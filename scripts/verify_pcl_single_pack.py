# -*- coding: utf-8 -*-
"""Read-only static verification of the built PCL single pack (JDK21 single-package delivery)."""
import argparse
import hashlib
import io
import json
import os
import zipfile

PACK_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = 'versions/灰烬余晖/'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--zip', default=os.path.join(PACK_ROOT, '..', 'releases', 'aschers-requiem-v0.4.3-pcl.zip'))
    args = ap.parse_args()
    z_path = os.path.abspath(args.zip)
    recipe = json.load(io.open(os.path.join(PACK_ROOT, 'pack-recipe.json'), encoding='utf-8'))
    with zipfile.ZipFile(z_path) as z:
        names = set(z.namelist())
        doc = json.loads(z.read(V + '灰烬余晖.json').decode('utf-8'))
        setup = z.read(V + 'PCL/Setup.ini').decode('utf-8')
        cfg = json.loads(z.read(V + 'PCL/config.json').decode('utf-8'))
        blobs = {n: z.read(n) for n in names
                 if n.startswith(V + 'mods/') and n.endswith('.jar')
                 or 'downgraded-17' in n}

    libs = doc.get('libraries', [])
    print('mainClass', doc.get('mainClass'))
    print('libraries', len(libs), 'client url', doc.get('downloads', {}).get('client', {}).get('url'))
    print('assetIndex', doc.get('assetIndex', {}).get('id'))
    print('Setup.ini:')
    print(setup.strip())
    print('config.json', cfg)
    print('zip sha256', hashlib.sha256(open(z_path, 'rb').read()).hexdigest())
    bad = []
    if hashlib.sha256(open(z_path, 'rb').read()).hexdigest() != recipe['expected_output_sha256']:
        bad.append('output sha256 != recipe')
    seen = set()
    for l in libs:
        n = l.get('name', '')
        if n in seen:
            bad.append('duplicate ' + n)
        seen.add(n)
        if 'lwjgl:2.9.1' in n or 'lwjgl-platform' in n or 'netty-all:4.0.10' in n:
            bad.append('legacy lib ' + n)
        url = (l.get('downloads') or {}).get('artifact', {}).get('url')
        if url and not url.startswith('https://'):
            bad.append('bad url ' + n + ' ' + str(url))
    for i, l in enumerate(libs):
        if 'forgePatches' in l.get('name', '') or 'forge:1.7.10-10.13.4.1614' in l.get('name', ''):
            print('order', i, l.get('name'))
    for req in [V + '灰烬余晖.jar', V + 'java9args.txt', V + 'PCL/Setup.ini', V + 'PCL/config.json',
                'libraries/local/aschers/netty41-shim/1.0/netty41-shim.jar',
                'libraries/local/aschers/mojang-netty/1.8.8/mojang-netty-1.8.8-no-bootstrap.jar']:
        if req not in names:
            bad.append('missing ' + req)
    mods = [x.split('/')[-1] for x in names if x.startswith(V + 'mods/') and x.endswith('.jar')]
    print('mod jars', len(mods))
    if len(mods) != recipe.get('expected_mod_jar_count', 34):
        bad.append('mod count %d' % len(mods))
    for s in ('fullscreenfix', 'netfix', 'fastchunkcodec'):
        if any(s in m.lower() for m in mods):
            bad.append('forbidden mod ' + s)
    for item in recipe.get('required_mods') or []:
        n = V + 'mods/' + item['file']
        if n not in blobs or hashlib.sha256(blobs[n]).hexdigest() != item['sha256']:
            bad.append('required mod sha mismatch ' + item['file'])
    al = V + 'mods/' + recipe['add_mods'][0]['file']
    if al not in blobs or hashlib.sha256(blobs[al]).hexdigest() != recipe['add_mods'][0]['sha256']:
        bad.append('AschersLink sha mismatch')
    for item in recipe.get('extra_overrides') or []:
        n = V + item['path'].replace('overrides/', '', 1)
        if n not in blobs or hashlib.sha256(blobs[n]).hexdigest() != item['sha256']:
            bad.append('extra override sha mismatch ' + item['path'])
    print('BAD:', bad if bad else 'NONE')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
