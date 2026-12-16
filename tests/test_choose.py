"""Choosing files inside a torrent, reading links for their size, and the torrents qbfeed added."""

import hashlib
import os
import time
import unittest

from qbfeed import config
from qbfeed.bencode import torrent_info
from qbfeed.engine import Session, probe
from qbfeed.models import Item, Meta

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, bencode, magnet
from .test_downloads import FileServer
from .test_web import WebTestCase


def multi_file_torrent(name="Open Movie Pack"):
    files = [
        {"path": ["film.mkv"], "length": 900_000},
        {"path": [".pad", "1"], "length": 100, "attr": "p"},  # BEP 47 padding: hidden
        {"path": ["extras", "making-of.mkv"], "length": 300_000},
        {"path": ["subs", "en.srt"], "length": 2_000},
    ]
    info = {"name": name, "piece length": 16384, "files": files, "pieces": b"\x02" * 20}
    data = bencode({"announce": "udp://tracker.example.org:1337", "info": info})
    return data, hashlib.sha1(bencode(info)).hexdigest()


class TorrentFilesTest(unittest.TestCase):
    def test_multi_file_torrents_list_their_files_without_padding(self):
        data, info_hash = multi_file_torrent()
        info = torrent_info(data)
        self.assertEqual(info.info_hash, info_hash)
        self.assertEqual(
            info.files,
            (("film.mkv", 900_000), ("extras/making-of.mkv", 300_000), ("subs/en.srt", 2_000)),
        )

    def test_v2_file_tree_is_walked_in_key_order(self):
        info = {
            "name": "tree",
            "meta version": 2,
            "piece length": 16384,
            "file tree": {"b.txt": {"": {"length": 5}}, "a": {"c.txt": {"": {"length": 7}}}},
        }
        found = torrent_info(bencode({"info": info}))
        self.assertEqual(found.files, (("a/c.txt", 7), ("b.txt", 5)))


class ChooseFilesTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeQBittorrent(style="json", username=None)
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        self.session = Session(config.load(url=self.fake.url))

    def item(self, paused=None):
        data, info_hash = multi_file_torrent()
        info = torrent_info(data)
        return Item(
            "file",
            "pack.torrent",
            info.name,
            info_hash,
            Meta(paused=paused),
            data=data,
            size=info.size,
            files=info.files,
        )

    def test_left_out_files_are_not_downloaded_and_the_torrent_starts(self):
        item = self.item()
        result = self.session.add_choosing(item, {"extras/making-of.mkv"})
        self.assertEqual((result.status, result.detail), ("added", "2 of 3 files"))
        self.assertEqual(self.fake.state.adds[-1].fields["stopped"], "true")  # never runs early
        priorities = [f["priority"] for f in self.fake.state.files[item.info_hash]]
        self.assertEqual(priorities, [1, 0, 1])
        self.assertEqual(self.fake.state.actions[-1], ("start", item.info_hash))

    def test_a_torrent_meant_to_stay_stopped_is_not_started(self):
        item = self.item(paused=True)
        self.session.add_choosing(item, {"subs/en.srt"})
        self.assertNotIn("start", [a for a, _ in self.fake.state.actions])

    def test_magnets_wait_for_their_file_list(self):
        self.fake.state.metadata_delay = 0.3
        item = Item("magnet", magnet(HASH_A, "Big+Buck+Bunny"), "Big Buck Bunny", HASH_A)
        self.assertEqual(self.session.hold_for_files(item).status, "added")
        self.assertEqual(self.fake.state.adds[-1].fields["stopCondition"], "MetadataReceived")
        self.assertEqual(self.session.torrent_files(HASH_A), [])
        time.sleep(0.4)
        files = self.session.torrent_files(HASH_A)
        self.assertEqual(len(files), 3)
        self.session.apply_choice(HASH_A, {files[1][0]}, start=True)
        self.assertEqual([f["priority"] for f in self.fake.state.files[HASH_A]], [1, 0, 1])

    def test_old_qbittorrent_cannot_hold_a_magnet(self):
        self.fake.state.webapi = "2.8.3"
        item = Item("magnet", magnet(HASH_A), None, HASH_A)
        with self.assertRaisesRegex(Exception, "qBittorrent 5 or later"):
            self.session.hold_for_files(item)

    def test_start_stop_and_remove_follow_the_version(self):
        self.session.stop([HASH_A])
        self.session.start([HASH_A])
        self.session.remove([HASH_A])
        self.assertEqual([a for a, _ in self.fake.state.actions], ["stop", "start", "delete"])
        old = FakeQBittorrent(style="json", username=None, webapi="2.9.3")
        with old:
            session = Session(config.load(url=old.url))
            session.stop([HASH_A])
            session.start([HASH_A])
            self.assertEqual([a for a, _ in old.state.actions], ["pause", "resume"])


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.web = FileServer()
        self.addCleanup(self.web.close)

    def test_a_torrent_link_is_read_in_memory(self):
        data, info_hash = multi_file_torrent()
        self.web.files["/get/pack.torrent"] = {"body": data, "type": "application/x-bittorrent"}
        item = probe(Item("url", self.web.url + "/get/pack.torrent"))
        self.assertEqual((item.info_hash, item.size, len(item.files)), (info_hash, 1_202_000, 3))
        self.assertEqual(item.data, data)

    def test_a_link_that_is_not_a_torrent_is_left_to_qbittorrent(self):
        self.web.files["/login"] = {"body": b"<html>sign in</html>", "type": "text/html"}
        item = Item("url", self.web.url + "/login")
        self.assertIs(probe(item), item)
        unreachable = Item("url", "http://127.0.0.1:9/x.torrent")
        self.assertIs(probe(unreachable, timeout=2), unreachable)

    def test_a_file_link_is_asked_for_its_size(self):
        self.web.files["/isos/x.iso"] = {"body": b"z" * 4321}
        item = probe(Item("download", self.web.url + "/isos/x.iso"))
        self.assertEqual(item.size, 4321)


class ChooseWebTest(WebTestCase):
    def setUp(self):
        super().setUp()
        self.files = FileServer()
        self.addCleanup(self.files.close)

    def poll(self, batch_id):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            data = self.call("GET", f"/api/batch?batch={batch_id}")[1]
            if not data["probing"] and not any(r.get("fetching") for r in data["items"]):
                return {r["display_name"]: r for r in data["items"]}
            time.sleep(0.1)
        self.fail("the batch never settled")

    def test_sizes_arrive_after_find_and_files_can_be_left_out(self):
        data, info_hash = multi_file_torrent()
        self.files.files["/t/pack.torrent"] = {"body": data, "type": "application/x-bittorrent"}
        self.files.files["/f/notes.pdf"] = {"body": b"%PDF" + b"x" * 996}
        text = f"{self.files.url}/t/pack.torrent\n{self.files.url}/f/notes.pdf\n"
        status, batch, _ = self.call("POST", "/api/find", {"text": text, "files": []})
        self.assertEqual(status, 200)
        self.assertTrue(batch["probing"])
        rows = self.poll(batch["batch"])
        pack = rows["Open Movie Pack"]
        self.assertEqual((pack["size"], pack["file_count"]), (1_202_000, 3))
        self.assertEqual(rows["notes.pdf"]["size"], 1000)
        edits = {"skip_files": ["extras/making-of.mkv"]}
        status, result, _ = self.call(
            "POST", "/api/add", {"batch": batch["batch"], "id": pack["id"], "edits": edits}
        )
        self.assertEqual((result["status"], result["detail"]), ("added", "2 of 3 files"))
        self.assertEqual(self.fake.state.adds[-1].files[0][1], data)  # the bytes, not the link
        self.assertEqual([f["priority"] for f in self.fake.state.files[info_hash]], [1, 0, 1])

    def test_a_magnet_is_held_until_its_files_arrive_then_added_with_a_choice(self):
        text = magnet(HASH_A, "Big+Buck+Bunny") + "\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        row = batch["items"][0]
        status, held, _ = self.call(
            "POST", "/api/files/fetch", {"batch": batch["batch"], "id": row["id"]}
        )
        self.assertEqual((status, held["status"], held["held"]), (200, "queued", True))
        self.assertIn(HASH_A, self.call("GET", "/api/watch")[1]["torrents"][0]["hash"])
        rows = self.poll(batch["batch"])
        files = rows["Big Buck Bunny"]["files"]
        self.assertEqual(len(files), 3)
        edits = {"skip_files": [files[2]["path"]]}
        result = self.call(
            "POST", "/api/add", {"batch": batch["batch"], "id": row["id"], "edits": edits}
        )[1]
        self.assertEqual((result["status"], result["detail"]), ("added", "2 of 3 files"))
        self.assertEqual([f["priority"] for f in self.fake.state.files[HASH_A]], [1, 1, 0])
        self.assertEqual(len(self.fake.state.adds), 1)  # held, then started: never added twice

    def test_watching_controls_only_reach_torrents_added_here(self):
        text = magnet(HASH_A, "Big+Buck+Bunny") + "\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        self.call("POST", "/api/add", {"batch": batch["batch"], "id": batch["items"][0]["id"]})
        status, _, _ = self.call("POST", "/api/torrents/stop", {"hashes": ["f" * 40]})
        self.assertEqual(status, 404)
        self.assertEqual(self.call("POST", "/api/torrents/stop", {"hashes": [HASH_A]})[0], 200)
        self.assertEqual(self.fake.state.torrents[HASH_A]["state"], "stoppedDL")
        self.assertEqual(self.call("POST", "/api/torrents/remove", {"hashes": [HASH_A]})[0], 200)
        self.assertNotIn(HASH_A, self.fake.state.torrents)
        self.assertEqual(self.fake.state.actions[-1], ("delete", HASH_A))

    def test_watching_remembers_across_a_restart(self):
        text = magnet(HASH_A, "Big+Buck+Bunny") + "\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        self.call("POST", "/api/add", {"batch": batch["batch"], "id": batch["items"][0]["id"]})
        path = os.path.join(os.environ["XDG_STATE_HOME"], "qbfeed", "watched.json")
        self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
        self.start(self.fake.url)  # a second server, as after a restart
        names = [t["name"] for t in self.call("GET", "/api/watch")[1]["torrents"]]
        self.assertEqual(names, ["Big Buck Bunny"])

    def test_skipped_web_links_are_listed(self):
        text = "see https://example.org/page?passkey=abc and https://example.org/other\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        links = batch["ignored"]["links"]
        self.assertEqual(len(links), 2)
        self.assertNotIn("abc", " ".join(links))  # passkeys stay hidden


if __name__ == "__main__":
    unittest.main()
