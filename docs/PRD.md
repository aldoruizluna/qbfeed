# PRD: qbfeed

| | |
|---|---|
| Status | v0.1 implemented |
| Owner | @aldoruizluna |
| Last updated | 2026-12-15 |

## 1. Summary

`qbfeed` is a command-line tool. It reads a block of text in any common format
(JSON, JSON Lines, CSV/TSV, RSS/Atom/XML, TOML, Markdown, HTML or plain text),
finds every torrent reference in it (magnet links, `.torrent` URLs, info hashes and
local `.torrent` files), and adds them to a running qBittorrent instance through its
Web UI API. The user pastes or pipes the data, and qbfeed turns it into downloads
without any copying one link at a time.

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
| FR-4 | A file argument that holds a valid bencoded torrent is added as a torrent file and is not parsed as text. |
| FR-5 | Each input is capped at 16 MiB. Larger inputs are rejected with a clear error. |

### 5.2 Format detection

| ID | Requirement |
|---|---|
| FR-10 | `--format auto` (the default) tries, in order: JSON → JSON Lines → XML → CSV/TSV (needs a recognised header) → TOML → text. The first parser that yields at least one torrent wins. |
| FR-11 | `--format` can force `json`, `jsonl`, `csv`, `xml`, `toml` or `text`. A forced format that fails to parse is an error, not a silent fallback. |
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
| FR-51 | Before adding, qbfeed asks qBittorrent (`torrents/info?hashes=…`) which hashes it already has and reports those as `exists` without re-adding them. `--no-dedupe` skips this check. |
| FR-52 | The info hash of a `.torrent` file is computed locally (SHA-1 of the bencoded `info` dictionary, for v1 and hybrid torrents). |

### 5.7 qBittorrent connection

| ID | Requirement |
|---|---|
| FR-60 | Settings are resolved in this order: CLI flag → environment (`QBT_URL`, `QBT_USERNAME`, `QBT_PASSWORD`) → config file → default (`http://localhost:8080`). |
| FR-61 | The config file is `$QBFEED_CONFIG` or `~/.config/qbfeed/config.toml` (`$XDG_CONFIG_HOME` is respected). It can hold `password` or `password_command`, a command whose stdout is the password (e.g. a keychain lookup). The command runs without a shell. |
| FR-62 | The password is never accepted as a command-line flag. qbfeed warns when a config file that holds a password can be read by group or others. |
| FR-63 | When a username is set, qbfeed logs in through `auth/login` and keeps the session cookie. Without a username it relies on qBittorrent's localhost or subnet auth bypass. A 403 in that case explains how to set credentials. |
| FR-64 | Every request sends a `Referer` equal to the base URL, to satisfy qBittorrent's CSRF check. |
| FR-65 | Both `torrents/add` response styles are understood: the legacy `Ok.`/`Fails.`/415 and WebAPI ≥ 2.14 JSON with 200/202/409. A 202 with `pending_count` is reported as `queued`. |
| FR-66 | `--check` logs in and prints the qBittorrent and WebAPI versions without reading any input. |

### 5.8 Output and exit codes

| ID | Requirement |
|---|---|
| FR-70 | Human output prints one line per torrent: status (`added`, `queued`, `exists`, `failed`, `would add`), display name and options, followed by a summary line. |
| FR-71 | URL query strings, which can hold private tracker passkeys, are hidden in human output. `--json` prints the full machine-readable result. |
| FR-72 | Exit codes: `0` success, `1` at least one torrent failed, `2` usage error or no torrents found, `3` cannot reach or authenticate to qBittorrent. |
| FR-73 | `--dry-run` parses and prints without any network access. |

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

```text
qbfeed [INPUT ...] [options]

Input:
  INPUT                 files to read; '-' for stdin; .torrent files are uploaded as-is
  -c, --clipboard       read the system clipboard
  -f, --format FMT      auto|json|jsonl|csv|xml|toml|text (default: auto)
      --any-url         treat every http(s) URL as a torrent URL

Torrent options (defaults; per-record values win):
      --category NAME
      --tags a,b
      --save-path PATH
      --paused          add in stopped/paused state

qBittorrent:
      --url URL         Web UI base URL (env QBT_URL)
      --username NAME   (env QBT_USERNAME; password via QBT_PASSWORD or config)
      --config PATH     config file (env QBFEED_CONFIG)
      --timeout SEC     per-request timeout (default 15)
      --no-dedupe       don't ask qBittorrent which torrents already exist
      --check           test the connection and print versions

Output:
  -n, --dry-run         show what would be added; no network
      --json            machine-readable output
  -q, --quiet           only print failures and the summary
  -V, --version
```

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
| `models.py` | `Item` and `Meta` dataclasses |
| `links.py` | regexes, trimming, magnet parsing, base32→hex, hash→magnet |
| `bencode.py` | bounded bencode reader, info hash and name of a `.torrent` |
| `extract.py` | format detection, record walking, text scanning, dedupe |
| `client.py` | qBittorrent WebAPI v2 client (login, versions, info, add) |
| `config.py` | settings resolution, `password_command`, permission warning |
| `cli.py` | argument parsing, inputs, orchestration, output, exit codes |

## 9. Acceptance criteria (v0.1)

1. Each of UC-1 to UC-7 is covered by an automated test against the fake server.
2. A Jackett-style and a Prowlarr-style JSON result produce one torrent per result,
   even when a result carries magnet, hash and download URL at once.
3. A Markdown message with prose, a fenced JSON block and loose magnets yields every
   torrent exactly once, with the JSON block's categories kept.
4. A 40-hex commit SHA inside a sentence is not picked up. A hash alone on a line is.
5. Against the legacy (`Ok.`) and the 2.14 JSON fake server styles, adds report the
   right `added`/`queued`/`failed` status, and auth failures exit with code 3.
6. `--dry-run` makes no network connection.
7. CI passes on Python 3.11, 3.12 and 3.13 on Linux, macOS and Windows.

## 10. Roadmap

| Version | Scope |
|---|---|
| v0.1 | Everything in §5. |
| v0.2 | `qbfeed watch DIR`: process text files dropped into a folder, then move them to `done/` or `failed/`. Optional clipboard watcher. |
| v0.3 | YAML input when PyYAML is installed (an optional extra). Per-run `--sequential`, `--first-last`, speed limits. A config profile for several qBittorrent instances. |
| Later | Browser bookmarklet or share-sheet shortcut that posts the selection to qbfeed. |

## 11. Risks and open questions

| Risk / question | Mitigation / decision |
|---|---|
| Heuristics pick up a URL that is not a torrent | Generic URLs are only accepted in torrent-shaped records or with `--any-url`. `--dry-run` shows everything first. |
| Heuristics miss a source's download link | `--any-url`, or `--format text` to scan the raw text. Add the key to the recognised list (one-line change). |
| `.torrent` URLs cannot be checked for duplicates before adding | qBittorrent itself ignores a torrent it already has. qbfeed reports these as `added` or `queued`, because it cannot know in advance. |
| Pending (202) adds may still fail inside qBittorrent | Reported as `queued`, not `added`. The final state is visible in qBittorrent's log. |
| Private tracker passkeys in URLs | Hidden in human output. Never logged. |
| Use for infringing content | qbfeed is a neutral transport, like qBittorrent's own "Add link" dialog. The README asks users to download only content they have the right to. |

## 12. Responsible use

qbfeed adds whatever torrents the input contains. Use it only for content you are
allowed to download and share, such as Linux distributions, public-domain media,
Creative Commons works and your own files.
