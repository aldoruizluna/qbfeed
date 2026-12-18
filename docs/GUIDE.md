# How to use qbfeed

This guide takes you from nothing to adding torrents, one step at a time. Links to
ordinary files (an `.iso`, a `.zip`, a video) are downloaded by qbfeed itself; see
[Links to files](#10-links-to-files). The examples use legal test torrents: Blender's
Creative Commons films and Debian's installer. Their
outputs come from qbfeed 0.2.0 running against qBittorrent 5.2.3.

- [1. What you need](#1-what-you-need)
- [2. Install qbfeed](#2-install-qbfeed)
- [3. Turn on qBittorrent's Web UI](#3-turn-on-qbittorrents-web-ui)
- [4. Tell qbfeed where qBittorrent is](#4-tell-qbfeed-where-qbittorrent-is)
- [5. Check the connection](#5-check-the-connection)
- [6. Your first run](#6-your-first-run)
- [7. Ways to give it input](#7-ways-to-give-it-input)
- [8. Input formats, with examples](#8-input-formats-with-examples)
- [9. Category, tags, save path, paused](#9-category-tags-save-path-paused)
- [10. Links to files](#10-links-to-files)
- [11. Duplicates](#11-duplicates)
- [12. Reading the result](#12-reading-the-result)
- [13. Recipes](#13-recipes)
- [14. Troubleshooting](#14-troubleshooting)
- [15. Command reference](#15-command-reference)
- [16. The browser interface](#16-the-browser-interface)
- [17. The terminal interface](#17-the-terminal-interface)

## 1. What you need

- **Python 3.11 or newer.** Check with `python3 --version`.
- **qBittorrent 4.1 or newer**, running on this computer or another machine you can
  reach (a home server or a seedbox).
- **pipx**, to install command-line tools in their own environment. On macOS:
  `brew install pipx && pipx ensurepath`. Elsewhere: `python3 -m pip install --user pipx`.

## 2. Install qbfeed

```bash
pipx install git+https://github.com/aldoruizluna/qbfeed
```

```bash
qbfeed --version
```

The second command prints `qbfeed 0.2.0`. To update to the latest version later:

```bash
pipx install --force git+https://github.com/aldoruizluna/qbfeed
```

For the terminal interface (`qbfeed tui`), install the optional extra, which adds
[Textual](https://textual.textualize.io/):

```bash
pipx install --force 'qbfeed[tui] @ git+https://github.com/aldoruizluna/qbfeed'
```

The CLI and the browser interface need nothing beyond Python. To remove qbfeed:
`pipx uninstall qbfeed`.

**Without installing**, from a clone of the repository:

```bash
git clone https://github.com/aldoruizluna/qbfeed && cd qbfeed
PYTHONPATH=src python3 -m qbfeed --version
```

## 3. Turn on qBittorrent's Web UI

qbfeed talks to qBittorrent through its Web UI, which is off by default.

1. Open qBittorrent → **Preferences** (⌘, on macOS, Tools → Options on Windows/Linux)
   → **Web UI**.
2. Tick **Web User Interface (Remote control)**.
3. **IP address**: `127.0.0.1` if qbfeed runs on the same computer. That way nothing
   else on your network can reach it. Use `*` only if qbfeed runs on another machine.
4. **Port**: `8080` (the default), or any free port.
5. **Authentication**: set a username and a strong password. If qbfeed runs on the
   same computer, you may tick **Bypass authentication for clients on localhost**
   instead. qbfeed then needs no password, but every program on this computer can
   control qBittorrent too.
6. Click **OK**. The Web UI starts right away.

qbittorrent-nox (headless) has the Web UI on from the start. On first run it prints a
temporary password in its log. Change it in the Web UI's own settings.

## 4. Tell qbfeed where qBittorrent is

qbfeed looks for settings in this order, first match wins: **command-line flag →
environment variable → config file → default** (`http://localhost:8080`, no login).

### Option A: no settings at all

If qBittorrent is on this computer at port 8080 with the localhost bypass ticked, skip
to step 5.

### Option B: the config file (recommended)

Create `~/.config/qbfeed/config.toml`:

```toml
url = "http://127.0.0.1:8080"
username = "admin"
password_command = "security find-generic-password -s qbittorrent -w"
```

Then make it readable only by you:

```bash
chmod 600 ~/.config/qbfeed/config.toml
```

`password_command` runs a command and uses what it prints as the password, so the
password itself never sits in a file. On macOS, store the password in your login
Keychain once. The command prompts you to type it:

```bash
security add-generic-password -a admin -s qbittorrent -w
```

On Linux, `password_command = "secret-tool lookup service qbittorrent"` or
`password_command = "pass show qbittorrent"` (a one-line entry: everything the command prints is the password) work the same way. You can also write
`password = "…"` in the file directly. qbfeed then warns you if the file is readable by
others.

The file can also set defaults for every run:

```toml
[defaults]
category = "inbox"
tags = ["qbfeed"]
# save_path = "/data/downloads"
# paused = true
```

A different file can be used with `--config path/to/file.toml` or the `QBFEED_CONFIG`
environment variable.

Settings in the file are checked when qbfeed starts. A typo such as `pasword` gets a
warning with the closest name; a wrong type, such as `timeout = "10"` in quotes, is an
error that says how to write it.

### Option C: environment variables

```bash
export QBT_URL=http://127.0.0.1:8080
export QBT_USERNAME=admin
export QBT_PASSWORD='your password'
```

The password is never accepted as a command-line flag, because flags are visible to
other users in the process list.

### Option D: a qBittorrent on another machine

```bash
qbfeed --url https://seedbox.example.net:8080 --check
```

Use `https://` whenever the Web UI is reachable over a network. Its certificate is
verified.

## 5. Check the connection

```bash
qbfeed --check
```

```text
Connected to qBittorrent v5.2.3 (WebAPI 2.15.1) at http://localhost:8080, no login (localhost bypass)
```

With a username it says `logged in as admin` instead. If you see an error, it says what
failed and, on the line below, what to do; see [Troubleshooting](#14-troubleshooting).

## 6. Your first run

Look before you add. `-n` (`--dry-run`) parses the input and lists what would be added.
It asks qBittorrent which of those torrents it already has (read-only), but adds nothing:

```bash
echo 'magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny' | qbfeed -n
```

```text
Found 1 torrent, read as plain text · checked against qBittorrent
  would add Big Buck Bunny
Summary: would add 1
```

`--offline` previews without contacting qBittorrent at all. If qBittorrent can't be
reached, `-n` still lists everything and warns that it couldn't check.

Then run it for real. Add `--paused` the first time if you want to check the torrent in
qBittorrent before it starts:

```bash
echo 'magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny' | qbfeed --paused
```

```text
Found 1 torrent, read as plain text · paused
  added     Big Buck Bunny
Summary: added 1
```

**Both in one step:** `-i` (`--confirm`) shows the list, asks, and adds only if you
answer `y`. It asks on the terminal itself, so it works with piped input too, and it
checks the connection first, so it never asks to add what can't be sent:

```text
$ pbpaste | qbfeed -i
Found 2 torrents, read as plain text · checked against qBittorrent
  would add Big Buck Bunny
  exists    08ada5a7…5a10 (no name, line 2)
Add 1 torrent (263 MiB) to http://localhost:8080? [y/N] y
Adding 1 torrent:
  added     Big Buck Bunny
Summary: added 1 · exists 1
```

(Big Buck Bunny and Sintel are Blender Foundation films under Creative Commons, handy
for tests.)

## 7. Ways to give it input

| How | Command |
|---|---|
| Pipe anything | `cat links.txt \| qbfeed` |
| The clipboard | `qbfeed --clipboard` (or `pbpaste \| qbfeed` on macOS) |
| One or more files | `qbfeed results.json feed.xml notes.md` |
| Standard input among files | `qbfeed - extra.csv < links.txt` (`-` means stdin) |
| `.torrent` files | `qbfeed ~/Downloads/*.torrent` (uploaded as they are) |
| Drag and drop | drop the file anywhere on the `qbfeed web` page, or onto the `qbfeed tui` window |
| Type or paste, then Ctrl-D | `qbfeed -`, paste, press Return, then Ctrl-D |
| Look, then decide | add `-i` to any of the above |

Several inputs in one run are combined, and a torrent that appears in more than one of
them is added once. Paths to `.torrent` files written inside a text file are read
relative to that file's folder.

## 8. Input formats, with examples

You don't name the format. qbfeed tries JSON, JSON Lines, XML, CSV/TSV and TOML in that
order, and falls back to scanning text. To force one: `-f json` (or `jsonl`, `csv`,
`xml`, `toml`, `text`). A forced format that doesn't parse is an error, not a silent
fallback.

**RTF files** (what TextEdit, WordPad and many mail apps save) are read as the text you
see in them, plus the address behind each hyperlink, so a link written as "the netinst
torrent" is still found. The header says `read as RTF (plain text)`. **PDF, Word,
Pages and image files** are not read: qbfeed names the file and asks you to copy its
text and paste it instead.

### Plain text, Markdown, HTML, chat messages

Anything with links in it works, and prose around the links is ignored:

```text
Here are the ISOs: magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel
and the Debian one https://cdimage.debian.org/debian-cd/current/amd64/bt-cd/debian-13.8.0-amd64-netinst.iso.torrent.
```

In text, qbfeed picks up:

- magnet links; trailing `.`, `,` and `)` are trimmed, and `&amp;` from HTML is decoded
- `http(s)` links whose path ends in `.torrent`
- links to files, such as `.iso`, `.zip` or `.pdf`, which qbfeed downloads itself (see
  [Links to files](#10-links-to-files))
- info hashes written alone on a line, or after a label such as `infohash:` or `btih=`.
  A 40-character hex string inside a sentence, like a git commit, is ignored.
- paths to `.torrent` files that exist

In a Markdown message, a fenced code block is read in its own format. A ` ```json `
block inside a chat message keeps its categories and tags.

### JSON

Any shape. Each object that holds a link is one torrent, and options can sit beside the
link or on a parent object:

```json
{
  "category": "linux",
  "tags": ["iso"],
  "torrents": [
    {"title": "Debian 13 netinst",
     "torrent_url": "https://cdimage.debian.org/debian-cd/current/amd64/bt-cd/debian-13.8.0-amd64-netinst.iso.torrent",
     "save_path": "/data/isos"},
    {"name": "Sintel", "infohash": "08ada5a7a6183aae1e09d831df6748d566095a10", "tags": "film", "paused": true}
  ]
}
```

Both torrents get category `linux`. The first is saved to `/data/isos`. The second gets
tags `iso` and `film` and is added paused.

**Keys qbfeed understands.** Case, `_` and `-` don't matter, so `downloadUrl`,
`download_url` and `Download-URL` are the same key.

| Meaning | Keys |
|---|---|
| Magnet | `magnet`, `magnet_uri`, `magnet_url`, `magnet_link`, or any value that is a magnet |
| Download link | `torrent`, `torrent_url`, `torrent_link`, `torrent_file`, `download`, `download_url`, `download_link`, `dl`, `enclosure`, `file`, or any URL ending in `.torrent` |
| Info hash | `hash`, `infohash`, `info_hash`, `btih` (40 hex or 32 base32 characters) |
| Generic link | `link`, `url`, `href`, `uri`, used only in indexer-style records (with `seeders`, `peers`, `indexer`, `tracker`, …) or with `--any-url` |
| Display name | `name`, `title`, `dn`, `display_name`, `filename` |
| Category | `category` |
| Tags | `tags`, `tag` (a list, or a comma-separated string) |
| Save path | `save_path`, `savepath`, `download_dir`, `download_path`, `destination`, `folder`, `dir` |
| Paused | `paused`, `stopped` (`true`/`false`, `yes`/`no`, `1`/`0`) |
| Rename in qBittorrent | `rename` |

Some rules worth knowing:

- **One object is one torrent.** If an object has a magnet, a hash and a download
  link, qbfeed picks one: magnet, then local file, then download link, then hash.
- **Lists are separate torrents.** `"magnets": ["magnet:…", "magnet:…"]` adds both.
- **Name → link maps work.** In `{"Ubuntu": "magnet:…", "Fedora": "magnet:…"}`, each
  key becomes the display name.
- `name`/`title` only label the torrent in qbfeed's output. Only `rename` changes the
  name qBittorrent shows.
- JSON output from Jackett and Prowlarr works as-is.

### JSON Lines

One JSON object per line, each read like the JSON above:

```text
{"magnet": "magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c", "category": "films"}
{"magnet": "magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10", "category": "films"}
```

### CSV / TSV

The header row must name a link column (`magnet`, `hash`, `torrent_url`, `url`, …).
Other columns use the same keys as JSON. Commas, tabs, `;` and `|` are all detected:

```csv
name,magnet,category,save_path
Big Buck Bunny,magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c,films,/data/films
Sintel,magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10,films,
```

A CSV with no recognisable header is still scanned as text, so its links are found,
but its other columns are not used.

### RSS / Atom feeds

A saved feed file works: `qbfeed feed.xml`. From each `<item>`/`<entry>` it takes the
magnet (`<torrent:magnetURI>`), the info hash, or a BitTorrent enclosure
(`type="application/x-bittorrent"`). The `<title>` becomes the display name. Audio and
video enclosures (podcasts) are skipped. Feed categories are **not** copied into
qBittorrent, so pass `--category` yourself. Feeds that declare a DTD are scanned as
text, for safety.

### TOML

```toml
[[torrents]]
name = "Sintel"
magnet = "magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10"
category = "films"
```

### YAML

YAML isn't parsed in this version. Its links are still found by the text scan, but
per-item options in YAML are ignored. Use `--category`, `--tags` and the other flags
instead.

## 9. Category, tags, save path, paused

Flags set the options for the whole run:

```bash
qbfeed --category linux --tags iso,inbox --save-path /data/isos --paused links.txt
```

- **Who wins:** a value written in the input (per torrent) beats the flag, and the flag
  beats the config file's `[defaults]`. Tags in the input are added to the run's tags.
- **Clearing a default:** `--category ''`, `--tags ''` and `--save-path ''` clear the
  config value for one run; `--no-paused` overrides `paused = true`.
- `--save-path` also turns off qBittorrent's Automatic Torrent Management for that
  torrent. Otherwise qBittorrent would ignore the path.
- `--paused` adds torrents stopped. Start them from qBittorrent when you're ready.
- A category or tag that doesn't exist yet is handed to qBittorrent as written.
- These options are for torrents. Files that qbfeed downloads itself go to the
  download folder instead; see [Links to files](#10-links-to-files).

## 10. Links to files

Not everything is a torrent. A link whose name ends in a file extension, such as
`https://www.debian.org/logos/openlogo-nd-100.png`, `…/manual.pdf` or `…/clip.mp4`, is
downloaded by qbfeed itself into your download folder, while torrents in the same input
still go to qBittorrent:

```text
$ cat links.txt
magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny&xl=276134947
https://www.debian.org/logos/openlogo-nd-100.png
$ qbfeed --paused links.txt
Found 1 torrent and 1 file, read as plain text · paused · files to ~/Downloads
  added     Big Buck Bunny
  saved     openlogo-nd-100.png
Summary: added 1 · saved 1
```

Options such as `paused` apply to the torrents. Run it again and both lines say
`exists`; the file's line adds `already in the download folder`.

- **Where files go:** `~/Downloads` unless you say otherwise, with `--download-dir DIR`,
  the `QBFEED_DOWNLOAD_DIR` environment variable, or the config file:

  ```toml
  [downloads]
  dir = "~/isos"
  ```

- **Names:** the name the server gives (`Content-Disposition`) wins; otherwise the last
  part of the link. A name that is taken gets ` (1)`, ` (2)`… instead of replacing
  your file. If the same file, of the same size, is already there, the line says
  `exists` and nothing is downloaded again.
- **Interrupted downloads resume.** A file arrives as `name.<code>.part`, the code taken
  from the whole link so two links ending the same way never share one, and is renamed
  when it is complete. If you stop qbfeed (Ctrl-C, or **Stop** in the browser), running
  the same link again continues where it stopped, as long as the file on the server is
  unchanged; a changed file is downloaded again from the start instead of being spliced.
- **Disk space** is checked before a download starts, when the server says the size, and
  again while it writes; when the disk is nearly full it stops and keeps the partial file.
- **Safety:** qbfeed checks the free space first, refuses a link that answers with a web
  page instead of a file, and never writes outside the download folder, whatever name
  the server suggests.
- **qBittorrent off?** Files still download; the torrents are listed as `not sent` and
  qbfeed exits with code 3 so a script notices.
- `--no-downloads` turns this off: links to files are then ignored, and only torrents
  are added.

**Links without an extension.** A download address such as
`https://example.org/export?id=7` doesn't say it is a file, so by default it is
ignored, and the `Ignored:` line counts it. `--any-file` downloads those too, naming the
file from what the server sends (`export.csv` for a CSV):

```bash
qbfeed --any-file -n links.txt
```

A link that turns out to be a web page fails with `the link gave a web page, not a
file`, and nothing is saved. Preview with `-n` first: `--any-file` treats every web link
in the input as a file. `--any-url` is its opposite: it sends those links to
qBittorrent as torrent links (some private trackers use links like that). Use one or the
other, not both.

## 11. Duplicates

- Within one run, the same torrent written twice (magnet and hash, two files, …) is
  added once. The `Ignored:` line counts these.
- Before adding, and during a `-n` preview, qbfeed asks qBittorrent which torrents it
  already has. Those are reported as `exists` and not sent again.
- If qBittorrent refuses a torrent that it turns out to have, the line says `exists`,
  not `failed`.
- A `.torrent` **link** can't be checked in advance, because its hash is only known once
  qBittorrent downloads it. qBittorrent itself ignores a torrent it already has, so
  nothing is duplicated, but the line says `queued` or `added`.
- `--no-dedupe` skips the check against qBittorrent.

## 12. Reading the result

```text
Found 4 torrents, read as plain text · tags=qbfeed
  added     Big Buck Bunny
  exists    08ada5a7…5a10 (no name, line 2)
  queued    debian-13.8.0-amd64-netinst.iso.torrent
            qBittorrent is still downloading the .torrent file
  failed    reject.torrent
            example.org: the link did not give qBittorrent a valid torrent, or it already has that torrent
Summary: added 1 · queued 1 · exists 1 · failed 1
```

- The **first line** gives the count, how qbfeed read the input, whether it checked
  qBittorrent, and the options every torrent shares. Options that differ appear in `[ ]`
  on the torrent's own line.
- Each line appears **as that torrent is sent**. A reason, when there is one, is on the
  indented line below.
- A `.torrent` link is shown by its file name; a torrent with no name shows its shortened
  hash and where it was found. URL query strings, which often carry private tracker
  passkeys, are never shown. `--json` has the full source. On a terminal, long names
  are shortened to fit.

| Status | Meaning |
|---|---|
| `added` | qBittorrent accepted it |
| `saved` | qbfeed downloaded the file into your download folder |
| `queued` | accepted, but qBittorrent is still downloading the `.torrent` file (newer qBittorrent versions). Watch qBittorrent for the final state. |
| `exists` | qBittorrent already had it, or the same file was already in the download folder, so nothing was sent or downloaded |
| `failed` | qBittorrent refused it, or the file couldn't be downloaded. The reason is on the next line. |
| `invalid` | a `.torrent` file you gave is damaged or isn't a torrent; it is not counted in "Found" |
| `not sent` | qbfeed stopped before sending or downloading it: qBittorrent went away, or you pressed Ctrl-C |
| `would add` | preview only (`-n`, `--offline`, or `-i` before you answer) |

An `Ignored:` line before the summary counts what qbfeed left out on purpose:
duplicates, web links that are neither torrents nor files (`--any-file` downloads them),
and inputs that held nothing to add. When the terminal supports colour, status words are coloured;
set `NO_COLOR=1` to turn that off.

**When qBittorrent can't be reached**, nothing is sent and the error comes last, with
the next step on the line below:

```text
Found 1 torrent, read as plain text
Nothing was sent to qBittorrent: 1 torrent still to add.
qbfeed: cannot reach qBittorrent at http://localhost:8080: nothing is listening at localhost:8080.
        Check that its Web UI is on (Preferences > Web UI), then run: qbfeed --check --url http://localhost:8080
```

**Ctrl-C** stops after the torrent being sent, lists every torrent that was not sent
(the one in flight says to check qBittorrent), and ends with, for example,
`Interrupted after 7 of 20: added 6 · failed 1 · not sent 13`.

Warnings go to standard error, such as a magnet without a hash, an unknown setting in
the config file, a config file other users can read, or a preview that couldn't check
qBittorrent.

**Exit codes**, for scripts:

| Code | Meaning |
|---|---|
| 0 | everything was added, saved, queued or already there |
| 1 | at least one torrent or file failed, or a `.torrent` file was invalid |
| 2 | usage or settings error |
| 3 | couldn't reach qBittorrent, or the login was refused |
| 4 | no torrents or file links found in the input |
| 70 | internal error (please report it) |
| 130 | interrupted with Ctrl-C |

**Machine-readable output** with `--json`. Every run prints exactly one JSON object,
errors and Ctrl-C included:

```bash
qbfeed --json links.txt | jq -r '.results[] | "\(.status)\t\(.display_name)"'
```

The object holds:

- `formats` and `dry_run`
- `checked` (`true`, `false` when the preview couldn't check, `null` when nothing was
  checked) and `check_error`
- `results`: each with `status`, `name` (as written in the input, or `null`),
  `display_name`, `kind`, `source`, `info_hash`, `size` (bytes or `null`), `category`,
  `tags`, `save_path`, `paused`, `origin` and `detail`
- `summary`: every status, with 0 when empty
- `ignored`: `duplicates`, `web_links` and `empty_inputs`
- `interrupted` and `warnings`
- `error`: `null`, or `{"kind": "usage" | "connection" | "auth" | "nothing_found" |
  "interrupted", "message": …}`

`--check --json` prints `{"check": {"url", "version", "webapi_version", "user"}, "error":
null}`, or `"check": null` with the error.

## 13. Recipes

**Add whatever is on the clipboard, after a look:**

```bash
qbfeed -i --clipboard
```

**A short alias** (put it in `~/.zshrc` or `~/.bashrc`):

```bash
alias qadd='qbfeed -i --clipboard --tags inbox'
```

**Process a folder of text files, then file them away by result:**

```bash
mkdir -p inbox/done inbox/failed
for f in inbox/*.txt; do
  qbfeed -q "$f"
  case $? in
    0|4) mv "$f" inbox/done/ ;;      # added, or nothing in it
    *)   mv "$f" inbox/failed/ ;;
  esac
done
```

**Only count what was found** (no network):

```bash
qbfeed --offline --json notes.md | jq '.summary.would_add'
```

**An indexer that uses plain `link` fields:**

```bash
qbfeed -n --any-url results.json
```

Preview first, because `--any-url` accepts *every* web link in the input.

## 14. Troubleshooting

| You see | What to do |
|---|---|
| `cannot reach qBittorrent at …: nothing is listening at localhost:8080.` | The Web UI is off, or on another port. The line below says what to check; recheck step 3 and the `url` setting. |
| `cannot reach qBittorrent at …: the host name … was not found.` | A typo in the host, or the machine is off the network. |
| `--url must be an http:// or https:// address` | Write the address in full, e.g. `http://localhost:8080` (`localhost:8080` also works). |
| `qBittorrent asks for a login.` | No credentials and no localhost bypass. Do step 4. |
| `no password set for user "admin".` | You set a username but no password. Add `QBT_PASSWORD`, or `password_command` in the config file. |
| `qBittorrent rejected the password for user "admin" (from QBT_PASSWORD).` | Wrong password from the named source. Log in to the Web UI in a browser to check it. |
| `password_command exited with status 1: …` | The command failed; the text after the colon is its own message. Run it by hand to see more. |
| `qBittorrent banned this IP after too many failed logins.` | Wait for the ban to end (qBittorrent's Web UI settings set the length), or restart qBittorrent. |
| `warning: did not check what qBittorrent already has: …` | The preview listed everything but couldn't ask qBittorrent; fix the connection or use `--offline`. |
| `no torrents or file links found in …, read as …` | The message says why: no links, magnets without a hash, or web links that are neither torrents nor files (preview with `-n --any-file`). |
| `the link gave a web page, not a file` | The address leads to a page (often a sign-in or a "download will start" page), not the file. Open it in a browser and copy the direct link. |
| `the server answered 404 …` | The file is gone or the link is wrong. |
| `needs 4.1 GiB, only 2.0 GiB free in ~/Downloads` | Free some space or choose another folder with `--download-dir`. |
| `the server stopped after … of …; adding it again resumes it` | The connection dropped. Run the same link again; the `.part` file is continued. |
| `the disk is nearly full, only … left in …` | Free some space, then add the same link again; it resumes. |
| `scan.pdf is a PDF, not text; …` | qbfeed reads text, RTF and `.torrent` files. Open the file, copy its text and paste it. |
| `stdin was empty` | Nothing was piped in. Pipe text, pass a file, or use `--clipboard`. |
| `stdin is not valid JSON (line 1, column 1: …)` | You forced `-f json` on something that isn't JSON. Leave out `-f`. |
| `unknown setting "pasword" … (did you mean "password"?)` | A typo in the config file. That setting has no effect until it's fixed. |
| `… holds a password and other users can read it` | `chmod 600 ~/.config/qbfeed/config.toml` |
| `invalid  broken.torrent` / `the torrent file is damaged` | That file is damaged or isn't a torrent. Download it again. |
| `queued` torrents never appear | qBittorrent couldn't download the `.torrent` file. See qBittorrent's log (View → Log). |
| A torrent landed in the wrong folder | A `save_path` in the input beats `--save-path`. Check with `-n --json`. |
| `internal error: …` | A bug in qbfeed. Please report it with the line shown. |

## 15. Command reference

This is the output of `qbfeed --help` (a test keeps it in step with the program):

<!-- help:start -->
```text
usage: qbfeed [-h] [-c] [-f FORMAT] [--any-url] [--category NAME] [--tags A,B] [--save-path DIR]
              [--paused | --no-paused] [--download-dir DIR] [--no-downloads] [--any-file] [-n]
              [--offline] [-i] [--url URL] [--username NAME] [--config FILE] [--timeout SECONDS]
              [--no-dedupe] [--check] [--json] [-q] [-V]
              [INPUT ...]

Find magnet links, .torrent links, info hashes and .torrent files in any text
(JSON, CSV, RSS, Markdown, HTML, chat messages, plain text) and add them to
qBittorrent through its Web UI. Links to files (.iso, .zip, .mp4, .pdf, ...) are
downloaded by qbfeed itself. Also: 'qbfeed web' (browser) and 'qbfeed tui'.

options:
  -h, --help            show this help message and exit

input:
  INPUT                 files to read; '-' reads stdin (paste, then Ctrl-D); .torrent files are
                        uploaded
  -c, --clipboard       read the system clipboard
  -f FORMAT, --format FORMAT
                        auto (default), json, jsonl, csv, xml (RSS/Atom), toml, or text (Markdown,
                        HTML, chat, anything)
  --any-url             treat every http(s) link as a torrent link (preview first)

torrent options (override the config defaults; values in the input win):
  --category NAME       qBittorrent category ('' for none)
  --tags A,B            comma-separated tags ('' for none)
  --save-path DIR       download folder (turns off automatic management)
  --paused, --no-paused
                        add torrents stopped (--no-paused overrides the config)

direct downloads (links to files, saved by qbfeed):
  --download-dir DIR    where files are saved (env QBFEED_DOWNLOAD_DIR; default ~/Downloads)
  --no-downloads        only torrents: skip direct file links
  --any-file            also download links without a file extension (web pages are refused)

preview and confirm:
  -n, --dry-run         show what would be added; asks qBittorrent what it already has when it can
  --offline             preview without contacting qBittorrent at all
  -i, --confirm         show the list and ask before adding

qBittorrent:
  --url URL             Web UI address (env QBT_URL; default http://localhost:8080)
  --username NAME       Web UI user (env QBT_USERNAME)
  --config FILE         config file (env QBFEED_CONFIG)
  --timeout SECONDS     seconds to wait for each answer (default 15)
  --no-dedupe           don't ask qBittorrent which torrents it already has
  --check               test the connection, print versions and exit

output:
  --json                one JSON object, for scripts
  -q, --quiet           only print problems and the summary
  -V, --version         show program's version number and exit

examples:
  pbpaste | qbfeed -n                  preview what is on the clipboard
  qbfeed -i --clipboard                show the list, ask, then add
  qbfeed -                             paste or type, then press Ctrl-D
  qbfeed results.json --category linux --paused
  qbfeed ~/Downloads/*.torrent
  qbfeed links.txt --download-dir ~/isos
  qbfeed --check                       test the connection
  qbfeed web                           open the browser interface
  qbfeed tui                           open the terminal interface

password:
  set QBT_PASSWORD, or put password_command in ~/.config/qbfeed/config.toml
  (never as a flag)

exit codes:
  0    everything was added, saved, queued or already there
  1    at least one torrent or file failed, or a .torrent file was invalid
  2    usage or settings error
  3    qBittorrent could not be reached, or refused the login
  4    no torrents or file links found in the input
  70   internal error (please report it)
  130  interrupted (Ctrl-C)

guide: https://github.com/aldoruizluna/qbfeed/blob/main/docs/GUIDE.md
issues: https://github.com/aldoruizluna/qbfeed/issues
```
<!-- help:end -->

## 16. The browser interface

```bash
qbfeed web
```

This starts a small server on this computer and opens it in your browser at
`http://127.0.0.1:8765/`. It needs nothing beyond Python and uses the same settings as
the CLI (`--url`, `--username`, `--config`, the environment variables and the config
file). Press Ctrl-C in the terminal to stop it.

- **Add**: paste anything and press **Find** (⌘↵ or Ctrl+↵), press **Paste** (it reads
  the clipboard where the browser allows it), press **Try an example**, or **drop a file
  anywhere on the page** (text, JSON, CSV, RTF, Markdown, HTML or `.torrent`), which is
  read and searched straight away. **Choose files** does the same from a picker, which is
  how it works on a phone. Nothing downloads until you press **Add**. After Find the paste
  card folds away so the list has the whole width; **Edit paste** brings it back, and
  **New paste** brings it back empty; **Back to the list** folds it again without a new
  Find.
  - **The list.** Every torrent and file link is a row with a sticker and its word:
    `would add` (the dashed outline of the star that lands when it is added; `not ticked`
    when you untick it), `held`,
    `exists` (already in qBittorrent, or a file of the same name and size already in the
    download folder), `problem` or `invalid`. A file row says which folder it goes to.
    Rows that are already there when you press Find leave the list for one line under it,
    **Already there**, which opens to name them; the **Exists** chip shows them as rows,
    and the **Listed** chip counts the rows the list shows. A row you have already seen
    keeps its place even if it turns out to be there. Sizes fill in a moment after Find:
    qbfeed reads each `.torrent` link in memory (never saved) for its size and file list,
    and asks each file link for its size. A link that can't be read says why in red
    ("the server answered 404 Not Found") under a torn `problem` sticker, is unticked,
    sits under the **Problems** chip, and has **Try again**, which says when it last
    asked. A link that is gone (404 or 410) can't be ticked until Try again reads it; any
    other unreadable link can, and the Add bar says so. Long names keep their end in view and give way in the middle.
  - **Magnet sizes.** A magnet's size and files come from peers. **Get size** on its row,
    or **Get sizes for N magnets** above the list, puts each magnet into qBittorrent
    stopped until its file list arrives (qBittorrent 5 or later); its sticker turns to
    `held`. A held magnet starts when you add it, with the category, tags, save path and
    name you set, even ones changed after it was held. The ones you don't add are taken back
    out of qBittorrent when you add, find again, load another batch or close the page, or
    at once with **Take back out**. They appear on Watching only once added.
  - **Picking rows.** Tick rows one by one, Shift-click (or Shift+Space) for a range,
    use the box in the header for all or none, or press `a` for every new row and `x`
    to clear. The bar above the list sets the category or save path of every ticked
    torrent at once and adds tags to them (**Clear tags** empties them); it stays in
    place, so ticking never moves the rows, and it says when the filter hides some of the
    ticked rows. A save path set for a row shows under its category. Every
    category menu ends with **New category…**; qBittorrent creates it when the first
    torrent in it is added. Save path boxes suggest the paths you used lately and
    qBittorrent's own folders. Filter the list with the sticker chips (with counts) or by
    name (`/`), and sort by name or size from the column headers.
  - **Details** (`e`): the save path (the category's own path shows as the hint), the
    name qBittorrent shows, whether it starts or stays stopped, and **Files**, where you
    untick the files you don't want: the row then says `2 of 3 files` and its size counts
    only those. For a magnet, **Get its file list** holds it as above.
  - **Adding.** The Add bar always shows what is ticked and its size against the free
    space where it goes: qBittorrent's default folder, each other save path when
    qBittorrent runs on this computer, and the download folder for files. **Add stopped**
    shows when torrents are ticked. **Add** (⇧⌘↵ or Ctrl+Shift+↵) sends the rows one by
    one; each sticker shows the foil edge while it is placed, then lands (`added · 14:02`,
    `queued`, `failed` with the reason), one row at a time; files are marked `saved`
    when they finish.
    **Stop** (or Esc twice) is a separate button: it leaves the rest `not sent`, ticked,
    so one more press of Add sends them, and stops running downloads, which resume when
    added again. A `failed` row can be ticked and sent again too. If a row can't be sent, adding
    stops there and the reason stays on that row and in the Add bar; only a lost
    connection to qBittorrent uses the banner at the top. Rows already added are frozen.
    If web links were ignored, the list says which, and **Download the web links as
    files** finds again with `--any-file`'s rule.
  - **Esc** closes Details first, then clears the filter; while adding, pressing it twice
    stops.
  - **Compact rows** in the top bar puts each row on one line (on a computer; a phone keeps
    its cards). The choice, and the category, tags and save paths you used last, are
    remembered in this browser until Settings changes them; then every browser starts
    from Settings.
  - **On a phone** the list comes first after Find; the Add button says **Review** until
    the rows have been on screen. One line above the list holds **Tick all**, a **Show**
    menu (the chips, with counts) and the sort; the bar's category, tags and save path
    open from one link.
- **Watching**: what you added from this page, with progress, state, download and upload
  speed, time left, size and when it was added, refreshed every 2 seconds in place (the
  keyboard stays where it was). Each state has its own sticker: downloading, waiting,
  stopped, seeding, complete, problem. Filter by state with the chips (with counts), sort
  by any column from its header (again: the other way) or the menu, or filter by name. **Start**, **Stop** or **Remove** one torrent from its row, or tick
  several (Space, `a`, `x`, `j`/`k` to move, Esc to untick) and use the bar above the
  list; `p` starts or stops and Delete removes the ticked torrents, or the row you are
  on. Start or Stop is offered only when it would change something. **Remove** takes it
  out of qBittorrent at once (what it downloaded stays on disk) and offers **Undo** until
  you dismiss it or do something else; Undo adds the same torrent back as it was,
  stopped if it was stopped, with only the files you chose, and qBittorrent checks what
  is already on disk. On a phone, one line above the list holds **Tick all** and a
  **Show** menu, and the bar for the ticked torrents sits at the bottom of the screen. Files qbfeed is saving are
  listed too, with **Stop**. The list survives restarting `qbfeed web`.
- **History**: past batches from this page and from `qbfeed tui`, newest first, with
  their first names, how many were sent and how many were already there, the size sent,
  and when they were added; their stickers are always in the same order. A batch keeps
  what you gave it: the rows qBittorrent already had, and the rows you left out (unticked,
  or a link that could not be read), each with why. A filter box (`/`) narrows the list to
  batches that hold a name, leading with the names that matched. **Load again** brings a
  batch back with the category, tags and save path it was added with, and asks first only
  when rows ticked on the Add tab would be lost. **Load again**
  puts a batch back on the Add tab; **Delete** and **Forget all history** remove them.
  The history lives in `~/.local/state/qbfeed/history.jsonl`, readable only by you.
- **Settings**: the qBittorrent address, login, version, default save path and free
  space, and a **Test connection** button. **Defaults** is a form: the category, tags,
  save path and stopped state every Find starts with, and the folder for links to files.
  **Save settings** writes them to the config file (readable only by you), where the
  command line and the terminal interface read them too; with `--lan` it works from a
  phone behind the web password. A folder must be a full path to an existing folder.
  `--download-dir` and `QBFEED_DOWNLOAD_DIR` still win while they are set, and the page
  says so. The qBittorrent address and login are changed in the config file.

Press `?` for every key and what each sticker means. The page follows your system's
light or dark setting.

**Safety.** The page listens on 127.0.0.1 only. It refuses requests addressed to any
other host name and requests from other websites, and the qBittorrent password never
reaches the browser. Sources stay on the server until you press **Show source**. Text you
paste is never used to read files on this computer.

**From a phone on your network.** Set a web password once, then start with `--lan`:

```bash
qbfeed web --set-password
```

```bash
qbfeed web --lan
```

It prints the address to open on the phone, which then asks for that password (stored
in the config file as a salted hash; five wrong tries lock the login for a minute).
Traffic on the network is not encrypted unless you give a certificate with `--cert`
and `--key`. Other options: `--port`, `--no-open`, `--download-dir`.

## 17. The terminal interface

```bash
qbfeed tui
```

The same four tabs in the terminal, keyboard first. It needs the optional extra:
`pipx install --force 'qbfeed[tui] @ git+https://github.com/aldoruizluna/qbfeed'` (without
it, `qbfeed tui` says how to install it). It takes the same settings as the CLI, plus
`--download-dir` and `--no-downloads`; `qbfeed tui FILE` starts with a file loaded.
`QBFEED_THEME=light` or `dark` picks the theme at start; `ctrl+t` switches it.

**Dropping a file onto the terminal** pastes its path; when the paste is nothing but
paths to existing files, qbfeed reads those files instead (escaped spaces, quotes and
`file://` links work) and finds straight away. A path that doesn't exist stays text.

| Where | Key | What it does |
|---|---|---|
| Everywhere | `1` to `4` | switch tabs (when no text field has focus) |
| | `Tab` | move focus |
| | `ctrl+r` | reconnect to qBittorrent |
| | `ctrl+t` | switch light and dark |
| | `ctrl+q` | quit |
| Add | `ctrl+enter` (or `ctrl+j`) | find |
| | `ctrl+s` | add the ticked rows |
| | `escape` | stop a batch in progress, downloads included |
| | `ctrl+o` | download the ignored web links as files |
| | `ctrl+l` | remove the given or dropped files |
| Found list | `j` / `k` or arrows | move |
| | `space` | tick or untick |
| | `a` | tick every new row (again: untick them) |
| | `e` or `enter` | edit the row (category, tags, save path, name, paused) |
| Edit card | `ctrl+s` or `enter` | save |
| | `escape` | cancel |
| Watching | `j` / `k` | move |
| | `x` | stop the download under the cursor |
| History | `j` / `k` | move |
| | `l` | load the batch into Add |
| | `d` or `delete` | delete it |
| | `x` | forget all history (asks first) |

Files download in the background while you keep working; the History records each batch
with the final result of its downloads. Choosing files inside a torrent and starting,
stopping or removing torrents are in the browser interface only for now.

## Use it responsibly

qbfeed adds whatever torrents its input contains. Use it only for content you have the
right to download and share.
