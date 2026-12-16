"""The docs quote the program; these checks keep the quotes true."""

import os
import pathlib
import re
import unittest
from unittest import mock

from qbfeed.cli import build_parser

ROOT = pathlib.Path(__file__).resolve().parent.parent


class DocsTest(unittest.TestCase):
    def test_guide_command_reference_is_the_real_help(self):  # F32
        guide = (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8")
        quoted = re.search(
            r"<!-- help:start -->\n```text\n(.*?)\n```\n<!-- help:end -->", guide, re.S
        )
        self.assertIsNotNone(quoted, "GUIDE.md lost its help markers")
        with mock.patch.dict(os.environ, {"COLUMNS": "100"}):
            actual = build_parser().format_help().rstrip()
        self.assertEqual(
            quoted.group(1).rstrip(), actual, "regenerate GUIDE §15 from qbfeed --help"
        )

    def test_exit_codes_agree_everywhere(self):
        codes = {"0", "1", "2", "3", "4", "70", "130"}
        for name in ("README.md", "docs/GUIDE.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            found = set(re.findall(r"^\| (\d+) \|", text, re.M))
            self.assertEqual(found, codes, name)


if __name__ == "__main__":
    unittest.main()
