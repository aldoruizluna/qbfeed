import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from qbfeed import cli, config
from qbfeed.cli import STATES, main, safe_text

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, HASH_B, HASH_C, REFUSED_TIMEOUT, magnet, make_torrent
from .test_client import free_port


class FakeStdin(io.StringIO):
    def __init__(self, text: str = "", tty: bool = False) -> None:
        super().__init__(text)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


class TtyOut(io.StringIO):
    def isatty(self) -> bool:
        return True


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("QBT_", "QBFEED_"))}
        env.pop("NO_COLOR", None)
        env["XDG_CONFIG_HOME"] = self.tmp.name  # no config file unless a test writes one
        # Never reach a real qBittorrent: every test points at a closed port by default.
        self.closed = f"http://127.0.0.1:{free_port()}"
        env["QBT_URL"] = self.closed
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv, stdin="", tty=False, out=None, ask=None):
        out = out if out is not None else io.StringIO()
        err = io.StringIO()
        code = main(list(argv), stdin=FakeStdin(stdin, tty), stdout=out, stderr=err, ask=ask)
        return code, out.getvalue(), err.getvalue()

    def write(self, name: str, content, mode: int = 0o600) -> str:
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb" if isinstance(content, bytes) else "w") as handle:
            handle.write(content)
        os.chmod(path, mode)
        return path


class PreviewTest(CliTestCase):
    def test_preview_with_qbittorrent_off_still_lists_and_says_so(self):
        text = json.dumps([{"magnet": magnet(HASH_A, "alpha")}, {"magnet": magnet(HASH_B)}])
        code, out, err = self.run_cli("-n", "--category", "linux", stdin=text)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Found 2 torrents, read as JSON · category=linux")
        self.assertIn("did not check what qBittorrent already has: nothing is listening", err)
        self.assertIn("  would add alpha", out)
        self.assertIn("would add 8f18036b…ddf2 (no name, $[1])", out)  # F17, F18
        self.assertNotIn("[category=linux]", out)  # F17: shared options are in the header
        self.assertEqual(lines[-1], "Summary: would add 2")

    def test_preview_marks_what_qbittorrent_already_has(self):  # F7
        text = f"{magnet(HASH_A, 'new')}\n{magnet(HASH_B, 'old')}\n"
        with FakeQBittorrent(username=None, existing={HASH_B}) as fake:
            code, out, _ = self.run_cli("-n", "--url", fake.url, stdin=text)
            self.assertEqual(fake.state.adds, [])
        self.assertEqual(code, 0)
        self.assertIn("· checked against qBittorrent", out.splitlines()[0])
        self.assertRegex(out, r"would add\s+new")
        self.assertRegex(out, r"exists\s+old")

    def test_offline_never_contacts_qbittorrent(self):
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli("--offline", "--url", fake.url, stdin=magnet(HASH_A))
            self.assertEqual(fake.state.referers, [])
        self.assertEqual(code, 0)
        self.assertNotIn("checked", out)

    def test_human_output_hides_passkeys_and_json_keeps_the_source(self):
        url = "https://tracker.example/dl/a.torrent?passkey=SECRET"
        code, out, _ = self.run_cli("--offline", stdin=url)
        self.assertEqual(code, 0)
        self.assertNotIn("SECRET", out)
        self.assertRegex(out, r"would add\s+a\.torrent")
        code, out, _ = self.run_cli("--offline", "--json", stdin=url)
        payload = json.loads(out)
        self.assertEqual(payload["results"][0]["source"], url)
        self.assertEqual(set(payload["summary"]), set(STATES))  # F25: every key, zeros included
        self.assertEqual(payload["summary"]["would_add"], 1)

    def test_long_details_go_on_their_own_line(self):  # F17
        bad = self.write("broken.torrent", b"d8:announce")
        code, out, _ = self.run_cli("--offline", bad)
        self.assertEqual(code, 1)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Found nothing to add, read as .torrent file")  # F9
        bad = next(i for i, line in enumerate(lines) if "invalid" in line)
        self.assertEqual(lines[bad].split(), ["invalid", "broken.torrent"])
        self.assertEqual(lines[bad + 1], "            the torrent file is damaged")


class InputTest(CliTestCase):
    def test_no_input_on_a_terminal_mentions_paste_mode(self):  # F22
        code, _, err = self.run_cli("-n", tty=True)
        self.assertEqual(code, 2)
        self.assertIn("qbfeed -", err)

    def test_nothing_found_exits_4_and_says_why(self):  # F15, F16
        code, _, err = self.run_cli("-n", stdin="just some words\n")
        self.assertEqual(code, 4)
        self.assertIn(
            "no torrents or file links found in stdin, read as plain text. qbfeed looks for", err
        )
        code, _, err = self.run_cli("-n", stdin="see https://example.org/download.php?id=4\n")
        self.assertEqual(code, 4)
        self.assertIn(
            "1 web link was neither a torrent nor a file; --any-file downloads them as files, "
            "--any-url sends them to qBittorrent",
            err,
        )

    def test_nothing_found_in_json_is_still_one_object(self):  # F10
        code, out, _ = self.run_cli("-n", "--json", stdin="nothing here")
        self.assertEqual(code, 4)
        self.assertEqual(json.loads(out)["results"], [])
        self.assertEqual(json.loads(out)["error"]["kind"], "nothing_found")  # F22

    def test_empty_stdin_says_it_was_empty(self):  # F27
        code, _, err = self.run_cli("-n", stdin="   \n")
        self.assertEqual(code, 4)
        self.assertIn("stdin was empty", err)

    def test_magnet_without_hash_is_named_as_the_reason(self):  # F26
        code, _, err = self.run_cli("--offline", stdin="magnet:?dn=nothing\n")
        self.assertEqual(code, 4)
        self.assertIn("1 magnet link had no BitTorrent hash", err)

    def test_ignored_items_are_counted(self):  # F14
        empty = self.write("empty.txt", "no links in here\n")
        text = f"{magnet(HASH_A)}\n{magnet(HASH_A.upper())}\nhttps://example.org/page\n"
        code, out, _ = self.run_cli("--offline", "-", empty, stdin=text)
        self.assertEqual(code, 0)
        self.assertIn(
            "Ignored: 1 duplicate; 1 web link that is neither a torrent nor a file "
            "(--any-file downloads them); nothing to add in empty.txt",
            out,
        )

    def test_corrupt_torrent_argument_is_reported_not_dropped(self):  # F8
        data, info_hash = make_torrent("good.iso")
        good = self.write("good.torrent", data)
        bad = self.write("broken.torrent", b"d8:announce")
        code, out, _ = self.run_cli("--offline", "--json", good, bad)
        self.assertEqual(code, 1)
        statuses = {r["display_name"]: r["status"] for r in json.loads(out)["results"]}
        self.assertEqual(statuses, {"good.iso": "would_add", "broken.torrent": "invalid"})
        code, out, _ = self.run_cli("--offline", bad)
        self.assertEqual(code, 1)

    def test_files_and_torrent_files_together(self):
        data, info_hash = make_torrent("local.iso")
        torrent = self.write("local.torrent", data)
        notes = self.write("notes.txt", f"{magnet(HASH_A)}\nlocal.torrent\n")
        code, out, _ = self.run_cli("--offline", "--json", torrent, notes)
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([r["info_hash"] for r in payload["results"]], [info_hash, HASH_A])
        self.assertEqual(payload["formats"], ["torrent", "text"])
        self.assertEqual(payload["ignored"]["duplicates"], 1)

    def test_forced_format_error_names_the_input_and_position(self):  # F13
        code, _, err = self.run_cli("-n", "-f", "json", stdin="magnet:?xt=urn:btih:x")
        self.assertEqual(code, 2)
        self.assertIn("stdin is not valid JSON (line 1, column 1: Expecting value)", err)
        self.assertIn("Leave out -f", err)

    def test_format_error_in_json_mode_is_json(self):  # F10
        code, out, _ = self.run_cli("-n", "-f", "json", "--json", stdin="nope")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["error"]["kind"], "usage")

    def test_markdown_and_html_are_named(self):  # F28
        markdown = f"Look:\n\n```json\n{json.dumps({'magnet': magnet(HASH_A)})}\n```\n"
        _, out, _ = self.run_cli("--offline", stdin=markdown)
        self.assertIn("read as Markdown", out)
        html = f'<p><a href="{magnet(HASH_B)}">x</a></p>'
        _, out, _ = self.run_cli("--offline", stdin=html)
        self.assertIn("read as HTML", out)


class ArgumentTest(CliTestCase):
    def test_bad_url_is_a_usage_error_not_a_traceback(self):  # F1, F12
        for url in ("not a url", "ftp://host", "http://host:99999", ""):
            with self.subTest(url=url):
                code, _, err = self.run_cli("--check", "--url", url)
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("qbfeed: --url "), err)

    def test_timeout_must_be_positive(self):  # F1, F26
        for value in ("0", "-1", "abc"):
            with self.subTest(value=value), self.assertRaises(SystemExit) as ctx:
                with mock.patch("sys.stderr", io.StringIO()):
                    self.run_cli("--check", "--timeout", value)
            self.assertEqual(ctx.exception.code, 2)

    def test_argument_error_with_json_is_json(self):  # F10
        out = io.StringIO()
        with self.assertRaises(SystemExit) as ctx:
            main(["--json", "--timeout", "-1"], stdin=FakeStdin(), stdout=out, stderr=io.StringIO())
        self.assertEqual(ctx.exception.code, 2)
        self.assertEqual(json.loads(out.getvalue())["error"]["kind"], "usage")

    def test_check_refuses_inputs(self):  # F24
        notes = self.write("notes.txt", magnet(HASH_A))
        code, _, err = self.run_cli("--check", notes)
        self.assertEqual(code, 2)
        self.assertIn("--check runs on its own; leave out inputs", err)

    def test_help_is_plain_ascii_with_examples(self):  # F21, F29
        text = cli.build_parser().format_help()
        text.encode("ascii")
        for needle in (
            "examples:",
            "qbfeed -",
            "xml (RSS/Atom)",
            "4    no torrents or file links found",
        ):
            self.assertIn(needle, text)

    def test_output_survives_an_ascii_only_terminal(self):  # F29, F30
        stream = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
        self.assertEqual(safe_text("08ada5a7… · x — y → z", stream), "08ada5a7... - x - y -> z")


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
        env = {"QBT_USERNAME": "admin", "QBT_PASSWORD": "secret"}
        with (
            FakeQBittorrent(style="json", existing={HASH_B}) as fake,
            mock.patch.dict(os.environ, env),
        ):
            code, out, _ = self.run_cli("--url", fake.url, "--tags", "qbfeed", stdin=text)
            sent = [call.fields.get("urls") for call in fake.state.adds]
        self.assertEqual(code, 1)
        self.assertNotIn(magnet(HASH_B, "already-there"), sent)
        self.assertEqual(len(sent), 3)
        self.assertTrue(out.startswith("Found 4 torrents, read as plain text · tags=qbfeed\n"))
        self.assertRegex(out, r"added\s+new\n")
        self.assertRegex(out, r"exists\s+already-there\n")
        self.assertRegex(out, r"queued\s+fresh\.torrent\n\s{12}qBittorrent is still downloading")
        self.assertRegex(out, r"failed\s+reject\.torrent\n\s{12}dl\.example: the link did not give")
        self.assertIn("Summary: added 1 · queued 1 · exists 1 · failed 1", out)
        self.assertEqual(fake.state.adds[0].fields["tags"], "qbfeed")

    def test_all_added_exits_zero(self):
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli("--url", fake.url, "-q", stdin=magnet(HASH_C))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "Summary: added 1")

    def test_unreachable_gives_one_error_with_a_next_step(self):  # F3, F9, F12, F16
        text = f"{magnet(HASH_A, 'a')}\nhttps://dl.example/b.torrent\n"
        code, out, err = self.run_cli("--timeout", REFUSED_TIMEOUT, stdin=text)
        self.assertEqual(code, 3)
        lines = err.strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("nothing is listening at 127.0.0.1:", lines[0])
        self.assertIn("then run: qbfeed --check --url", lines[1])
        self.assertNotIn("Errno", err)
        self.assertIn("Nothing was sent to qBittorrent: 2 torrents still to add.", out)
        self.assertNotIn("Summary", out)

    def test_unreachable_in_json_is_one_object(self):  # F10
        code, out, _ = self.run_cli("--json", "--timeout", "2", stdin=magnet(HASH_A))
        payload = json.loads(out)
        self.assertEqual(code, 3)
        self.assertEqual(payload["error"]["kind"], "connection")
        self.assertEqual([r["status"] for r in payload["results"]], ["not_sent"])

    def test_wrong_password_exits_three(self):
        with FakeQBittorrent() as fake, mock.patch.dict(os.environ, {"QBT_PASSWORD": "wrong"}):
            code, _, err = self.run_cli(
                "--url", fake.url, "--username", "admin", stdin=magnet(HASH_A)
            )
            self.assertEqual(fake.state.adds, [])
        self.assertEqual(code, 3)
        self.assertIn('rejected the password for user "admin" (from QBT_PASSWORD)', err)  # F11

    def test_username_without_password_says_so(self):  # F11
        with FakeQBittorrent() as fake:
            code, _, err = self.run_cli(
                "--url", fake.url, "--username", "admin", stdin=magnet(HASH_A)
            )
            self.assertEqual(fake.state.logins, 0)
        self.assertEqual(code, 3)
        self.assertIn('no password set for user "admin".', err)
        self.assertIn("Set QBT_PASSWORD, or password_command in", err)

    def test_no_dedupe_skips_the_lookup(self):
        with FakeQBittorrent(username=None, existing={HASH_A}) as fake:
            code, _, _ = self.run_cli("--url", fake.url, "--no-dedupe", stdin=magnet(HASH_A))
            self.assertEqual(len(fake.state.adds), 1)
        self.assertEqual(code, 0)

    def test_interrupt_reports_what_was_and_was_not_sent(self):  # F5
        text = "\n".join(magnet(h) for h in (HASH_A, HASH_B, HASH_C))
        from qbfeed import client as client_module

        real_add = client_module.QBittorrentClient.add
        calls = []

        def add(self, item):
            calls.append(item)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return real_add(self, item)

        with (
            FakeQBittorrent(username=None) as fake,
            mock.patch.object(client_module.QBittorrentClient, "add", add),
        ):
            code, out, _ = self.run_cli("--url", fake.url, stdin=text)
        self.assertEqual(code, 130)
        self.assertIn("Interrupted after 1 of 3: added 1 · not sent 2", out)
        self.assertIn("interrupted while being sent: check qBittorrent", out)  # F2
        code, out, _ = self.run_cli("--json", "--url", self.closed, "-n", stdin=text)
        self.assertFalse(json.loads(out)["interrupted"])

    def test_check(self):
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli("--url", fake.url, "--check", "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["check"]["version"], "v5.0.4")  # F8
        self.assertIsNone(payload["error"])
        self.assertIn('\n  "check"', out)  # F25: same indented style as the main output

    def test_colour_only_on_a_terminal_and_never_with_no_color(self):  # F27
        with FakeQBittorrent(username=None) as fake:
            _, out, _ = self.run_cli("--url", fake.url, stdin=magnet(HASH_A), out=TtyOut())
            self.assertIn("\033[32madded\033[0m", out)
            with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
                _, out, _ = self.run_cli(
                    "--url", fake.url, "--no-dedupe", stdin=magnet(HASH_B), out=TtyOut()
                )
            self.assertNotIn("\033[", out)


class ConfirmTest(CliTestCase):  # F6
    def test_yes_adds_after_showing_the_list(self):
        prompts = []
        with FakeQBittorrent(username=None, existing={HASH_B}) as fake:
            code, out, _ = self.run_cli(
                "-i",
                "--url",
                fake.url,
                stdin=f"{magnet(HASH_A, 'a')}\n{magnet(HASH_B, 'b')}",
                ask=lambda p: prompts.append(p) or True,
            )
            self.assertEqual(len(fake.state.adds), 1)
        self.assertEqual(code, 0)
        self.assertEqual(prompts, [f"Add 1 torrent (size unknown) to {fake.url}? [y/N] "])
        self.assertRegex(out, r"would add\s+a")
        self.assertIn("Adding 1 torrent:", out)
        self.assertIn("Summary: added 1", out)

    def test_no_adds_nothing(self):
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli(
                "-i", "--url", fake.url, stdin=magnet(HASH_A), ask=lambda p: False
            )
            self.assertEqual(fake.state.adds, [])
        self.assertEqual(code, 0)
        self.assertIn("Nothing was added.", out)

    def test_without_a_terminal_it_refuses(self):
        with FakeQBittorrent(username=None) as fake:
            code, _, err = self.run_cli(
                "-i", "--url", fake.url, stdin=magnet(HASH_A), ask=lambda p: None
            )
        self.assertEqual(code, 2)
        self.assertIn("needs a terminal", err)

    def test_nothing_to_ask_when_everything_exists(self):
        with FakeQBittorrent(username=None, existing={HASH_A}) as fake:
            code, out, _ = self.run_cli(
                "-i", "--url", fake.url, stdin=magnet(HASH_A), ask=lambda p: 1 / 0
            )
        self.assertEqual(code, 0)
        self.assertIn("Nothing to add", out)

    def test_confirm_does_not_mix_with_json_or_preview(self):
        for extra in ("--json", "-n"):
            with self.subTest(extra=extra):
                code, _, _ = self.run_cli("-i", extra, stdin=magnet(HASH_A))
                self.assertEqual(code, 2)


class ConfigTest(CliTestCase):
    def config_file(self, body: str, mode: int = 0o600) -> str:
        return self.write("config.toml", body, mode)

    def test_password_command_and_defaults(self):
        command = f"{sys.executable} -c \"print('secret')\""
        path = self.config_file(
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
        self.assertEqual(fields["tags"], "cli")  # a flag replaces the config default
        self.assertEqual(fields["stopped"], "true")

    def test_offline_preview_never_runs_password_command(self):  # F20
        path = self.config_file('username = "admin"\npassword_command = "false"\n')
        code, _, err = self.run_cli("--config", path, "--offline", stdin=magnet(HASH_A))
        self.assertEqual(code, 0, err)

    def test_failing_password_command_shows_its_error(self):  # F20
        command = f"{sys.executable} -c \"import sys; sys.exit('vault locked')\""
        path = self.config_file(f'username = "admin"\npassword_command = {json.dumps(command)}\n')
        with FakeQBittorrent() as fake:
            code, _, err = self.run_cli("--config", path, "--url", fake.url, stdin=magnet(HASH_A))
        self.assertEqual(code, 3)
        self.assertIn("password_command exited with status 1: vault locked", err)

    def test_paused_must_really_be_a_boolean(self):  # F3
        path = self.config_file('[defaults]\npaused = "false"\n')
        self.assertIsNot(config.load(path).defaults.paused, True)
        path = self.config_file('[defaults]\npaused = "maybe"\n')
        with self.assertRaisesRegex(
            config.ConfigError, 'paused must be true or false, got "maybe"'
        ):
            config.load(path)

    def test_unknown_settings_are_warned_about(self):  # F4
        path = self.config_file('pasword = "x"\n[default]\ncategory = "a"\n')
        warnings = config.load(path).warnings
        self.assertIn('unknown setting "pasword"', warnings[0])
        self.assertIn('did you mean "password"?', warnings[0])
        self.assertIn('did you mean "defaults"?', warnings[1])

    def test_wrong_types_are_errors_not_tracebacks(self):  # F2
        for body, needle in (
            ('timeout = "abc"\n', "timeout"),
            ("url = 8080\n", "url"),
            ("timeout = 0\n", "timeout"),
            ("[defaults]\ntags = 3\n", "tags"),
        ):
            with self.subTest(body=body):
                path = self.config_file(body)
                code, _, err = self.run_cli("--config", path, "-n", stdin=magnet(HASH_A))
                self.assertEqual(code, 2)
                self.assertIn(needle, err)
                self.assertNotIn("Traceback", err)

    def test_missing_config_named_by_env_is_an_error(self):  # F23
        with mock.patch.dict(
            os.environ, {"QBFEED_CONFIG": os.path.join(self.tmp.name, "nope.toml")}
        ):
            code, _, err = self.run_cli("--offline", stdin=magnet(HASH_A))
        self.assertEqual(code, 2)
        self.assertIn("named by QBFEED_CONFIG", err)

    def test_missing_explicit_config_is_an_error(self):
        code, _, err = self.run_cli(
            "--config", os.path.join(self.tmp.name, "nope.toml"), "-n", stdin=magnet(HASH_A)
        )
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_input_values_beat_cli_defaults(self):
        text = json.dumps({"magnet": magnet(HASH_A), "category": "from-input"})
        code, out, _ = self.run_cli("--offline", "--json", "--category", "from-cli", stdin=text)
        self.assertEqual(json.loads(out)["results"][0]["category"], "from-input")

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX permissions")
    def test_world_readable_password_warns(self):
        path = self.config_file('password = "x"\n', mode=0o644)
        settings = config.load(path)
        self.assertTrue(any("chmod 600" in w for w in settings.warnings))

    def test_env_beats_config(self):
        path = self.config_file('url = "http://from-config:1"\n')
        with mock.patch.dict(os.environ, {"QBT_URL": "http://from-env:2"}):
            self.assertEqual(config.load(path).url, "http://from-env:2")
            self.assertEqual(config.load(path, url="http://flag:3").url, "http://flag:3")


if __name__ == "__main__":
    unittest.main()


class RoundTwoTest(CliTestCase):
    """Second critique pass of the CLI."""

    def test_confirm_does_not_ask_when_qbittorrent_is_off(self):  # F1
        asked = []
        code, out, err = self.run_cli(
            "-i", "--timeout", REFUSED_TIMEOUT, stdin=magnet(HASH_A), ask=lambda p: asked.append(p)
        )
        self.assertEqual((code, asked), (3, []))
        self.assertIn("would add", out)
        self.assertIn("nothing is listening", err)

    def test_confirm_summary_keeps_what_already_existed(self):  # F35
        text = f"{magnet(HASH_A, 'new')}\n{magnet(HASH_B, 'old')}\n"
        with FakeQBittorrent(username=None, existing={HASH_B}) as fake:
            _, out, _ = self.run_cli("-i", "--url", fake.url, stdin=text, ask=lambda p: True)
        self.assertIn("Summary: added 1 · exists 1", out)

    def test_empty_url_is_an_error(self):  # F6
        code, _, err = self.run_cli("--offline", "--url", "", stdin=magnet(HASH_A))
        self.assertEqual(code, 2)
        self.assertIn("--url is empty", err)

    def test_host_and_port_without_scheme_is_accepted(self):  # F25
        self.assertEqual(config.load(url="localhost:8080").url, "http://localhost:8080")

    def test_infinite_timeout_is_refused(self):  # F7
        for value in ("inf", "1e999", "7200"):
            with self.subTest(value=value), self.assertRaises(SystemExit) as ctx:
                with mock.patch("sys.stderr", io.StringIO()):
                    self.run_cli("--check", "--timeout", value)
            self.assertEqual(ctx.exception.code, 2)

    def test_argument_errors_are_one_line(self):  # F13
        err = io.StringIO()
        with mock.patch("sys.stderr", err), self.assertRaises(SystemExit):
            main(["--timeout", "x"], stdin=FakeStdin(), stdout=io.StringIO())
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)
        self.assertIn("Run 'qbfeed --help' for usage.", err.getvalue())

    def test_check_refuses_preview_and_torrent_options(self):  # F23
        code, _, err = self.run_cli("--check", "--offline", "--paused")
        self.assertEqual(code, 2)
        self.assertIn("leave out --offline, --paused", err)

    def test_check_names_the_login(self):  # F34
        with FakeQBittorrent(username=None) as fake:
            _, out, _ = self.run_cli("--check", "--url", fake.url)
        self.assertIn("no login (localhost bypass)", out)

    def test_no_paused_and_empty_category_override_the_config(self):  # F24
        path = self.write("config.toml", '[defaults]\npaused = true\ncategory = "c"\n')
        code, out, _ = self.run_cli(
            "--config",
            path,
            "--offline",
            "--json",
            "--no-paused",
            "--category",
            "",
            stdin=magnet(HASH_A),
        )
        result = json.loads(out)["results"][0]
        self.assertEqual((result["paused"], result["category"]), (False, None))

    def test_csv_row_name_follows_a_hash_in_any_column(self):  # F10
        text = f"name,link\nSintel,{HASH_B}\n"
        _, out, _ = self.run_cli("--offline", stdin=text)
        self.assertRegex(out, r"would add\s+Sintel")

    def test_nameless_rows_say_where_they_came_from(self):  # F17
        _, out, _ = self.run_cli("--offline", stdin=f"{HASH_C}\n")
        self.assertIn("(no name, line 1)", out)

    def test_json_separates_name_and_display_name(self):  # F21
        _, out, _ = self.run_cli("--offline", "--json", stdin=f"{HASH_C}\n")
        result = json.loads(out)["results"][0]
        self.assertIsNone(result["name"])
        self.assertIn("(no name", result["display_name"])

    def test_refused_torrent_that_exists_reads_as_exists(self):  # F19
        from qbfeed import client as client_module

        state = {}

        def add(self, item):
            state["fake"].state.existing.add(item.info_hash)
            return client_module.AddResult("failed", "refused")

        with (
            FakeQBittorrent(username=None) as fake,
            mock.patch.object(client_module.QBittorrentClient, "add", add),
        ):
            state["fake"] = fake
            code, out, _ = self.run_cli("--url", fake.url, "--no-dedupe", stdin=magnet(HASH_A))
        self.assertEqual(code, 0)
        self.assertRegex(out, r"exists\s+")

    def test_internal_errors_are_reported_without_a_traceback(self):  # F7
        err = io.StringIO()
        with (
            mock.patch.object(cli, "main", side_effect=RuntimeError("boom")),
            mock.patch("sys.stderr", err),
            self.assertRaises(SystemExit) as ctx,
        ):
            cli.run()
        self.assertEqual(ctx.exception.code, 70)
        self.assertIn("internal error: RuntimeError: boom", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
