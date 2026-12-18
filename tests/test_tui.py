"""The terminal desk (qbfeed tui), driven with Textual's Pilot against the fake qBittorrent.

Every app here talks to tests/fake_qbittorrent.py or to a closed port; none reaches a real
qBittorrent. Set QBFEED_SCREENSHOTS=1 to write the review screenshots into
.impeccable/review/tui/ (otherwise they go to a temporary folder).
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from .fake_qbittorrent import FakeQBittorrent
from .helpers import make_torrent
from .test_client import free_port
from .test_downloads import FileServer

try:
    import textual  # noqa: F401
except ImportError:  # the TUI is an optional extra
    HAVE_TEXTUAL = False
else:
    HAVE_TEXTUAL = True

if HAVE_TEXTUAL:
    from rich.console import Console
    from textual import events
    from textual.widgets import Input, Select, Static, TextArea

    from qbfeed import config, history
    from qbfeed.engine import InputError, source_from_bytes
    from qbfeed.models import Item, Meta
    from qbfeed.tui import main
    from qbfeed.tui.app import DeskApp
    from qbfeed.tui.marks import (
        FRAMES,
        budget,
        counts_text,
        ramp_length,
        shown_source,
        source_line,
        stamp,
    )
    from qbfeed.tui.screens import ConfirmScreen, EditScreen
    from qbfeed.tui.theme import LIGHT, prefers_dark
    from qbfeed.tui.widgets import dropped_paths

BUNNY = "dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c"  # Big Buck Bunny (CC BY, Blender Foundation)
SINTEL = "08ada5a7a6183aae1e09d831df6748d566095a10"  # Sintel (CC BY, Blender Foundation)
DEBIAN = (
    "https://cdimage.debian.org/debian-cd/current/amd64/bt-cd/"
    "debian-13.2.0-amd64-netinst.iso.torrent"
)
BUNNY_MAGNET = f"magnet:?xt=urn:btih:{BUNNY}&dn=Big+Buck+Bunny"
SINTEL_MAGNET = f"magnet:?xt=urn:btih:{SINTEL}&dn=Sintel"
FEED = json.dumps(
    {
        "torrents": [
            {
                "title": "Big Buck Bunny",
                "magnet": BUNNY_MAGNET,
                "size": "276 MiB",
                "category": "films",
                "tags": ["inbox"],
            },
            {"title": "Sintel", "magnet": SINTEL_MAGNET, "size": "129 MiB", "category": "films"},
            {"title": "debian-13.2.0-amd64-netinst", "link": DEBIAN, "category": "linux"},
            {"title": "Example release", "link": "https://example.org/files/example-2.0.torrent"},
        ]
    },
    indent=2,
)
REVIEW = Path(__file__).resolve().parent.parent / ".impeccable" / "review" / "tui"
SIZE = (120, 40)
WRITE_REVIEW = bool(os.environ.get("QBFEED_SCREENSHOTS"))  # read before tests clear QBFEED_*


def plain(renderable) -> str:
    """What a Rich renderable says, without styles."""
    console = Console(width=200, record=True, file=io.StringIO(), color_system=None)
    console.print(renderable)
    return console.export_text()


def shown(app, selector: str) -> str:
    return plain(app.query_one(selector, Static).content)


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed (pip install 'qbfeed[tui]')")
class DeskTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("QBT_", "QBFEED_"))}
        env.pop("NO_COLOR", None)
        env["XDG_CONFIG_HOME"] = os.path.join(self.tmp.name, "config")
        env["XDG_STATE_HOME"] = os.path.join(self.tmp.name, "state")
        env["QBT_URL"] = f"http://127.0.0.1:{free_port()}"  # never the real qBittorrent
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncSetUp(self) -> None:
        asyncio.get_running_loop().set_debug(False)  # quiet the slow-callback warnings

    def desk(self, url: str, *, files=None, text: str = "", dark: bool = False, **kwargs):
        kwargs.setdefault("download_dir", os.path.join(self.tmp.name, "downloads"))
        settings = config.load(url=url, **kwargs)
        return DeskApp(settings, files or [], text, dark=dark)

    async def settle(self, app, pilot, delay: float = 0.0) -> None:
        await app.workers.wait_for_complete()
        await pilot.pause(delay or None)
        await app.workers.wait_for_complete()
        await pilot.pause()

    async def find(self, app, pilot, text: str) -> None:
        app.add_pane.query_one("#paste", TextArea).load_text(text)
        app.add_pane.query_one("#paste", TextArea).focus()
        await pilot.press("ctrl+enter")
        await self.settle(app, pilot)

    def rows(self, app) -> dict:
        return {r.item.info_hash or r.item.source: r for r in app.add_pane.rows.values()}

    def stamp_text(self, app, row) -> str:
        return app.add_pane.query_one("#found").get_cell(row.key, "status").plain


class FindTest(DeskTestCase):
    async def test_paste_find_shows_every_status(self):
        broken = source_from_bytes(
            "broken.torrent", b"<html>not a torrent</html>", "broken.torrent"
        )
        with FakeQBittorrent(style="json", username=None, existing={SINTEL}) as fake:
            app = self.desk(fake.url, files=[broken])
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                self.assertIn("qBittorrent 5.0.4", shown(app, "#conn"))
                self.assertIn("1.7 TiB free", shown(app, "#conn"))
                await self.find(app, pilot, f"{BUNNY_MAGNET}\n{SINTEL_MAGNET}\n{DEBIAN}\n")
                rows = self.rows(app)
                self.assertEqual(rows[BUNNY].status, "would_add")
                self.assertTrue(rows[BUNNY].include)
                self.assertEqual(rows[SINTEL].status, "exists")
                self.assertFalse(rows[SINTEL].include)  # already in qBittorrent: unticked
                self.assertEqual(rows[DEBIAN].status, "would_add")
                invalid = next(r for r in app.add_pane.rows.values() if r.status == "invalid")
                self.assertEqual(invalid.detail, "the file isn't a torrent")
                self.assertIn("WOULD ADD", self.stamp_text(app, rows[BUNNY]))
                self.assertIn("EXISTS", self.stamp_text(app, rows[SINTEL]))
                self.assertIn("INVALID", self.stamp_text(app, invalid))
                head = shown(app, "#found-head")
                self.assertIn("Found 4 torrents", head)
                self.assertIn("checked against qBittorrent", head)
                self.assertIn("Add 2 torrents", str(app.add_pane.query_one("#add-button").label))
                words = shown(app, "#budget-words")
                self.assertIn("2 selected", words)
                self.assertIn("1.7 TiB free on /data/downloads", words)
        self.assertEqual(fake.state.adds, [])  # nothing is sent by finding

    async def test_json_rows_show_source_line_size_and_category(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, FEED)
                table = app.add_pane.query_one("#found")
                bunny = self.rows(app)[BUNNY]
                torrent = table.get_cell(bunny.key, "torrent").plain
                self.assertIn("Big Buck Bunny", torrent)
                self.assertIn("magnet · $.torrents[0]", torrent)
                self.assertIn("276 MiB", table.get_cell(bunny.key, "size").plain)
                filed = table.get_cell(bunny.key, "filed").plain
                self.assertIn("films", filed)
                self.assertIn("inbox", filed)
                self.assertIn("read as JSON", shown(app, "#found-head"))
                words = shown(app, "#budget-words")
                self.assertIn("4 selected", words)
                self.assertIn("+ 2 of unknown size", words)

    async def test_nothing_found_says_why(self):
        app = self.desk(os.environ["QBT_URL"])
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            await self.find(app, pilot, "see https://example.org/about for details")
            head = shown(app, "#found-head")
            self.assertIn("No torrents found in pasted text", head)
            self.assertIn("1 web link was neither a torrent nor a file", head)
            self.assertIn("ctrl+o downloads them as files", head)
            await pilot.press("ctrl+o")  # find again, taking the link as a file
            await self.settle(app, pilot)
            rows = self.rows(app)
            self.assertEqual(rows["https://example.org/about"].item.kind, "download")
            self.assertIn("Found 1 file to download", shown(app, "#found-head"))


class EditTest(DeskTestCase):
    async def test_toggle_select_all_and_edit_one_row(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, f"{BUNNY_MAGNET}\n{SINTEL_MAGNET}\n")
                pane = app.add_pane
                bunny, sintel = self.rows(app)[BUNNY], self.rows(app)[SINTEL]
                self.assertIs(app.focused, pane.query_one("#found"))
                await pilot.press("space")
                self.assertFalse(bunny.include)
                self.assertIn("[ ]", pane.query_one("#found").get_cell(bunny.key, "include").plain)
                self.assertIn("Add 1 torrent", str(pane.query_one("#add-button").label))
                await pilot.press("a")  # selects every new one
                self.assertTrue(bunny.include and sintel.include)
                await pilot.press("a")  # and again unselects them
                self.assertFalse(bunny.include or sintel.include)
                await pilot.press("a")
                await pilot.press("j")  # j/k move like the arrows
                self.assertEqual(pane.query_one("#found").cursor_key, sintel.key)
                await pilot.press("k", "e")
                await pilot.pause()
                self.assertIsInstance(app.screen, EditScreen)
                app.screen.query_one("#e-category", Select).value = "films"
                app.screen.query_one("#e-tags", Input).value = "inbox, 4k"
                app.screen.query_one("#e-save", Input).value = "/data/films/blender"
                app.screen.query_one("#e-paused", Select).value = "yes"
                app.screen.query_one("#e-rename", Input).value = "Big Buck Bunny (2008)"
                await pilot.press("ctrl+s")
                await pilot.pause()
                self.assertNotIsInstance(app.screen, EditScreen)
                self.assertTrue(bunny.edited)
                self.assertEqual(
                    bunny.item.meta, Meta("films", ("inbox", "4k"), "/data/films/blender", True)
                )
                self.assertEqual(bunny.item.rename, "Big Buck Bunny (2008)")
                cell = pane.query_one("#found").get_cell(bunny.key, "torrent").plain
                self.assertIn("Big Buck Bunny (2008)", cell)
                # escape leaves a row as it was
                await pilot.press("enter")
                await pilot.pause()
                self.assertIsInstance(app.screen, EditScreen)
                await pilot.press("escape")
                await pilot.pause()
                self.assertEqual(bunny.item.rename, "Big Buck Bunny (2008)")

    async def test_for_all_fields_apply_to_rows_not_edited(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, FEED)
                pane = app.add_pane
                pane.query_one("#all-tags", Input).value = "blender"
                pane.query_one("#add-paused").value = True
                await pilot.pause()
                bunny, debian = self.rows(app)[BUNNY], self.rows(app)[DEBIAN]
                self.assertEqual(bunny.item.meta.tags, ("blender", "inbox"))
                self.assertEqual(bunny.item.meta.category, "films")  # the input's own option
                self.assertTrue(debian.item.meta.paused)


class AddTest(DeskTestCase):
    async def test_add_stamps_results_records_history_and_watches(self):
        with FakeQBittorrent(style="json", username=None, existing={SINTEL}) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, FEED)
                await pilot.press("ctrl+s")
                await self.settle(app, pilot, 0.3)
                rows = self.rows(app)
                self.assertEqual(rows[BUNNY].status, "added")
                self.assertEqual(rows[DEBIAN].status, "queued")
                self.assertEqual(rows[SINTEL].status, "exists")
                stamp_text = self.stamp_text(app, rows[BUNNY])
                self.assertIn("ADDED", stamp_text)
                self.assertIn(time.strftime("%d %b").upper(), stamp_text)
                self.assertFalse(rows[BUNNY].inked)  # the stamp has landed
                self.assertIn("QUEUED", self.stamp_text(app, rows[DEBIAN]))
                self.assertIn("This batch: added 1 · queued 2", shown(app, "#found-head"))
                sent = [call.fields.get("urls") for call in fake.state.adds]
                self.assertNotIn(SINTEL_MAGNET, sent)  # nothing qBittorrent has is sent again
                self.assertEqual(fake.state.adds[0].fields["category"], "films")

                batch = history.load()[0]
                self.assertEqual(batch["surface"], "tui")
                self.assertEqual(batch["inputs"], ["pasted text"])
                self.assertEqual(batch["text"], FEED)
                statuses = sorted(r["status"] for r in batch["results"])
                self.assertEqual(statuses, ["added", "exists", "queued", "queued"])
                self.assertIn("added 1", shown(app, "#slip"))

                await pilot.press("2")
                await self.settle(app, pilot)
                watch = app.query_one("#watch-table")
                self.assertEqual(watch.row_count, 1)
                cells = [plain(c) for c in watch.get_row(BUNNY)]
                self.assertIn("Big Buck Bunny", cells[0])
                self.assertIn("0%", cells[1])
                self.assertIn("0 / 844 MiB", cells[2])  # done / total, with its ramp mark
                self.assertIn("downloading", cells[5])
                self.assertIn("Watching 1", str(app.query_one("#tab-watching").label))
                self.assertIn("844 MiB left", shown(app, "#watch-head"))
                self.assertIn("save path", shown(app, "#watch-detail"))

    async def test_a_result_lands_in_two_steps(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, BUNNY_MAGNET)
                row = self.rows(app)[BUNNY]
                app.add_pane._stamp(row, "added", "")
                self.assertTrue(row.inked)  # first frame: the ink impression
                await pilot.pause(0.3)
                self.assertFalse(row.inked)  # second frame: the settled stamp

    async def test_escape_stops_and_marks_the_rest_not_sent(self):
        text = "\n".join(
            [BUNNY_MAGNET, SINTEL_MAGNET, "https://example.org/files/example-2.0.torrent"]
        )
        with FakeQBittorrent(style="json", username=None, add_delay=0.6) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, text)
                await pilot.press("ctrl+s")
                deadline = time.time() + 10
                while not fake.state.adds and time.time() < deadline:  # the first is in flight
                    await pilot.pause(0.02)
                await pilot.pause(0.05)
                self.assertTrue(app.add_pane.sending)
                self.assertIn("of 3 torrents · escape stops", shown(app, "#budget-words"))
                await pilot.press("escape")
                await self.settle(app, pilot, 0.3)
                statuses = [r.status for r in app.add_pane.rows.values()]
                sent = statuses.count("added")
                self.assertGreaterEqual(sent, 1)  # the one in flight finishes
                self.assertEqual(statuses, ["added"] * sent + ["not_sent"] * (3 - sent))
                self.assertLess(sent, 3)
                rest = list(app.add_pane.rows.values())[-1]
                self.assertEqual(rest.detail, "stopped before it was sent")
                self.assertTrue(rest.include)  # still ticked, ready to send again
                self.assertIn("NOT SENT", self.stamp_text(app, rest))
                self.assertEqual(len(fake.state.adds), sent)
                results = history.load()[0]["results"]
                self.assertEqual([r["status"] for r in results], statuses)


class ConnectionTest(DeskTestCase):
    async def test_unreachable_qbittorrent_shows_a_banner_with_the_next_step(self):
        url = os.environ["QBT_URL"]
        app = self.desk(url)
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            banner = shown(app, "#banner")
            self.assertTrue(app.query_one("#banner").has_class("-shown"))
            self.assertIn(f"cannot reach qBittorrent at {url}: nothing is listening", banner)
            self.assertIn("Check that its Web UI is on", banner)
            self.assertIn("not connected", shown(app, "#conn"))
            await self.find(app, pilot, BUNNY_MAGNET)
            self.assertIn("not checked: not connected", shown(app, "#found-head"))
            await pilot.press("ctrl+s")  # adding says what happened, sends nothing
            await self.settle(app, pilot, 0.2)
            row = self.rows(app)[BUNNY]
            self.assertEqual(row.status, "not_sent")
            self.assertEqual(history.load()[0]["results"][0]["status"], "not_sent")

    async def test_missing_password_shows_what_to_set(self):
        with FakeQBittorrent(style="json", username="admin") as fake:
            app = self.desk(fake.url, username="admin")
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                banner = shown(app, "#banner")
                self.assertIn('no password set for user "admin".', banner)
                self.assertIn("QBT_PASSWORD", banner)

    async def test_reconnect_clears_the_banner(self):
        with FakeQBittorrent(style="json", username="admin") as fake:
            app = self.desk(fake.url, username="admin")
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                self.assertTrue(app.query_one("#banner").has_class("-shown"))
                os.environ["QBT_PASSWORD"] = fake.state.password
                app.settings = config.load(url=fake.url, username="admin")
                await pilot.press("ctrl+r")
                await self.settle(app, pilot)
                self.assertFalse(app.query_one("#banner").has_class("-shown"))
                self.assertIn("qBittorrent 5.0.4", shown(app, "#conn"))


class HistoryTabTest(DeskTestCase):
    def record(self, text: str | None, status: str, started: float) -> None:
        batch = history.new_batch("cli", ["stdin"], text)
        batch["started"] = started
        item = Item("magnet", BUNNY_MAGNET, "Big Buck Bunny", BUNNY, Meta("films"))
        batch["results"] = [history.result_record(item, status, "")]
        history.record(batch)

    async def test_load_delete_and_clear(self):
        self.record(SINTEL_MAGNET, "failed", time.time() - 7200)
        self.record(None, "added", time.time() - 60)
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                app.action_show_tab("history")  # digits switch tabs when no text field has focus
                await pilot.pause()
                batches = app.query_one("#batches")
                self.assertEqual(batches.row_count, 2)
                self.assertIn("added 1", plain(batches.get_row_at(0)[1]))  # newest first
                results = app.query_one("#batch-results")
                self.assertEqual(results.row_count, 1)
                await pilot.press("l")  # no text kept: its links are found again
                await self.settle(app, pilot)
                self.assertEqual(app.query_one("#pages").current, "add")
                self.assertEqual(app.add_pane.query_one("#paste", TextArea).text, BUNNY_MAGNET)
                self.assertIn(BUNNY, self.rows(app))

                await pilot.press("3")
                await pilot.pause()
                await pilot.press("j", "l")  # the older batch kept its text
                await self.settle(app, pilot)
                self.assertIn(SINTEL, self.rows(app))

                await pilot.press("3")
                await pilot.pause()
                await pilot.press("d")
                await pilot.pause()
                self.assertEqual(len(history.load()), 1)
                await pilot.press("x")
                await pilot.pause()
                self.assertIsInstance(app.screen, ConfirmScreen)
                await pilot.press("escape")  # the safe answer
                await pilot.pause()
                self.assertEqual(len(history.load()), 1)
                await pilot.press("x")
                await pilot.pause()
                await pilot.click("#c-yes")
                await pilot.pause()
                self.assertEqual(history.load(), [])
                self.assertIn("No batches yet", shown(app, "#batches-empty"))


class SettingsTabTest(DeskTestCase):
    async def test_shows_the_connection_and_never_the_password(self):
        os.environ["QBT_PASSWORD"] = "s3cret-pass"
        with FakeQBittorrent(style="json", username="admin", password="s3cret-pass") as fake:
            app = self.desk(fake.url, username="admin")
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await pilot.press("4")
                await pilot.pause()
                facts = shown(app, "#conn-facts")
                self.assertIn("5.0.4 · WebAPI 2.14.0", facts)
                self.assertIn(fake.url, facts)
                self.assertIn("admin", facts)
                self.assertIn("(not created yet)", facts)
                self.assertIn("films, linux", facts)
                help_text = shown(app, "#help")
                self.assertIn("QBT_PASSWORD", help_text)
                self.assertIn("never shown here", help_text)
                await pilot.click("#test")
                await self.settle(app, pilot)
                self.assertIn("Connected at", shown(app, "#test-note"))
                everything = facts + help_text + shown(app, "#test-note") + shown(app, "#conn")
                self.assertNotIn("s3cret-pass", everything)

    async def test_localhost_bypass_is_named(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await pilot.press("4")
                await pilot.pause()
                self.assertIn("no login (localhost bypass)", shown(app, "#conn-facts"))


class AppearanceTest(DeskTestCase):
    async def test_theme_switches_and_no_color_keeps_words(self):
        os.environ["NO_COLOR"] = "1"
        with FakeQBittorrent(style="json", username=None, existing={SINTEL}) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                self.assertTrue(app.no_color)
                self.assertEqual(app.theme, "qbfeed-desk")
                await pilot.press("ctrl+t")
                self.assertEqual(app.theme, "qbfeed-desk-dark")
                await self.find(app, pilot, f"{BUNNY_MAGNET}\n{SINTEL_MAGNET}")
                self.assertIn("EXISTS", self.stamp_text(app, self.rows(app)[SINTEL]))

    async def test_small_terminal_keeps_add_in_reach(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=(80, 24)) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, FEED)
                button = app.add_pane.query_one("#add-button")
                self.assertTrue(app.screen.region.contains_region(button.region))
                self.assertFalse(app.add_pane._filed)  # the status column stays, category goes

    def test_theme_preference(self):
        self.assertTrue(prefers_dark({"QBFEED_THEME": "dark"}))
        self.assertFalse(prefers_dark({"QBFEED_THEME": "light", "COLORFGBG": "15;0"}))
        self.assertTrue(prefers_dark({"COLORFGBG": "15;0"}))
        self.assertFalse(prefers_dark({"COLORFGBG": "0;15"}))

    def test_each_state_has_its_own_frame(self):
        frames = {status: FRAMES[status][:6] for status in FRAMES if status != "invalid"}
        # failed and invalid share the struck frame on purpose; every other state differs
        self.assertEqual(len(set(frames.values())), len(frames))
        for status in FRAMES:
            text = stamp(status, LIGHT, time.time()).plain
            self.assertEqual({len(line) for line in text.splitlines()}, {16})

    def test_budget_counts_unknown_sizes_and_warns_before_overflow(self):
        items = [Item("magnet", "m", size=600 * 2**30), Item("url", "u")]
        words, bar = budget(items, 2**40, "/data", LIGHT, 30)
        self.assertIn("2 selected · 600 GiB + 1 of unknown size", words.plain)
        self.assertIn("1.0 TiB free on /data", words.plain)
        self.assertEqual(len(bar.plain), 30)
        self.assertTrue(bar.plain.endswith(" leaves 424 GiB"))  # what is left after adding
        words, _ = budget(items, 2**40, "/a/very/long/path/to/the/save/folder", LIGHT, 30, 50)
        self.assertTrue(words.plain.endswith("1.0 TiB free"))  # the path goes before the figure
        words, bar = budget(items, 650 * 2**30, "/data", LIGHT, 30)
        self.assertIn("leaves only 50.0 GiB free", words.plain)
        self.assertTrue(bar.plain.endswith(" leaves 50.0 GiB"))
        words, bar = budget(items, 500 * 2**30, "/data", LIGHT, 30)
        self.assertIn("100 GiB more than the 500 GiB free", words.plain)
        self.assertEqual(bar.plain, "━" * 17 + " 100 GiB over")

    def test_unknown_states_and_kinds_render_with_their_words(self):
        text = stamp("vanished", LIGHT).plain
        self.assertIn("VANISHED", text)
        self.assertEqual({len(line) for line in text.splitlines()}, {16})
        self.assertEqual(
            counts_text([{"status": "added"}, {"status": "vanished"}]), "added 1 · vanished 1"
        )
        link = Item("download", "https://example.org/debian.iso?key=abc", origin="line 3")
        self.assertEqual(source_line(link), "download link · line 3")
        self.assertEqual(shown_source(link), "https://example.org/debian.iso?…")

    def test_size_ramp_is_logarithmic(self):
        lengths = [ramp_length(2**n) for n in (10, 20, 25, 30, 35, 40, 45)]
        self.assertEqual(lengths, sorted(lengths))
        self.assertEqual((lengths[1], lengths[5]), (1, 8))


class SlowFileServer:
    """Serves one large file a little at a time, so a download can be stopped mid-way."""

    def __init__(self, size: int = 4 * 1024 * 1024, step: float = 0.05) -> None:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                sent = 0
                try:
                    while sent < size:
                        piece = min(64 * 1024, size - sent)
                        self.wfile.write(b"\0" * piece)
                        sent += piece
                        time.sleep(step)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class DownloadTest(DeskTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.web = FileServer()
        self.addCleanup(self.web.close)
        self.web.files["/debian-13.2.0-amd64-netinst.iso"] = {"body": b"iso" * 100_000}
        self.link = f"{self.web.url}/debian-13.2.0-amd64-netinst.iso"
        self.folder = Path(self.tmp.name) / "downloads"

    async def wait_for(self, pilot, condition, seconds: float = 10.0) -> None:
        deadline = time.time() + seconds
        while not condition() and time.time() < deadline:
            await pilot.pause(0.05)
        self.assertTrue(condition(), "timed out waiting")

    async def test_a_file_link_is_saved_into_the_download_folder(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, f"{BUNNY_MAGNET}\n{self.link}\n")
                rows = self.rows(app)
                iso = rows[self.link]
                self.assertEqual(iso.item.kind, "download")
                self.assertIn("Found 1 torrent and 1 file to download", shown(app, "#found-head"))
                filed = app.add_pane.query_one("#found").get_cell(iso.key, "filed").plain
                self.assertIn("to ", filed)
                self.assertIn("Add 1 + 1 file", str(app.add_pane.query_one("#add-button").label))
                words = shown(app, "#budget-words")
                self.assertIn("torrents: 1 selected", words)
                self.assertIn("files: 1 selected", words)
                await pilot.press("ctrl+s")
                await self.settle(app, pilot, 0.3)
                self.assertEqual(rows[BUNNY].status, "added")
                self.assertEqual(iso.status, "saved")
                saved = self.folder / "debian-13.2.0-amd64-netinst.iso"
                self.assertEqual(saved.read_bytes(), b"iso" * 100_000)
                self.assertIn("SAVED", self.stamp_text(app, iso))
                results = history.load()[0]["results"]
                kinds = {r["kind"]: r["status"] for r in results}
                self.assertEqual(kinds["download"], "saved")
                self.assertEqual(fake.state.adds[0].fields["urls"], BUNNY_MAGNET)
                self.assertEqual(len(fake.state.adds), 1)  # the file never went to qBittorrent

    async def test_files_download_while_qbittorrent_is_unreachable(self):
        app = self.desk(os.environ["QBT_URL"])
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            await self.find(app, pilot, f"{BUNNY_MAGNET}\n{self.link}\n")
            await pilot.press("ctrl+s")
            await self.settle(app, pilot, 0.3)
            rows = self.rows(app)
            self.assertEqual(rows[BUNNY].status, "not_sent")
            self.assertEqual(rows[self.link].status, "saved")
            self.assertTrue(app.query_one("#banner").has_class("-shown"))
            self.assertIn("nothing is listening", shown(app, "#banner"))

    async def test_a_batch_of_files_never_asks_qbittorrent(self):
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                calls = len(fake.state.referers)
                await self.find(app, pilot, self.link)
                self.assertIn("Download 1 file", str(app.add_pane.query_one("#add-button").label))
                await pilot.press("ctrl+s")
                await self.settle(app, pilot, 0.3)
                self.assertEqual(self.rows(app)[self.link].status, "saved")
                self.assertEqual(len(fake.state.referers), calls)

    async def test_escape_stops_a_download_and_keeps_its_part_file(self):
        slow = SlowFileServer()
        self.addCleanup(slow.close)
        link = f"{slow.url}/big.iso"
        app = self.desk(os.environ["QBT_URL"])
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            await self.find(app, pilot, link)
            row = self.rows(app)[link]
            await pilot.press("ctrl+s")
            await self.wait_for(pilot, lambda: row.job is not None and row.job.received > 0)
            await pilot.pause(0.3)
            cell = app.add_pane.query_one("#found").get_cell(row.key, "torrent").plain
            self.assertIn("downloading", cell)
            self.assertIn("downloading 1 file", shown(app, "#budget-words"))
            await pilot.press("escape")
            await self.settle(app, pilot, 0.3)
            self.assertEqual(row.status, "not_sent")
            self.assertIn("stopped", row.detail)
            self.assertTrue(list(self.folder.glob("big.iso*.part")))  # kept, to resume
            self.assertFalse((self.folder / "big.iso").exists())
            self.assertEqual(history.load()[0]["results"][0]["status"], "not_sent")

    async def test_downloads_appear_in_watching_and_can_be_stopped_there(self):
        slow = SlowFileServer()
        self.addCleanup(slow.close)
        link = f"{slow.url}/big.iso"
        app = self.desk(os.environ["QBT_URL"])
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            await self.find(app, pilot, f"{self.link}\n{link}")
            await pilot.press("ctrl+s")
            saved = self.rows(app)[self.link]
            big = self.rows(app)[link]
            await self.wait_for(pilot, lambda: saved.status == "saved")
            await self.wait_for(pilot, lambda: big.job is not None and big.job.received > 0)
            app.action_show_tab("watching")
            await pilot.pause()
            table = app.query_one("#watch-table")
            self.assertEqual(table.row_count, 2)
            states = {key.value: plain(table.get_cell(key.value, "state")) for key in table.rows}
            self.assertIn("SAVED ·", states[f"dl:{saved.job.id}"])
            self.assertIn("downloading", states[f"dl:{big.job.id}"])
            self.assertIn("Watching 2 files", shown(app, "#watch-head"))
            table.move_to_key(f"dl:{big.job.id}")
            await pilot.pause()
            self.assertIn("saving into", shown(app, "#watch-detail"))
            await pilot.press("x")
            await self.settle(app, pilot, 0.3)
            self.assertEqual(big.status, "not_sent")
            app.query_one("#watching").poll()
            await pilot.pause()
            states = {key.value: plain(table.get_cell(key.value, "state")) for key in table.rows}
            self.assertIn("not sent", states[f"dl:{big.job.id}"])

    async def test_no_downloads_leaves_file_links_out(self):
        settings = config.load(url=os.environ["QBT_URL"])
        app = DeskApp(settings, downloads=False)
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            await self.find(app, pilot, f"{BUNNY_MAGNET}\n{self.link}")
            self.assertEqual(list(self.rows(app)), [BUNNY])


class DropTest(DeskTestCase):
    """Dropping files on the terminal pastes their paths; the desk reads the files."""

    def write(self, name: str, data: bytes) -> str:
        path = os.path.join(self.tmp.name, "My Files", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    async def paste(self, app, pilot, text: str) -> None:
        app.add_pane.query_one("#paste", TextArea).focus()
        await pilot.pause()
        app.post_message(events.Paste(text))  # what the terminal sends; the app forwards it
        await self.settle(app, pilot)

    async def test_dropped_files_are_read_not_searched(self):
        notes = self.write("notes.txt", f"{BUNNY_MAGNET}\n".encode())
        torrent_data, torrent_hash = make_torrent("example.iso")
        torrent = self.write("example.torrent", torrent_data)
        escaped = notes.replace(" ", "\\ ")  # as macOS Terminal and iTerm paste it
        with FakeQBittorrent(style="json", username=None) as fake:
            app = self.desk(fake.url)
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.paste(app, pilot, f"{escaped} '{torrent}'\n")
                self.assertEqual(app.add_pane.query_one("#paste", TextArea).text, "")
                self.assertIn(BUNNY, self.rows(app))
                self.assertIn(torrent_hash, self.rows(app))
                files = shown(app, "#files")
                self.assertIn("2 files: notes.txt, example.torrent", files)
                self.assertIn("removes", files)
                await pilot.press("ctrl+s")
                await self.settle(app, pilot, 0.3)
                inputs = history.load()[0]["inputs"]
                self.assertEqual(inputs, ["notes.txt", "example.torrent"])
                await pilot.press("ctrl+l")
                await pilot.pause()
                self.assertEqual(app.add_pane.files, [])
                self.assertTrue(app.add_pane.query_one("#files").has_class("-hidden"))

    async def test_file_urls_and_double_quotes(self):
        notes = self.write("my list.txt", f"{SINTEL_MAGNET}\n".encode())
        url = "file://" + notes.replace(" ", "%20")
        app = self.desk(os.environ["QBT_URL"])
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            await self.paste(app, pilot, url)
            self.assertIn(SINTEL, self.rows(app))
            self.assertIn("1 file: my list.txt", shown(app, "#files"))
            app.add_pane.action_forget_files()
            await self.paste(app, pilot, f'"{notes}"')
            self.assertIn("1 file: my list.txt", shown(app, "#files"))

    async def test_text_that_is_not_only_existing_paths_stays_text(self):
        notes = self.write("notes.txt", b"nothing")
        app = self.desk(os.environ["QBT_URL"])
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            area = app.add_pane.query_one("#paste", TextArea)
            await self.paste(app, pilot, "/no/such/file.txt")
            self.assertEqual(area.text, "/no/such/file.txt")
            area.load_text("")
            await self.paste(app, pilot, f"see {notes}")
            self.assertEqual(area.text, f"see {notes}")
            self.assertEqual(app.add_pane.files, [])

    async def test_an_unreadable_drop_says_which_file(self):
        pdf = self.write("scan.pdf", b"%PDF-1.4 binary")
        app = self.desk(os.environ["QBT_URL"])
        refused = InputError("scan.pdf is a PDF; qbfeed reads text and .torrent files")
        async with app.run_test(size=SIZE) as pilot:
            await self.settle(app, pilot)
            with mock.patch("qbfeed.tui.add_tab.source_from_bytes", side_effect=refused):
                await self.paste(app, pilot, pdf.replace(" ", "\\ "))
            head = shown(app, "#found-head")
            self.assertIn("Could not read a dropped file", head)
            self.assertIn("scan.pdf is a PDF", head)
            self.assertEqual(app.add_pane.files, [])

    def test_path_forms(self):
        notes = self.write("a b.txt", b"x")
        plain_path = self.write("c.txt", b"x")
        home = os.path.expanduser("~")
        self.assertEqual(dropped_paths(notes.replace(" ", "\\ ")), [notes])
        self.assertEqual(dropped_paths(f"'{notes}'\n\"{plain_path}\""), [notes, plain_path])
        self.assertIsNone(dropped_paths(f"'{plain_path}' and more"))
        self.assertIsNone(dropped_paths(""))
        if plain_path.startswith(home + os.sep):
            tilde = "~" + plain_path[len(home) :]
            self.assertEqual(dropped_paths(f"'{tilde}'".replace("'~", "~'")), [plain_path])


class MainTest(DeskTestCase):
    def test_bad_settings_exit_with_usage_error(self):
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            self.assertEqual(main(["--url", "ftp://example.org"]), 2)
            self.assertEqual(main(["-"]), 2)
        self.assertIn("qbfeed tui: error: --url must be an http:// or https://", err.getvalue())
        self.assertIn("paste into it instead", err.getvalue())


class ScreenshotTest(DeskTestCase):
    """Saves each tab at 120x40 for the design review."""

    async def test_screenshots(self):
        out = REVIEW if WRITE_REVIEW else Path(self.tmp.name)
        out.mkdir(parents=True, exist_ok=True)
        broken = source_from_bytes(
            "broken.torrent", b"<html>not a torrent</html>", "broken.torrent"
        )
        web = FileServer()
        self.addCleanup(web.close)
        web.files["/debian-13.2.0-amd64-DVD-1.iso"] = {"body": b"iso" * 200_000}
        feed = json.loads(FEED)
        feed["torrents"].append(
            {"title": "debian DVD 1", "link": f"{web.url}/debian-13.2.0-amd64-DVD-1.iso"}
        )
        text = json.dumps(feed, indent=2)
        with FakeQBittorrent(style="json", username=None, existing={SINTEL}) as fake:
            app = self.desk(fake.url, files=[broken])
            async with app.run_test(size=SIZE) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, text)
                app.save_screenshot("add.svg", str(out))
                await pilot.press("ctrl+s")
                await self.settle(app, pilot, 0.3)
                app.save_screenshot("add-results.svg", str(out))
                await pilot.press("2")
                await self.settle(app, pilot)
                app.save_screenshot("watching.svg", str(out))
                await pilot.press("3")
                await pilot.pause()
                app.save_screenshot("history.svg", str(out))
                await pilot.press("4")
                await pilot.pause()
                app.save_screenshot("settings.svg", str(out))
                await pilot.press("1", "ctrl+t")
                await pilot.pause()
                app.save_screenshot("add-results-dark.svg", str(out))
            app = self.desk(fake.url, files=[broken])
            async with app.run_test(size=(80, 24)) as pilot:
                await self.settle(app, pilot)
                await self.find(app, pilot, text)
                await pilot.press("ctrl+s")
                await self.settle(app, pilot, 0.3)
                app.save_screenshot("add-results-80x24.svg", str(out))
        names = (
            "add",
            "add-results",
            "watching",
            "history",
            "settings",
            "add-results-dark",
            "add-results-80x24",
        )
        for name in names:
            self.assertTrue((out / f"{name}.svg").read_text(encoding="utf-8").startswith("<svg"))


if __name__ == "__main__":
    unittest.main()
