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
        actual = sha256_file(os.path.join(mods_dir, name))
        if req.get('sha256') and actual != req['sha256']:
            raise SystemExit(f'Required mod SHA-256 mismatch for {name}: {actual} != {req["sha256"]}')
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--recipe', default=os.path.join(REPO_ROOT, 'pack-recipe.json'))
    ap.add_argument('--base-zip', default=None, help='Upstream base CF zip path (default: recipe base.zip_name in cwd)')
    ap.add_argument('--al-jar', default=None, help='AschersLink jar path (default: recipe add_mods[0].file in cwd)')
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

    base_zip = args.base_zip or recipe['base']['zip_name']
    if args.al_jar:
        al_jar = args.al_jar
    elif al_entry.get('jar_url'):
        dl_dir = tempfile.mkdtemp(prefix='al_jar_dl_')
        al_jar = os.path.join(dl_dir, add_mod_name)
        urllib.request.urlretrieve(al_entry['jar_url'], al_jar)
    else:
        al_jar = al_entry['file']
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

    replacement_mods = list(recipe.get('replacement_mods') or [])
    extra_overrides = list(recipe.get('extra_overrides') or [])
    replacements = []
    for item in replacement_mods:
        src = item.get('local_path') or item['file']
        if not os.path.isfile(src):
            raise SystemExit(f"Replacement mod input missing: {src}")
        actual = sha256_file(src)
        expected = item.get('sha256')
        if expected and actual != expected:
            raise SystemExit(f"Replacement mod SHA-256 mismatch for {item['file']}: {actual} != {expected}")
        replacements.append((item['file'], src, actual))
    extras = []
    for item in extra_overrides:
        src = item.get('local_path')
        rel = item.get('path')
        if not src or not rel or not os.path.isfile(src):
            raise SystemExit(f"Extra override input missing: {item}")
        actual = sha256_file(src)
        expected = item.get('sha256')
        if expected and actual != expected:
            raise SystemExit(f"Extra override SHA-256 mismatch for {rel}: {actual} != {expected}")
        extras.append((rel.replace('\\', '/'), src, actual))

    parent = os.path.dirname(os.path.abspath(out_dir))
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix='al_rel_stage_', dir=parent)
    try:
        with zipfile.ZipFile(base_zip) as z:
            z.extractall(stage)

        mods_dir = os.path.join(stage, 'overrides', 'mods')
        for rm_name in remove_mods:
            old_path = os.path.join(mods_dir, rm_name)
            if not os.path.isfile(old_path):
                raise SystemExit(f'{rm_name} not found in base zip mods')
            os.remove(old_path)
        shutil.copy2(al_jar, os.path.join(mods_dir, add_mod_name))
        for name, src, _actual in replacements:
            shutil.copy2(src, os.path.join(mods_dir, name))
        for rel, src, _actual in extras:
            target = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(src, target)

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

        if os.path.exists(out_dir):
            bak = out_dir + '.bak_' + time.strftime('%Y%m%d_%H%M%S')
            os.rename(out_dir, bak)
            print('existing out-dir moved to', bak)
        os.rename(stage, out_dir)
        stage = None

        tmp_zip = out_zip + '.tmp'
        n_entries = 0
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for dp, dn, fn in os.walk(out_dir):
                dn.sort()
                fn.sort()
                for name in fn:
                    p = os.path.join(dp, name)
                    arc = os.path.relpath(p, out_dir).replace(os.sep, '/')
                    zi = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = (0o644 & 0xFFFF) << 16
                    with open(p, 'rb') as f:
                        z.writestr(zi, f.read(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                    n_entries += 1
        os.replace(tmp_zip, out_zip)
        zsha = sha256_file(out_zip)
        expected_out_sha = recipe.get('expected_output_sha256')
        hash_ok = (not expected_out_sha) or (zsha == expected_out_sha)
        with open(out_zip + '.sha256.txt', 'w', encoding='utf-8') as f:
            f.write(f'{zsha}  {os.path.basename(out_zip)}\n')
        print(json.dumps({
            'zip': out_zip, 'zip_bytes': os.path.getsize(out_zip), 'zip_sha256': zsha,
            'matches_recipe_expected_sha256': hash_ok,
            'entries': n_entries, 'mod_jars': len(jars), 'al_jar_sha256': al_sha,
            'replacement_mods': [name for name, _s, _h in replacements],
            'extra_overrides': [rel for rel, _s, _h in extras],
            'base_zip_sha256': base_sha, 'recipe_version': version,
            'submodule_head_check': sub_head_state,
        }, ensure_ascii=False, indent=2))
        if expected_out_sha and not hash_ok and not args.no_verify_output_hash:
            raise SystemExit(
                f'Output zip SHA-256 differs from recipe: {zsha} != {expected_out_sha}. '
                'If inputs were intentionally changed, update pack-recipe.json or pass --no-verify-output-hash.')
    finally:
        if stage and os.path.isdir(stage):
            print('WARN leftover stage dir (not auto-deleted to avoid bulk-delete guard):', stage)


if __name__ == '__main__':
    main()
