import base64
import json
import os
import tempfile
import unittest

from qbfeed.extract import FormatError, Options, extract

from .helpers import HASH_A, HASH_B, HASH_C, magnet, make_torrent


def hashes(result):
    return [item.info_hash for item in result.items]


class JsonTest(unittest.TestCase):
    def test_nested_records_inherit_options_and_collapse_duplicates(self):
        data = {
            "category": "linux",
            "tags": ["iso"],
            "torrents": [
                {"title": "Ubuntu", "magnet": magnet(HASH_A, "ubuntu.iso"), "hash": HASH_A},
                {"name": "Debian", "infohash": HASH_B, "tags": "netinst", "save_path": "/data"},
                {"category": "other", "magnets": [magnet(HASH_C), magnet(HASH_A)]},
            ],
        }
        result = extract(json.dumps(data))
        self.assertEqual(result.format, "json")
        self.assertEqual(hashes(result), [HASH_A, HASH_B, HASH_C])
        ubuntu, debian, third = result.items
        self.assertEqual(ubuntu.name, "Ubuntu")
        self.assertEqual(ubuntu.meta.category, "linux")
        self.assertEqual(ubuntu.meta.tags, ("iso",))
        self.assertIsNone(ubuntu.rename)
        self.assertEqual(debian.kind, "magnet")
        self.assertIn("dn=Debian", debian.source)
        self.assertEqual(debian.meta.tags, ("iso", "netinst"))
        self.assertEqual(debian.meta.save_path, "/data")
        self.assertEqual(third.meta.category, "other")
        self.assertEqual(ubuntu.origin, "$.torrents[0]")

    def test_jackett_style_results(self):
        data = {
            "Results": [
                {
                    "Title": "With magnet",
                    "Link": "http://127.0.0.1:9117/dl/x/?jackett_apikey=k&path=1",
                    "MagnetUri": magnet(HASH_A),
                    "InfoHash": HASH_A,
                    "Seeders": 9,
                    "Tracker": "x",
                    "Details": "https://tracker.example/details/1",
                    "Category": [2000, 100001],
                },
                {
                    "Title": "Link only",
                    "Link": "http://127.0.0.1:9117/dl/x/?jackett_apikey=k&path=2",
                    "MagnetUri": None,
                    "InfoHash": None,
                    "Seeders": 3,
                    "Tracker": "x",
                },
            ]
        }
        result = extract(json.dumps(data))
        self.assertEqual([i.kind for i in result.items], ["magnet", "url"])
        self.assertEqual(result.items[1].source, data["Results"][1]["Link"])
        self.assertEqual(result.items[1].name, "Link only")
        self.assertIsNone(result.items[0].meta.category)

    def test_prowlarr_style_results(self):
        data = [
            {
                "title": "Some.Release",
                "guid": magnet(HASH_B),
                "magnetUrl": magnet(HASH_B),
                "downloadUrl": "http://prowlarr:9696/1/download?link=abc",
                "infoHash": HASH_B,
                "infoUrl": "https://site.example/details/1",
                "seeders": 4,
                "indexer": "Example",
                "categories": [{"id": 2000, "name": "Movies"}],
            },
            {
                "title": "No.Magnet",
                "downloadUrl": "http://prowlarr:9696/1/download?link=def",
                "infoUrl": "https://site.example/details/2",
                "seeders": 1,
            },
        ]
        result = extract(json.dumps(data))
        self.assertEqual([i.kind for i in result.items], ["magnet", "url"])
        self.assertEqual(result.items[1].source, "http://prowlarr:9696/1/download?link=def")

    def test_generic_url_needs_torrent_shaped_record_or_any_url(self):
        text = json.dumps([{"name": "Homepage", "url": "https://example.com/page"}])
        self.assertEqual(extract(text).items, [])
        loose = extract(text, options=Options(any_url=True))
        self.assertEqual([i.source for i in loose.items], ["https://example.com/page"])

    def test_torrent_url_is_found_under_any_key(self):
        text = json.dumps({"homepage": "https://example.com", "x": "https://a.example/b.torrent"})
        self.assertEqual([i.source for i in extract(text).items], ["https://a.example/b.torrent"])

    def test_mapping_of_names_to_links(self):
        text = json.dumps({"Ubuntu": magnet(HASH_A), "Fedora": magnet(HASH_B)})
        result = extract(text)
        self.assertEqual([i.name for i in result.items], ["Ubuntu", "Fedora"])

    def test_rename_and_paused_are_read(self):
        text = json.dumps({"magnet": magnet(HASH_A), "rename": "Nice name", "paused": "yes"})
        item = extract(text).items[0]
        self.assertEqual(item.rename, "Nice name")
        self.assertTrue(item.meta.paused)

    def test_link_embedded_in_prose_field(self):
        text = json.dumps({"description": f"mirror at {magnet(HASH_C)} thanks"})
        self.assertEqual(hashes(extract(text)), [HASH_C])

    def test_jsonl(self):
        lines = [json.dumps({"magnet": magnet(h), "category": "c"}) for h in (HASH_A, HASH_B)]
        result = extract("\n".join(lines) + "\n")
        self.assertEqual(result.format, "jsonl")
        self.assertEqual(hashes(result), [HASH_A, HASH_B])
        self.assertEqual(result.items[1].origin, "line 2")


class TabularAndMarkupTest(unittest.TestCase):
    def test_csv_with_options(self):
        text = (
            "name,magnet,category,save_path\n"
            f"Ubuntu,{magnet(HASH_A)},linux,/isos\n"
            f"Debian,{magnet(HASH_B)},,\n"
        )
        result = extract(text)
        self.assertEqual(result.format, "csv")
        self.assertEqual(hashes(result), [HASH_A, HASH_B])
        self.assertEqual(result.items[0].meta.save_path, "/isos")
        self.assertIsNone(result.items[1].meta.category)
        self.assertEqual(result.items[0].origin, "row 2")

    def test_tsv_of_hashes(self):
        text = f"hash\tname\n{HASH_A}\tAlpha\n{HASH_B}\tBeta\n"
        result = extract(text)
        self.assertEqual(result.format, "csv")
        self.assertEqual([i.name for i in result.items], ["Alpha", "Beta"])
        self.assertIn("dn=Alpha", result.items[0].source)

    def test_rss_torrent_feed(self):
        text = f"""<?xml version="1.0"?>
<rss version="2.0" xmlns:torrent="http://xmlns.ezrss.it/0.1/">
 <channel><title>Feed</title>
  <item><title>Alpha</title><category>Movies</category>
   <link>https://site.example/details/1</link>
   <torrent:infoHash>{HASH_A}</torrent:infoHash>
   <torrent:magnetURI><![CDATA[{magnet(HASH_A)}&tr=udp://t.example:1]]></torrent:magnetURI>
  </item>
  <item><title>Beta</title>
   <enclosure url="https://site.example/beta.torrent" type="application/x-bittorrent" length="1"/>
  </item>
  <item><title>Podcast</title>
   <enclosure url="https://site.example/episode.mp3" type="audio/mpeg" length="1"/>
  </item>
 </channel>
</rss>"""
        result = extract(text)
        self.assertEqual(result.format, "xml")
        self.assertEqual([i.name for i in result.items], ["Alpha", "Beta"])
        self.assertEqual(result.items[0].kind, "magnet")
        self.assertIsNone(result.items[0].meta.category)  # feed categories are not imported
        self.assertEqual(result.items[1].source, "https://site.example/beta.torrent")

    def test_atom_bittorrent_link(self):
        text = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Gamma</title>
  <link href="https://site.example/page"/>
  <link rel="enclosure" type="application/x-bittorrent" href="https://dl.example/get?id=7"/>
</entry></feed>"""
        result = extract(text)
        self.assertEqual([i.source for i in result.items], ["https://dl.example/get?id=7"])

    def test_xml_with_dtd_is_scanned_as_text(self):
        text = f"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>
<rss><item><title>&lol2;</title><link>{magnet(HASH_A).replace("&", "&amp;")}</link></item></rss>"""
        result = extract(text)
        self.assertEqual(result.format, "text")
        self.assertEqual(hashes(result), [HASH_A])

    def test_html_links_are_unescaped(self):
        text = (
            f'<html><body><a href="{magnet(HASH_A, "x").replace("&", "&amp;")}">get</a>'
            '<a href="/about">about</a><a href="https://dl.example/f.torrent?k=1">t</a></body></html>'
        )
        result = extract(text)
        self.assertEqual(result.items[0].source, magnet(HASH_A, "x"))
        self.assertEqual(result.items[1].source, "https://dl.example/f.torrent?k=1")

    def test_toml(self):
        text = f"""
[defaults_unused]
note = "ignored"

[[torrents]]
name = "Alpha"
magnet = "{magnet(HASH_A)}"
category = "linux"
"""
        result = extract(text)
        self.assertEqual(result.format, "toml")
        self.assertEqual(result.items[0].meta.category, "linux")


class TextTest(unittest.TestCase):
    def test_markdown_with_fenced_json_and_prose(self):
        block = json.dumps({"category": "linux", "torrents": [{"magnet": magnet(HASH_A)}]})
        text = (
            "Here you go:\n\n```json\n" + block + "\n```\n\n"
            f"Also [this one]({magnet(HASH_B, 'b')}) and https://dl.example/c.torrent.\n"
        )
        result = extract(text)
        self.assertEqual(result.format, "text")
        self.assertEqual([i.kind for i in result.items], ["magnet", "magnet", "url"])
        self.assertEqual(result.items[0].meta.category, "linux")
        self.assertEqual(result.items[0].origin, "block 1 $.torrents[0]")
        self.assertEqual(result.items[1].source, magnet(HASH_B, "b"))
        self.assertEqual(result.items[1].origin, "line 7")
        self.assertEqual(result.items[2].source, "https://dl.example/c.torrent")

    def test_trailing_punctuation_and_parentheses(self):
        uri = magnet(HASH_A, "Movie+(2020)")
        text = f"Watch it ({uri}). Or this: {magnet(HASH_B)}, thanks!"
        result = extract(text)
        self.assertEqual([i.source for i in result.items], [uri, magnet(HASH_B)])

    def test_commit_sha_in_prose_is_ignored_but_lone_and_labelled_hashes_count(self):
        text = (
            f"Fixed in commit {HASH_C} yesterday.\n"
            f"{HASH_A}\n"
            f'  "{HASH_B}",\n'
            "infohash: 1111111111111111111111111111111111111111\n"
        )
        result = extract(text)
        self.assertEqual(hashes(result), [HASH_A, HASH_B, "1" * 40])

    def test_tracker_urls_inside_magnets_are_not_torrents(self):
        uri = magnet(HASH_A) + "&tr=http://tracker.example.org:6969/announce"
        result = extract(uri, options=Options(any_url=True))
        self.assertEqual([i.source for i in result.items], [uri])

    def test_base32_magnet_and_hex_hash_are_the_same_torrent(self):
        b32 = base64.b32encode(bytes.fromhex(HASH_A)).decode()
        text = f"magnet:?xt=urn:btih:{b32}&dn=a\nmagnet:?xt=urn:btih:{HASH_A.upper()}\n"
        result = extract(text)
        self.assertEqual(hashes(result), [HASH_A])

    def test_magnet_without_bittorrent_hash_is_skipped(self):
        result = extract("magnet:?dn=nothing&tr=udp://x\n")
        self.assertEqual(result.items, [])
        self.assertEqual(len(result.warnings), 1)

    def test_v2_magnet_is_kept_without_v1_hash(self):
        uri = "magnet:?xt=urn:btmh:1220" + "ab" * 32
        result = extract(uri)
        self.assertEqual(result.items[0].kind, "magnet")
        self.assertIsNone(result.items[0].info_hash)

    def test_local_torrent_paths(self):
        data, expected = make_torrent("local.iso")
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a.torrent"), "wb") as handle:
                handle.write(data)
            with open(os.path.join(tmp, "fake.torrent"), "wb") as handle:
                handle.write(b"not a torrent")
            text = "a.torrent\nmissing.torrent\nfake.torrent\n"
            result = extract(text, options=Options(base_dir=tmp))
        self.assertEqual([i.kind for i in result.items], ["file"])
        self.assertEqual(result.items[0].info_hash, expected)
        self.assertEqual(result.items[0].name, "local.iso")
        self.assertEqual(result.items[0].data, data)
        self.assertEqual(len(result.warnings), 1)

    def test_forced_format_mismatch_raises(self):
        with self.assertRaises(FormatError):
            extract("not json", "json")

    def test_forced_text_ignores_structure(self):
        text = json.dumps({"category": "linux", "magnet": magnet(HASH_A)})
        result = extract(text, "text")
        self.assertEqual(hashes(result), [HASH_A])
        self.assertIsNone(result.items[0].meta.category)


if __name__ == "__main__":
    unittest.main()


class ReportingTest(unittest.TestCase):
    """What the extractor tells the CLI besides the torrents (F13, F14, F28)."""

    def test_flavors(self):
        rss_magnet = magnet(HASH_A).replace("&", "&amp;")
        rss = (
            f"<rss><channel><item><title>A</title><guid>{rss_magnet}</guid></item></channel></rss>"
        )
        atom = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry><link rel="enclosure" '
            'type="application/x-bittorrent" href="https://x.example/a"/></entry></feed>'
        )
        cases = {
            json.dumps({"magnet": magnet(HASH_A)}): "JSON",
            f"hash\tname\n{HASH_A}\tAlpha\n": "TSV",
            f"name,magnet\nA,{magnet(HASH_A)}\n": "CSV",
            rss: "RSS",
            atom: "Atom",
            f'<html><a href="{magnet(HASH_A)}">x</a></html>': "HTML",
            f"see\n```\n{magnet(HASH_A)}\n```\n": "Markdown",
            magnet(HASH_A): "text",
        }
        for text, flavor in cases.items():
            with self.subTest(flavor=flavor):
                self.assertEqual(extract(text).flavor, flavor)

    def test_skipped_web_links_are_counted_once(self):
        text = json.dumps(
            [
                {"name": "page", "url": "https://example.com/page"},
                {"homepage": "https://example.com", "magnet": magnet(HASH_A)},
            ]
        )
        self.assertEqual(extract(text).skipped_links, 2)
        self.assertEqual(
            extract("a https://x.example/p and https://y.example/q\n").skipped_links, 2
        )
        self.assertEqual(
            extract("https://x.example/p", options=Options(any_url=True)).skipped_links, 0
        )

    def test_duplicates_are_counted(self):
        text = f"{magnet(HASH_A)}\n{magnet(HASH_A.upper())}\n{HASH_A}\n"
        result = extract(text)
        self.assertEqual((len(result.items), result.duplicates), (1, 2))

    def test_format_errors_say_where(self):
        # Python 3.12 points at the closing brace; 3.13 names the trailing comma itself.
        with self.assertRaisesRegex(FormatError, r"JSON \(line (2, column 1|1, column 8)"):
            extract('{"a": 1,\n}', "json")
        with self.assertRaisesRegex(FormatError, "no magnet, hash, torrent_url or url column"):
            extract("name,size\na,1\n", "csv")
        with self.assertRaisesRegex(FormatError, "declares a DTD"):
            extract('<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "xml")
