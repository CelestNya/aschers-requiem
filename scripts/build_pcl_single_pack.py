# -*- coding: utf-8 -*-
"""Build the deterministic single-file PCL ordinary-zip pack (JDK21 + lwjgl3ify + Netty 4.1).

Reads pack-recipe.json from the pack root (repo root is the parent of scripts/).
All recipe inputs (base zip, AschersLink jar, replacement_mods, extra_mods,
extra_overrides) are copied to a private snapshot and verified against their
SHA-256 before anything is staged. External JDK21 delivery-lab assets and the vanilla version
reference JSON are snapshotted too; the real PCL2 instance is never read.

Byte-exact output requires CPython linked against stock upstream zlib, not
zlib-ng: Python 3.14.3 with zlib 1.3.2 reproduces the recipe hash, while
zlib-ng builds produce a different compressed stream at compresslevel 6.

Usage:
  python -X utf8 scripts/build_pcl_single_pack.py --lab-dir DIR [--ref-json FILE]
         [--base-zip FILE] [--al-jar FILE] [--out-dir DIR] [--no-verify-output-hash]

--lab-dir (or PACK_PCL_LAB_DIR) is required: it points to the external JDK21
delivery-lab assets (generated_classpath_netty41.txt, downloads/, runtime/gd).
--ref-json defaults to scripts/reference/pcl_single_pack_1.7.10.json. --base-zip
and --al-jar default to <parent of pack>/runtime/jdk21_lab/base/<base.zip_name>
and <parent of pack>/dist/<add_mods file>; pass them explicitly when building
from a worktree or another machine.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
import zlib

PACK_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(PACK_ROOT)
DEFAULT_REF_JSON = os.path.join(PACK_ROOT, 'scripts', 'reference', 'pcl_single_pack_1.7.10.json')

VER_NAME = '灰烬余晖'
DEFAULT_REMOVE_MODS = [
    'AschersRequiem-NetFix-1.0.jar',
    'fastchunkcodec-1.0.jar',
    'AschersRequiem-FullscreenFix-1.0.jar',
]
DEFAULT_FORBIDDEN = ('netfix', 'fastchunkcodec', 'keel', 'fullscreenfix')
LOCAL_COMPAT = {
    'mojang_netty_1.8.8_no_bootstrap.jar': (
        'local.aschers:mojang-netty:1.8.8',
        'local/aschers/mojang-netty/1.8.8/mojang-netty-1.8.8-no-bootstrap.jar'),
    'netty41_shim.jar': (
        'local.aschers:netty41-shim:1.0',
        'local/aschers/netty41-shim/1.0/netty41-shim.jar'),
}
COMPAT_CLIENT_JAR = 'client_1.7.10_netty41_compat.jar'
SHA256_RE = re.compile(r'^[0-9a-fA-F]{64}$')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def require_sha256(value, label):
    """Reject absent, empty or malformed checksums (--no-verify-output-hash never bypasses inputs)."""
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value.strip()):
        raise SystemExit('%s: a non-empty 64-hex-character sha256 is required, got %r' % (label, value))
    return value.strip().lower()


def require_file(path, expected_sha=None, label=None):
    tag = label or os.path.basename(path)
    if not os.path.isfile(path):
        raise SystemExit('missing input (%s): %s' % (tag, path))
    if expected_sha is not None:
        expected = require_sha256(expected_sha, tag)
        actual = sha256(path)
        if actual != expected:
            raise SystemExit('%s: sha256 mismatch: %s != %s' % (tag, actual, expected))
    return path


def repo_relative(path, repo_root, label):
    """Resolve a recipe-local input relative to the repository root, not the process cwd."""
    if not isinstance(path, str) or not path.strip():
        raise SystemExit('%s: missing path' % label)
    candidate = path if os.path.isabs(path) else os.path.join(repo_root, path.replace('/', os.sep))
    resolved = os.path.realpath(candidate)
    root = os.path.realpath(repo_root)
    if os.path.commonpath([root, resolved]) != root:
        raise SystemExit('%s: path escapes the repository root: %s' % (label, path))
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


def snapshot_input(source, label, snapshot_dir, expected_sha=None):
    """Copy once into a private snapshot, then hash/verify the copied bytes."""
    if not isinstance(source, str) or not os.path.isfile(source):
        raise SystemExit('missing input (%s): %s' % (label, source))
    expected = require_sha256(expected_sha, label) if expected_sha is not None else None
    snap_dir = tempfile.mkdtemp(prefix='pcl_input_', dir=snapshot_dir)
    target = os.path.join(snap_dir, os.path.basename(source))
    shutil.copyfile(source, target)
    actual = sha256(target)
    if expected is not None and actual != expected:
        raise SystemExit('%s: SHA-256 mismatch after snapshot: %s != %s' % (label, actual, expected))
    return target, actual


def build_maven_index(version_json):
    idx = {}
    for lib in version_json.get('libraries', []):
        name = lib.get('name')
        dls = lib.get('downloads') or {}
        art = dls.get('artifact') or {}
        if art.get('path') and art.get('url'):
            idx[art['path']] = (name, art['url'])
        for cl in (dls.get('classifiers') or {}).values():
            if cl.get('path') and cl.get('url'):
                idx[cl['path']] = (name, cl['url'])
    return idx


def infer_name_from_rel(rel):
    parts = rel.split('/')
    if len(parts) < 4:
        raise SystemExit('unexpected maven path: ' + rel)
    fname, version, artifact = parts[-1], parts[-2], parts[-3]
    group = '.'.join(parts[:-3])
    base = fname[:-4] if fname.endswith('.jar') else fname
    if base.startswith(artifact + '-' + version + '-'):
        return '%s:%s:%s:%s' % (group, artifact, version, base[len(artifact + '-' + version + '-'):])
    return '%s:%s:%s' % (group, artifact, version)


def build_libraries(cp_entries, idx, compat_paths):
    libs, local_files, skipped = [], {}, []
    for entry in cp_entries:
        e = entry.replace('\\', '/').strip()
        if not e or not e.lower().endswith('.jar'):
            continue
        b = os.path.basename(e)
        if '-natives-windows-x86.jar' in b or '-natives-windows-arm64.jar' in b:
            skipped.append(b)
            continue
        if b == COMPAT_CLIENT_JAR:
            continue
        if b in LOCAL_COMPAT:
            name, rel = LOCAL_COMPAT[b]
            libs.append({'name': name})
            local_files[rel] = require_file(compat_paths[b], label='compat jar ' + b)
            continue
        low = e.lower()
        if '/libraries/maven2/' in low:
            rel = e.split('/libraries/maven2/', 1)[1]
            url = 'https://repo1.maven.org/maven2/' + rel
        elif '/.minecraft/libraries/' in low:
            rel = e.split('/.minecraft/libraries/', 1)[1]
            url = 'https://libraries.minecraft.net/' + rel
        elif '/runtime/libraries/' in low:
            rel = e.split('/runtime/libraries/', 1)[1]
            url = 'https://maven.minecraftforge.net/' + rel
        elif '/runtime/downloads/netty41/' in low:
            rel = 'io/netty/' + b[:-4].split('-4.1.')[0] + '/4.1.93.Final/' + b
            url = 'https://repo1.maven.org/maven2/' + rel
        elif '/runtime/downloads/' in low:
            rel = None
        else:
            raise SystemExit('unmapped classpath entry: ' + e)

        if b == 'lwjgl3ify-3.1.3-forgePatches.jar':
            name = 'com.github.GTNewHorizons:lwjgl3ify:3.1.3:forgePatches'
            url = 'https://nexus.gtnewhorizons.com/repository/public/com/github/GTNewHorizons/lwjgl3ify/3.1.3/lwjgl3ify-3.1.3-forgePatches.jar'
        elif rel in idx:
            name, url = idx[rel]
        elif rel:
            name = infer_name_from_rel(rel)
        else:
            raise SystemExit('no maven coordinate for: ' + e)
        if url.startswith('https://repo1.maven.org/maven2/'):
            url = 'https://maven.aliyun.com/repository/public/' + url[len('https://repo1.maven.org/maven2/'):]
        libs.append({'name': name, 'downloads': {'artifact': {'url': url}}})
    return libs, local_files, skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--recipe', default=os.path.join(PACK_ROOT, 'pack-recipe.json'))
    ap.add_argument('--lab-dir', default=None, help='Required external JDK21 delivery-lab directory (or PACK_PCL_LAB_DIR)')
    ap.add_argument('--ref-json', default=DEFAULT_REF_JSON, help='Vanilla version reference JSON (default: scripts/reference/pcl_single_pack_1.7.10.json)')
    ap.add_argument('--base-zip', default=None)
    ap.add_argument('--al-jar', default=None)
    ap.add_argument('--out-dir', default=None)
    ap.add_argument('--no-verify-output-hash', action='store_true')
    args = ap.parse_args()

    recipe = json.load(io.open(args.recipe, encoding='utf-8'))
    lab_arg = args.lab_dir or os.environ.get('PACK_PCL_LAB_DIR')
    if not lab_arg:
        raise SystemExit('--lab-dir is required (or set PACK_PCL_LAB_DIR): external JDK21 delivery-lab assets are not part of the repository')
    lab = os.path.abspath(lab_arg)
    if not os.path.isdir(lab):
        raise SystemExit('lab dir does not exist: ' + lab)
    dl = os.path.join(lab, 'runtime', 'downloads')
    mc_opt = os.path.dirname(lab)
    ref_json_arg = os.path.abspath(args.ref_json or DEFAULT_REF_JSON)
    cp_path = os.path.join(lab, 'runtime', 'generated_classpath_netty41.txt')
    version_json_path = os.path.join(dl, 'version.json')
    java9args = os.path.join(dl, 'java9args.txt')
    lwjgl3ify_jar = os.path.join(lab, 'runtime', 'gd', 'mods', 'lwjgl3ify-3.1.3.jar')
    compat_client_path = os.path.join(dl, COMPAT_CLIENT_JAR)

    add_mods = recipe.get('add_mods') or []
    if len(add_mods) != 1:
        raise SystemExit('This pack variant expects exactly one add_mods entry in pack-recipe.json')
    al_entry = add_mods[0]
    remove_mods = list(recipe.get('remove_mods') or DEFAULT_REMOVE_MODS)
    forbidden = tuple(s.lower() for s in (recipe.get('forbidden_mod_substrings') or DEFAULT_FORBIDDEN))
    al_name = al_entry.get('file')
    if not isinstance(al_name, str) or not al_name or os.path.basename(al_name) != al_name or not al_name.lower().endswith('.jar'):
        raise SystemExit('invalid AschersLink jar file name in recipe: %r' % (al_name,))
    al_sha_expected = require_sha256(al_entry.get('sha256'), 'AschersLink jar')
    base_sha_expected = require_sha256(recipe['base'].get('sha256'), 'base zip')
    expected_out = None
    if recipe.get('expected_output_sha256'):
        expected_out = require_sha256(recipe['expected_output_sha256'], 'expected_output_sha256')
    output_zip_name = recipe.get('output_zip_name')
    if (not isinstance(output_zip_name, str) or not output_zip_name
            or os.path.basename(output_zip_name) != output_zip_name
            or not output_zip_name.lower().endswith('.zip')):
        raise SystemExit('invalid output_zip_name in recipe: %r' % (output_zip_name,))

    base_zip_arg = args.base_zip or os.path.join(
        REPO_ROOT, 'runtime', 'jdk21_lab', 'base', recipe['base']['zip_name'])
    al_jar_arg = args.al_jar or os.path.join(REPO_ROOT, 'dist', al_name)
    out_dir = os.path.abspath(args.out_dir or os.path.join(mc_opt, 'runtime', 'single_pack_build'))
    out_zip = os.path.join(out_dir, output_zip_name)
    stage = os.path.join(out_dir, 'stage')

    snapshots = tempfile.mkdtemp(prefix='pcl_pack_snap_')
    tmp_zip = None
    try:
        pins = recipe.get('lab_input_sha256') or {}
        if not isinstance(pins, dict):
            raise SystemExit('lab_input_sha256 must be a mapping if present')
        base_zip, _base_sha = snapshot_input(base_zip_arg, 'base zip', snapshots, base_sha_expected)
        al_jar, al_sha = snapshot_input(al_jar_arg, 'AschersLink jar', snapshots, al_sha_expected)
        if al_entry.get('bytes') is not None:
            if not isinstance(al_entry['bytes'], int) or os.path.getsize(al_jar) != al_entry['bytes']:
                raise SystemExit('AschersLink jar byte size mismatch')

        ref_path, _ref_sha = snapshot_input(ref_json_arg, 'reference json', snapshots, pins.get('reference_json'))
        cp_snap, _ = snapshot_input(cp_path, 'classpath file', snapshots, pins.get('classpath'))
        vj_path, _ = snapshot_input(version_json_path, 'lab version.json', snapshots, pins.get('version_json'))
        java9args_snap, _ = snapshot_input(java9args, 'java9args.txt', snapshots, pins.get('java9args'))
        lwjgl3ify_snap, _ = snapshot_input(lwjgl3ify_jar, 'lwjgl3ify jar', snapshots, pins.get('lwjgl3ify'))
        compat_client_snap, _ = snapshot_input(compat_client_path, 'compat client jar', snapshots, pins.get('compat_client'))
        compat_snaps = {}
        for name in LOCAL_COMPAT:
            compat_snaps[name], _ = snapshot_input(os.path.join(dl, name), 'compat jar ' + name, snapshots,
                                                   pins.get('compat:' + name))

        replacements = []
        for item in recipe.get('replacement_mods') or []:
            name = item.get('file')
            if (not isinstance(name, str) or not name or os.path.basename(name) != name
                    or '/' in name or '\\' in name or not name.lower().endswith('.jar')):
                raise SystemExit('invalid replacement mod file name: %r' % (name,))
            label = 'replacement mod %s' % name
            raw_src = item.get('local_path') or name
            src = repo_relative(raw_src, PACK_ROOT, label)
            expected = require_sha256(item.get('sha256'), label)
            snap, actual = snapshot_input(src, label, snapshots, expected)
            replacements.append((name, snap, actual))
        extra_mods = []
        for item in recipe.get('extra_mods') or []:
            name = item.get('file')
            if (not isinstance(name, str) or not name or os.path.basename(name) != name
                    or '/' in name or '\\' in name or not name.lower().endswith('.jar')):
                raise SystemExit('invalid extra mod file name: %r' % (name,))
            label = 'extra mod %s' % name
            raw_src = item.get('local_path')
            if not raw_src:
                raise SystemExit('extra mod input missing: %r' % (item,))
            src = repo_relative(raw_src, PACK_ROOT, label)
            expected = require_sha256(item.get('sha256'), label)
            snap, actual = snapshot_input(src, label, snapshots, expected)
            if item.get('bytes') is not None:
                if not isinstance(item['bytes'], int) or os.path.getsize(snap) != item['bytes']:
                    raise SystemExit('extra mod %s byte size mismatch' % name)
            extra_mods.append((name, snap, actual))
        extras = []
        for item in recipe.get('extra_overrides') or []:
            raw_src = item.get('local_path')
            rel = item.get('path')
            label = 'extra override %s' % rel
            if not raw_src or not rel:
                raise SystemExit('extra override input missing: %r' % (item,))
            src = repo_relative(raw_src, PACK_ROOT, label)
            expected = require_sha256(item.get('sha256'), label)
            snap, actual = snapshot_input(src, label, snapshots, expected)
            rel = rel.replace('\\', '/')
            if not rel.startswith('overrides/'):
                raise SystemExit('extra override must start with overrides/: ' + rel)
            extras.append((rel, snap, actual))

        ver_dir_planned = os.path.join(stage, 'versions', VER_NAME)
        mods_dir_planned = os.path.join(ver_dir_planned, 'mods')
        al_target, _ = safe_child(mods_dir_planned, al_name, 'AschersLink jar')
        lwjgl_filename = os.path.basename(lwjgl3ify_snap)
        lwjgl_target, _ = safe_child(mods_dir_planned, lwjgl_filename, 'lwjgl3ify jar')
        safe_replacements = []
        for name, snap, actual in replacements:
            target, _ = safe_child(mods_dir_planned, name, 'replacement mod %s' % name)
            safe_replacements.append((name, target, snap, actual))
        replacements = safe_replacements
        safe_extras = []
        reserved = (VER_NAME + '.json', VER_NAME + '.jar', 'java9args.txt')
        for rel, snap, actual in extras:
            target, canonical = safe_child(ver_dir_planned, rel[len('overrides/'):], 'extra override ' + rel)
            low = canonical.lower()
            if low.split('/')[0] in ('mods', 'pcl') or low in reserved:
                raise SystemExit('extra override may not target reserved version files: ' + rel)
            safe_extras.append((rel, target, snap, actual))
        extras = safe_extras
        safe_extra_mods = []
        for name, snap, actual in extra_mods:
            target, _ = safe_child(mods_dir_planned, name, 'extra mod %s' % name)
            if any(name.casefold() == existing.casefold() for existing in remove_mods):
                raise SystemExit('extra mod is also listed in remove_mods: ' + name)
            safe_extra_mods.append((name, target, snap, actual))
        extra_mods = safe_extra_mods
        seen_mod_names = {}
        for existing in [al_name, lwjgl_filename] + [x[0] for x in replacements] + [x[0] for x in extra_mods]:
            key = existing.casefold()
            if key in seen_mod_names:
                raise SystemExit('duplicate mod jar name: ' + existing)
            seen_mod_names[key] = True

        with io.open(ref_path, encoding='utf-8') as f:
            ref = json.load(f)
        for key in ('main_class', 'minecraftArguments', 'assetIndex', 'downloads'):
            if key not in ref:
                raise SystemExit('reference json missing field: ' + key)
        try:
            client_url = ref['downloads']['client']['url']
        except (KeyError, TypeError):
            raise SystemExit('reference json missing downloads.client.url')
        cp_entries = [x for x in io.open(cp_snap, encoding='utf-8').read().strip().split(';') if x]
        with io.open(vj_path, encoding='utf-8') as f:
            vj = json.load(f)
        libs, local_files, skipped = build_libraries(cp_entries, build_maven_index(vj), compat_snaps)
        print('classpath entries:', len(cp_entries), '| libraries:', len(libs),
              '| local compat:', len(local_files), '| skipped non-x64 natives:', len(skipped))

        if os.path.isdir(stage):
            raise SystemExit('stage dir already exists, inspect before rerun: ' + stage)
        os.makedirs(stage)

        with zipfile.ZipFile(base_zip) as z:
            for info in z.infolist():
                if not info.filename.startswith('overrides/') or info.is_dir():
                    continue
                rel = info.filename[len('overrides/'):]
                target, _ = safe_child(ver_dir_planned, rel, 'base zip member ' + info.filename)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, 'wb') as dst:
                    shutil.copyfileobj(src, dst)

        mods_dir = os.path.join(ver_dir_planned, 'mods')
        for name in remove_mods:
            p = os.path.join(mods_dir, name)
            if not os.path.isfile(p):
                raise SystemExit('base mod missing: ' + name)
            os.remove(p)
        shutil.copy2(al_jar, al_target)
        shutil.copy2(lwjgl3ify_snap, lwjgl_target)
        for _name, target, snap, _actual in replacements:
            shutil.copyfile(snap, target)
        for _name, target, snap, _actual in extra_mods:
            shutil.copyfile(snap, target)
        jars = sorted(f for f in os.listdir(mods_dir) if f.lower().endswith('.jar'))
        expected_count = recipe.get('expected_mod_jar_count', 35)
        if not isinstance(expected_count, int) or len(jars) != expected_count:
            raise SystemExit('expected %d mod jars, got %d' % (expected_count, len(jars)))
        for item in recipe.get('required_mods') or []:
            name = item.get('file')
            exp = require_sha256(item.get('sha256'), 'required mod %s' % name)
            if not isinstance(name, str) or os.path.basename(name) != name or name not in jars:
                raise SystemExit('required mod missing: %s' % name)
            if sha256(os.path.join(mods_dir, name)) != exp:
                raise SystemExit('required mod mismatch: ' + name)
        for j in jars:
            if j != os.path.basename(al_target) and any(s in j.lower() for s in forbidden):
                raise SystemExit('forbidden mod present: ' + j)
        for _rel, target, snap, _actual in extras:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(snap, target)

        version_doc = {
            'id': VER_NAME,
            'jar': VER_NAME,
            'mainClass': ref['main_class'],
            'minecraftArguments': ref['minecraftArguments'],
            'assets': ref.get('assets', '1.7.10'),
            'assetIndex': ref['assetIndex'],
            'downloads': {'client': {'url': client_url}},
            'libraries': libs,
            'releaseTime': '2027-01-02T00:00:00+00:00',
            'time': '2027-01-02T00:00:00+00:00',
            'type': 'release',
        }
        with io.open(os.path.join(ver_dir_planned, VER_NAME + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(version_doc, f, ensure_ascii=False, indent=2)
            f.write('\n')

        shutil.copy2(compat_client_snap, os.path.join(ver_dir_planned, VER_NAME + '.jar'))
        shutil.copy2(java9args_snap, os.path.join(ver_dir_planned, 'java9args.txt'))
        for rel, src in local_files.items():
            dst = os.path.join(stage, 'libraries', rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

        pcl_dir = os.path.join(ver_dir_planned, 'PCL')
        os.makedirs(pcl_dir, exist_ok=True)
        with io.open(os.path.join(pcl_dir, 'Setup.ini'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join([
                'VersionArgumentIndie:1',
                'VersionArgumentIndieV2:True',
                'VersionArgumentJavaV2:1',
                'VersionArgumentJavaRange:[21,22)',
                'VersionAdvanceGC:1',
                'VersionAdvanceJvm:@java9args.txt '
                '-Dfml.ignoreInvalidMinecraftCertificates=true '
                '-Dio.netty.allocator.type=unpooled '
                '-Dio.netty.noPreferDirect=true -Dfml.readTimeout=120',
                '',
            ]))
        with io.open(os.path.join(pcl_dir, 'config.json'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('{"InstanceMigratedJava": true}\n')

        os.makedirs(out_dir, exist_ok=True)
        tmp_zip = out_zip + '.tmp'
        n = 0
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
                    n += 1
        zsha = sha256(tmp_zip)
        if expected_out and zsha != expected_out and not args.no_verify_output_hash:
            hint = ''
            if 'zlib-ng' in zlib.ZLIB_RUNTIME_VERSION.lower():
                hint = (' Hint: this Python uses zlib-ng (%s); byte-exact output requires CPython with stock zlib (e.g. Python 3.14.3 / zlib 1.3.2). Pass --no-verify-output-hash only to inspect a non-release build.' % zlib.ZLIB_RUNTIME_VERSION)
            raise SystemExit('output zip sha256 differs from recipe: %s != %s.%s' % (zsha, expected_out, hint))
        os.replace(tmp_zip, out_zip)
        tmp_zip = None
        with io.open(out_zip + '.sha256.txt', 'w', encoding='utf-8', newline='\n') as f:
            f.write('%s  %s\n' % (zsha, os.path.basename(out_zip)))
        print(json.dumps({
            'zip': out_zip,
            'bytes': os.path.getsize(out_zip),
            'sha256': zsha,
            'matches_recipe': zsha == expected_out if expected_out else None,
            'entries': n,
            'mod_jars': len(jars),
            'libraries': len(libs),
            'replacements': [x[0] for x in replacements],
            'extra_mods': [x[0] for x in extra_mods],
            'extra_overrides': [x[0] for x in extras],
            'local_compat_files': sorted(local_files),
            'skipped_natives': sorted(set(skipped)),
            'main_class': ref['main_class'],
            'zlib_runtime_version': zlib.ZLIB_RUNTIME_VERSION,
        }, ensure_ascii=False, indent=2))
    finally:
        if tmp_zip and os.path.isfile(tmp_zip):
            os.remove(tmp_zip)
        shutil.rmtree(snapshots, ignore_errors=True)


if __name__ == '__main__':
    main()
