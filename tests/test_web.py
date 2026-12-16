import base64
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from qbfeed import config, history
from qbfeed.web import State, check_password, hash_password, serve
from qbfeed.web import main as web_main

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, HASH_B, magnet, make_torrent
from .test_client import free_port
from .test_downloads import FileServer


class WebTestCase(unittest.TestCase):
    lan = False
    password = "correct horse battery"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("QBT_", "QBFEED_"))}
        env["XDG_CONFIG_HOME"] = os.path.join(self.tmp.name, "config")
        env["XDG_STATE_HOME"] = os.path.join(self.tmp.name, "state")
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = FakeQBittorrent(style="json", username=None, existing={HASH_B})
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        self.start(self.fake.url)

    def start(self, qb_url):
        settings = config.load(url=qb_url)
        if self.lan:
            settings.web_password_hash = hash_password(self.password, rounds=1000)
        self.state = State(settings, lan=self.lan)
        self.server = serve(self.state, "127.0.0.1", 0, None, None)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.cookie = ""

    def call(self, method, path, body=None, *, host=None, token=True, origin=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        if token:
            headers["X-Qbfeed-Token"] = self.state.token
        if origin:
            headers["Origin"] = origin
        if self.cookie:
            headers["Cookie"] = self.cookie
        data = json.dumps(body).encode() if body is not None else None
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        cookie = response.getheader("Set-Cookie")
        if cookie:
            self.cookie = cookie.split(";")[0]
        connection.close()
        content_type = response.getheader("Content-Type") or ""
        payload = json.loads(raw) if "json" in content_type else raw.decode()
        return response.status, payload, response


class PageTest(WebTestCase):
    def test_page_has_token_and_strict_headers(self):
        status, html, response = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(f'content="{self.state.token}"', html)
        self.assertIn("script-src 'self'", response.getheader("Content-Security-Policy"))
        self.assertEqual(response.getheader("X-Frame-Options"), "DENY")
        for name, kind in (
            ("app.css", "text/css"),
            ("app.js", "text/javascript"),
            ("icon.svg", "image/svg"),
        ):
            status, _, response = self.call("GET", f"/static/{name}")
            self.assertEqual(status, 200)
            self.assertTrue(response.getheader("Content-Type").startswith(kind))
        self.assertEqual(self.call("GET", "/static/../__init__.py")[0], 404)

    def test_other_hosts_are_refused(self):  # DNS rebinding
        status, payload, _ = self.call("GET", "/api/status", host="evil.example")
        self.assertEqual(status, 403)
        self.assertEqual(self.call("GET", "/api/status", host="qbfeed.localhost")[0], 200)

    def test_posts_need_the_token_and_the_same_origin(self):
        body = {"text": magnet(HASH_A)}
        self.assertEqual(self.call("POST", "/api/find", body, token=False)[0], 403)
        self.assertEqual(self.call("POST", "/api/find", body, origin="http://evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/find", body)[0], 200)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.putrequest("POST", "/api/find")
        connection.putheader("X-Qbfeed-Token", "tökén".encode("latin-1"))
        connection.putheader("Content-Length", "2")
        connection.endheaders(b"{}")
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()

    def test_status_reports_qbittorrent(self):
        status, payload, _ = self.call("GET", "/api/status")
        qb = payload["qbittorrent"]
        self.assertTrue(qb["ok"])
        self.assertEqual(qb["categories"], {"films": "/data/films", "linux": ""})
        self.assertEqual(qb["free_space"], 1_900_000_000_000)
        self.assertNotIn("password", json.dumps(payload).lower().replace("password_command", ""))


class SettingsTest(WebTestCase):
    def config_path(self):
        return Path(os.environ["XDG_CONFIG_HOME"]) / "qbfeed" / "config.toml"

    def test_settings_change_the_defaults_and_the_download_folder(self):
        folder = Path(self.tmp.name) / "files"
        folder.mkdir()
        body = {
            "defaults": {
                "category": "linux",
                "tags": "iso, inbox",
                "save_path": "/data/isos",
                "paused": True,
            },
            "download_dir": str(folder),
        }
        status, result, _ = self.call("POST", "/api/settings", body)
        self.assertEqual((status, result["ok"], result["note"]), (200, True, ""))
        saved = config.load(str(self.config_path()))
        self.assertEqual(saved.defaults.category, "linux")
        self.assertEqual(saved.defaults.tags, ("iso", "inbox"))
        self.assertEqual((saved.defaults.save_path, saved.defaults.paused), ("/data/isos", True))
        self.assertEqual(saved.download_dir, folder)
        self.assertEqual(oct(os.stat(self.config_path()).st_mode & 0o777), "0o600")
        status_now = self.call("GET", "/api/status")[1]
        self.assertEqual(status_now["defaults"]["category"], "linux")
        self.assertEqual(status_now["downloads"]["from"], "config")
        # Clearing a field removes it from the file.
        self.call("POST", "/api/settings", {"defaults": {"category": ""}, "download_dir": ""})
        cleared = config.load(str(self.config_path()))
        self.assertEqual((cleared.defaults.category, cleared.download_dir_from), (None, "default"))

    def test_saving_without_the_folder_leaves_it_alone(self):
        folder = Path(self.tmp.name) / "kept"
        folder.mkdir()
        self.call("POST", "/api/settings", {"defaults": {}, "download_dir": str(folder)})
        status, result, _ = self.call("POST", "/api/settings", {"defaults": {"tags": "x"}})
        self.assertEqual((status, result["note"]), (200, ""))
        saved = config.load(str(self.config_path()))
        self.assertEqual((saved.download_dir, saved.defaults.tags), (folder, ("x",)))

    def test_settings_refuse_what_they_cannot_keep(self):
        cases = [
            ({"defaults": {"category": "/films"}}, "category"),
            ({"download_dir": "relative/folder"}, "full path"),
            ({"download_dir": str(Path(self.tmp.name) / "nowhere")}, "not a folder"),
            ({"defaults": {"save_path": "bad\x07path"}}, "characters"),
        ]
        for body, words in cases:
            with self.subTest(body=body):
                status, result, _ = self.call("POST", "/api/settings", body)
                self.assertEqual(status, 400)
                self.assertIn(words, result["error"]["message"])
        self.assertFalse(self.config_path().exists())


class ConfigWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.toml"

    def test_only_the_named_keys_change(self):
        self.path.write_text(
            '# my qBittorrent\nurl = "http://nas:8080"\n\n[defaults]\n# keep me\n'
            'category = "old"\ntags = [\n  "a",\n  "b",\n]\npaused = true\n\n'
            '[web]\npassword_hash = "x"\n',
            encoding="utf-8",
        )
        config.set_tables(
            self.path,
            {"defaults": {"category": 'say "hi" \\ there', "tags": ["c"], "paused": None}},
        )
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("# my qBittorrent", text)
        self.assertIn("# keep me", text)
        self.assertIn('password_hash = "x"', text)
        settings = config.load(str(self.path))
        self.assertEqual(settings.url, "http://nas:8080")
        self.assertEqual(settings.defaults.category, 'say "hi" \\ there')
        self.assertEqual((settings.defaults.tags, settings.defaults.paused), (("c",), None))

    def test_a_table_left_empty_is_left_out(self):
        original = 'url = "http://nas:8080"\n\n[defaults]\ntags = ["a"]\n'
        self.path.write_text(original, encoding="utf-8")
        config.set_tables(self.path, {"defaults": {"tags": None}})
        self.assertEqual(self.path.read_text(encoding="utf-8"), 'url = "http://nas:8080"\n')

    def test_a_file_it_cannot_update_safely_is_left_alone(self):
        original = 'defaults = { category = "x" }\n'
        self.path.write_text(original, encoding="utf-8")
        with self.assertRaises(config.ConfigError):
            config.set_tables(self.path, {"defaults": {"category": "y"}})
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)


class FlowTest(WebTestCase):
    def find(self, text="", files=None, **extra):
        status, payload, _ = self.call(
            "POST", "/api/find", {"text": text, "files": files or [], **extra}
        )
        self.assertEqual(status, 200, payload)
        return payload

    def test_find_add_watch_and_history(self):
        data, info_hash = make_torrent("local.iso")
        files = [
            {"name": "local.torrent", "data": base64.b64encode(data).decode()},
            {"name": "broken.torrent", "data": base64.b64encode(b"d8:announce").decode()},
        ]
        text = f"{magnet(HASH_A, 'Big+Buck+Bunny')}&xl=276134947\n{magnet(HASH_B, 'Sintel')}\n"
        batch = self.find(text, files, defaults={"tags": "inbox"})
        rows = {r["display_name"]: r for r in batch["items"]}
        self.assertEqual(rows["Big Buck Bunny"]["status"], "would_add")
        self.assertEqual(rows["Big Buck Bunny"]["size"], 276134947)
        self.assertEqual(rows["Big Buck Bunny"]["tags"], ["inbox"])
        self.assertEqual(rows["Sintel"]["status"], "exists")
        self.assertEqual(rows["local.iso"]["size"], 1024)
        self.assertEqual(rows["broken.torrent"]["status"], "invalid")
        self.assertNotIn("btih", json.dumps(batch))  # sources stay on the server until asked for

        bbb = rows["Big Buck Bunny"]
        status, result, _ = self.call(
            "POST",
            "/api/add",
            {
                "batch": batch["batch"],
                "id": bbb["id"],
                "edits": {"category": "films", "paused": True},
            },
        )
        self.assertEqual((status, result["status"]), (200, "added"))
        sent = self.fake.state.adds[-1].fields
        self.assertEqual(
            (sent["category"], sent["stopped"], sent["tags"]), ("films", "true", "inbox")
        )

        status, source, _ = self.call("GET", f"/api/source?batch={batch['batch']}&id={bbb['id']}")
        self.assertIn(HASH_A, source["source"])

        status, watch, _ = self.call("GET", "/api/watch")
        self.assertEqual([t["name"] for t in watch["torrents"]], ["Big Buck Bunny"])

        status, done, _ = self.call(
            "POST", "/api/finish", {"batch": batch["batch"], "not_sent": [rows["local.iso"]["id"]]}
        )
        self.assertEqual(done["recorded"], 3)  # what was given: the row qBittorrent had too
        saved = history.load()
        statuses = sorted(r["status"] for r in saved[0]["results"])
        self.assertEqual(statuses, ["added", "exists", "not_sent"])
        self.assertEqual(oct(os.stat(history.history_path()).st_mode & 0o777), "0o600")

        status, listing, _ = self.call("GET", "/api/history")
        counts = listing["batches"][0]["counts"]
        self.assertEqual(counts, {"added": 1, "exists": 1, "not_sent": 1})
        status, again, _ = self.call("POST", "/api/history/reload", {"id": saved[0]["id"]})
        self.assertIn("Big Buck Bunny", [r["display_name"] for r in again["items"]])
        self.assertEqual(
            self.call("POST", "/api/history/delete", {"id": saved[0]["id"]})[1], {"ok": True}
        )
        self.assertEqual(history.load(), [])

    def test_pasted_paths_are_never_read(self):
        data, _ = make_torrent("secret.iso")
        path = os.path.join(self.tmp.name, "secret.torrent")
        with open(path, "wb") as handle:
            handle.write(data)
        batch = self.find(f"{path}\n{magnet(HASH_A)}\n")
        self.assertEqual([r["kind"] for r in batch["items"]], ["magnet"])

    def test_qbittorrent_going_away_is_reported_with_a_hint(self):
        batch = self.find(magnet(HASH_A))
        self.fake.__exit__()
        self.state.session.client.base_url = f"http://127.0.0.1:{free_port()}"
        status, payload, _ = self.call(
            "POST", "/api/add", {"batch": batch["batch"], "id": batch["items"][0]["id"]}
        )
        self.assertEqual(status, 502)
        self.assertIn("nothing is listening", payload["error"]["message"])
        self.assertIn("Web UI", payload["error"]["qbittorrent"]["hint"])

    def test_nothing_to_find_is_a_clear_error(self):
        status, payload, _ = self.call("POST", "/api/find", {"text": "   "})
        self.assertEqual(status, 400)
        self.assertIn("paste some text", payload["error"]["message"])


class DownloadFlowTest(WebTestCase):
    """Direct file links go to qbfeed's own downloader, not to qBittorrent."""

    def setUp(self):
        super().setUp()
        self.files = FileServer()
        self.addCleanup(self.files.close)
        self.files.files["/clips/sample.mp4"] = {"body": b"\x00" * 4096}
        self.folder = Path(self.tmp.name) / "downloads"
        self.state.settings.download_dir = self.folder

    def wait_for(self, job):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            rows = self.call("GET", "/api/watch")[1]["torrents"]
            row = next(r for r in rows if r["hash"] == job)
            if row["state"] not in ("queued", "downloading"):
                return row
            time.sleep(0.05)
        self.fail(f"{job} never finished")

    def test_file_links_are_downloaded_watched_and_recorded(self):
        text = f"{magnet(HASH_A, 'Big+Buck+Bunny')}\n{self.files.url}/clips/sample.mp4\n"
        status, batch, _ = self.call("POST", "/api/find", {"text": text, "files": []})
        self.assertEqual(status, 200, batch)
        rows = {r["display_name"]: r for r in batch["items"]}
        clip = rows["sample.mp4"]
        self.assertEqual((clip["kind"], clip["status"]), ("download", "would_add"))

        status, status_info, _ = self.call("GET", "/api/status")
        self.assertEqual(status_info["downloads"]["dir"], config.short_path(self.folder))

        status, queued, _ = self.call(
            "POST", "/api/add", {"batch": batch["batch"], "id": clip["id"]}
        )
        self.assertEqual((status, queued["status"]), (200, "queued"))
        self.assertEqual(self.fake.state.adds, [])  # qBittorrent never saw the file link

        # Closing the batch while the file is still on its way writes no history yet.
        status, done, _ = self.call(
            "POST",
            "/api/finish",
            {"batch": batch["batch"], "not_sent": [rows["Big Buck Bunny"]["id"]]},
        )
        row = self.wait_for(queued["job"])
        self.assertEqual((row["kind"], row["state"]), ("download", "saved"))
        self.assertEqual(row["detail"], "")  # the name is already on the row
        self.assertEqual((self.folder / "sample.mp4").read_bytes(), b"\x00" * 4096)

        deadline = time.monotonic() + 5
        while not history.load() and time.monotonic() < deadline:
            time.sleep(0.05)
        saved = history.load()
        self.assertEqual(len(saved), 1)
        self.assertEqual(sorted(r["status"] for r in saved[0]["results"]), ["not_sent", "saved"])
        # Either the file was still running (written later) or it had already finished.
        self.assertIn((done["recorded"], done["waiting_for"]), [(0, 1), (2, 0)])

    def test_a_stopped_download_says_how_to_resume(self):
        self.files.files["/big.iso"] = {"body": b"\x01" * (8 * 1024 * 1024)}
        text = f"{self.files.url}/big.iso\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        item = batch["items"][0]
        queued = self.call("POST", "/api/add", {"batch": batch["batch"], "id": item["id"]})[1]
        self.assertEqual(
            self.call("POST", "/api/download/stop", {"job": queued["job"]})[1], {"ok": True}
        )
        row = self.wait_for(queued["job"])
        self.assertIn(row["state"], ("not_sent", "saved"))  # a fast machine may finish first
        if row["state"] == "not_sent":
            self.assertIn("adding it again resumes it", row["detail"])


class LanTest(WebTestCase):
    lan = True

    def test_everything_needs_the_web_login(self):
        status, payload, _ = self.call("GET", "/api/status", host="192.168.1.20:8765")
        self.assertEqual((status, payload["error"].get("login")), (401, True))
        status, _, _ = self.call(
            "POST", "/api/login", {"password": "nope"}, host="192.168.1.20:8765"
        )
        self.assertEqual(status, 401)
        status, _, response = self.call(
            "POST", "/api/login", {"password": self.password}, host="192.168.1.20:8765"
        )
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly; SameSite=Strict", response.getheader("Set-Cookie"))
        self.assertEqual(self.call("GET", "/api/status", host="192.168.1.20:8765")[0], 200)

    def test_repeated_wrong_passwords_lock_the_login(self):
        for _ in range(5):
            self.call("POST", "/api/login", {"password": "wrong"})
        status, payload, _ = self.call("POST", "/api/login", {"password": self.password})
        self.assertEqual(status, 429)
        self.assertIn("try again in", payload["error"]["message"])


class CommandTest(unittest.TestCase):
    def test_password_hash_round_trip(self):
        stored = hash_password("a long passphrase", rounds=1000)
        self.assertTrue(check_password("a long passphrase", stored))
        self.assertFalse(check_password("a long passphrasf", stored))
        self.assertFalse(check_password("x", "not-a-hash"))

    def test_lan_needs_a_password_first(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}, clear=False),
            mock.patch("sys.stderr") as err,
        ):
            os.environ.pop("QBFEED_CONFIG", None)
            self.assertEqual(web_main(["--lan", "--no-open"]), 2)
        self.assertIn("--set-password", "".join(c.args[0] for c in err.write.call_args_list))

    def test_set_password_writes_a_hash_into_the_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.toml")
            with open(path, "w") as handle:
                handle.write('url = "http://localhost:8080"\n')
            config.set_web_password_hash(config.Path(path), "pbkdf2_sha256$1$abc$def")
            settings = config.load(path)
            self.assertEqual(settings.web_password_hash, "pbkdf2_sha256$1$abc$def")
            self.assertEqual(settings.url, "http://localhost:8080")


if __name__ == "__main__":
    unittest.main()
