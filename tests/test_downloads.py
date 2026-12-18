import io
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from qbfeed.cli import main
from qbfeed.downloads import (
    DownloadManager,
    download,
    free_path,
    part_path,
    safe_name,
    with_extension,
)
from qbfeed.extract import Options, extract
from qbfeed.models import Item

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, REFUSED_TIMEOUT, magnet
from .test_cli import FakeStdin
from .test_client import free_port

PAYLOAD = bytes(range(256)) * 4096  # 1 MiB


class FileServer:
    """Serves in-memory files; can honour Range, name the file, or answer with a page."""

    def __init__(self) -> None:
        self.files: dict[str, dict] = {}
        self.requests: list[dict] = []
        files, requests = self.files, self.requests

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:  # noqa: N802
                requests.append(
                    {
                        "path": self.path,
                        "range": self.headers.get("Range"),
                        "if_range": self.headers.get("If-Range"),
                    }
                )
                entry = files.get(self.path)
                if entry is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = entry["body"]
                start = 0
                wanted = self.headers.get("Range")
                if_range = self.headers.get("If-Range")
                if if_range and if_range != entry.get("etag"):
                    wanted = None  # the client's copy is of another version: send it all
                if wanted and entry.get("ranges", True):
                    start = int(wanted.removeprefix("bytes=").split("-")[0])
                    if start >= len(body):
                        self.send_response(416)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", entry.get("type", "application/octet-stream"))
                if entry.get("etag"):
                    self.send_header("ETag", entry["etag"])
                self.send_header("Content-Length", str(len(body) - start))
                if entry.get("name"):
                    self.send_header(
                        "Content-Disposition", f'attachment; filename="{entry["name"]}"'
                    )
                self.end_headers()
                try:
                    self.wfile.write(body[start:])
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the client stopped early on purpose

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class DownloadTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "downloads"
        self.web = FileServer()
        self.addCleanup(self.web.close)
        self.web.files["/isos/debian-test.iso"] = {"body": PAYLOAD}

    def item(self, path: str) -> Item:
        return Item("download", self.web.url + path)


class DownloadTest(DownloadTestCase):
    def test_saves_the_file_under_its_url_name(self):
        result = download(self.item("/isos/debian-test.iso"), self.folder)
        self.assertEqual(result.status, "saved")
        self.assertEqual((self.folder / "debian-test.iso").read_bytes(), PAYLOAD)
        self.assertEqual(list(self.folder.glob("*.part*")), [])  # nothing left behind

    def test_server_given_name_wins_and_is_made_safe(self):
        self.web.files["/get?id=7"] = {"body": b"x" * 10, "name": "../../evil name?.pdf"}
        result = download(self.item("/get?id=7"), self.folder)
        self.assertEqual(result.status, "saved")
        self.assertTrue((self.folder / "evil name_.pdf").exists())

    def test_same_file_already_there_is_exists_and_a_different_one_is_kept(self):
        self.folder.mkdir()
        (self.folder / "debian-test.iso").write_bytes(PAYLOAD)
        self.assertEqual(download(self.item("/isos/debian-test.iso"), self.folder).status, "exists")
        (self.folder / "debian-test.iso").write_bytes(b"older, different file")
        result = download(self.item("/isos/debian-test.iso"), self.folder)
        self.assertEqual(result.status, "saved")
        self.assertEqual((self.folder / "debian-test (1).iso").read_bytes(), PAYLOAD)
        self.assertEqual((self.folder / "debian-test.iso").read_bytes(), b"older, different file")

    def test_resumes_a_part_file_with_a_range_request(self):
        self.folder.mkdir()
        part_path(self.folder, self.web.url + "/isos/debian-test.iso").write_bytes(PAYLOAD[:1000])
        result = download(self.item("/isos/debian-test.iso"), self.folder)
        self.assertEqual(result.status, "saved")
        self.assertEqual(self.web.requests[-1]["range"], "bytes=1000-")
        self.assertEqual((self.folder / "debian-test.iso").read_bytes(), PAYLOAD)

    def test_restarts_when_the_server_ignores_ranges(self):
        self.web.files["/isos/debian-test.iso"]["ranges"] = False
        self.folder.mkdir()
        part_path(self.folder, self.web.url + "/isos/debian-test.iso").write_bytes(b"stale bytes")
        download(self.item("/isos/debian-test.iso"), self.folder)
        self.assertEqual((self.folder / "debian-test.iso").read_bytes(), PAYLOAD)

    def test_refuses_a_web_page_where_a_file_was_expected(self):
        self.web.files["/login.zip"] = {"body": b"<html>sign in</html>", "type": "text/html"}
        result = download(self.item("/login.zip"), self.folder)
        self.assertEqual(result.status, "failed")
        self.assertIn("a web page, not a file", result.detail)

    def test_http_errors_and_other_schemes_fail_with_a_reason(self):
        self.assertIn("answered 404", download(self.item("/missing.iso"), self.folder).detail)
        result = download(Item("download", "ftp://example.org/x.iso"), self.folder)
        self.assertIn("only http:// and https://", result.detail)
        closed = Item("download", f"http://127.0.0.1:{free_port()}/x.iso")
        self.assertEqual(download(closed, self.folder, timeout=2).status, "failed")

    def test_checks_free_space_first(self):
        usage = mock.Mock(free=100)
        with mock.patch("qbfeed.downloads.shutil.disk_usage", return_value=usage):
            result = download(self.item("/isos/debian-test.iso"), self.folder)
        self.assertEqual(result.status, "failed")
        self.assertIn("only 100 B free", result.detail)

    def test_stopping_keeps_the_part_for_later(self):
        stop = threading.Event()

        def progress(received, total):
            stop.set()

        result = download(
            self.item("/isos/debian-test.iso"), self.folder, progress=progress, stop=stop
        )
        self.assertEqual(result.status, "not_sent")
        self.assertIn("adding it again resumes it", result.detail)
        self.assertTrue(part_path(self.folder, self.web.url + "/isos/debian-test.iso").exists())

    def test_two_links_with_the_same_name_never_share_a_partial_file(self):
        self.web.files["/a/x.bin"] = {"body": b"A" * 600_000}
        self.web.files["/b/x.bin"] = {"body": b"B" * 600_000}
        stop = threading.Event()
        first = download(
            self.item("/a/x.bin"), self.folder, progress=lambda *a: stop.set(), stop=stop
        )
        self.assertEqual(first.status, "not_sent")
        self.assertEqual(download(self.item("/b/x.bin"), self.folder).status, "saved")
        self.assertEqual(download(self.item("/a/x.bin"), self.folder).status, "saved")
        self.assertEqual((self.folder / "x.bin").read_bytes(), b"B" * 600_000)
        self.assertEqual((self.folder / "x (1).bin").read_bytes(), b"A" * 600_000)

    def test_a_file_that_changed_on_the_server_is_not_spliced(self):
        entry = self.web.files["/isos/debian-test.iso"]
        entry["etag"] = '"v1"'
        stop = threading.Event()
        item = self.item("/isos/debian-test.iso")
        download(item, self.folder, progress=lambda *a: stop.set(), stop=stop)
        entry["body"], entry["etag"] = bytes(reversed(PAYLOAD)), '"v2"'
        self.assertEqual(download(item, self.folder).status, "saved")
        self.assertEqual(self.web.requests[-1]["if_range"], '"v1"')
        self.assertEqual((self.folder / "debian-test.iso").read_bytes(), bytes(reversed(PAYLOAD)))

    def test_an_unknown_partial_file_the_server_rejects_starts_over(self):
        url = self.web.url + "/isos/debian-test.iso"
        self.folder.mkdir()
        part_path(self.folder, url).write_bytes(b"x" * (len(PAYLOAD) + 10))  # longer: 416
        self.assertEqual(download(self.item("/isos/debian-test.iso"), self.folder).status, "saved")
        self.assertEqual((self.folder / "debian-test.iso").read_bytes(), PAYLOAD)

    def test_the_disk_filling_up_mid_download_keeps_the_partial_file(self):
        plenty, little = mock.Mock(free=10**12), mock.Mock(free=1024)
        big = {"body": b"z" * (40 * 256 * 1024)}  # 40 chunks: one check while writing
        self.web.files["/big.iso"] = big
        with mock.patch("qbfeed.downloads.shutil.disk_usage", side_effect=[plenty, little, little]):
            result = download(self.item("/big.iso"), self.folder)
        self.assertEqual(result.status, "failed")
        self.assertIn("the disk is nearly full", result.detail)
        self.assertTrue(part_path(self.folder, self.web.url + "/big.iso").exists())

    def test_names_and_paths(self):
        self.assertEqual(safe_name("../a/b\\c:d.iso"), "c_d.iso")
        self.assertEqual(safe_name(".."), "download")
        self.folder.mkdir()
        (self.folder / "a.iso").write_bytes(b"")
        self.assertEqual(free_path(self.folder, "a.iso").name, "a (1).iso")

    def test_manager_runs_downloads_in_the_background(self):
        finished = threading.Event()
        manager = DownloadManager(workers=1, on_done=lambda job: finished.set())
        manager.submit("j1", self.item("/isos/debian-test.iso"), self.folder)
        self.assertTrue(finished.wait(10))
        job = manager.snapshot()[0]
        self.assertEqual(
            (job["state"], job["received"], job["progress"]), ("saved", len(PAYLOAD), 1.0)
        )


class EndpointTest(DownloadTestCase):
    """Links without a file extension, downloaded with --any-file."""

    def test_an_endpoint_gets_its_extension_from_the_content_type(self):
        self.web.files["/export?id=7"] = {"body": b"a,b\n1,2\n", "type": "text/csv; charset=utf-8"}
        result = download(self.item("/export?id=7"), self.folder)
        self.assertEqual((result.status, result.detail), ("saved", "saved as export.csv"))

    def test_an_endpoint_that_answers_with_a_page_is_refused(self):
        self.web.files["/landing"] = {"body": b"<html></html>", "type": "text/html"}
        result = download(self.item("/landing"), self.folder)
        self.assertEqual(result.status, "failed")
        self.assertIn("gave a web page, not a file", result.detail)
        self.assertFalse(any(self.folder.glob("landing*")))

    def test_with_extension(self):
        self.assertEqual(with_extension("export", "text/csv"), "export.csv")
        self.assertEqual(with_extension("data.bin", "text/csv"), "data.bin")
        self.assertEqual(with_extension("download", "application/octet-stream"), "download")
        self.assertEqual(with_extension("download", ""), "download")


class FindingTest(unittest.TestCase):
    def test_links_to_files_become_downloads(self):
        text = (
            "https://example.org/isos/a.iso and https://example.org/page\n"
            "https://example.org/x.torrent\n"
        )
        result = extract(text)
        self.assertEqual([i.kind for i in result.items], ["download", "url"])
        self.assertEqual(result.skipped_links, 1)
        off = extract(text, options=Options(downloads=False))
        self.assertEqual([i.kind for i in off.items], ["url"])

    def test_any_file_downloads_links_without_an_extension(self):
        text = "https://example.org/export?id=7\nhttps://example.org/x.torrent\n"
        self.assertEqual(extract(text).skipped_links, 1)
        found = extract(text, options=Options(any_file=True))
        self.assertEqual([i.kind for i in found.items], ["download", "url"])
        self.assertEqual(found.skipped_links, 0)
        record = json.dumps([{"title": "Report", "url": "https://example.org/r?id=1"}])
        item = extract(record, options=Options(any_file=True)).items[0]
        self.assertEqual((item.kind, item.name), ("download", "Report"))

    def test_each_file_in_a_record_is_its_own_download(self):
        text = json.dumps(
            {"name": "Debian", "iso": "https://e.org/a.iso", "checksum": "https://e.org/a.iso.sig"}
        )
        self.assertEqual(len(extract(text).items), 2)

    def test_a_record_with_one_file_keeps_its_name(self):
        text = json.dumps([{"title": "Manual", "url": "https://e.org/files/m.pdf", "size": 2048}])
        item = extract(text).items[0]
        self.assertEqual((item.kind, item.name, item.size), ("download", "Manual", 2048))


class CliDownloadTest(DownloadTestCase):
    def setUp(self):
        super().setUp()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("QBT_", "QBFEED_"))}
        env["XDG_CONFIG_HOME"] = self.tmp.name
        env["QBT_URL"] = f"http://127.0.0.1:{free_port()}"
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv, stdin="", ask=None):
        out, err = io.StringIO(), io.StringIO()
        code = main(list(argv), stdin=FakeStdin(stdin), stdout=out, stderr=err, ask=ask)
        return code, out.getvalue(), err.getvalue()

    def test_downloads_a_file_link(self):
        url = self.web.url + "/isos/debian-test.iso"
        code, out, _ = self.run_cli("--download-dir", str(self.folder), stdin=url)
        self.assertEqual(code, 0)
        self.assertIn("Found 1 file, read as plain text · files to", out)
        self.assertRegex(out, r"saved\s+debian-test\.iso\nSummary: saved 1")
        self.assertTrue((self.folder / "debian-test.iso").exists())

    def test_files_still_download_when_qbittorrent_is_off(self):
        text = f"{magnet(HASH_A, 'a')}\n{self.web.url}/isos/debian-test.iso\n"
        code, out, err = self.run_cli(
            "--download-dir", str(self.folder), "--timeout", REFUSED_TIMEOUT, stdin=text
        )
        self.assertEqual(code, 3)
        self.assertIn("Nothing was sent to qBittorrent: 1 torrent still to add.", out)
        self.assertRegex(out, r"saved\s+debian-test\.iso")
        self.assertIn("nothing is listening", err.splitlines()[0])

    def test_any_file_downloads_an_endpoint(self):
        self.web.files["/export?id=7"] = {"body": b"a,b\n", "type": "text/csv"}
        url = self.web.url + "/export?id=7"
        code, out, err = self.run_cli("--download-dir", str(self.folder), stdin=url)
        self.assertEqual(code, 4)
        self.assertIn("--any-file downloads them as files", err)
        code, out, _ = self.run_cli("--any-file", "--download-dir", str(self.folder), stdin=url)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.folder / "export.csv").exists())

    def test_any_file_conflicts_are_explained(self):
        code, _, err = self.run_cli("--any-file", "--no-downloads", stdin="x")
        self.assertEqual(code, 2)
        self.assertIn("--no-downloads skips them", err)
        code, _, err = self.run_cli("--any-file", "--any-url", stdin="x")
        self.assertEqual(code, 2)
        self.assertIn("pick one", err)

    def test_no_downloads_leaves_file_links_alone(self):
        url = self.web.url + "/isos/debian-test.iso"
        code, _, err = self.run_cli("--no-downloads", "--download-dir", str(self.folder), stdin=url)
        self.assertEqual(code, 4)
        self.assertFalse(self.folder.exists())

    def test_confirm_names_both_destinations(self):
        prompts = []
        text = f"{magnet(HASH_A, 'a')}\n{self.web.url}/isos/debian-test.iso\n"
        with FakeQBittorrent(username=None) as fake:
            code, out, _ = self.run_cli(
                "-i",
                "--url",
                fake.url,
                "--download-dir",
                str(self.folder),
                stdin=text,
                ask=lambda p: prompts.append(p) or True,
            )
        self.assertEqual(code, 0)
        self.assertRegex(
            prompts[0],
            r"^Add 1 torrent \(size unknown\) to http://127\.0\.0\.1:\d+ and download 1 file "
            r"\(size unknown\) to .+downloads\? \[y/N\] $",
        )
        self.assertIn("Summary: added 1 · saved 1", out)


if __name__ == "__main__":
    unittest.main()
