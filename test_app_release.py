"""Check the executable name and checksum in published Windows ZIPs."""
import hashlib
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from tools.prepare_app_release import package_windows


class WindowsArchiveTests(unittest.TestCase):
    def test_zip_uses_release_version_even_for_a_legacy_source_name(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exe = root / '갤럭시 초기화 V8.exe'
            payload = bytearray(128)
            payload[:2] = b'MZ'
            struct.pack_into('<I', payload, 60, 64)
            payload[64:68] = b'PE\0\0'
            exe.write_bytes(payload)
            for version, expected in [('1.1.32', '갤럭시 초기화 v32.exe'),
                                      ('1.1.33', '갤럭시 초기화 v33.exe')]:
                with self.subTest(version=version):
                    archive = package_windows(exe, root, version)
                    with zipfile.ZipFile(archive) as bundle:
                        self.assertEqual(bundle.namelist(), [expected])
                        self.assertEqual(bundle.read(bundle.namelist()[0]), payload)
                    self.assertEqual(archive.with_suffix('.zip.sha256').read_text().split()[0],
                                     hashlib.sha256(archive.read_bytes()).hexdigest())

    def test_invalid_executable_cannot_be_published(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exe = root / 'bad.exe'
            exe.write_bytes(b'not a Windows executable')
            with self.assertRaises(ValueError):
                package_windows(exe, root, '1.1.32')
            self.assertFalse(list(root.glob('*.zip')))

    def test_invalid_version_cannot_become_a_zip_path(self):
        with self.assertRaises(ValueError):
            package_windows(Path('unused'), Path('unused'), '../32')


if __name__ == '__main__':
    unittest.main()
