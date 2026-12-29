import base64
import unittest
from storage_verification import parse_inventory, recoverable_packages


class StorageProtocolTests(unittest.TestCase):
    empty = 'STORAGE_SCAN_V1\nFILES=0\nMARKERS=0\nERRORS=0\nEND_STORAGE_SCAN_V1\n'

    def test_complete_empty_inventory_is_required(self):
        self.assertTrue(parse_inventory(self.empty).verified_empty)
        for value in (self.empty.replace('END_STORAGE_SCAN_V1', ''),
                      self.empty.replace('FILES=0', 'FILES=-1'),
                      self.empty.replace('ERRORS=0', 'ERRORS=1'),
                      self.empty.replace('FILES=0', 'FILES=0\nFILES=0')):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                parse_inventory(value)

    def test_blocked_paths_are_not_a_zero_file_success(self):
        path = '/storage/emulated/0/Android/data/com.samsung.android.video'
        encoded = base64.b64encode(path.encode()).decode()
        value = self.empty.replace('ERRORS=0', 'ERRORS=1\nBLOCKED=' + encoded + ':AccessDeniedException')
        inventory = parse_inventory(value)
        self.assertFalse(inventory.verified_empty)
        self.assertEqual(recoverable_packages(inventory), {'com.samsung.android.video'})
        other = self.empty.replace('ERRORS=0', 'ERRORS=1\nBLOCKED=' + base64.b64encode((path + '.extra').encode()).decode() + ':AccessDeniedException')
        self.assertEqual(recoverable_packages(parse_inventory(other)), set())

    def test_filenames_with_newlines_cannot_corrupt_the_protocol(self):
        path = '/storage/emulated/0/Download/a\nERRORS=0\nfile.jpg'
        value = self.empty.replace('FILES=0', 'FILES=1\nSAMPLE=' + base64.b64encode(path.encode()).decode())
        inventory = parse_inventory(value)
        self.assertFalse(inventory.verified_empty)
        self.assertEqual(inventory.samples, (path,))

    def test_invalid_paths_and_unexpected_lines_cannot_pass(self):
        for value in (self.empty.replace('ERRORS=0', 'ERRORS=1\nBLOCKED=%%%:AccessDeniedException'),
                      self.empty.replace('FILES=0', 'FILES=1\nSAMPLE=' + base64.b64encode(b'/outside/storage').decode()),
                      self.empty.replace('MARKERS=0', 'MARKERS=0\nUNEXPECTED=ok')):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                parse_inventory(value)


if __name__ == '__main__':
    unittest.main()
