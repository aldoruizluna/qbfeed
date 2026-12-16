"""Plain text out of RTF, enough to find links in it (standard library only).

RTF is what TextEdit, WordPad and many mail clients save. qbfeed only needs the words a
person sees, plus the targets of hyperlinks: formatting, fonts, colours, pictures and
document properties are dropped.
"""

from __future__ import annotations

import re

# Groups whose text is never shown: font and colour tables, pictures, metadata…
_HIDDEN = frozenset(
    """
    fonttbl colortbl stylesheet info pict object header footer headerl headerr headerf
    footerl footerr footerf footnote annotation themedata colorschememapping latentstyles
    datastore xmlnstbl listtable listoverridetable rsidtbl generator mmathPr filetbl
    revtbl pgdsctbl expandedcolortbl listtext fldtype bkmkstart bkmkend
    """.split()
)
_BREAKS = {
    "par": "\n",
    "line": "\n",
    "row": "\n",
    "sect": "\n",
    "page": "\n",
    "tab": "\t",
    "cell": "\t",
    "emdash": "\u2014",
    "endash": "\u2013",
    "bullet": "\u2022",
    "lquote": "\u2018",
    "rquote": "\u2019",
    "ldblquote": "\u201c",
    "rdblquote": "\u201d",
}
_TOKEN = re.compile(
    r"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?"  # a control word, its number, one eaten space
    r"|\\'([0-9a-fA-F]{2})"  # a byte in the document's code page
    r"|\\([^a-zA-Z])"  # a control symbol: \\ \{ \} \~ \- \_ \* or a line break
    r"|([{}])"  # a group starts or ends
    r"|([\r\n]+)"  # line breaks in the file are not text
    r"|([^\\{}\r\n]+)",  # plain text
)


def looks_like_rtf(data: bytes) -> bool:
    return data.lstrip(b"\xef\xbb\xbf \t\r\n")[:5] == b"{\\rtf"


def to_text(data: bytes) -> str:
    """The visible text of an RTF document, with hyperlink targets kept on their own line."""
    source = data.decode("latin-1")  # every byte maps to one character; \'hh decodes later
    out: list[str] = []
    pending = bytearray()  # \'hh bytes waiting to be decoded together (multi-byte code pages)
    codepage = "cp1252"
    skip_after_unicode = 1  # \ucN: how many fallback characters follow each \uN
    to_skip = 0
    hidden = False
    stack: list[tuple[bool, int]] = []
    starts_group = False  # the previous token opened a group (\* only counts there)

    def flush() -> None:
        if pending:
            out.append(pending.decode(codepage, errors="replace"))
            pending.clear()

    for match in _TOKEN.finditer(source):
        word, number, hexbyte, symbol, brace, newline, text = match.groups()
        opened = starts_group
        starts_group = False
        if newline:
            continue
        if to_skip and (text or hexbyte or symbol):
            if text:
                taken = min(to_skip, len(text))
                to_skip -= taken
                text = text[taken:]
                if not text:
                    continue
            else:
                to_skip -= 1
                continue
        if hexbyte is None:
            flush()
        if brace == "{":
            stack.append((hidden, skip_after_unicode))
            starts_group = True
        elif brace == "}":
            if stack:
                hidden, skip_after_unicode = stack.pop()
            to_skip = 0
        elif word:
            if word == "ansicpg" and number:
                codepage = f"cp{number}"
                try:
                    b"".decode(codepage)
                except LookupError:
                    codepage = "cp1252"
            elif word == "uc" and number:
                skip_after_unicode = max(0, int(number))
            elif word == "u" and number:
                if not hidden:
                    value = int(number)
                    out.append(chr(value + 65536 if value < 0 else value))
                to_skip = skip_after_unicode
            elif word == "fldinst":
                # A hyperlink's target: keep it visible even inside a \* group.
                hidden = False
                out.append("\n")
            elif word == "fldrslt":
                out.append(" ")
            elif word in _HIDDEN:
                hidden = True
            elif not hidden and word in _BREAKS:
                out.append(_BREAKS[word])
        elif symbol is not None:
            if symbol == "*":
                if opened:
                    hidden = True
                    starts_group = True  # the destination's own word follows
            elif hidden:
                continue
            elif symbol in "\\{}":
                out.append(symbol)
            elif symbol in "\r\n":
                out.append("\n")  # TextEdit writes a backslash before each line break
            elif symbol == "~":
                out.append(" ")
            elif symbol == "_":
                out.append("-")
        elif hexbyte and not hidden:
            pending.append(int(hexbyte, 16))
        elif text and not hidden:
            out.append(text)
    flush()
    return "".join(out)
