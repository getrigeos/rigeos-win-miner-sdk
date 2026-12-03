"""Self-tests of tools/rigeos_pack.py: only real risks are refused, as in RigeOS Win Client.

    python3 -m unittest discover -s tests

Standard library only; nothing is downloaded.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import rigeos_pack as sdk  # noqa: E402

HOOK = b'<job><script language="JScript">WScript.Quit(0);</script></job>'
RUNTIME = {'hooks': {'config': 'R-config.wsf', 'run': 'R-run.wsf', 'stats': 'R-stats.wsf'}, 'devices_kind': 'gpu'}


class Pack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lines = []

    def official(self, files, name='official.zip'):
        path = self.root / name
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as official:
            for member, data in files.items():
                official.writestr(member, data)
        return path

    def scripts(self, names=('R-config.wsf', 'R-run.wsf', 'R-stats.wsf'), extra=None):
        folder = self.root / 'scripts'
        folder.mkdir(exist_ok=True)
        for name in names:
            (folder / name).write_bytes(HOOK)
        for name, data in (extra or {}).items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
        return folder

    def pack(self, official, exe, miner='example', version='1.2.3', coins=('EX',), runtime=None, scripts=None,
             repo=None, include=(), revision=None):
        runtime_path = self.root / 'runtime.json'
        runtime_path.write_text(json.dumps(runtime or RUNTIME), encoding='utf-8')
        options = argparse.Namespace(
            official=str(official), official_exe=exe, miner=miner, version=version, revision=revision,
            coin=list(coins), scripts=str(scripts or self.scripts()), runtime=str(runtime_path),
            repo=repo or 'getrigeos/%s-rigeos-win-release' % miner, include=list(include), dest='',
            worker_max_length=64, official_sha256=None, output=str(self.root / 'dist'))
        return sdk.pack(options, report=self.lines.append)

    # ids -------------------------------------------------------------------------------------------------------
    def test_publisher_spelled_ids_pack_and_verify(self):
        official = self.official({'SRBMiner-Multi-2-7-1/SRBMiner-MULTI.exe': b'srb'})
        result = self.pack(official, 'SRBMiner-Multi-2-7-1/SRBMiner-MULTI.exe', miner='SRBMiner-Multi',
                           version='2.7.1', repo='getrigeos/srbminer-multi-rigeos-win-release')
        self.assertEqual(Path(result['zip']).name, 'SRBMiner-Multi-rigeos-win-2.7.1.zip')
        self.assertEqual(result['download_url'], 'https://github.com/getrigeos/srbminer-multi-rigeos-win-release/'
                                                 'releases/download/v2.7.1/SRBMiner-Multi-rigeos-win-2.7.1.zip')
        self.assertEqual(result['warnings'], [])
        for good in ('lolMiner', 'T-Rex', 'xmrig_6', 'a.b+c', 'X' * 64):
            self.assertEqual(sdk.check_miner_id(good), good)

    def test_reserved_ids_are_refused_in_any_case(self):
        for bad in ('custom', 'CUSTOM', 'Custom', 'x-rigeos-win', 'My-RigeOS-Win', '', '-x', 'a b', 'a/b',
                    'X' * 65):
            with self.subTest(bad=bad), self.assertRaises(sdk.PackageError):
                sdk.check_miner_id(bad)
        self.assertIsNone(sdk.ARCHIVE_PATTERN.fullmatch('miner-windows-v2.4.3.zip'))

    def test_repository_and_public_url_ignore_case_but_stay_official(self):
        sdk.release_repo('lolMiner', 'getrigeos/lolminer-rigeos-win-release')
        url = 'https://github.com/getrigeos/%s/releases/download/v1.92/%s'
        self.assertEqual(sdk.check_public_url(url % ('lolminer-rigeos-win-release', 'lolMiner-rigeos-win-1.92.zip'),
                                              'lolMiner', '1.92'), 'getrigeos/lolminer-rigeos-win-release')
        for bad in ('https://ghfast.top/' + url % ('lolminer-rigeos-win-release', 'lolMiner-rigeos-win-1.92.zip'),
                    url % ('lolminer-rigeos-win-release', 'lolMiner-rigeos-win-1.92.zip') + '?x=1',
                    url % ('lolminer-rigeos-win-release', 'lolMiner-rigeos-win-1.92.zip') + '#x',
                    url % ('lolminer-rigeos-win-release', 'lolMiner-rigeos-win-1.93.zip'),
                    url % ('xmrig-rigeos-win-release', 'lolMiner-rigeos-win-1.92.zip'),
                    'http://github.com/getrigeos/lolminer-rigeos-win-release/releases/download/v1.92/'
                    'lolMiner-rigeos-win-1.92.zip'):
            with self.subTest(bad=bad), self.assertRaises(sdk.PackageError):
                sdk.check_public_url(bad, 'lolMiner', '1.92')
        with self.assertRaises(sdk.PackageError):
            sdk.release_repo('lolMiner', 'getrigeos/xmrig-rigeos-win-release')
        with self.assertRaisesRegex(sdk.PackageError, 'reserved'):
            sdk.official_version('1.0-r1')

    # hooks, unknown fields, coins ------------------------------------------------------------------------------
    def test_hook_names_match_in_any_case(self):
        official = self.official({'bin/m.exe': b'm'})
        scripts = self.scripts(names=('r-config.WSF', 'R-Run.wsf', 'R-STATS.ps1'))
        runtime = dict(RUNTIME, hooks={'config': 'R-config.wsf', 'run': 'r-run.WSF', 'stats': 'R-stats.ps1'})
        result = self.pack(official, 'bin/m.exe', runtime=runtime, scripts=scripts)
        with zipfile.ZipFile(result['zip']) as package:
            names = package.namelist()
        self.assertEqual(names[:4], ['m.exe', 'r-config.WSF', 'R-Run.wsf', 'R-STATS.ps1'])
        for bad in ('R-config.bat', 'R-other.wsf'):
            with self.subTest(bad=bad), self.assertRaises(sdk.PackageError):
                sdk.check_runtime(dict(RUNTIME, hooks=dict(RUNTIME['hooks'], config=bad)))
        with self.assertRaises(sdk.PackageError):
            sdk.check_runtime({'hooks': {'config': 'R-config.wsf', 'run': 'R-run.wsf'}})

    def test_unknown_fields_and_case_variants_warn_without_failing(self):
        official = self.official({'m.exe': b'm'})
        runtime = dict(RUNTIME, future_option=True, hooks=dict(RUNTIME['hooks'], stop='R-stop.wsf'),
                       algorithm_aliases={'KawPow': 'kawpow', 'kawpow': 'kawpow2'})
        result = self.pack(official, 'm.exe', runtime=runtime, coins=(' PEARL ', 'pearl', 'PRL'))
        text = '\n'.join(result['warnings'])
        for expected in ('future_option', "['stop']", 'KawPow', "['PEARL', 'PRL']"):
            self.assertIn(expected, text)
        self.assertTrue(any(line.startswith('WARN') for line in self.lines))
        with zipfile.ZipFile(result['zip']) as package:
            descriptor = json.loads(package.read('rigeos-miner.json'))
        self.assertEqual(descriptor['coins'], ['PEARL', 'PRL'])
        self.assertTrue(descriptor['runtime']['future_option'])  # Kept as published; the client ignores it.

        # A descriptor field unknown to the client, written in a non-canonical form, still verifies.
        edited = self.root / 'edited' / Path(result['zip']).name
        edited.parent.mkdir()
        descriptor['publisher_note'] = 'hi'
        with zipfile.ZipFile(result['zip']) as source, zipfile.ZipFile(edited, 'w', zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                if info.filename != 'rigeos-miner.json':
                    target.writestr(info, source.read(info))
            target.writestr('rigeos-miner.json', json.dumps(descriptor, indent=2))
        checked = sdk.verify(edited, report=self.lines.append)
        self.assertTrue(any('publisher_note' in w for w in checked['warnings']))
        self.assertTrue(any('canonical' in w for w in checked['warnings']))
        del descriptor['coins']
        with self.assertRaisesRegex(sdk.PackageError, 'missing'):
            sdk.check_descriptor(descriptor)

    # sizes, counts, zip bombs ----------------------------------------------------------------------------------
    def test_many_files_pack(self):
        files = {'m/m.exe': b'm'}
        files.update({'m/data/%04d.bin' % n: b'%d' % n for n in range(300)})
        result = self.pack(self.official(files), 'm/m.exe', include=['m/data/*'])
        self.assertEqual(result['files'], 301 + 3)
        self.assertEqual((sdk.MAX_ARCHIVE_BYTES, sdk.MAX_FILE_BYTES, sdk.MAX_EXPANDED_BYTES, sdk.MAX_ENTRIES),
                         (1 << 30, 1 << 30, 4 << 30, 10000))

    def test_zip_bombs_are_refused_and_repetitive_official_files_are_stored(self):
        zeros = bytes(4 * 1024 * 1024)
        result = self.pack(self.official({'m/m.exe': b'm', 'm/table.bin': zeros}), 'm/m.exe',
                           include=['m/table.bin'])
        with zipfile.ZipFile(result['zip']) as package:
            self.assertEqual(package.getinfo('table.bin').compress_type, zipfile.ZIP_STORED)
        # A hand-made package compressing that file 1000:1 is refused.
        bomb = self.root / 'bomb' / Path(result['zip']).name
        bomb.parent.mkdir()
        with zipfile.ZipFile(result['zip']) as source, zipfile.ZipFile(bomb, 'w', zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                target.writestr(info.filename, source.read(info), zipfile.ZIP_DEFLATED)
        with self.assertRaisesRegex(sdk.PackageError, 'zip bomb'):
            sdk.verify(bomb, report=self.lines.append)

    # what stays refused ----------------------------------------------------------------------------------------
    def test_real_risks_stay_refused(self):
        for path in ('../x', '/x', 'a\\b', 'CON.txt', 'a/aux', 'x.', 'a:b', 'gost.exe', 'proxy.exe'):
            with self.subTest(path=path), self.assertRaises(sdk.PackageError):
                sdk.check_path(path)
        with self.assertRaises(sdk.PackageError):
            sdk.check_environment({'PATH': 'x'}, 'runtime.environment')
        with self.assertRaises(sdk.PackageError):
            sdk.check_environment({'MY_API_KEY': 'x'}, 'runtime.environment')
        descriptor = {'schema_version': 1, 'id': 'Example', 'version': '1', 'platform': 'windows-x64',
                      'adapter': 'r-scripts', 'adapter_version': 1, 'coins': ['EX'], 'executable': 'm.exe',
                      'files': {name: 'a' * 64 for name in ('m.exe', 'R-config.wsf', 'R-run.wsf', 'R-stats.wsf')},
                      'runtime': RUNTIME, 'worker_max_length': 64}
        self.assertEqual(sdk.check_descriptor(dict(descriptor, aliases=['ExampleMiner'])), dict(descriptor,
                                                                                               aliases=['ExampleMiner']))
        for extra in ({'overlay': {}}, {'aliases': ['custom']}, {'aliases': ['x-rigeos-win']},
                      {'min_cuda_driver_api': 11000}):
            with self.subTest(extra=extra), self.assertRaises(sdk.PackageError):
                sdk.check_descriptor(dict(descriptor, **extra))
        # A GOST module path split across two read chunks is still found.
        data = os.urandom(4 * 1024 * 1024 - 5) + b'github.com/go-gost/x' + os.urandom(64)
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr('m.exe', data)
        with zipfile.ZipFile(archive) as package, self.assertRaisesRegex(sdk.PackageError, 'GOST'):
            sdk.member_digest(package, package.getinfo('m.exe'), 'm.exe')
        with zipfile.ZipFile(archive) as package:
            self.assertEqual(sdk.member_digest(package, package.getinfo('m.exe'), 'm.dat'),
                             hashlib.sha256(data).hexdigest())


if __name__ == '__main__':
    unittest.main()
