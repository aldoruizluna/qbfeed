"""RTF documents (TextEdit, WordPad, mail clients) are read as their visible text."""

import base64
import unittest

from qbfeed import rtf
from qbfeed.engine import InputError, find, source_from_bytes

from .test_web import WebTestCase

# The shape TextEdit saves: tables first, a hyperlink field, \' and \u escapes. A raw
# line break inside the link is ignored, as RTF readers do.
TEXTEDIT = rb"""{\rtf1\ansi\ansicpg1252\cocoartf2822
\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fswiss\fcharset0 Helvetica;}
{\colortbl;\red255\green255\blue255;}
{\*\expandedcolortbl;;}
\paperw11900\paperh16840\margl1440\margr1440\vieww11520\viewh8400\viewkind0
\pard\tx720\tx1440\pardirnatural\partightenfactor0

\f0\fs24 \cf0 Caf\'e9 films \uc1\u8212 - for the weekend:\
magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny\
Debian: {\field{\*\fldinst{HYPERLINK "https://cdimage.debian.org/debian-cd/current/amd64/
bt-cd/debian-13.8.0-amd64-netinst.iso.torrent"}}{\fldrslt the netinst torrent}}\
https://www.debian.org/logos/openlogo-nd-100.png\
braces \{ok\} and a back\\slash}
"""

# WordPad style: \par paragraphs, no TextEdit line breaks.
WORDPAD = (
    rb"{\rtf1\ansi\deff0{\fonttbl{\f0\fnil\fcharset0 Calibri;}}"
    rb"{\*\generator Riched20 10.0.19041}\viewkind4\uc1 \pard\f0\fs22 first line\par "
    rb"magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel\par }"
)


class RtfTest(unittest.TestCase):
    def test_visible_text_and_hyperlink_targets(self):
        text = rtf.to_text(TEXTEDIT)
        self.assertIn("Café films — for the weekend:\n", text)
        self.assertIn("&dn=Big+Buck+Bunny\n", text)
        self.assertIn('HYPERLINK "https://cdimage.debian.org/', text)
        self.assertIn("braces {ok} and a back\\slash", text)
        for hidden in ("Helvetica", "red255", "expandedcolortbl", "paperw"):
            self.assertNotIn(hidden, text)

    def test_wordpad_paragraphs(self):
        self.assertEqual(
            rtf.to_text(WORDPAD).splitlines(),
            [
                "first line",
                "magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel",
            ],
        )

    def test_a_dropped_rtf_file_is_searched_as_its_text(self):
        source = source_from_bytes("notes.rtf", TEXTEDIT)
        found = find([source], "auto")
        names = [i.display_name() for i in found.items]
        self.assertEqual(
            names,
            ["Big Buck Bunny", "debian-13.8.0-amd64-netinst.iso.torrent", "openlogo-nd-100.png"],
        )
        self.assertEqual(found.flavors, ["RTF (plain text)"])

    def test_binary_files_are_refused_by_name(self):
        for data, kind in (
            (b"%PDF-1.7\n...", "a PDF"),
            (b"PK\x03\x04rest", "a Word, Pages or zip file"),
            (b"\x89PNG\r\n\x1a\n", "an image"),
            (b"\x00\x01\x02 text", "a binary file"),
        ):
            with self.subTest(kind=kind), self.assertRaises(InputError) as caught:
                source_from_bytes("/somewhere/list.bin", data)
            self.assertIn(f"list.bin is {kind}, not text", str(caught.exception))
            self.assertIn("paste it instead", str(caught.exception))

    def test_utf16_text_files_are_read(self):
        data = "magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c".encode("utf-16")
        self.assertEqual(len(find([source_from_bytes("links.txt", data)], "auto").items), 1)


class DroppedFileWebTest(WebTestCase):
    def find_files(self, *files):
        payload = [{"name": n, "data": base64.b64encode(d).decode()} for n, d in files]
        return self.call("POST", "/api/find", {"text": "", "files": payload})

    def test_a_dropped_rtf_is_listed(self):
        status, batch, _ = self.find_files(("weekend.rtf", TEXTEDIT))
        self.assertEqual(status, 200, batch)
        self.assertEqual(batch["flavors"], ["RTF (plain text)"])
        self.assertEqual(sorted(r["kind"] for r in batch["items"]), ["download", "magnet", "url"])

    def test_a_dropped_pdf_says_what_to_do(self):
        status, payload, _ = self.find_files(("scan.pdf", b"%PDF-1.4 ..."))
        self.assertEqual(status, 400)
        self.assertIn("scan.pdf is a PDF, not text", payload["error"]["message"])


if __name__ == "__main__":
    unittest.main()
