# qbfeed

Paste or pipe any block of text into `qbfeed` and it adds every torrent it finds to
qBittorrent.

It reads JSON, JSON Lines, CSV/TSV, RSS/Atom, TOML, Markdown (including fenced code
blocks), HTML and plain text. In that text it recognises magnet links, `.torrent` URLs,
info hashes and local `.torrent` files, and sends them to qBittorrent's Web UI. When the
input carries options (category, tags, save path, paused), qbfeed keeps them per item.

```console
$ pbpaste | qbfeed --tags inbox
Found 3 torrents (json)
  added     Ubuntu 24.04 Desktop  [category=linux tags=inbox,iso]
  exists    debian-12.8.0-amd64-netinst.iso  [tags=inbox]
  queued    https://releases.example.org/fedora-41.torrent  [tags=inbox]
Summary: 1 added, 1 queued, 1 already present
```

It needs only the Python 3.11+ standard library. The product requirements are in
[docs/PRD.md](docs/PRD.md).

## Install

```bash
pipx install git+https://github.com/aldoruizluna/qbfeed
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
qbfeed --clipboard                   # read the clipboard directly
qbfeed ~/Downloads/*.torrent         # upload .torrent files
qbfeed -n notes.md                   # dry run: show what would be added, no network
qbfeed --category linux --tags iso --save-path /data/isos list.csv
qbfeed --paused --json feed.xml      # machine-readable result for scripts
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

### Exit codes

| Code | Meaning |
|---|---|
| 0 | every torrent was added, queued or already present |
| 1 | at least one torrent failed |
| 2 | usage error, or no torrents found |
| 3 | qBittorrent unreachable, or login refused |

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
