import unittest

from qbfeed.bencode import is_torrent, torrent_info

from .helpers import make_torrent


class TorrentInfoTest(unittest.TestCase):
    def test_v1_hash_is_sha1_of_info_dictionary(self):
        data, expected = make_torrent("ubuntu.iso")
        info = torrent_info(data)
        self.assertEqual(info.info_hash, expected)
        self.assertEqual(info.name, "ubuntu.iso")

    def test_pure_v2_torrent_has_no_v1_hash(self):
        data, _ = make_torrent("v2only", v1=False)
        info = torrent_info(data)
        self.assertIsNone(info.info_hash)
        self.assertEqual(info.name, "v2only")

    def test_rejects_garbage(self):
        for data in (b"", b"hello", b"d4:infoi1ee", b"d4:info", b"d99999:abce", b"<html>"):
            with self.subTest(data=data):
                self.assertFalse(is_torrent(data))
                with self.assertRaises(ValueError):
                    torrent_info(data)

    def test_deep_nesting_is_refused_without_recursion_error(self):
        data = b"d4:info" + b"l" * 10_000 + b"e" * 10_000 + b"e"
        with self.assertRaises(ValueError):
            torrent_info(data)


if __name__ == "__main__":
    unittest.main()
