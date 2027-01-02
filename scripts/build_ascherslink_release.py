# -*- coding: utf-8 -*-
"""Recipe-driven CurseForge pack builder: AschersLink replaces NetFix.

Reads pack-recipe.json (repo root by default) for version, base zip SHA-256, mod
add/remove list, expected mod count and expected output zip SHA-256.
Output zip is deterministic (fixed entry timestamps/order/compression), so the
same inputs reproduce the exact expected_output_sha256.

Only logical changes to the base zip:
  1. remove_mods deleted from overrides/mods/
  2. add_mods copied into overrides/mods/
  3. replacement_mods (opt-in recipe field) overwrite extra perf jars in overrides/mods/
  4. extra_overrides (opt-in recipe field) add/overwrite extra files under overrides/
     (for example the JDK21 jvmdowngrader-17 dependency cache under overrides/falsepattern/)
  5. manifest.json version updated + modlist.html regenerated
No other overrides (configs, resourcepacks, shaderpacks, options.txt) are touched.
CLI --base-zip / --al-jar / --out-dir / --out-zip override recipe defaults.
Existing out-dir (if any) is renamed to a timestamped .bak_* folder, never deleted.
"""
import argparse
import hashlib
import html
import json
import os
import shutil
import re
import subprocess
import tempfile
import time
import urllib.request
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


SHA256_RE = re.compile(r'^[0-9a-fA-F]{64}$')


def require_sha256(value, label):
    """Reject absent, empty or malformed checksums (--no-verify-output-hash must not bypass inputs)."""
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value.strip()):
        raise SystemExit(f'{label}: a non-empty 64-hex-character sha256 is required, got {value!r}')
    return value.strip().lower()


def repo_relative(path, repo_root, label):
    """Resolve a recipe-local input relative to the repository root, not the process cwd."""
    if not isinstance(path, str) or not path.strip():
        raise SystemExit(f'{label}: missing path')
    candidate = path if os.path.isabs(path) else os.path.join(repo_root, path.replace('/', os.sep))
    resolved = os.path.realpath(candidate)
    root = os.path.realpath(repo_root)
    if os.path.commonpath([root, resolved]) != root:
        raise SystemExit(f'{label}: path escapes the repository root: {path}')
    return resolved


WINDOWS_RESERVED_NAMES = frozenset(
    {'con', 'prn', 'aux', 'nul'} | {'com%d' % i for i in range(1, 10)} | {'lpt%d' % i for i in range(1, 10)}
)


def validate_relative_parts(relative, label):
    """Reject Windows aliases and device names before they can normalize into protected targets."""
    if not isinstance(relative, str) or not relative.strip():
        raise SystemExit('%s: empty relative destination' % label)
    normalized = relative.replace('\\', '/')
    if os.path.isabs(normalized) or normalized.startswith('/') or re.match(r'^[A-Za-z]:', normalized):
        raise SystemExit('%s: absolute destination not allowed: %s' % (label, relative))
    parts = [p for p in normalized.split('/') if p not in ('', '.')]
    if any(p == '..' for p in parts) or not parts:
        raise SystemExit('%s: destination may not contain .. or be empty: %s' % (label, relative))
    for part in parts:
        if ':' in part or any(ord(c) < 32 for c in part):
            raise SystemExit('%s: invalid Windows path segment: %s' % (label, relative))
        if part != part.rstrip('. ') or part.strip() != part:
            raise SystemExit('%s: Windows alias (trailing dot/space) not allowed: %s' % (label, relative))
        if part.split('.', 1)[0].lower() in WINDOWS_RESERVED_NAMES:
            raise SystemExit('%s: reserved Windows device name not allowed: %s' % (label, relative))
    return parts


def safe_child(base_dir, relative, label):
    """Join a recipe-supplied relative target and refuse absolute paths or escapes."""
    parts = validate_relative_parts(relative, label)
    base_abs = os.path.realpath(base_dir)
    target = os.path.realpath(os.path.join(base_abs, *parts))
    if (os.path.normcase(os.path.commonpath([base_abs, target])) != os.path.normcase(base_abs)
            or os.path.normcase(target) == os.path.normcase(base_abs)):
        raise SystemExit('%s: destination escapes %s: %s' % (label, base_abs, relative))
    return target, '/'.join(parts)


def snapshot_verified(source, expected, label, snapshot_dir):
    """Copy once into a private staging snapshot and hash the copied bytes."""
    expected = require_sha256(expected, label)
    name = os.path.basename(source)
    snap = tempfile.mkdtemp(prefix='al_input_', dir=snapshot_dir)
    target = os.path.join(snap, name)
    shutil.copyfile(source, target)
    actual = sha256_file(target)
    if actual != expected:
        raise SystemExit(f'{label}: SHA-256 mismatch after snapshot: {actual} != {expected}')
    return target, actual


def verify_submodule_head(repo_root, al_entry, skip=False):
    rel = al_entry.get('submodule_path')
    expected = al_entry.get('source_commit')
    if not rel or not expected:
        return 'not configured in recipe'
    if skip:
        return 'skipped by CLI flag'
    sub_dir = os.path.join(repo_root, rel)
    if not os.path.exists(os.path.join(sub_dir, '.git')):
        raise SystemExit(
            f'Submodule not initialized at {sub_dir}. Run: git submodule update --init '
            '(or pass --skip-submodule-check for non-git source archives).')
    r = subprocess.run(['git', '-C', sub_dir, 'rev-parse', 'HEAD'], capture_output=True, text=True)
    head = (r.stdout or '').strip()
    if r.returncode != 0 or head.lower() != expected.lower():
        raise SystemExit(
            f'Submodule HEAD mismatch at {rel}: HEAD={head or r.stderr.strip()} != recipe source_commit={expected}. '
            'Bump submodule and pack-recipe.json together so they match, or pass --skip-submodule-check.')
    return head


def verify_required_mods(mods_dir, jars, required_mods):
    """Hard gate: perf/non-optional mods that must exist with exact SHA-256."""
    for req in required_mods:
        name = req['file']
        if name not in jars:
            raise SystemExit(f'Required mod missing from pack: {name} (reason: {req.get("reason", "")})')
        expected = require_sha256(req.get('sha256'), f'required mod {name}')
        actual = sha256_file(os.path.join(mods_dir, name))
        if actual != expected:
            raise SystemExit(f'Required mod SHA-256 mismatch for {name}: {actual} != {expected}')
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--recipe', default=os.path.join(REPO_ROOT, 'pack-recipe.json'))
    ap.add_argument('--base-zip', default=None, help='Upstream base CF zip path (default: recipe base.zip_name under the repository root)')
    ap.add_argument('--al-jar', default=None, help='AschersLink jar path (default: recipe add_mods[0].file under the repository root)')
    ap.add_argument('--expected-al-sha256', default=None, help='Override expected AschersLink SHA-256')
    ap.add_argument('--out-dir', default=None)
    ap.add_argument('--out-zip', default=None)
    ap.add_argument('--version', default=None, help='Override target manifest version')
    ap.add_argument('--no-verify-output-hash', action='store_true',
                    help='Do not fail when output zip SHA-256 differs from recipe expected_output_sha256')
    ap.add_argument('--skip-submodule-check', action='store_true',
                    help='Skip verifying submodule HEAD equals recipe source_commit')
    args = ap.parse_args()

    with open(args.recipe, encoding='utf-8') as f:
        recipe = json.load(f)

    version = args.version or recipe['target_version']
    add_mods = recipe['add_mods']
    if len(add_mods) != 1:
        raise SystemExit('This pack variant expects exactly one add_mods entry in pack-recipe.json')
    al_entry = add_mods[0]
    remove_mods = list(recipe['remove_mods'])
    expected_mod_count = int(recipe['expected_mod_jar_count'])
    forbidden_substr = tuple(s.lower() for s in recipe['forbidden_mod_substrings'])
    add_mod_name = al_entry['file']

    sub_head_state = verify_submodule_head(REPO_ROOT, al_entry, args.skip_submodule_check)

    # Recipe-local inputs (pack_inputs/, fallback jar) resolve against the repository
    # root so invoking the script from any working directory behaves identically.
    base_zip = args.base_zip or repo_relative(recipe['base']['zip_name'], REPO_ROOT, 'base zip')
    if args.al_jar:
        al_jar = args.al_jar
    elif al_entry.get('jar_url'):
        dl_dir = tempfile.mkdtemp(prefix='al_jar_dl_')
        al_jar = os.path.join(dl_dir, add_mod_name)
        urllib.request.urlretrieve(al_entry['jar_url'], al_jar)
    else:
        al_jar = repo_relative(al_entry['file'], REPO_ROOT, 'AschersLink jar')
    expected_al_sha = args.expected_al_sha256 or al_entry['sha256']
    out_dir = args.out_dir or os.path.join('./build', version)
    out_zip = args.out_zip or os.path.join('./build', recipe['output_zip_name'])

    base_sha = sha256_file(base_zip)
    expected_base_sha = recipe['base'].get('sha256')
    if expected_base_sha and base_sha != expected_base_sha:
        raise SystemExit(f'Base zip SHA-256 mismatch: {base_sha} != {expected_base_sha}')

    al_sha = sha256_file(al_jar)
    if al_sha != expected_al_sha:
        raise SystemExit(f'AschersLink jar SHA-256 mismatch: {al_sha} != {expected_al_sha}')

    parent = os.path.dirname(os.path.abspath(out_dir))
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix='al_rel_stage_', dir=parent)
    snapshots = tempfile.mkdtemp(prefix='al_inputs_', dir=parent)
    try:
        replacement_mods = list(recipe.get('replacement_mods') or [])
        extra_overrides = list(recipe.get('extra_overrides') or [])
        replacements = []
        for item in replacement_mods:
            raw_src = item.get('local_path') or item['file']
            src = repo_relative(raw_src, REPO_ROOT, 'replacement mod')
            if not os.path.isfile(src):
                raise SystemExit(f"Replacement mod input missing: {raw_src}")
            expected = require_sha256(item.get('sha256'), f"replacement mod {item.get('file')}")
            snap, actual = snapshot_verified(src, expected, f"replacement mod {item.get('file')}", snapshots)
            replacements.append((item['file'], snap, actual))
        extras = []
        for item in extra_overrides:
            raw_src = item.get('local_path')
            rel = item.get('path')
            if not raw_src or not rel:
                raise SystemExit(f"Extra override input missing: {item}")
            src = repo_relative(raw_src, REPO_ROOT, 'extra override')
            if not os.path.isfile(src):
                raise SystemExit(f"Extra override input missing: {raw_src}")
            expected = require_sha256(item.get('sha256'), f"extra override {rel}")
            snap, actual = snapshot_verified(src, expected, f"extra override {rel}", snapshots)
            extras.append((rel.replace('\\', '/'), snap, actual))

        # Validate every destination before creating directories or copying anything.
        replacements = [(name, safe_child(os.path.join(stage, 'overrides', 'mods'), name,
                                         f"replacement mod {name}")[0], src, actual)
                        for name, src, actual in replacements]
        extras = [(rel, safe_child(stage, rel, f"extra override {rel}")[0], src, actual)
                  for rel, src, actual in extras]

        with zipfile.ZipFile(base_zip) as z:
            z.extractall(stage)

        mods_dir = os.path.join(stage, 'overrides', 'mods')
        for rm_name in remove_mods:
            old_path = os.path.join(mods_dir, rm_name)
            if not os.path.isfile(old_path):
                raise SystemExit(f'{rm_name} not found in base zip mods')
            os.remove(old_path)
        shutil.copy2(al_jar, os.path.join(mods_dir, add_mod_name))
        for name, target, src, _actual in replacements:
            shutil.copyfile(src, target)
        for rel, target, src, _actual in extras:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(src, target)

        jars = sorted(f for f in os.listdir(mods_dir) if f.lower().endswith('.jar'))
        verify_required_mods(mods_dir, jars, recipe.get('required_mods') or [])
        if len(jars) != expected_mod_count:
            raise SystemExit(f'Expected {expected_mod_count} mod jars, got {len(jars)}')
        for j in jars:
            low = j.lower()
            if j != add_mod_name and any(s in low for s in forbidden_substr):
                raise SystemExit(f'Forbidden overlapping network/compression mod present: {j}')

        manifest_path = os.path.join(stage, 'manifest.json')
        with open(manifest_path, encoding='utf-8') as f:
            manifest = json.load(f)
        if manifest.get('name') != recipe['pack_name'] or manifest.get('files') != []:
            raise SystemExit('Unexpected upstream manifest shape')
        manifest['version'] = version
        with open(manifest_path, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
            f.write('\n')

        title = f"灰烬余晖 · Aschers' Requiem {version}"
        lis = '\n'.join(f'<li>{html.escape(j)}</li>' for j in sorted(jars, key=str.lower))
        ml = (
            f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{html.escape(title)}</title></head>\n'
            f'<body><h1>{html.escape(title)}</h1>\n'
            '<p>Minecraft 1.7.10 / Forge 10.13.4.1614 · 模组全部随包内置（manifest files 为空，经 overrides 提供）</p>\n'
            '<p>基座：v0.4.2-perf（完整保留 Lumi 与 TickIndex 性能模组；FCC 的 libdeflate 压缩已内置于 AschersLink，故移除独立 FCC jar 与 NetFix）。</p>\n'
            '<p>联机网络栈：AschersLink（基于 Keel 1.7.10 fork 的私有整合模组，合并 NetFix 要点、libdeflate 与 Better LAN）。</p>\n'
            f'<ul>\n{lis}\n</ul>\n</body></html>\n'
        )
        with open(os.path.join(stage, 'modlist.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(ml)

        # Build and verify the zip from the private staging tree before publishing
        # either the output directory or the zip. A bad output hash must leave
        # no unverified release artifact behind.
        tmp_zip = out_zip + '.tmp'
        n_entries = 0
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for dp, dn, fn in os.walk(stage):
                dn.sort()
                fn.sort()
                for name in fn:
                    p = os.path.join(dp, name)
                    arc = os.path.relpath(p, stage).replace(os.sep, '/')
                    zi = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = (0o644 & 0xFFFF) << 16
                    with open(p, 'rb') as f:
                        z.writestr(zi, f.read(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                    n_entries += 1
        zsha = sha256_file(tmp_zip)
        expected_out_sha = recipe.get('expected_output_sha256')
        hash_ok = (not expected_out_sha) or (zsha == expected_out_sha)
        if expected_out_sha and not hash_ok and not args.no_verify_output_hash:
            os.remove(tmp_zip)
            raise SystemExit(
                f'Output zip SHA-256 differs from recipe: {zsha} != {expected_out_sha}. '
                'If inputs were intentionally changed, update pack-recipe.json or pass --no-verify-output-hash.')

        if os.path.exists(out_dir):
            bak = out_dir + '.bak_' + time.strftime('%Y%m%d_%H%M%S')
            os.rename(out_dir, bak)
            print('existing out-dir moved to', bak)
        os.rename(stage, out_dir)
        stage = None
        os.replace(tmp_zip, out_zip)
        with open(out_zip + '.sha256.txt', 'w', encoding='utf-8') as f:
            f.write(f'{zsha}  {os.path.basename(out_zip)}\n')
        print(json.dumps({
            'zip': out_zip, 'zip_bytes': os.path.getsize(out_zip), 'zip_sha256': zsha,
            'matches_recipe_expected_sha256': hash_ok,
            'entries': n_entries, 'mod_jars': len(jars), 'al_jar_sha256': al_sha,
            'replacement_mods': [name for name, _t, _s, _h in replacements],
            'extra_overrides': [rel for rel, _t, _s, _h in extras],
            'base_zip_sha256': base_sha, 'recipe_version': version,
            'submodule_head_check': sub_head_state,
        }, ensure_ascii=False, indent=2))
    finally:
        if snapshots and os.path.isdir(snapshots):
            shutil.rmtree(snapshots, ignore_errors=True)
        if stage and os.path.isdir(stage):
            print('WARN leftover stage dir (not auto-deleted to avoid bulk-delete guard):', stage)


if __name__ == '__main__':
    main()
