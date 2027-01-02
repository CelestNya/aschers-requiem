# -*- coding: utf-8 -*-
"""Build the deterministic single-file PCL ordinary-zip pack (JDK21 + lwjgl3ify + Netty 4.1).

Reads pack-recipe.json from the pack root (repo root is the parent of scripts/).
All recipe inputs (base zip, AschersLink jar, replacement_mods, extra_overrides)
are verified against their SHA-256 before anything is staged.

Usage:
  python -X utf8 scripts/build_pcl_single_pack.py [--lab-dir DIR] [--base-zip FILE]
         [--al-jar FILE] [--out-dir DIR] [--no-verify-output-hash]

--lab-dir points to the JDK21 delivery-lab assets (launch_ref_jdk21_netty41.json,
generated_classpath_netty41.txt, downloads/, runtime/natives). Default is this
machine's mc_opt/jdk21_fork; pass the directory when building elsewhere.
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import zipfile

PACK_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(PACK_ROOT)
DEFAULT_LAB = r'C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\jdk21_fork'
MC_OPT_ROOT = os.path.dirname(DEFAULT_LAB)
REAL_INSTANCE = r'D:\Program\PCL2\.minecraft\versions\灰烬余晖'

VER_NAME = '灰烬余晖'
REMOVE_MODS = [
    'AschersRequiem-NetFix-1.0.jar',
    'fastchunkcodec-1.0.jar',
    'AschersRequiem-FullscreenFix-1.0.jar',
]
FORBIDDEN = ('netfix', 'fastchunkcodec', 'keel', 'fullscreenfix')
LOCAL_COMPAT = {
    'mojang_netty_1.8.8_no_bootstrap.jar': (
        'local.aschers:mojang-netty:1.8.8',
        'local/aschers/mojang-netty/1.8.8/mojang-netty-1.8.8-no-bootstrap.jar'),
    'netty41_shim.jar': (
        'local.aschers:netty41-shim:1.0',
        'local/aschers/netty41-shim/1.0/netty41-shim.jar'),
}
COMPAT_CLIENT_JAR = 'client_1.7.10_netty41_compat.jar'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def require_file(path, expected_sha=None, label=None):
    tag = label or os.path.basename(path)
    if not os.path.isfile(path):
        raise SystemExit('missing input (%s): %s' % (tag, path))
    if expected_sha:
        if not isinstance(expected_sha, str) or len(expected_sha.strip()) != 64:
            raise SystemExit('%s: a 64-hex sha256 is required' % tag)
        actual = sha256(path)
        if actual != expected_sha.strip().lower():
            raise SystemExit('%s: sha256 mismatch: %s != %s' % (tag, actual, expected_sha))
    return path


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


def build_libraries(cp_entries, idx, dl_dir):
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
            local_files[rel] = require_file(os.path.join(dl_dir, b), label='compat jar ' + b)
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
    ap.add_argument('--lab-dir', default=DEFAULT_LAB)
    ap.add_argument('--base-zip', default=None)
    ap.add_argument('--al-jar', default=None)
    ap.add_argument('--out-dir', default=None)
    ap.add_argument('--no-verify-output-hash', action='store_true')
    args = ap.parse_args()

    recipe = json.load(io.open(args.recipe, encoding='utf-8'))
    lab = os.path.abspath(args.lab_dir)
    dl = os.path.join(lab, 'runtime', 'downloads')
    mc_opt = os.path.dirname(lab)
    ref_path = os.path.join(mc_opt, 'runtime', 'launch_ref_jdk21_netty41.json')
    cp_path = os.path.join(lab, 'runtime', 'generated_classpath_netty41.txt')
    version_json_path = os.path.join(dl, 'version.json')
    java9args = os.path.join(dl, 'java9args.txt')
    lwjgl3ify_jar = os.path.join(lab, 'runtime', 'gd', 'mods', 'lwjgl3ify-3.1.3.jar')

    al_entry = recipe['add_mods'][0]
    al_sha = al_entry['sha256']
    al_bytes = al_entry.get('bytes')
    base_zip = args.base_zip or os.path.join(
        REPO_ROOT, 'runtime', 'jdk21_lab', 'base', recipe['base']['zip_name'])
    al_jar = args.al_jar or os.path.join(REPO_ROOT, 'dist', al_entry['file'])
    out_dir = args.out_dir or os.path.join(mc_opt, 'runtime', 'single_pack_build')
    out_zip = os.path.join(out_dir, recipe['output_zip_name'])
    stage = os.path.join(out_dir, 'stage')

    require_file(base_zip, recipe['base']['sha256'], 'base zip')
    require_file(al_jar, al_sha, 'AschersLink jar')
    if al_bytes and os.path.getsize(al_jar) != al_bytes:
        raise SystemExit('AschersLink jar byte size mismatch')
    for p in (ref_path, cp_path, version_json_path, java9args, lwjgl3ify_jar,
              os.path.join(dl, COMPAT_CLIENT_JAR)):
        require_file(p)
    for name in LOCAL_COMPAT:
        require_file(os.path.join(dl, name), label='compat jar ' + name)

    replacements = []
    for item in recipe.get('replacement_mods') or []:
        src = os.path.join(PACK_ROOT, item['local_path'].replace('/', os.sep))
        require_file(src, item.get('sha256'), 'replacement mod ' + item['file'])
        replacements.append((item['file'], src))
    extras = []
    for item in recipe.get('extra_overrides') or []:
        src = os.path.join(PACK_ROOT, item['local_path'].replace('/', os.sep))
        require_file(src, item.get('sha256'), 'extra override ' + item['path'])
        rel = item['path'].replace('\\', '/')
        if not rel.startswith('overrides/'):
            raise SystemExit('extra override must start with overrides/: ' + rel)
        extras.append((rel[len('overrides/'):], src))

    ref = json.load(io.open(ref_path, encoding='utf-8'))
    cp_entries = [x for x in io.open(cp_path, encoding='utf-8').read().strip().split(';') if x]
    vj = json.load(io.open(version_json_path, encoding='utf-8'))
    real_json = json.load(io.open(os.path.join(REAL_INSTANCE, VER_NAME + '.json'), encoding='utf-8-sig'))
    libs, local_files, skipped = build_libraries(cp_entries, build_maven_index(vj), dl)
    print('classpath entries:', len(cp_entries), '| libraries:', len(libs),
          '| local compat:', len(local_files), '| skipped non-x64 natives:', len(skipped))

    if os.path.isdir(stage):
        raise SystemExit('stage dir already exists, inspect before rerun: ' + stage)
    os.makedirs(stage)

    ver_dir = os.path.join(stage, 'versions', VER_NAME)
    with zipfile.ZipFile(base_zip) as z:
        for info in z.infolist():
            if not info.filename.startswith('overrides/') or info.is_dir():
                continue
            rel = info.filename[len('overrides/'):]
            target = os.path.join(ver_dir, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, 'wb') as dst:
                shutil.copyfileobj(src, dst)

    mods_dir = os.path.join(ver_dir, 'mods')
    for name in REMOVE_MODS:
        p = os.path.join(mods_dir, name)
        if not os.path.isfile(p):
            raise SystemExit('base mod missing: ' + name)
        os.remove(p)
    shutil.copy2(al_jar, os.path.join(mods_dir, os.path.basename(al_jar)))
    shutil.copy2(lwjgl3ify_jar, os.path.join(mods_dir, os.path.basename(lwjgl3ify_jar)))
    for name, src in replacements:
        shutil.copyfile(src, os.path.join(mods_dir, name))
    jars = sorted(f for f in os.listdir(mods_dir) if f.lower().endswith('.jar'))
    if len(jars) != recipe.get('expected_mod_jar_count', 34):
        raise SystemExit('expected %d mod jars, got %d' % (recipe.get('expected_mod_jar_count', 34), len(jars)))
    for item in recipe.get('required_mods') or []:
        name, exp = item['file'], item['sha256']
        if name not in jars or sha256(os.path.join(mods_dir, name)) != exp:
            raise SystemExit('required mod mismatch: ' + name)
    for j in jars:
        if j != os.path.basename(al_jar) and any(s in j.lower() for s in FORBIDDEN):
            raise SystemExit('forbidden mod present: ' + j)
    for rel, src in extras:
        target = os.path.join(ver_dir, rel.replace('/', os.sep))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(src, target)

    version_doc = {
        'id': VER_NAME,
        'jar': VER_NAME,
        'mainClass': ref['main_class'],
        'minecraftArguments': real_json['minecraftArguments'],
        'assets': real_json.get('assets', '1.7.10'),
        'assetIndex': real_json['assetIndex'],
        'downloads': {'client': {'url': real_json['downloads']['client']['url']}},
        'libraries': libs,
        'releaseTime': '2027-01-02T00:00:00+00:00',
        'time': '2027-01-02T00:00:00+00:00',
        'type': 'release',
    }
    with io.open(os.path.join(ver_dir, VER_NAME + '.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(version_doc, f, ensure_ascii=False, indent=2)
        f.write('\n')

    shutil.copy2(os.path.join(dl, COMPAT_CLIENT_JAR), os.path.join(ver_dir, VER_NAME + '.jar'))
    shutil.copy2(java9args, os.path.join(ver_dir, 'java9args.txt'))
    for rel, src in local_files.items():
        dst = os.path.join(stage, 'libraries', rel.replace('/', os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

    pcl_dir = os.path.join(ver_dir, 'PCL')
    os.makedirs(pcl_dir, exist_ok=True)
    io.open(os.path.join(pcl_dir, 'Setup.ini'), 'w', encoding='utf-8', newline='\n').write('\n'.join([
        'VersionArgumentIndie:1',
        'VersionArgumentIndieV2:True',
        'VersionArgumentJavaV2:1',
        'VersionArgumentJavaRange:[21,22)',
        'VersionAdvanceJvm:@java9args.txt '
        '-Dfml.ignoreInvalidMinecraftCertificates=true '
        '-Dio.netty.allocator.type=unpooled '
        '-Dio.netty.noPreferDirect=true -Dfml.readTimeout=120',
        '',
    ]))
    io.open(os.path.join(pcl_dir, 'config.json'), 'w', encoding='utf-8', newline='\n').write(
        '{"InstanceMigratedJava": true}\n')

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
    expected_out = recipe.get('expected_output_sha256')
    if expected_out and zsha != expected_out and not args.no_verify_output_hash:
        os.remove(tmp_zip)
        raise SystemExit('output zip sha256 differs from recipe: %s != %s' % (zsha, expected_out))
    os.replace(tmp_zip, out_zip)
    io.open(out_zip + '.sha256.txt', 'w', encoding='utf-8', newline='\n').write(
        '%s  %s\n' % (zsha, os.path.basename(out_zip)))
    print(json.dumps({
        'zip': out_zip,
        'bytes': os.path.getsize(out_zip),
        'sha256': zsha,
        'matches_recipe': zsha == expected_out if expected_out else None,
        'entries': n,
        'mod_jars': len(jars),
        'libraries': len(libs),
        'replacements': [x[0] for x in replacements],
        'extra_overrides': [x[0] for x in extras],
        'local_compat_files': sorted(local_files),
        'skipped_natives': sorted(set(skipped)),
        'main_class': ref['main_class'],
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
