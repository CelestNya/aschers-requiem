# -*- coding: utf-8 -*-
"""Regression tests for scripts/build_pcl_single_pack.py (synthetic lab fixture)."""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO_ROOT, 'scripts', 'build_pcl_single_pack.py')
REFERENCE = os.path.join(REPO_ROOT, 'scripts', 'reference', 'pcl_single_pack_1.7.10.json')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    with open(path, 'rb') as f:
        return sha(f.read())


def make_zip(path, entries):
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in entries.items():
            z.writestr(name, data)


def load_builder_module():
    spec = importlib.util.spec_from_file_location('build_pcl_single_pack_testmod', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PclBuilderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pcl_builder_test_')
        self.repo = os.path.join(self.tmp, 'repo')
        os.makedirs(os.path.join(self.repo, 'scripts', 'reference'))
        os.makedirs(os.path.join(self.repo, 'pack_inputs', 'mods'))
        os.makedirs(os.path.join(self.repo, 'pack_inputs', 'falsepattern'))
        os.makedirs(os.path.join(self.repo, 'pack_inputs', 'config'))
        self.cwd = os.path.join(self.tmp, 'elsewhere')
        os.makedirs(self.cwd)
        shutil.copy2(SCRIPT, os.path.join(self.repo, 'scripts', 'build_pcl_single_pack.py'))
        shutil.copy2(REFERENCE, os.path.join(self.repo, 'scripts', 'reference', 'pcl_single_pack_1.7.10.json'))
        self.script = os.path.join(self.repo, 'scripts', 'build_pcl_single_pack.py')
        self.lab = os.path.join(self.tmp, 'lab')
        dl = os.path.join(self.lab, 'runtime', 'downloads')
        os.makedirs(dl)
        os.makedirs(os.path.join(self.lab, 'runtime', 'gd', 'mods'))
        self.al = b'ascherslink jar bytes'
        self.tick_new = b'tickindex new bytes'
        self.tick_old = b'tickindex old bytes'
        self.dep = b'downgraded dependency bytes'
        self.keep = b'keep mod bytes'
        self.hodge = b'hodgepodge jar bytes'
        self.hodge_cfg = b'hodgepodge cfg bytes'
        self.hodge_early = b'hodgepodge early bytes'
        self.lwjgl = b'lwjgl3ify jar bytes'
        self.mojang_compat = b'mojang netty compat bytes'
        self.netty_shim = b'netty shim bytes'
        self.client_compat = b'client compat jar bytes'
        with open(os.path.join(self.repo, 'pack_inputs', 'mods', 'tickindex-1.0.jar'), 'wb') as f:
            f.write(self.tick_new)
        with open(os.path.join(self.repo, 'pack_inputs', 'falsepattern', 'dep.jar'), 'wb') as f:
            f.write(self.dep)
        with open(os.path.join(self.repo, 'pack_inputs', 'mods', 'hodgepodge-2.8.43-pre.jar'), 'wb') as f:
            f.write(self.hodge)
        with open(os.path.join(self.repo, 'pack_inputs', 'config', 'hodgepodge.cfg'), 'wb') as f:
            f.write(self.hodge_cfg)
        with open(os.path.join(self.repo, 'pack_inputs', 'config', 'hodgepodgeEarly.properties'), 'wb') as f:
            f.write(self.hodge_early)
        for name, data in (
            ('mojang_netty_1.8.8_no_bootstrap.jar', self.mojang_compat),
            ('netty41_shim.jar', self.netty_shim),
            ('client_1.7.10_netty41_compat.jar', self.client_compat),
            ('java9args.txt', b'--add-opens java.base/java.lang=ALL-UNNAMED\n'),
        ):
            with open(os.path.join(dl, name), 'wb') as f:
                f.write(data)
        with open(os.path.join(dl, 'version.json'), 'w', encoding='utf-8') as f:
            json.dump({'libraries': [{
                'name': 'com.example:lib:1.0',
                'downloads': {'artifact': {'path': 'com/example/lib/1.0/lib-1.0.jar',
                                           'url': 'https://repo1.maven.org/maven2/com/example/lib/1.0/lib-1.0.jar'}},
            }]}, f)
        with open(os.path.join(self.lab, 'runtime', 'generated_classpath_netty41.txt'), 'w', encoding='utf-8') as f:
            f.write(';'.join([
                'C:/fake/libraries/maven2/com/example/lib/1.0/lib-1.0.jar',
                'C:/fake/libraries/maven2/lwjgl3ify-3.1.3-forgePatches.jar',
                'C:/fake/foo-natives-windows-x86.jar',
                'C:/fake/mojang_netty_1.8.8_no_bootstrap.jar',
                'C:/fake/netty41_shim.jar',
                'C:/fake/client_1.7.10_netty41_compat.jar',
            ]))
        with open(os.path.join(self.lab, 'runtime', 'gd', 'mods', 'lwjgl3ify-3.1.3.jar'), 'wb') as f:
            f.write(self.lwjgl)
        self.base = os.path.join(self.repo, 'base.zip')
        self.base_entries = {
            'overrides/mods/keep.jar': self.keep,
            'overrides/mods/tickindex-1.0.jar': self.tick_old,
            'overrides/mods/AschersRequiem-NetFix-1.0.jar': b'old netfix',
            'overrides/mods/fastchunkcodec-1.0.jar': b'old fcc',
            'overrides/mods/AschersRequiem-FullscreenFix-1.0.jar': b'old fullscreen',
            'overrides/config/test.cfg': b'config',
        }
        make_zip(self.base, self.base_entries)
        self.recipe = {
            'schema': 1,
            'pack_name': 'TestPack',
            'target_version': 'v9.9.9',
            'base': {'version': 'v0.4.2-perf', 'zip_name': 'base.zip', 'sha256': sha_file(self.base)},
            'remove_mods': ['AschersRequiem-NetFix-1.0.jar', 'fastchunkcodec-1.0.jar', 'AschersRequiem-FullscreenFix-1.0.jar'],
            'add_mods': [{
                'file': 'ascherslink-0.1.0+1.7.10-forge.jar',
                'sha256': sha(self.al),
                'bytes': len(self.al),
                'source_repo': 'CelestNya/Keel',
                'source_ref': 'fix/mainline-jdk21-review',
                'source_commit': '0' * 40,
                'submodule_path': 'vendor/AschersLink',
                'jar_url': None,
            }],
            'required_mods': [
                {'file': 'keep.jar', 'sha256': sha(self.keep), 'reason': 'kept'},
                {'file': 'tickindex-1.0.jar', 'sha256': sha(self.tick_new), 'reason': 'replaced'},
            ],
            'replacement_mods': [{
                'file': 'tickindex-1.0.jar',
                'local_path': 'pack_inputs/mods/tickindex-1.0.jar',
                'sha256': sha(self.tick_new),
            }],
            'extra_mods': [{
                'file': 'hodgepodge-2.8.43-pre.jar',
                'local_path': 'pack_inputs/mods/hodgepodge-2.8.43-pre.jar',
                'sha256': sha(self.hodge),
                'bytes': len(self.hodge),
            }],
            'extra_overrides': [{
                'path': 'overrides/falsepattern/dep.jar',
                'local_path': 'pack_inputs/falsepattern/dep.jar',
                'sha256': sha(self.dep),
            },
            {
                'path': 'overrides/config/hodgepodge.cfg',
                'local_path': 'pack_inputs/config/hodgepodge.cfg',
                'sha256': sha(self.hodge_cfg),
            },
            {
                'path': 'overrides/config/hodgepodgeEarly.properties',
                'local_path': 'pack_inputs/config/hodgepodgeEarly.properties',
                'sha256': sha(self.hodge_early),
            }],
            'expected_mod_jar_count': 5,
            'forbidden_mod_substrings': ['netfix', 'fastchunkcodec', 'keel', 'fullscreenfix'],
            'output_zip_name': 'out.zip',
        }
        self.al_path = os.path.join(self.tmp, 'ascherslink.jar')
        with open(self.al_path, 'wb') as f:
            f.write(self.al)
        self.write_recipe()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_recipe(self):
        with open(os.path.join(self.repo, 'pack-recipe.json'), 'w', encoding='utf-8') as f:
            json.dump(self.recipe, f, ensure_ascii=False)

    def build(self, *extra, lab=True, env=None):
        cmd = [sys.executable, '-X', 'utf8', self.script]
        if lab:
            cmd += ['--lab-dir', self.lab]
        cmd += ['--base-zip', self.base, '--al-jar', self.al_path, *extra]
        env2 = os.environ.copy()
        if env:
            env2.update(env)
        else:
            env2.pop('PACK_PCL_LAB_DIR', None)
        return subprocess.run(cmd, cwd=self.cwd, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env2)

    def test_build_succeeds_with_synthetic_lab_and_contains_replacements(self):
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        out_zip = os.path.join(out_dir, 'out.zip')
        with zipfile.ZipFile(out_zip) as z:
            names = set(z.namelist())
            self.assertIn('versions/灰烬余晖/mods/ascherslink-0.1.0+1.7.10-forge.jar', names)
            self.assertIn('versions/灰烬余晖/mods/lwjgl3ify-3.1.3.jar', names)
            self.assertEqual(self.tick_new, z.read('versions/灰烬余晖/mods/tickindex-1.0.jar'))
            self.assertEqual(self.keep, z.read('versions/灰烬余晖/mods/keep.jar'))
            self.assertEqual(self.dep, z.read('versions/灰烬余晖/falsepattern/dep.jar'))
            self.assertEqual(self.hodge, z.read('versions/灰烬余晖/mods/hodgepodge-2.8.43-pre.jar'))
            self.assertEqual(self.hodge_cfg, z.read('versions/灰烬余晖/config/hodgepodge.cfg'))
            self.assertEqual(self.hodge_early, z.read('versions/灰烬余晖/config/hodgepodgeEarly.properties'))
            self.assertIn('versions/灰烬余晖/PCL/Setup.ini', names)
            self.assertIn('versions/灰烬余晖/java9args.txt', names)
            self.assertIn('versions/灰烬余晖/灰烬余晖.jar', names)
            self.assertIn('libraries/local/aschers/mojang-netty/1.8.8/mojang-netty-1.8.8-no-bootstrap.jar', names)
            self.assertIn('libraries/local/aschers/netty41-shim/1.0/netty41-shim.jar', names)
            for gone in ('AschersRequiem-NetFix-1.0.jar', 'fastchunkcodec-1.0.jar', 'AschersRequiem-FullscreenFix-1.0.jar'):
                self.assertNotIn('versions/灰烬余晖/mods/' + gone, names)
            setup = z.read('versions/灰烬余晖/PCL/Setup.ini').decode('utf-8')
            self.assertIn('VersionArgumentJavaRange:[21,22)', setup)
            self.assertIn('VersionAdvanceGC:1\n', setup)
            doc = json.loads(z.read('versions/灰烬余晖/灰烬余晖.json').decode('utf-8'))
            self.assertEqual(4, len(doc['libraries']))
            lib = doc['libraries'][0]
            self.assertEqual('com.example:lib:1.0', lib['name'])
            self.assertEqual('https://maven.aliyun.com/repository/public/com/example/lib/1.0/lib-1.0.jar',
                             lib['downloads']['artifact']['url'])
            self.assertEqual('com.gtnewhorizons.retrofuturabootstrap.MainStartOnFirstThread', doc['mainClass'])
            self.assertTrue(os.path.isfile(out_zip + '.sha256.txt'))

    def test_extra_mod_requires_sha_and_matching_bytes(self):
        base = dict(self.recipe['extra_mods'][0])
        cases = [
            ('missing sha', lambda item: item.pop('sha256', None), 'sha256 is required'),
            ('bad sha', lambda item: item.__setitem__('sha256', '0' * 64), 'SHA-256 mismatch after snapshot'),
            ('bad bytes', lambda item: item.__setitem__('bytes', 1), 'byte size mismatch'),
        ]
        for label, change, expected in cases:
            item = dict(base)
            change(item)
            self.recipe['extra_mods'] = [item]
            self.write_recipe()
            out_dir = os.path.join(self.tmp, 'outdir_' + label.replace(' ', '_'))
            r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
            self.assertNotEqual(0, r.returncode, label)
            self.assertIn(expected, r.stdout + r.stderr, label)
            self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')), label)
        self.recipe['extra_mods'] = [base]

    def test_extra_mod_cannot_duplicate_existing_mod_name(self):
        self.recipe['extra_mods'][0]['file'] = 'tickindex-1.0.jar'
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('duplicate mod jar name', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')))

    def test_lab_dir_is_required_without_hardcoded_user_path(self):
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), lab=False)
        self.assertNotEqual(0, r.returncode)
        self.assertIn('--lab-dir is required', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'outdir')))

    def test_missing_sha_is_rejected_even_without_output_verification(self):
        self.recipe['replacement_mods'][0].pop('sha256', None)
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('sha256 is required', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')))

    def test_replacement_sha_mismatch_is_rejected(self):
        self.recipe['replacement_mods'][0]['sha256'] = '0' * 64
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('SHA-256 mismatch after snapshot', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')))

    def test_replacement_absolute_or_parent_destination_is_rejected(self):
        out_zip = os.path.join(self.tmp, 'outdir', 'out.zip')
        outside = os.path.join(self.tmp, 'escape.jar')
        for bad in (outside, '../escape.jar'):
            self.recipe['replacement_mods'][0]['file'] = bad
            self.write_recipe()
            r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--no-verify-output-hash')
            self.assertNotEqual(0, r.returncode)
            self.assertIn('invalid replacement mod file name', r.stdout + r.stderr)
            self.assertFalse(os.path.exists(out_zip))
            self.assertFalse(os.path.exists(outside))

    def test_extra_override_escape_is_rejected(self):
        self.recipe['extra_overrides'][0]['path'] = 'overrides/../../escape.jar'
        self.write_recipe()
        out_zip = os.path.join(self.tmp, 'outdir', 'out.zip')
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('destination', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'escape.jar')))
        self.assertFalse(os.path.exists(out_zip))

    def test_extra_override_reserved_version_target_is_rejected(self):
        out_zip = os.path.join(self.tmp, 'outdir', 'out.zip')
        for bad in ('overrides/PCL/Setup.ini', 'overrides/mods/evil.jar', 'overrides/灰烬余晖.json'):
            self.recipe['extra_overrides'][0]['path'] = bad
            self.write_recipe()
            r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--no-verify-output-hash')
            self.assertNotEqual(0, r.returncode)
            self.assertIn('reserved version files', r.stdout + r.stderr)
            self.assertFalse(os.path.exists(out_zip))

    def test_windows_alias_segments_are_rejected(self):
        out_zip = os.path.join(self.tmp, 'outdir', 'out.zip')
        for bad in ('overrides/mods./evil.jar', 'overrides/mods /evil.jar', 'overrides/mods:evil.jar',
                    'overrides/PCL./Setup.ini', 'overrides/CON.txt', 'overrides/NUL/x', 'overrides/file. '):
            self.recipe['extra_overrides'][0]['path'] = bad
            self.write_recipe()
            r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--no-verify-output-hash')
            self.assertNotEqual(0, r.returncode, bad)
            self.assertIn('Windows', r.stdout + r.stderr, bad)
            self.assertFalse(os.path.exists(out_zip))

    def test_lab_input_sha_mismatch_is_rejected(self):
        self.recipe['lab_input_sha256'] = {'reference_json': '0' * 64}
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('SHA-256 mismatch', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')))

    def test_input_outside_repo_is_rejected(self):
        outside = os.path.join(self.tmp, 'outside.jar')
        with open(outside, 'wb') as f:
            f.write(self.dep)
        self.recipe['extra_overrides'][0]['local_path'] = '../outside.jar'
        self.recipe['extra_overrides'][0]['sha256'] = sha(self.dep)
        self.write_recipe()
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('escapes the repository root', r.stdout + r.stderr)

    def test_base_zip_member_traversal_is_rejected(self):
        entries = dict(self.base_entries)
        entries['overrides/../escape.jar'] = b'escape'
        make_zip(self.base, entries)
        self.recipe['base']['sha256'] = sha_file(self.base)
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('destination', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'escape.jar')))

    def test_bad_output_hash_publishes_no_zip(self):
        self.recipe['expected_output_sha256'] = 'f' * 64
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        out_zip = os.path.join(out_dir, 'out.zip')
        r = self.build('--out-dir', out_dir)
        self.assertNotEqual(0, r.returncode)
        self.assertIn('output zip sha256 differs from recipe', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(out_zip))
        self.assertFalse(os.path.exists(out_zip + '.sha256.txt'))
        self.assertFalse(os.path.exists(out_zip + '.tmp'))

    def test_matching_output_hash_publishes_zip(self):
        first_dir = os.path.join(self.tmp, 'outdir1')
        first_zip = os.path.join(first_dir, 'out.zip')
        first = self.build('--out-dir', first_dir, '--no-verify-output-hash')
        self.assertEqual(0, first.returncode, first.stdout + first.stderr)
        self.recipe['expected_output_sha256'] = sha_file(first_zip)
        self.write_recipe()
        second_dir = os.path.join(self.tmp, 'outdir2')
        second_zip = os.path.join(second_dir, 'out.zip')
        second = self.build('--out-dir', second_dir)
        self.assertEqual(0, second.returncode, second.stdout + second.stderr)
        self.assertTrue(os.path.isfile(second_zip))
        self.assertTrue(os.path.isfile(second_zip + '.sha256.txt'))

    def test_reference_json_missing_field_is_rejected(self):
        ref = {
            'main_class': 'x',
            'minecraftArguments': '--x',
            'assets': '1.7.10',
            'assetIndex': {'id': '1.7.10'},
            'downloads': {'client': {'url': 'https://example.invalid/client.jar'}},
        }
        del ref['main_class']
        ref_path = os.path.join(self.tmp, 'ref.json')
        with open(ref_path, 'w', encoding='utf-8') as f:
            json.dump(ref, f)
        out_dir = os.path.join(self.tmp, 'outdir')
        r = self.build('--out-dir', out_dir, '--ref-json', ref_path, '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('reference json missing field: main_class', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out_dir, 'out.zip')))

    def test_snapshot_input_hashes_copied_bytes_and_ignores_later_source_change(self):
        mod = load_builder_module()
        snap_root = os.path.join(self.tmp, 'snaps')
        os.makedirs(snap_root)
        src = os.path.join(self.tmp, 'source.jar')
        with open(src, 'wb') as f:
            f.write(b'original bytes')
        expected = sha(b'original bytes')
        snap, actual = mod.snapshot_input(src, 'source', snap_root, expected)
        self.assertEqual(expected, actual)
        self.assertNotEqual(os.path.realpath(src), os.path.realpath(snap))
        with open(src, 'wb') as f:
            f.write(b'mutated source')
        with open(snap, 'rb') as f:
            self.assertEqual(b'original bytes', f.read())
        with self.assertRaises(SystemExit) as ctx:
            mod.snapshot_input(src, 'source', snap_root, expected)
        self.assertIn('SHA-256 mismatch after snapshot', str(ctx.exception))

    def test_require_sha256_rejects_missing_empty_and_malformed(self):
        mod = load_builder_module()
        for bad in (None, '', '   ', 'f' * 63, 'g' * 64, 123):
            with self.assertRaises(SystemExit):
                mod.require_sha256(bad, 'field')
        self.assertEqual('a' * 64, mod.require_sha256('A' * 64, 'field'))


if __name__ == '__main__':
    unittest.main()
