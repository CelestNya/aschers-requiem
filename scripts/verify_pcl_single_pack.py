# -*- coding: utf-8 -*-
"""Read-only static verification of the built PCL single pack (JDK21 single-package delivery)."""
import argparse
import hashlib
import io
import json
import os
import sys
import zipfile

PACK_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = 'versions/灰烬余晖/'


def parse_setup_ini(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith((';', '#')):
            continue
        key, sep, value = line.partition(':')
        if sep:
            values[key.strip()] = value.strip()
    return values


def verify_zip(z_path, recipe):
    bad = []
    with zipfile.ZipFile(z_path) as z:
        raw_names = z.namelist()
        if len(raw_names) != len(set(raw_names)):
            bad.append('duplicate zip members')
        names = set(raw_names)
        doc = json.loads(z.read(V + '灰烬余晖.json').decode('utf-8'))
        setup_text = z.read(V + 'PCL/Setup.ini').decode('utf-8')
        cfg = json.loads(z.read(V + 'PCL/config.json').decode('utf-8'))
        extra_paths = {V + item['path'].replace('overrides/', '', 1)
                       for item in recipe.get('extra_overrides') or []}
        blobs = {n: z.read(n) for n in names
                 if (n.startswith(V + 'mods/') and n.endswith('.jar'))
                 or 'downgraded-17' in n or n in extra_paths}

    setup = parse_setup_ini(setup_text)
    if setup.get('VersionArgumentJavaV2') != '1':
        bad.append('Setup.ini VersionArgumentJavaV2 != 1')
    if setup.get('VersionArgumentJavaRange') != '[21,22)':
        bad.append('Setup.ini VersionArgumentJavaRange != [21,22)')
    advance = setup.get('VersionAdvanceJvm', '')
    if setup.get('VersionAdvanceGC') != '1':
        bad.append('Setup.ini VersionAdvanceGC != 1 (ZGC feature disabled)')
    if 'UseZGC' in advance or 'ZGenerational' in advance:
        bad.append('Setup.ini must select GC through VersionAdvanceGC, not explicit GC flags')
    for token in ('@java9args.txt', '-Dfml.readTimeout=120', '-Dio.netty.allocator.type=unpooled'):
        if token not in advance:
            bad.append('Setup.ini VersionAdvanceJvm missing ' + token)
    if cfg.get('InstanceMigratedJava') is not True:
        bad.append('config.json InstanceMigratedJava is not true')

    libs = doc.get('libraries', [])
    if len(libs) != 77:
        bad.append('libraries count %d != 77' % len(libs))
    seen = set()
    for lib in libs:
        n = lib.get('name', '')
        if n in seen:
            bad.append('duplicate ' + n)
        seen.add(n)
        if 'lwjgl:2.9.1' in n or 'lwjgl-platform' in n or 'netty-all:4.0.10' in n:
            bad.append('legacy lib ' + n)
        url = (lib.get('downloads') or {}).get('artifact', {}).get('url')
        if url and not url.startswith('https://'):
            bad.append('bad url ' + n + ' ' + str(url))
    for required in [V + '灰烬余晖.jar', V + 'java9args.txt', V + 'PCL/Setup.ini', V + 'PCL/config.json',
                     'libraries/local/aschers/netty41-shim/1.0/netty41-shim.jar',
                     'libraries/local/aschers/mojang-netty/1.8.8/mojang-netty-1.8.8-no-bootstrap.jar']:
        if required not in names:
            bad.append('missing ' + required)
    mods = [x.split('/')[-1] for x in names if x.startswith(V + 'mods/') and x.endswith('.jar')]
    expected_count = recipe.get('expected_mod_jar_count')
    if len(mods) != expected_count:
        bad.append('mod count %d != %r' % (len(mods), expected_count))
    for s in recipe.get('forbidden_mod_substrings') or []:
        if any(s.lower() in m.lower() for m in mods):
            bad.append('forbidden mod ' + s)
    for item in recipe.get('required_mods') or []:
        n = V + 'mods/' + item['file']
        if n not in blobs or hashlib.sha256(blobs[n]).hexdigest() != item.get('sha256'):
            bad.append('required mod sha mismatch ' + item['file'])
    al = V + 'mods/' + recipe['add_mods'][0]['file']
    if al not in blobs or hashlib.sha256(blobs[al]).hexdigest() != recipe['add_mods'][0]['sha256']:
        bad.append('AschersLink sha mismatch')
    for item in recipe.get('extra_mods') or []:
        n = V + 'mods/' + item['file']
        if n not in blobs or hashlib.sha256(blobs[n]).hexdigest() != item.get('sha256'):
            bad.append('extra mod sha mismatch ' + item['file'])
        elif item.get('bytes') is not None and len(blobs[n]) != item['bytes']:
            bad.append('extra mod byte size mismatch ' + item['file'])
    for item in recipe.get('extra_overrides') or []:
        n = V + item['path'].replace('overrides/', '', 1)
        if n not in blobs or hashlib.sha256(blobs[n]).hexdigest() != item['sha256']:
            bad.append('extra override sha mismatch ' + item['path'])
    return bad, libs, setup, cfg


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--zip', default=os.path.join(PACK_ROOT, '..', 'releases', 'aschers-requiem-v0.4.3-pcl.zip'))
    ap.add_argument('--recipe', default=os.path.join(PACK_ROOT, 'pack-recipe.json'))
    args = ap.parse_args()
    z_path = os.path.abspath(args.zip)
    with io.open(args.recipe, encoding='utf-8') as f:
        recipe = json.load(f)
    bad, libs, setup, cfg = verify_zip(z_path, recipe)
    with zipfile.ZipFile(z_path) as z:
        doc = json.loads(z.read(V + '灰烬余晖.json').decode('utf-8'))
    print('mainClass', doc.get('mainClass'))
    print('libraries', len(libs), 'client url', doc.get('downloads', {}).get('client', {}).get('url'))
    print('assetIndex', doc.get('assetIndex', {}).get('id'))
    print('Setup.ini:', setup)
    print('config.json', cfg)
    print('zip sha256', hashlib.sha256(open(z_path, 'rb').read()).hexdigest())
    if hashlib.sha256(open(z_path, 'rb').read()).hexdigest() != recipe['expected_output_sha256']:
        bad.append('output sha256 != recipe')
    print('BAD:', bad if bad else 'NONE')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
