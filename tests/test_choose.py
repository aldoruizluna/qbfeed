"""Choosing files inside a torrent, reading links for their size, and the torrents qbfeed added."""

import hashlib
import os
import time
import unittest
from pathlib import Path

from qbfeed import config, history
from qbfeed.bencode import torrent_info
from qbfeed.engine import Session, probe
from qbfeed.models import Item, Meta

from .fake_qbittorrent import FakeQBittorrent
from .helpers import HASH_A, HASH_C, bencode, magnet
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
        self.assertEqual((status, held["status"], held["held"]), (200, "held", True))
        self.assertEqual(self.call("GET", "/api/watch")[1]["torrents"], [])  # not added yet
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
        self.assertEqual(self.call("GET", "/api/watch")[1]["torrents"][0]["hash"], HASH_A)

    def hold_and_wait(self, text):
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        row = batch["items"][0]
        self.call("POST", "/api/files/fetch", {"batch": batch["batch"], "id": row["id"]})
        rows = self.poll(batch["batch"])
        return batch["batch"], row["id"], next(iter(rows.values()))["files"]

    def test_options_changed_after_holding_reach_qbittorrent(self):
        self.fake.state.categories["films"] = ""
        batch_id, row_id, _ = self.hold_and_wait(magnet(HASH_A, "Big+Buck+Bunny") + "\n")
        edits = {
            "category": "films",
            "tags": ["late"],
            "save_path": "/data/late",
            "rename": "Late Name",
        }
        result = self.call("POST", "/api/add", {"batch": batch_id, "id": row_id, "edits": edits})[1]
        self.assertEqual(result["status"], "added")
        torrent = self.fake.state.torrents[HASH_A]
        self.assertEqual(
            (torrent["category"], torrent["tags"], torrent["save_path"], torrent["name"]),
            ("films", "late", "/data/late", "Late Name"),
        )
        self.assertIn(("setAutoManagement", "false"), self.fake.state.actions)
        self.assertEqual(len(self.fake.state.adds), 1)  # adjusted in place, never added twice

    def test_undo_brings_a_torrent_back_stopped_and_with_its_files(self):
        batch_id, row_id, files = self.hold_and_wait(magnet(HASH_A, "Big+Buck+Bunny") + "\n")
        edits = {"skip_files": [files[2]["path"]]}
        self.call("POST", "/api/add", {"batch": batch_id, "id": row_id, "edits": edits})
        self.call("POST", "/api/torrents/stop", {"hashes": [HASH_A]})
        self.call("POST", "/api/torrents/remove", {"hashes": [HASH_A]})
        status, result, _ = self.call("POST", "/api/torrents/readd", {"hash": HASH_A})
        self.assertEqual((status, result["status"]), (200, "added"))
        self.assertEqual(self.fake.state.adds[-1].fields["stopped"], "true")
        self.assertEqual([f["priority"] for f in self.fake.state.files[HASH_A]], [1, 1, 0])
        self.assertNotIn(self.fake.state.torrents[HASH_A]["state"], ("downloading",))

    def test_a_held_magnet_never_shows_on_watching_even_after_a_link_add(self):
        data, _ = multi_file_torrent()
        self.files.files["/t/pack.torrent"] = {"body": b"not read in memory"}
        batch = self.call("POST", "/api/find", {"text": f"{self.files.url}/t/pack.torrent\n"})[1]
        self.call("POST", "/api/add", {"batch": batch["batch"], "id": batch["items"][0]["id"]})
        self.hold_and_wait(magnet(HASH_A, "Big+Buck+Bunny") + "\n")
        hashes = [t["hash"] for t in self.call("GET", "/api/watch")[1]["torrents"]]
        self.assertNotIn(HASH_A, hashes)

    def test_history_keeps_the_rows_left_out_and_why(self):
        text = (
            magnet(HASH_A, "Big+Buck+Bunny") + "\n" + magnet(HASH_C, "Left+Out") + "\n"
            f"{self.files.url}/gone.iso\n"
        )
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        rows = self.poll(batch["batch"])
        self.assertTrue(rows["gone.iso"]["problem"])
        self.call("POST", "/api/add", {"batch": batch["batch"], "id": rows["Big Buck Bunny"]["id"]})
        self.call("POST", "/api/finish", {"batch": batch["batch"], "not_sent": []})
        kept = {r["display_name"]: r for r in history.load()[0]["results"]}
        self.assertEqual(kept["Big Buck Bunny"]["status"], "added")
        self.assertEqual(
            (kept["Left Out"]["status"], kept["Left Out"]["detail"]), ("unticked", "left unticked")
        )
        self.assertEqual(kept["gone.iso"]["status"], "problem")
        self.assertTrue(kept["gone.iso"]["detail"].startswith("the server answered 404"))

    def test_watching_shows_when_add_was_pressed_and_undo_keeps_it(self):
        batch_id, row_id, _ = self.hold_and_wait(magnet(HASH_A, "Big+Buck+Bunny") + "\n")
        self.fake.state.torrents[HASH_A]["added_on"] = 1_000  # when qBittorrent first saw it
        self.call("POST", "/api/add", {"batch": batch_id, "id": row_id})
        added = self.call("GET", "/api/watch")[1]["torrents"][0]["added_on"]
        self.assertGreater(added, 1_000)
        self.call("POST", "/api/torrents/remove", {"hashes": [HASH_A]})
        self.call("POST", "/api/torrents/readd", {"hash": HASH_A})
        self.assertEqual(self.call("GET", "/api/watch")[1]["torrents"][0]["added_on"], added)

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

    def test_a_link_that_cannot_be_read_says_why_and_can_be_retried(self):
        url = f"{self.files.url}/later/pack.torrent"
        batch = self.call("POST", "/api/find", {"text": url + "\n", "files": []})[1]
        row = self.poll(batch["batch"])["pack.torrent"]
        self.assertEqual(row["problem"], "the server answered 404 Not Found")
        data, _ = multi_file_torrent()
        self.files.files["/later/pack.torrent"] = {"body": data, "type": "application/x-bittorrent"}
        again = self.call("POST", "/api/probe", {"batch": batch["batch"], "id": row["id"]})[1]
        self.assertNotIn("problem", again)
        self.assertEqual(again["file_count"], 3)

    def test_a_file_already_in_the_download_folder_shows_at_find(self):
        folder = Path(self.tmp.name) / "downloads"
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(b"x" * 500)
        self.state.settings.download_dir = folder
        self.files.files["/clip.mp4"] = {"body": b"x" * 500}
        batch = self.call(
            "POST", "/api/find", {"text": f"{self.files.url}/clip.mp4\n", "files": []}
        )[1]
        row = self.poll(batch["batch"])["clip.mp4"]
        self.assertEqual(
            (row["status"], row["detail"]), ("exists", "already in the download folder")
        )

    def test_sizes_for_every_magnet_and_release_of_the_ones_not_added(self):
        text = magnet(HASH_A, "Big+Buck+Bunny") + "\n" + magnet(HASH_C, "Sintel+Again") + "\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        held = self.call("POST", "/api/files/fetch-all", {"batch": batch["batch"]})[1]["items"]
        self.assertEqual([r["status"] for r in held], ["held", "held"])
        rows = self.poll(batch["batch"])
        self.assertEqual(rows["Big Buck Bunny"]["size"], 884_951_000)
        first = rows["Big Buck Bunny"]["id"]
        self.call("POST", "/api/add", {"batch": batch["batch"], "id": first})
        done = self.call("POST", "/api/finish", {"batch": batch["batch"], "not_sent": []})[1]
        self.assertEqual(done["recorded"], 2)
        self.assertIn(HASH_A, self.fake.state.torrents)
        self.assertNotIn(HASH_C, self.fake.state.torrents)  # never added: released
        results = {r["display_name"]: r for r in history.load()[0]["results"]}
        self.assertEqual(results["Sintel Again"]["status"], "not_sent")
        self.assertIn("released", results["Sintel Again"]["detail"])

    def test_a_new_category_is_created_before_adding(self):
        batch = self.call("POST", "/api/find", {"text": magnet(HASH_A, "x") + "\n", "files": []})[1]
        edits = {"category": "open-movies"}
        self.call(
            "POST",
            "/api/add",
            {"batch": batch["batch"], "id": batch["items"][0]["id"], "edits": edits},
        )
        self.assertIn(("createCategory", "open-movies"), self.fake.state.actions)
        self.assertEqual(self.fake.state.adds[-1].fields["category"], "open-movies")

    def test_remove_can_be_undone(self):
        batch = self.call("POST", "/api/find", {"text": magnet(HASH_A, "x") + "\n", "files": []})[1]
        self.call("POST", "/api/add", {"batch": batch["batch"], "id": batch["items"][0]["id"]})
        self.call("POST", "/api/torrents/remove", {"hashes": [HASH_A]})
        self.assertNotIn(HASH_A, self.fake.state.torrents)
        result = self.call("POST", "/api/torrents/readd", {"hash": HASH_A})[1]
        self.assertEqual(result["status"], "added")
        self.assertIn(HASH_A, self.fake.state.torrents)

    def test_free_space_for_a_save_path_on_this_computer(self):
        status, space, _ = self.call("GET", "/api/space?path=" + self.tmp.name)
        self.assertEqual(status, 200)
        self.assertGreater(space["free"], 0)

    def test_skipped_web_links_are_listed(self):
        text = "see https://example.org/page?passkey=abc and https://example.org/other\n"
        batch = self.call("POST", "/api/find", {"text": text, "files": []})[1]
        links = batch["ignored"]["links"]
        self.assertEqual(len(links), 2)
        self.assertNotIn("abc", " ".join(links))  # passkeys stay hidden


if __name__ == "__main__":
    unittest.main()
