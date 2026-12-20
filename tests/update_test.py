import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

spec = importlib.util.spec_from_file_location('update', Path(__file__).resolve().parents[1] / 'native/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)

NUMBER = '0.7.0'
PREFIX = update.PRODUCT + NUMBER


def package(extra=None, key='key'):
    out = io.BytesIO()
    with ZipFile(out, 'w') as archive:
        archive.writestr(PREFIX + '/extension/manifest.json', json.dumps({'key': key, 'version': NUMBER}))
        for name in ('background.js', 'ui.js', 'content.js', 'popup.html'):
            archive.writestr(PREFIX + '/extension/' + name, 'new')
        for name in (*update.RUNTIME, 'install.py', 'update.py'):
            archive.writestr(PREFIX + '/native/' + name, 'new')
        if extra:
            archive.writestr(extra, 'unexpected')
    return out.getvalue()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'release'
        self.runtime = Path(tmp.name) / 'runtime'
        for directory in (self.root / 'native', self.root / 'extension', self.runtime):
            directory.mkdir(parents=True)
        for path in ['native/host.py', 'extension/ui.js']:
            (self.root / path).write_text('old')
        for path in ['host.py', 'mcp-config.json', 'launch.sh']:
            (self.runtime / path).write_text('old')

    def install(self, data):
        update.install(self.root, self.runtime, data, NUMBER, 'key')

    def test_version(self):
        self.assertGreater(update.version('0.10.0'), update.version('0.9.9'))
        for value in ('1.0.0-rc', '1.2', '01.0.0', '1.0.0/../../other'):
            with self.assertRaises(ValueError):
                update.version(value)

    def test_release_integrity(self):
        data = package()
        url = f'https://github.com/{update.REPO}/releases/download/v{NUMBER}/{PREFIX}.zip'
        asset = {'size': len(data), 'digest': 'sha256:' + hashlib.sha256(data).hexdigest(),
                 'name': PREFIX + '.zip', 'browser_download_url': url}
        with patch.object(update, 'fetch', return_value=data) as fetch:
            self.assertEqual(data, update.download({'assets': [asset]}, NUMBER))
            for change in [{'size': 2}, {'digest': 'sha256:' + '1' * 64}, {'digest': None},
                           {'browser_download_url': 'https://example.org/'}, {'name': 'another.zip'}]:
                with self.assertRaises(ValueError):
                    update.download({'assets': [{**asset, **change}]}, NUMBER)
            self.assertEqual(fetch.call_count, 3)

    def test_reject_links_escapes_and_wrong_extension(self):
        link = ZipInfo(PREFIX + '/native/file')
        link.external_attr = 0o120777 << 16
        for data in [package(link), package(PREFIX + '/extension/../../bad'), package('/absolute'),
                     package(key='other')]:
            with self.assertRaises(ValueError):
                self.install(data)
        self.assertEqual((self.root / 'extension/ui.js').read_text(), 'old')
        self.assertEqual((self.runtime / 'host.py').read_text(), 'old')
        self.assertFalse((self.root / 'bad').exists())

    def test_config_and_launcher_preserved(self):
        self.install(package())
        for path in ['native/host.py', 'extension/ui.js']:
            self.assertEqual((self.root / path).read_text(), 'new')
        self.assertEqual((self.runtime / 'host.py').read_text(), 'new')
        for name in ('launch.sh', 'mcp-config.json'):
            self.assertEqual((self.runtime / name).read_text(), 'old')

    def test_roll_back_all_if_final_swap_fails(self):
        move = os.replace

        def fail_last(src, dst):
            if src.name == 'extension' and dst == self.root / 'extension':
                raise PermissionError('busy')
            move(src, dst)

        with patch.object(update.os, 'replace', side_effect=fail_last):
            with self.assertRaises(PermissionError):
                self.install(package())
        for path in ['native/host.py', 'extension/ui.js']:
            self.assertEqual((self.root / path).read_text(), 'old')
        self.assertEqual((self.runtime / 'host.py').read_text(), 'old')
        self.assertFalse((self.runtime / 'bridge.py').exists())
