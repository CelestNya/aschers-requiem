# -*- coding: utf-8 -*-
"""Build Aschers Requiem CurseForge zip with AschersLink replacing AschersRequiem-NetFix.

Default base is the official upstream v0.4.2 CF zip. Only three logical changes:
  1. overrides/mods/AschersRequiem-NetFix-1.0.jar removed
  2. overrides/mods/ascherslink-0.1.0+1.7.10-forge.jar added
  3. manifest.json version string + regenerated modlist.html updated
No other overrides (configs, resourcepacks, shaderpacks, HQM jars, options.txt) are touched.
Zero-deletion swap of output directory: existing out-dir is renamed to a timestamped .bak_* folder.
"""
import argparse
import hashlib
import html
import json
import os
import shutil
import tempfile
import time
import zipfile

REMOVE_MOD = 'AschersRequiem-NetFix-1.0.jar'
ADD_MOD = 'ascherslink-0.1.0+1.7.10-forge.jar'
EXPECTED_MOD_COUNT = 32
FORBIDDEN_SUBSTR = ('netfix', 'fastchunkcodec', 'keel')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-zip', default='aschers-requiem-v0.4.2-cf.zip')
    ap.add_argument('--al-jar', default='ascherslink-0.1.0+1.7.10-forge.jar')
    ap.add_argument('--expected-al-sha256', default='3115ae3db20ca8da0b5d38e0bcaecf12b97e21e74f45cb1557b9a88f546add85')
    ap.add_argument('--out-dir', default='./build/v0.4.3-ascherslink')
    ap.add_argument('--out-zip', default='./aschers-requiem-v0.4.3-ascherslink-cf.zip')
    ap.add_argument('--version', default='v0.4.3-ascherslink')
    args = ap.parse_args()

    al_sha = sha256_file(args.al_jar)
    if al_sha != args.expected_al_sha256:
        raise SystemExit(f'AschersLink jar SHA-256 mismatch: {al_sha} != {args.expected_al_sha256}')

    parent = os.path.dirname(os.path.abspath(args.out_dir))
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix='al_rel_stage_', dir=parent)
    try:
        with zipfile.ZipFile(args.base_zip) as z:
            z.extractall(stage)

        mods_dir = os.path.join(stage, 'overrides', 'mods')
        old_path = os.path.join(mods_dir, REMOVE_MOD)
        if not os.path.isfile(old_path):
            raise SystemExit(f'{REMOVE_MOD} not found in base zip mods')
        os.remove(old_path)
        shutil.copy2(args.al_jar, os.path.join(mods_dir, ADD_MOD))

        jars = sorted(f for f in os.listdir(mods_dir) if f.lower().endswith('.jar'))
        if len(jars) != EXPECTED_MOD_COUNT:
            raise SystemExit(f'Expected {EXPECTED_MOD_COUNT} mod jars, got {len(jars)}')
        for j in jars:
            low = j.lower()
            if j != ADD_MOD and any(s in low for s in FORBIDDEN_SUBSTR):
                raise SystemExit(f'Forbidden overlapping network/compression mod present: {j}')

        manifest_path = os.path.join(stage, 'manifest.json')
        with open(manifest_path, encoding='utf-8') as f:
            manifest = json.load(f)
        if manifest.get('name') != '灰烬余晖' or manifest.get('files') != []:
            raise SystemExit('Unexpected upstream manifest shape')
        manifest['version'] = args.version
        with open(manifest_path, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
            f.write('\n')

        title = f"灰烬余晖 · Aschers' Requiem {args.version}"
        lis = '\n'.join(f'<li>{html.escape(j)}</li>' for j in sorted(jars, key=str.lower))
        ml = (
            f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{html.escape(title)}</title></head>\n'
            f'<body><h1>{html.escape(title)}</h1>\n'
            '<p>Minecraft 1.7.10 / Forge 10.13.4.1614 · 模组全部随包内置（manifest files 为空，经 overrides 提供）</p>\n'
            '<p>联机网络栈：AschersLink（基于 Keel 1.7.10 fork 的私有整合模组，合并 NetFix 要点、libdeflate 与 Better LAN），替换原 AschersRequiem-NetFix-1.0.jar。</p>\n'
            f'<ul>\n{lis}\n</ul>\n</body></html>\n'
        )
        with open(os.path.join(stage, 'modlist.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(ml)

        if os.path.exists(args.out_dir):
            bak = args.out_dir + '.bak_' + time.strftime('%Y%m%d_%H%M%S')
            os.rename(args.out_dir, bak)
            print('existing out-dir moved to', bak)
        os.rename(stage, args.out_dir)
        stage = None

        tmp_zip = args.out_zip + '.tmp'
        n_entries = 0
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for dp, dn, fn in os.walk(args.out_dir):
                dn.sort()
                fn.sort()
                for name in fn:
                    p = os.path.join(dp, name)
                    arc = os.path.relpath(p, args.out_dir).replace(os.sep, '/')
                    zi = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.external_attr = (0o644 & 0xFFFF) << 16
                    with open(p, 'rb') as f:
                        z.writestr(zi, f.read(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                    n_entries += 1
        os.replace(tmp_zip, args.out_zip)
        zsha = sha256_file(args.out_zip)
        with open(args.out_zip + '.sha256.txt', 'w', encoding='utf-8') as f:
            f.write(f'{zsha}  {os.path.basename(args.out_zip)}\n')
        print(json.dumps({
            'zip': args.out_zip, 'zip_bytes': os.path.getsize(args.out_zip), 'zip_sha256': zsha,
            'entries': n_entries, 'mod_jars': len(jars), 'al_jar_sha256': al_sha,
        }, ensure_ascii=False, indent=2))
    finally:
        if stage and os.path.isdir(stage):
            print('WARN leftover stage dir (not auto-deleted to avoid bulk-delete guard):', stage)


if __name__ == '__main__':
    main()
