import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from qbfeed import config
from qbfeed.cli import main

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, HASH_B, HASH_C, magnet, make_torrent
from .test_client import free_port


class FakeStdin(io.StringIO):
    def __init__(self, text: str = "", tty: bool = False) -> None:
        super().__init__(text)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("QBT_", "QBFEED_"))}
        env["QBFEED_CONFIG"] = os.path.join(self.tmp.name, "absent.toml")
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv: str, stdin: str = "", tty: bool = False):
        out, err = io.StringIO(), io.StringIO()
        code = main(list(argv), stdin=FakeStdin(stdin, tty), stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()


class DryRunTest(CliTestCase):
    def test_dry_run_needs_no_server(self):
        text = json.dumps([{"magnet": magnet(HASH_A, "alpha")}, {"magnet": magnet(HASH_B)}])
        code, out, _ = self.run_cli(
            "--dry-run",
            "--url",
            f"http://127.0.0.1:{free_port()}",
            "--category",
            "linux",
            stdin=text,
        )
        self.assertEqual(code, 0)
        self.assertIn("would add alpha  [category=linux]", out)
        self.assertIn("Summary: 2 would be added", out)

    def test_json_output_keeps_full_source_but_human_output_hides_passkeys(self):
        url = "https://tracker.example/dl/a.torrent?passkey=SECRET"
        code, out, _ = self.run_cli("--dry-run", stdin=url)
        self.assertEqual(code, 0)
        self.assertNotIn("SECRET", out)
        self.assertIn("https://tracker.example/dl/a.torrent?…", out)
        code, out, _ = self.run_cli("--dry-run", "--json", stdin=url)
        payload = json.loads(out)
        self.assertEqual(payload["results"][0]["source"], url)
        self.assertEqual(payload["summary"], {"would_add": 1})

    def test_nothing_found(self):
        code, _, err = self.run_cli("--dry-run", stdin="just some words\n")
        self.assertEqual(code, 2)
        self.assertIn("no torrents found", err)

    def test_no_input_on_a_terminal(self):
        code, _, err = self.run_cli("--dry-run", tty=True)
        self.assertEqual(code, 2)
        self.assertIn("no input", err)

    def test_files_and_torrent_files_together(self):
        data, info_hash = make_torrent("local.iso")
        torrent = os.path.join(self.tmp.name, "local.torrent")
        notes = os.path.join(self.tmp.name, "notes.txt")
        with open(torrent, "wb") as handle:
            handle.write(data)
        with open(notes, "w") as handle:
            handle.write(f"{magnet(HASH_A)}\nlocal.torrent\n")
        code, out, _ = self.run_cli("--dry-run", "--json", torrent, notes)
        payload = json.loads(out)
        self.assertEqual(code, 0)
        # The same .torrent given directly and referenced in notes.txt is added once.
        self.assertEqual([r["info_hash"] for r in payload["results"]], [info_hash, HASH_A])
        self.assertEqual(payload["formats"], ["torrent file", "text"])


class SendTest(CliTestCase):
    def test_end_to_end_with_dedupe_and_statuses(self):
        text = "\n".join(
            [
                magnet(HASH_A, "new"),
                magnet(HASH_B, "already-there"),
                "https://dl.example/fresh.torrent",
                "https://dl.example/reject.torrent",
            ]
        )
        with FakeQBittorrent(style="json", existing={HASH_B}) as fake:
            with mock.patch.dict(os.environ, {"QBT_USERNAME": "admin", "QBT_PASSWORD": "secret"}):
                code, out, _ = self.run_cli("--url", fake.url, "--tags", "qbfeed", stdin=text)
            sent = [call.fields.get("urls") for call in fake.state.adds]
        self.assertEqual(code, 1)
        self.assertNotIn(magnet(HASH_B, "already-there"), sent)
        self.assertEqual(len(sent), 3)
        self.assertRegex(out, r"added\s+new")
        self.assertRegex(out, r"exists\s+already-there")
        self.assertRegex(out, r"queued\s+https://dl.example/fresh.torrent")
        self.assertRegex(out, r"failed\s+https://dl.example/reject.torrent")
        self.assertIn("Summary: 1 added, 1 queued, 1 already present, 1 failed", out)
        self.assertEqual(fake.state.adds[0].fields["tags"], "qbfeed")

    def test_all_added_exits_zero(self):
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli("--url", fake.url, "-q", stdin=magnet(HASH_C))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "Summary: 1 added")

    def test_wrong_password_exits_three(self):
        with FakeQBittorrent() as fake:
            with mock.patch.dict(os.environ, {"QBT_PASSWORD": "wrong"}):
                code, _, err = self.run_cli(
                    "--url", fake.url, "--username", "admin", stdin=magnet(HASH_A)
                )
            self.assertEqual(fake.state.adds, [])
        self.assertEqual(code, 3)
        self.assertIn("rejected the username or password", err)

    def test_unreachable_exits_three(self):
        code, _, err = self.run_cli(
            "--url", f"http://127.0.0.1:{free_port()}", "--timeout", "2", stdin=magnet(HASH_A)
        )
        self.assertEqual(code, 3)
        self.assertIn("cannot reach qBittorrent", err)

    def test_no_dedupe_skips_the_lookup(self):
        with FakeQBittorrent(username=None, existing={HASH_A}) as fake:
            code, _, _ = self.run_cli("--url", fake.url, "--no-dedupe", stdin=magnet(HASH_A))
            self.assertEqual(len(fake.state.adds), 1)
        self.assertEqual(code, 0)

    def test_check(self):
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli("--url", fake.url, "--check", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["version"], "v5.0.4")


class ConfigTest(CliTestCase):
    def write_config(self, body: str, mode: int = 0o600) -> str:
        path = os.path.join(self.tmp.name, "config.toml")
        with open(path, "w") as handle:
            handle.write(body)
        os.chmod(path, mode)
        return path

    def test_password_command_and_defaults(self):
        command = f"{sys.executable} -c \"print('secret')\""
        path = self.write_config(
            f'username = "admin"\npassword_command = {json.dumps(command)}\n'
            '[defaults]\ncategory = "from-config"\ntags = ["cfg"]\npaused = true\n'
        )
        with FakeQBittorrent() as fake:
            code, _, err = self.run_cli(
                "--config", path, "--url", fake.url, "--tags", "cli", stdin=magnet(HASH_A)
            )
            fields = fake.state.adds[0].fields
        self.assertEqual(code, 0, err)
        self.assertEqual(fields["category"], "from-config")
        self.assertEqual(fields["tags"], "cfg,cli")
        self.assertEqual(fields["stopped"], "true")

    def test_input_values_beat_cli_defaults(self):
        text = json.dumps({"magnet": magnet(HASH_A), "category": "from-input"})
        code, out, _ = self.run_cli("--dry-run", "--json", "--category", "from-cli", stdin=text)
        self.assertEqual(json.loads(out)["results"][0]["category"], "from-input")

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX permissions")
    def test_world_readable_password_warns(self):
        path = self.write_config('password = "x"\n', mode=0o644)
        settings = config.load(path)
        self.assertTrue(any("chmod 600" in w for w in settings.warnings))

    def test_env_beats_config(self):
        path = self.write_config('url = "http://from-config:1"\n')
        with mock.patch.dict(os.environ, {"QBT_URL": "http://from-env:2"}):
            self.assertEqual(config.load(path).url, "http://from-env:2")
            self.assertEqual(config.load(path, url="http://flag:3").url, "http://flag:3")

    def test_missing_explicit_config_is_an_error(self):
        code, _, err = self.run_cli(
            "--config", os.path.join(self.tmp.name, "nope.toml"), "--dry-run", stdin=magnet(HASH_A)
        )
        self.assertEqual(code, 2)
        self.assertIn("not found", err)


if __name__ == "__main__":
    unittest.main()
