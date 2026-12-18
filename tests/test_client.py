import socket
import unittest

from qbfeed.client import (
    AuthFailed,
    ConnectionFailed,
    QBittorrentClient,
    parse_add_response,
)
from qbfeed.models import Item, Meta

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, HASH_B, REFUSED_TIMEOUT, magnet, make_torrent


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ClientTest(unittest.TestCase):
    def test_login_and_versions_send_referer(self):
        with FakeQBittorrent() as fake:
            client = QBittorrentClient(fake.url, "admin", "secret")
            client.login()
            self.assertEqual(client.app_version(), "v5.0.4")
            self.assertEqual(client.webapi_version(), "2.11.2")
            self.assertTrue(all(ref == fake.url for ref in fake.state.referers))

    def test_wrong_password_in_both_api_styles(self):
        for style in ("legacy", "json"):
            with self.subTest(style=style), FakeQBittorrent(style=style) as fake:
                with self.assertRaises(AuthFailed):
                    QBittorrentClient(fake.url, "admin", "nope").login()

    def test_missing_credentials_explain_what_to_set(self):
        with FakeQBittorrent() as fake:
            client = QBittorrentClient(fake.url)
            client.login()  # no username: nothing to do
            with self.assertRaises(AuthFailed) as ctx:
                client.add(Item("magnet", magnet(HASH_A), info_hash=HASH_A))
            self.assertIn("QBT_USERNAME", ctx.exception.hint)

    def test_auth_bypass_without_username(self):
        with FakeQBittorrent(username=None) as fake:
            result = QBittorrentClient(fake.url).add(Item("magnet", magnet(HASH_A)))
            self.assertEqual(result.status, "added")

    def test_add_sends_all_options(self):
        item = Item(
            "magnet",
            magnet(HASH_A),
            info_hash=HASH_A,
            rename="Nice",
            meta=Meta("linux", ("iso", "new"), "/data/isos", True),
        )
        with FakeQBittorrent() as fake:
            client = QBittorrentClient(fake.url, "admin", "secret")
            client.login()
            self.assertEqual(client.add(item).status, "added")
            fields = fake.state.adds[0].fields
        self.assertEqual(
            fields,
            {
                "urls": magnet(HASH_A),
                "savepath": "/data/isos",
                "autoTMM": "false",
                "category": "linux",
                "tags": "iso,new",
                "stopped": "true",
                "paused": "true",
                "rename": "Nice",
            },
        )

    def test_add_without_options_sends_only_the_url(self):
        with FakeQBittorrent(username=None) as fake:
            QBittorrentClient(fake.url).add(Item("url", "https://dl.example/a.torrent"))
            self.assertEqual(fake.state.adds[0].fields, {"urls": "https://dl.example/a.torrent"})

    def test_torrent_file_upload(self):
        data, info_hash = make_torrent()
        with FakeQBittorrent(username=None) as fake:
            client = QBittorrentClient(fake.url)
            ok = client.add(Item("file", "/x/a.torrent", info_hash=info_hash, data=data))
            bad = client.add(Item("file", "/x/b.torrent", data=b"garbage"))
            self.assertEqual(fake.state.adds[0].files, [(f"{info_hash}.torrent", data)])
        self.assertEqual(ok.status, "added")
        self.assertEqual((bad.status, bad.detail), ("failed", "not a valid torrent file"))

    def test_json_style_statuses(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            client = QBittorrentClient(fake.url)
            self.assertEqual(client.add(Item("magnet", magnet(HASH_A))).status, "added")
            self.assertEqual(
                client.add(Item("url", "https://dl.example/a.torrent")).status, "queued"
            )
            self.assertEqual(
                client.add(Item("url", "https://dl.example/reject.torrent")).status, "failed"
            )

    def test_existing_hashes(self):
        with FakeQBittorrent(username=None, existing={HASH_B}) as fake:
            found = QBittorrentClient(fake.url).existing_hashes([HASH_A, HASH_B.upper()])
        self.assertEqual(found, {HASH_B})

    def test_unreachable_server(self):
        client = QBittorrentClient(f"http://127.0.0.1:{free_port()}", timeout=2)
        with self.assertRaises(ConnectionFailed) as ctx:
            client.app_version()
        self.assertIn("Web UI", ctx.exception.hint)


class ParseAddResponseTest(unittest.TestCase):
    def test_matrix(self):
        cases = [
            (200, "Ok.", "added"),
            (200, "Fails.", "failed"),
            (415, "Torrent file is not valid", "failed"),
            (200, '{"success_count":1,"failure_count":0,"pending_count":0}', "added"),
            (202, '{"success_count":0,"failure_count":0,"pending_count":2}', "queued"),
            (200, '{"success_count":0,"failure_count":1,"pending_count":0}', "failed"),
            (409, "Conflict", "failed"),
            (500, "boom", "failed"),
            (200, "", "added"),
        ]
        for status, body, expected in cases:
            with self.subTest(status=status, body=body):
                self.assertEqual(parse_add_response(status, body).status, expected)


if __name__ == "__main__":
    unittest.main()


class PlainLanguageTest(unittest.TestCase):
    def test_refused_connection_names_the_cause_without_errno(self):
        port = free_port()
        with self.assertRaises(ConnectionFailed) as ctx:
            QBittorrentClient(
                f"http://127.0.0.1:{port}", timeout=float(REFUSED_TIMEOUT)
            ).app_version()
        message = str(ctx.exception)
        self.assertIn(f"nothing is listening at 127.0.0.1:{port}", message)
        self.assertNotIn("Errno", message)
        self.assertNotIn("→", message)

    def test_unknown_host(self):
        with self.assertRaises(ConnectionFailed) as ctx:
            QBittorrentClient("http://qbfeed-no-such-host.invalid:8080", timeout=2).app_version()
        self.assertIn("was not found", str(ctx.exception))

    def test_refusal_wording_depends_on_what_was_sent(self):
        self.assertIn("the link did not give", parse_add_response(200, "Fails.", "url").detail)
        self.assertIn("refused the file", parse_add_response(409, "", "file").detail)

    def test_password_is_only_asked_for_when_needed(self):
        asked = []
        with FakeQBittorrent() as fake:
            client = QBittorrentClient(fake.url, "admin", lambda: asked.append(1) or "secret")
            self.assertEqual(asked, [])
            client.login()
        self.assertEqual(asked, [1])
