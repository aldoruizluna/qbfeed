# qbfeed

Paste or pipe any block of text into `qbfeed` and it adds every torrent it finds to
qBittorrent, and downloads every link to an ordinary file itself.

It reads JSON, JSON Lines, CSV/TSV, RSS/Atom, TOML, Markdown (including fenced code
blocks), HTML, RTF and plain text. In that text it recognises magnet links, `.torrent` URLs,
info hashes and local `.torrent` files, and sends them to qBittorrent's Web UI. When the
input carries options (category, tags, save path, paused), qbfeed keeps them per item.
Links to files (`.iso`, `.zip`, `.mp4`, `.pdf`, …) are saved into `~/Downloads`, or the
folder you choose with `--download-dir`, with resume and a free-space check;
`--any-file` also takes download addresses that have no file extension. See
[Links to files](docs/GUIDE.md#10-links-to-files).

```console
$ pbpaste | qbfeed --tags inbox
Found 3 torrents, read as JSON · tags=inbox
  added     Big Buck Bunny  [category=films]
  exists    Sintel  [category=films]
  queued    Debian 13 netinst  [category=linux]
            qBittorrent is still downloading the .torrent file
Summary: added 1 · queued 1 · exists 1
```

Lines appear as each torrent is sent. Ctrl-C stops the run and still lists what was and
wasn't sent. Add `-i` to see the list and answer `y` before anything is added.

Prefer a window? `qbfeed web` opens the same thing in your browser: drop a file anywhere
on the page or paste, see sizes and file lists before adding (for every magnet at once
too), tick in bulk, untick files inside a torrent, add, then start, stop or remove what
you added (with Undo) and look back at the history. `qbfeed tui` does the same in the
terminal.

It needs only the Python 3.11+ standard library. **Step-by-step guide: [docs/GUIDE.md](docs/GUIDE.md).**
The product requirements are in [docs/PRD.md](docs/PRD.md).

## Install

```bash
pipx install git+https://github.com/aldoruizluna/qbfeed
```

The terminal interface needs one extra package, [Textual](https://textual.textualize.io/):

```bash
pipx install --force 'qbfeed[tui] @ git+https://github.com/aldoruizluna/qbfeed'
```

To run from a checkout without installing: `python -m qbfeed` with `PYTHONPATH=src`.

## Set up qBittorrent

1. In qBittorrent, open **Preferences → Web UI**, tick **Web User Interface (Remote
   control)**, and set a username and password. The default port is 8080.
2. Tell qbfeed where it is. Use environment variables:

   ```bash
   export QBT_URL=http://localhost:8080 QBT_USERNAME=admin QBT_PASSWORD=…
   ```

   or `~/.config/qbfeed/config.toml` (run `chmod 600` on it):

   ```toml
   url = "http://localhost:8080"
   username = "admin"
   # password = "…"                     # or, better, read it from a keychain:
   password_command = "security find-generic-password -s qbittorrent -w"

   [defaults]                           # optional; values in the input win
   category = "inbox"
   tags = ["qbfeed"]
   # save_path = "/data/downloads"
   # paused = true
   ```

3. Check the connection:

   ```bash
   qbfeed --check
   ```

If **Bypass authentication for clients on localhost** is on, the username and password
can be left out.

## Usage

```bash
qbfeed links.json                    # any file, any supported format
pbpaste | qbfeed                     # stdin
qbfeed -                             # paste or type, then press Ctrl-D
qbfeed -i --clipboard                # show the list, ask, then add
qbfeed ~/Downloads/*.torrent         # upload .torrent files
qbfeed -n notes.md                   # preview; marks what qBittorrent already has
qbfeed --offline notes.md            # preview without contacting qBittorrent
qbfeed --category linux --tags iso --save-path /data/isos list.csv
qbfeed --paused --json feed.xml      # one JSON object, for scripts
```

### What it recognises

| Input | Torrents found | Options kept per item |
|---|---|---|
| JSON / JSON Lines / TOML | every object with a magnet, hash, `.torrent` URL or download URL; lists of links | `category`, `tags`, `save_path`, `paused`, `rename`, inherited from parent objects |
| CSV / TSV | rows, when the header has a `magnet`/`hash`/`url`/`torrent`/`download_url` column | same columns as JSON |
| RSS / Atom | `magnetURI`, `infoHash`, BitTorrent enclosures | title as display name |
| Markdown | fenced code blocks are parsed by format, the rest as text | from the blocks |
| HTML / plain text | magnets, `.torrent` URLs, labelled or line-alone info hashes, existing `.torrent` paths | — |

Indexer output from Jackett and Prowlarr works as-is. When one record has a magnet, an
info hash and a download link for the same torrent, it is added once. To protect your
private tracker passkeys, human output hides URL query strings.

Some sources use plain `link`/`url` fields that point at downloads. qbfeed accepts those
only in records that look like indexer results (they have `seeders`, `peers`, `tracker`,
…). Pass `--any-url` to accept every `http(s)` URL instead.

### Browser and terminal

```bash
qbfeed web                 # opens http://127.0.0.1:8765/ in your browser
qbfeed web --lan           # also on your network, behind a web password (qbfeed web --set-password)
qbfeed tui                 # the same desk in the terminal (needs the tui extra)
```

Both show every torrent before anything is added, let you tick and edit each one (category
from qBittorrent's list, tags, save path, paused, name), keep the selected size against
free space in view, stamp each row as qBittorrent answers, follow the added torrents'
progress, and keep a local history of batches. See [GUIDE §16–17](docs/GUIDE.md#16-the-browser-interface).

### Exit codes

| Code | Meaning |
|---|---|
| 0 | everything was added, saved, queued or already there |
| 1 | at least one torrent or file failed, or a `.torrent` file was invalid |
| 2 | usage or settings error |
| 3 | qBittorrent unreachable, or login refused |
| 4 | no torrents or file links found in the input |
| 70 | internal error (please report it) |
| 130 | interrupted with Ctrl-C |

## Development

```bash
python -m unittest -v      # no network needed: tests run against a fake qBittorrent
ruff check . && ruff format --check .
```

The fake server speaks both styles of the `torrents/add` reply: the legacy `Ok.`/`Fails.`
and the JSON reply of WebAPI 2.14+.

## Responsible use

qbfeed adds whatever torrents its input contains. Use it only for content you have the
right to download and share.

## License

MIT
