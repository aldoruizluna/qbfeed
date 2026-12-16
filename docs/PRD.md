# PRD: qbfeed

| | |
|---|---|
| Status | v0.2 implemented: CLI (two impeccable critique rounds), browser interface, terminal interface |
| Owner | @aldoruizluna |
| Last updated | 2026-12-15 |

## 1. Summary

`qbfeed` is a command-line tool. It reads a block of text in any common format
(JSON, JSON Lines, CSV/TSV, RSS/Atom/XML, TOML, Markdown, HTML or plain text),
finds every torrent reference in it (magnet links, `.torrent` URLs, info hashes and
local `.torrent` files), and adds them to a running qBittorrent instance through its
Web UI API. Links to ordinary files (`.iso`, `.zip`, `.mp4`, `.pdf`, …) in the same
input are downloaded by qbfeed itself into a download folder. The user pastes or pipes
the data, and qbfeed turns it into downloads without any copying one link at a time.

## 2. Problem

Torrent links usually arrive inside other data:

- JSON responses from indexers and aggregators (Jackett, Prowlarr, custom scripts)
- RSS feeds, spreadsheets and CSV exports
- Markdown notes, chat messages, web pages and LLM output with fenced code blocks

To add them today, you open qBittorrent and copy each magnet or URL into the "Add
torrent link" dialog by hand. You also have to set the category, tags and save path
again every time. This is slow and error-prone, and the same torrent often gets added
twice. qBittorrent's Web API can accept torrents programmatically, but every new input
shape needs its own glue script.

## 3. Goals and non-goals

### Goals

1. **Any shape in.** Accept structured and unstructured text without asking the user
   which format it is, while keeping per-item metadata when the input carries it.
2. **One command out.** Add everything found to qBittorrent in a single run, with
   clear per-item results.
3. **Safe by default.** `--dry-run` shows exactly what would be added. Duplicates are
   detected before anything is sent. Credentials never appear on the command line.
4. **Zero dependencies.** Uses only the Python 3.11+ standard library and installs with
   `pipx`. It runs on macOS, Linux and Windows.
5. **Works across qBittorrent versions.** Supports qBittorrent 4.1+ (WebAPI v2) through
   5.x, including the `paused`→`stopped` rename and the JSON response that
   `torrents/add` returns from WebAPI 2.14 on.

### Non-goals (v0.1)

- Searching indexers or scraping web pages on its own. qbfeed only reads what it is given.
- Managing torrents after they are added (pause, delete, move, priorities).
- Being a long-running daemon. Watch mode is planned for v0.2, see §10.
- Supporting clients other than qBittorrent.
- Downloading `.torrent` URLs locally. qBittorrent fetches them itself.
- Being a full download manager (segmented downloads, mirrors, schedules, browser
  capture). Direct downloads (§5.11) cover one file per link, with resume.

## 4. Users and use cases

The primary user runs qBittorrent with the Web UI enabled, on the same machine, a
home server or a seedbox, and is comfortable in a terminal.

| ID | Use case |
|---|---|
| UC-1 | Paste a JSON array from an indexer API and add every result: `pbpaste \| qbfeed` |
| UC-2 | Add everything in a Markdown note that mixes prose with a fenced JSON block |
| UC-3 | Pipe a CSV export with `magnet,category,save_path` columns, with per-row options |
| UC-4 | Feed an RSS feed file and add each item's magnet or enclosure |
| UC-5 | Add a folder of local `.torrent` files: `qbfeed ~/Downloads/*.torrent` |
| UC-6 | Preview first (`--dry-run`), then run for real |
| UC-7 | Use it from scripts and cron with `--json` output and stable exit codes |

## 5. Functional requirements

### 5.1 Input sources

| ID | Requirement |
|---|---|
| FR-1 | Positional arguments are files. `-` means stdin. |
| FR-2 | With no positional arguments and a piped stdin, read stdin. |
| FR-3 | `--clipboard` reads the system clipboard (`pbpaste`, `wl-paste`/`xclip`/`xsel`, PowerShell `Get-Clipboard`). |
| FR-3a | Every surface reads a file the same way: a `.torrent` is uploaded; an RTF document is converted to its visible text plus hyperlink targets; UTF-8 and UTF-16 text is read as is; PDF, Word/zip, image and other binary files are refused with a message that names the file and says to paste its text. |
| FR-3b | Drag and drop: a file dropped anywhere on the browser page (or picked with Choose files) is read and searched at once, without pressing Find; a path pasted into the TUI by dropping a file on the terminal is read as that file. Adding still needs Add. |
| FR-4 | A file argument that holds a valid bencoded torrent is added as a torrent file and is not parsed as text. |
| FR-5 | Each input is capped at 16 MiB. Larger inputs are rejected with a clear error. |

### 5.2 Format detection

| ID | Requirement |
|---|---|
| FR-10 | `--format auto` (the default) tries, in order: JSON → JSON Lines → XML → CSV/TSV (needs a recognised header) → TOML → text. The first parser that yields at least one torrent wins. |
| FR-11 | `--format` can force `json`, `jsonl`, `csv`, `xml`, `toml` or `text`. A forced format that fails to parse is an error, not a silent fallback. The error names the input, says where parsing failed (line and column where known), and suggests leaving out `-f`. |
| FR-12 | In text mode, Markdown fenced code blocks are parsed separately with auto-detection (the language hint is used first), so a JSON block inside a chat message keeps its metadata. Text outside the blocks is scanned line by line. |
| FR-13 | XML that declares a DTD or entities (`<!DOCTYPE`, `<!ENTITY`) is never handed to the XML parser. It is scanned as text instead, which also covers HTML pages. |

### 5.3 What counts as a torrent

| ID | Requirement |
|---|---|
| FR-20 | **Magnet URIs** (`magnet:?xt=urn:btih:…` or `urn:btmh:…`). HTML entities (`&amp;`) are decoded. Trailing punctuation and unbalanced closing brackets from prose or Markdown links are trimmed. |
| FR-21 | **`.torrent` URLs**: `http(s)` URLs whose path ends in `.torrent`, found anywhere. |
| FR-22 | **Download URLs** in structured data under download-type keys (`torrent`, `torrent_url`, `download_url`, `downloadUrl`, `dl`, `enclosure`, …). Generic `link`/`url` keys count only when the record looks like a torrent record (it has keys such as `seeders`, `peers`, `indexer` or `tracker`) or when `--any-url` is set. |
| FR-23 | **Info hashes**: 40-character hex or 32-character base32 under hash keys (`hash`, `infohash`, `btih`). In text they must be labelled (`infohash: …`) or stand alone on a line, so commit SHAs inside prose are not picked up. A hash becomes a magnet, using the record's name as `dn` when one exists. |
| FR-24 | **Local `.torrent` files** that are referenced by path in the input, exist, and parse as bencode. |
| FR-25 | `--any-url` accepts every `http(s)` URL as a torrent URL, for sources whose download links have no recognisable shape. |

### 5.4 Records and metadata

| ID | Requirement |
|---|---|
| FR-30 | In JSON, TOML, CSV and XML, each object/row/item is a **record**. A record yields at most one torrent from its scalar fields, choosing in priority order: magnet → local file → `.torrent`/download URL → info hash → generic URL. This prevents adding the same torrent twice when a record has both `magnet` and `hash`. |
| FR-31 | Strings inside list fields (e.g. `"magnets": [...]`) and links embedded in free text fields are separate torrents. |
| FR-32 | A mapping whose keys are all unrecognised and whose values are links (`{"Ubuntu": "magnet:…", "Fedora": "magnet:…"}`) is treated as name → link pairs. |
| FR-33 | Per-record options are read from: `category`; `tags` (comma string or list); `save_path`/`savepath`/`download_dir`/`destination`/`folder`/`dir`; `paused`/`stopped`; `rename`. Key matching ignores case, `_` and `-`. |
| FR-34 | `category`, `tags`, `save_path` and `paused` set on a parent object are inherited by nested records. A child value overrides a scalar, and tags are merged. |
| FR-35 | RSS/Atom items only contribute a display name. Feed-side `<category>` values are never turned into qBittorrent categories. |
| FR-36 | `name`/`title` are used for display and for `dn` on hash-only items. They rename a torrent in qBittorrent only when given as `rename`. |

### 5.5 Options and precedence

| ID | Requirement |
|---|---|
| FR-40 | `--category`, `--tags`, `--save-path` and `--paused` set defaults. A value carried by the record wins over the CLI default, and tags are merged. |
| FR-41 | When a save path is set, qbfeed sends `autoTMM=false` so qBittorrent does not ignore the path. |
| FR-42 | The paused state is sent as both `stopped` (WebAPI ≥ 2.11) and `paused` (older versions). |

### 5.6 Deduplication

| ID | Requirement |
|---|---|
| FR-50 | Items are deduplicated within one run by info hash, or by normalised source when the hash is unknown. |
| FR-51 | Before adding, and during a `-n` preview, qbfeed asks qBittorrent (`torrents/info?hashes=…`) which hashes it already has and reports those as `exists` without re-adding them. `--no-dedupe` skips this check. The preview waits at most 3 s and says so if it couldn't check. |
| FR-52 | The info hash of a `.torrent` file is computed locally (SHA-1 of the bencoded `info` dictionary, for v1 and hybrid torrents). |

### 5.7 qBittorrent connection

| ID | Requirement |
|---|---|
| FR-60 | Settings are resolved in this order: CLI flag → environment (`QBT_URL`, `QBT_USERNAME`, `QBT_PASSWORD`) → config file → default (`http://localhost:8080`). |
| FR-61 | The config file is `$QBFEED_CONFIG` or `~/.config/qbfeed/config.toml` (`$XDG_CONFIG_HOME` is respected). It can hold `password` or `password_command`, a command whose stdout is the password (e.g. a keychain lookup). The command runs without a shell. |
| FR-62 | The password is never accepted as a command-line flag. qbfeed warns when a config file that holds a password can be read by group or others. |
| FR-63 | When a username is set, qbfeed logs in through `auth/login` and keeps the session cookie. Without a username it relies on qBittorrent's localhost or subnet auth bypass. A 403 in that case explains how to set credentials. A username with no password is reported as exactly that, before any request. The password, including `password_command`, is only resolved when a request needs it. |
| FR-64 | Every request sends a `Referer` equal to the base URL, to satisfy qBittorrent's CSRF check. |
| FR-65 | Both `torrents/add` response styles are understood: the legacy `Ok.`/`Fails.`/415 and WebAPI ≥ 2.14 JSON with 200/202/409. A 202 with `pending_count` is reported as `queued`. |
| FR-66 | `--check` logs in and prints the qBittorrent and WebAPI versions. It refuses inputs. |
| FR-67 | Before the first add, qbfeed checks the connection once. If qBittorrent can't be reached, it prints one plain-language error (nothing listening, no answer within the timeout, host not found, certificate not trusted) and lists every torrent as `not sent`. |
| FR-68 | URL, timeout and every config value are validated when settings load. A bad value is a usage error with exit 2, never a traceback. Unknown config keys produce a warning with the closest valid name. |

### 5.8 Output and exit codes

| ID | Requirement |
|---|---|
| FR-70 | Human output prints a header (count, format as a person would name it, options shared by every torrent), then one line per torrent **as it is sent**: status (`added`, `queued`, `exists`, `failed`, `not sent`, `would add`), display name and any options that differ. A reason goes on an indented second line. An `Ignored:` line counts duplicates, skipped web links and inputs that held nothing. A summary line closes the run, using the same word for each state. |
| FR-71 | URL query strings, which can hold private tracker passkeys, are hidden in human output. `.torrent` links are shown by file name, and nameless hashes are shortened. `--json` prints exactly one object per run, errors included (`error: {kind, message}`), with every status key in `summary`. |
| FR-72 | Exit codes: `0` success; `1` at least one torrent failed (an invalid `.torrent` argument counts); `2` usage or settings error; `3` cannot reach or authenticate to qBittorrent; `4` no torrents found; `130` interrupted. |
| FR-73 | `-n/--dry-run` adds nothing; it asks qBittorrent read-only which torrents it already has. `--offline` makes no network access at all. |
| FR-74 | `-i/--confirm` shows the preview, asks `Add N torrents to qBittorrent at URL? [y/N]` on the terminal (works with piped input), and adds only on `y`. |
| FR-75 | Ctrl-C during sending prints which torrents were added, failed and not sent, then exits 130. |
| FR-76 | Status words are coloured only on a terminal, and never when `NO_COLOR` is set. Output that the terminal can't encode falls back to ASCII instead of crashing. |

### 5.9 Browser interface (`qbfeed web`)

| ID | Requirement |
|---|---|
| FR-80 | `qbfeed web` serves a page from the standard library at `http://127.0.0.1:8765/` (next free port if taken) and opens it. Tabs: Add, Watching, History, Settings. |
| FR-81 | Add: paste text, drop or choose `.torrent` files, or load a legal example; Find lists every torrent with its stamp (`would add`, `exists` unticked, `invalid`). Per torrent: include, category from qBittorrent's list, tags, and in Details save path, paused and the name in qBittorrent. |
| FR-82 | The Add bar is always in view: selected count, selected size against qBittorrent's free space (warns before overflow, counts unknown sizes), Add paused, and the primary Add button. Adding stamps each row as qBittorrent answers; Stop leaves the rest `not sent`. |
| FR-83 | Watching polls the torrents added from the page every 2 s while visible: progress, state in words, speed, time left, size. |
| FR-84 | History lists past batches (from the page and the TUI) with counts; a batch can be expanded, loaded again, deleted, or all history forgotten. History is a local file readable only by the user. |
| FR-85 | Settings shows the qBittorrent address, login, version, default save path and free space, with Test connection, and edits the defaults (category, tags, save path, stopped) and the download folder, writing only those keys of the config file (comments and other keys kept, the result checked before it replaces the file, mode 600). Over `--lan` it needs the web password like every other change. |
| FR-86 | Security: loopback only by default; requests naming another host are refused (DNS rebinding); every POST needs the page's token and a same-origin request; strict CSP; no request logging; the qBittorrent password never reaches the browser; sources stay on the server until asked for; pasted text never reads local files. |
| FR-87 | `--lan` listens on the network only after `qbfeed web --set-password` (PBKDF2-SHA256, 600 000 rounds); session cookie HttpOnly and SameSite=Strict (Secure with `--cert`/`--key`); five wrong passwords lock the login for 60 s. |
| FR-88 | Design: the "holographic stickers" direction on a rainbow road (`.impeccable/surfaces/`, `DESIGN.md`): one sticker silhouette per state, the sticker being placed shown with a foil edge for at least 900 ms, holographic top and Add bars, calm panels for everything that is read, light and dark, WCAG 2.2 AA, a Comfortable / Compact row switch, keyboard (j/k, Space, e, a, x, /, Esc, ?), phone layout with the Add bar fixed to the bottom. |
| FR-89 | Beyond qBittorrent's own dialogs: magnet sizes before adding (one row, or every magnet at once) by holding the magnets stopped in qBittorrent until their file lists arrive, released again when not added; links that can't be read keep their reason and can be read again; files already in the download folder are `exists`; category, tags and save path for every ticked torrent at once, a new category made on the spot, recent save paths suggested, free space per save path; Watching with state chips, ticks, bulk Start/Stop/Remove, and Undo after Remove. |

### 5.10 Terminal interface (`qbfeed tui`)

| ID | Requirement |
|---|---|
| FR-90 | `qbfeed tui` offers the same four tabs and the same capabilities as the browser interface, keyboard-first, built with Textual as the optional extra `qbfeed[tui]`. Without Textual, `qbfeed tui` says how to install it. |
| FR-91 | It shares the engine, the vocabulary and the history with the CLI and the browser interface, and renders the same direction in the terminal (stamp frames readable without colour, `NO_COLOR` honoured). |

### 5.11 Direct downloads

| ID | Requirement |
|---|---|
| FR-100 | A `http(s)` link whose path ends in a known file extension (archives, disc images, installers, packages, video, audio, images, documents, fonts, checksums and signatures) is a **file**, not a torrent: qbfeed downloads it itself, in the same run as the torrents. In a record, each file link is its own item; a record with a single file link lends it the record's name and size. |
| FR-101 | Files go to `~/Downloads`, or `--download-dir`, `QBFEED_DOWNLOAD_DIR`, or `[downloads] dir` in the config file, in that order of precedence. The folder is created if needed. |
| FR-102 | The file name comes from `Content-Disposition`, else the link's last path segment; it is made safe (no path separators, no `..`, no control characters, at most 200 characters) so nothing is written outside the folder. A taken name gets ` (1)`, ` (2)`…; the same name with the same size is `exists` and is not downloaded again. |
| FR-103 | A file arrives as `name.<code>.part`, the code a hash of the whole link so links that end the same way never share a partial file, and is renamed when complete. Running the same link again resumes with a `Range` request carrying the server's validator in `If-Range` (strong ETag, else Last-Modified) beside a notes file; a changed file, a size that no longer matches, or a 416 for a partial file of unknown origin starts over once; a server that ignores ranges restarts the file; a short body is `failed` with "adding it again resumes it". Free space is checked again while writing; below 64 MiB the download stops and keeps its partial file. |
| FR-104 | Before writing, qbfeed refuses a response that is a web page (`text/html`) when a file was expected, and a file larger than the folder's free space. HTTP errors, refused connections and timeouts are `failed` with the host and the reason. |
| FR-105 | `saved` is the success status for files. Files still download when qBittorrent is unreachable; the torrents are then `not sent` and the exit code is 3. Ctrl-C (CLI) or Stop (browser, TUI) leaves the `.part` file for later and marks the file `not sent`. |
| FR-106 | `--no-downloads` ignores file links; `--any-file` also downloads links without a file extension (download endpoints), taking the extension from the content type. `--any-file` conflicts with `--no-downloads` and with `--any-url`. |
| FR-107 | The CLI shows a progress line on a terminal and states the folder in the header (`files to ~/Downloads`); `-i` names both destinations. The browser and the TUI show files in the same list with a "to folder" cell, a file budget line (count, size, free space in the folder), live progress in Watching, a Stop action, and the history. The browser offers "Download them as files" when web links were ignored. |

## 6. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | Python ≥ 3.11 and only the standard library at runtime (`tomllib`, `urllib`, `xml.etree`, `csv`). |
| NFR-2 | Installable with `pipx install git+https://github.com/aldoruizluna/qbfeed`. It also runs as `python -m qbfeed` from a checkout. |
| NFR-3 | Parsing 10,000 magnets takes under one second on a laptop. Network calls are sequential, one `torrents/add` per torrent, so each item gets its own result. |
| NFR-4 | Untrusted input cannot run code or read arbitrary files. Only paths ending in `.torrent` that parse as bencode are read, bencode parsing is bounded, and XML with a DTD is refused. |
| NFR-5 | HTTPS certificates are verified by the standard library. There is no switch to turn verification off in v0.1. |
| NFR-6 | Tests run with `python -m unittest` and need no network. They use an in-process fake qBittorrent server that speaks both API response styles. |

## 7. CLI specification

`qbfeed --help` is the specification; [GUIDE §15](GUIDE.md#15-command-reference) quotes it
word for word, and a test fails if the two drift apart.

## 8. Architecture

```text
inputs ──► cli.gather_inputs ──► extract.extract(text) ──► list[Item]
                                   │  json / jsonl / xml / csv / toml / text+fences
                                   │  links.py   magnet + hash + URL rules
                                   │  bencode.py .torrent info hash
                                   ▼
                  apply CLI defaults ─► dedupe (local, then torrents/info)
                                   ▼
                  client.QBittorrentClient.add(item) ─► results ─► report
```

| Module | Responsibility |
|---|---|
| `models.py` | `Item` and `Meta`, sizes, display names |
| `links.py` | regexes, trimming, magnet parsing (incl. `xl`), base32→hex, hash→magnet |
| `bencode.py` | bounded bencode reader: info hash, name and size of a `.torrent` |
| `extract.py` | format detection, record walking, text scanning, dedupe |
| `client.py` | qBittorrent WebAPI v2 client; errors carry a short reason and a next step |
| `config.py` | settings resolution and validation, `password_command`, `[web]` password hash |
| `engine.py` | shared by every surface: `find()` over sources, `Session` (connect, existing, add, categories, tags, free space, torrents), `split()` into torrents and files |
| `downloads.py` | the standard-library downloader: safe names, `.part` and resume, free-space and web-page checks, a small background manager for the browser and the TUI |
| `history.py` | local history of batches (JSON Lines, mode 600) |
| `cli.py` | arguments, the report, preview/confirm, exit codes |
| `web/` | the standard-library server and its page (`static/index.html`, `app.css`, `app.js`) |
| `tui/` | the Textual application (`qbfeed[tui]`) |

## 9. Acceptance criteria

1. Each of UC-1 to UC-7 is covered by an automated test against the fake server.
2. A Jackett-style and a Prowlarr-style JSON result produce one torrent per result,
   even when a result carries magnet, hash and download URL at once.
3. A Markdown message with prose, a fenced JSON block and loose magnets yields every
   torrent exactly once, with the JSON block's categories kept.
4. A 40-hex commit SHA inside a sentence is not picked up. A hash alone on a line is.
5. Against the legacy (`Ok.`) and the 2.14 JSON fake server styles, adds report the
   right `added`/`queued`/`failed` status, and auth failures exit with code 3.
6. `--offline` makes no network connection; `-n` asks qBittorrent read-only and still
   lists everything when it can't.
7. CI passes on Python 3.11, 3.12 and 3.13 on Linux, macOS and Windows.
8. The browser interface passes its server tests (host and token checks, find/add/watch/
   history, network login and lockout) and an independent impeccable finish review.
9. The terminal interface passes its Textual pilot tests and an impeccable review.
10. Direct downloads pass tests against a local file server: names, resume, restart,
    web-page refusal, free space, stop, `--any-file`, and the browser's add/watch/history
    flow for files.

## 10. Roadmap

| Version | Scope |
|---|---|
| v0.1 | Everything in §5 except FR-67, FR-68 and FR-74 to FR-76. |
| v0.2 | Two impeccable critique rounds on the CLI (24/40 → 28/40, then 35 more findings fixed), the shared engine, the browser interface, the terminal interface, and direct downloads of file links (§5.11). |
| v0.3 | `qbfeed watch DIR`: process text files dropped into a folder, then move them to `done/` or `failed/`. Optional clipboard watcher. |
| v0.4 | YAML input when PyYAML is installed (an optional extra). Per-run `--sequential`, `--first-last`, speed limits. A config profile for several qBittorrent instances. |
| Later | Browser bookmarklet or share-sheet shortcut that posts the selection to qbfeed. |

## 11. Risks and open questions

| Risk / question | Mitigation / decision |
|---|---|
| Heuristics pick up a URL that is not a torrent | Generic URLs are only accepted in torrent-shaped records or with `--any-url`. `--dry-run` shows everything first. |
| A file link leads to a page, not the file | The downloader refuses `text/html` where a file was expected and saves nothing; the reason says so. |
| A server suggests a hostile file name | Names are reduced to a safe base name inside the download folder (FR-102). |
| Heuristics miss a source's download link | `--any-url`, or `--format text` to scan the raw text. Add the key to the recognised list (one-line change). |
| `.torrent` URLs cannot be checked for duplicates before adding | qBittorrent itself ignores a torrent it already has. qbfeed reports these as `added` or `queued`, because it cannot know in advance; a refusal of a torrent qBittorrent turns out to have reads `exists`. |
| Pending (202) adds may still fail inside qBittorrent | Reported as `queued`, not `added`. The final state is visible in qBittorrent's log. |
| Private tracker passkeys in URLs | Hidden in human output. Never logged. |
| Use for infringing content | qbfeed is a neutral transport, like qBittorrent's own "Add link" dialog. The README asks users to download only content they have the right to. |

## 12. Responsible use

qbfeed adds whatever torrents the input contains. Use it only for content you are
allowed to download and share, such as Linux distributions, public-domain media,
Creative Commons works and your own files.
