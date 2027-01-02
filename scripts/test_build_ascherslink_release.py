# -*- coding: utf-8 -*-
"""Regression tests for scripts/build_ascherslink_release.py.

Each test builds a throw-away pack repository (script copy, pack-recipe.json,
synthetic base zip and pack_inputs) and invokes the builder from a working
directory that is not the repository root."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO_ROOT, 'scripts', 'build_ascherslink_release.py')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_zip(path, entries):
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in entries.items():
            z.writestr(name, data)


class BuilderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pack_builder_test_')
        self.repo = os.path.join(self.tmp, 'repo')
        os.makedirs(os.path.join(self.repo, 'scripts'))
        os.makedirs(os.path.join(self.repo, 'pack_inputs', 'mods'))
        os.makedirs(os.path.join(self.repo, 'pack_inputs', 'falsepattern'))
        self.cwd = os.path.join(self.tmp, 'elsewhere')
        os.makedirs(self.cwd)
        shutil.copy2(SCRIPT, os.path.join(self.repo, 'scripts', 'build_ascherslink_release.py'))
        self.script = os.path.join(self.repo, 'scripts', 'build_ascherslink_release.py')
        self.al = b'ascherslink jar bytes'
        self.tick_new = b'tickindex new bytes'
        self.tick_old = b'tickindex old bytes'
        self.dep = b'downgraded dependency bytes'
        self.keep = b'keep mod bytes'
        self.removed = b'remove me'
        with open(os.path.join(self.repo, 'pack_inputs', 'mods', 'tickindex-1.0.jar'), 'wb') as f:
            f.write(self.tick_new)
        with open(os.path.join(self.repo, 'pack_inputs', 'falsepattern', 'dep.jar'), 'wb') as f:
            f.write(self.dep)
        self.base = os.path.join(self.repo, 'aschers-requiem-v0.4.2-perf.zip')
        make_zip(self.base, {
            'manifest.json': json.dumps({'name': 'TestPack', 'version': 'old', 'files': []}).encode('utf-8'),
            'overrides/mods/keep.jar': self.keep,
            'overrides/mods/remove.jar': self.removed,
            'overrides/mods/tickindex-1.0.jar': self.tick_old,
            'overrides/mods/fastchunkcodec-1.0.jar': b'old fcc',
            'overrides/mods/NetFix-1.0.jar': b'old netfix',
        })
        self.recipe = {
            'schema': 1,
            'pack_name': 'TestPack',
            'target_version': 'v9.9.9',
            'base': {'version': 'v0.4.2-perf', 'zip_name': 'aschers-requiem-v0.4.2-perf.zip', 'sha256': sha(open(self.base, 'rb').read())},
            'remove_mods': ['remove.jar', 'fastchunkcodec-1.0.jar', 'NetFix-1.0.jar', 'tickindex-1.0.jar'],
            'add_mods': [{
                'file': 'ascherslink-0.1.0+1.7.10-forge.jar',
                'sha256': sha(self.al),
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
            'extra_overrides': [{
                'path': 'overrides/falsepattern/dep.jar',
                'local_path': 'pack_inputs/falsepattern/dep.jar',
                'sha256': sha(self.dep),
            }],
            'expected_mod_jar_count': 3,
            'forbidden_mod_substrings': ['fastchunkcodec', 'netfix'],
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

    def build(self, *extra):
        return subprocess.run(
            [sys.executable, '-X', 'utf8', self.script, '--al-jar', self.al_path,
             '--skip-submodule-check', *extra],
            cwd=self.cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')

    def test_build_works_from_another_cwd_and_contains_replacements(self):
        out_zip = os.path.join(self.tmp, 'out.zip')
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--out-zip', out_zip,
                       '--no-verify-output-hash')
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        with zipfile.ZipFile(out_zip) as z:
            names = set(z.namelist())
            self.assertIn('overrides/mods/ascherslink-0.1.0+1.7.10-forge.jar', names)
            self.assertEqual(self.tick_new, z.read('overrides/mods/tickindex-1.0.jar'))
            self.assertEqual(self.dep, z.read('overrides/falsepattern/dep.jar'))
            self.assertNotIn('overrides/mods/remove.jar', names)

    def test_replacement_absolute_destination_is_rejected(self):
        outside = os.path.join(self.tmp, 'escape.jar')
        self.recipe['replacement_mods'][0]['file'] = outside
        self.write_recipe()
        out_zip = os.path.join(self.tmp, 'out.zip')
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--out-zip', out_zip,
                       '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('absolute destination', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(outside))
        self.assertFalse(os.path.exists(out_zip))

    def test_replacement_parent_escape_is_rejected(self):
        self.recipe['replacement_mods'][0]['file'] = '../escape.jar'
        self.write_recipe()
        out_zip = os.path.join(self.tmp, 'out.zip')
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--out-zip', out_zip,
                       '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('destination', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(out_zip))

    def test_extra_override_escape_is_rejected(self):
        self.recipe['extra_overrides'][0]['path'] = 'overrides/../../escape.jar'
        self.write_recipe()
        out_zip = os.path.join(self.tmp, 'out.zip')
        r = self.build('--out-dir', os.path.join(self.tmp, 'outdir'), '--out-zip', out_zip,
                       '--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('destination', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'escape.jar')))
        self.assertFalse(os.path.exists(out_zip))

    def test_input_outside_repo_is_rejected(self):
        outside = os.path.join(self.tmp, 'outside.jar')
        with open(outside, 'wb') as f:
            f.write(self.dep)
        self.recipe['extra_overrides'][0]['local_path'] = '../outside.jar'
        self.recipe['extra_overrides'][0]['sha256'] = sha(self.dep)
        self.write_recipe()
        r = self.build('--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('escapes the repository root', r.stdout + r.stderr)

    def test_missing_sha_is_rejected_even_without_output_verification(self):
        for field in ('sha256',):
            self.recipe['replacement_mods'][0].pop('sha256', None)
            self.write_recipe()
            r = self.build('--no-verify-output-hash')
            self.assertNotEqual(0, r.returncode)
            self.assertIn('sha256 is required', r.stdout + r.stderr)
        self.recipe['replacement_mods'][0]['sha256'] = sha(self.tick_new)
        self.recipe['extra_overrides'][0]['sha256'] = ''
        self.write_recipe()
        r = self.build('--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('sha256 is required', r.stdout + r.stderr)

    def test_sha_mismatch_is_rejected(self):
        self.recipe['replacement_mods'][0]['sha256'] = '0' * 64
        self.write_recipe()
        r = self.build('--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('SHA-256 mismatch', r.stdout + r.stderr)

    def test_required_mod_without_sha_is_rejected(self):
        self.recipe['required_mods'][0].pop('sha256', None)
        self.write_recipe()
        r = self.build('--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('sha256 is required', r.stdout + r.stderr)

    def test_alias_override_destination_is_rejected(self):
        self.recipe['extra_overrides'][0]['path'] = 'overrides/mods./evil.jar'
        self.write_recipe()
        r = self.build('--no-verify-output-hash')
        self.assertNotEqual(0, r.returncode)
        self.assertIn('Windows', r.stdout + r.stderr)

    def test_bad_output_hash_publishes_nothing(self):
        self.recipe['expected_output_sha256'] = 'f' * 64
        self.write_recipe()
        out_dir = os.path.join(self.tmp, 'outdir')
        out_zip = os.path.join(self.tmp, 'out.zip')
        r = self.build('--out-dir', out_dir, '--out-zip', out_zip)
        self.assertNotEqual(0, r.returncode)
        self.assertIn('Output zip SHA-256 differs', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(out_zip))
        self.assertFalse(os.path.exists(out_dir))
        self.assertFalse(os.path.exists(out_zip + '.sha256.txt'))

    def test_matching_output_hash_publishes_zip(self):
        out_dir = os.path.join(self.tmp, 'outdir')
        out_zip = os.path.join(self.tmp, 'out.zip')
        first = self.build('--out-dir', out_dir, '--out-zip', out_zip, '--no-verify-output-hash')
        self.assertEqual(0, first.returncode, first.stdout + first.stderr)
        self.recipe['expected_output_sha256'] = sha(open(out_zip, 'rb').read())
        self.write_recipe()
        second = self.build('--out-dir', out_dir, '--out-zip', out_zip)
        self.assertEqual(0, second.returncode, second.stdout + second.stderr)
        self.assertTrue(os.path.isfile(out_zip))
        self.assertTrue(os.path.isfile(out_zip + '.sha256.txt'))


if __name__ == '__main__':
    unittest.main()