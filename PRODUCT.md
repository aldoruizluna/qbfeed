# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary:** a person who runs qBittorrent, on their own computer or on a home server or
  seedbox, and collects torrent links from many places. Those places include indexer
  results (Jackett, Prowlarr), RSS feeds, spreadsheets, Markdown notes, chat messages and
  web pages. Their job is to get a pile of links into qBittorrent correctly, with the
  right category, tags and folder, without copying each link by hand.
- **Where they are:** at a desktop terminal (CLI or TUI), in a browser tab beside
  qBittorrent (web GUI), or on a phone on the same home network, pasting from a chat app
  (web GUI in network mode).
- **Who installs it:** anyone, from the public GitHub repository. The maintainer uses it
  daily on macOS with qBittorrent 5.2.

## Product Purpose

qbfeed turns any block of text into downloads. It finds every torrent in the text, and
every link to an ordinary file, and shows exactly what will happen: new, already there,
or invalid. Torrents go to qBittorrent; files are saved by qbfeed into a download folder. You
choose what to add and how to file it, and then it adds those torrents. The CLI, the TUI
and the web GUI share one engine and use the same words for every state.

Success means paste → see → add, with no surprises:

- nothing is added that the user did not see first;
- nothing already in qBittorrent is sent twice;
- every failure says why and what to do.

## Positioning

- **Any shape of text.** qbfeed reads any structure (JSON, CSV, feeds, Markdown, HTML,
  prose) rather than a single format. It keeps per-torrent options written in the input,
  and checks duplicates against the live qBittorrent before adding.
- **qBittorrent stays the torrent manager.** qbfeed feeds it and watches what it fed.
  The TUI and web GUI are front ends to qbfeed's engine, not another torrent client.
- **Files are a side door, not a download manager.** A direct file link is saved once,
  with resume, a free-space check and a refusal of web pages; no mirrors, segments or
  schedules.

## Operating Context

- **qBittorrent:** 4.1+ with its Web UI enabled. It is usually local and bound to
  127.0.0.1; sometimes it runs on another machine and is reached over HTTPS.
- **Input sources:** indexer JSON, RSS/Atom files, CSV exports, notes and chat text, and
  local `.torrent` files.
- **Desktops:** macOS, Linux and Windows terminals; a modern browser on desktop and phone.
- **Usage:** sessions are short and frequent. Paste a batch, review it, add it, glance at
  progress, leave.

## Capabilities and Constraints

- **Engine (shared):**
  - format detection
  - per-torrent options from the input (category, tags, save path, paused, rename)
  - de-duplication within the input and against qBittorrent
  - adding with per-torrent results
  - statuses: `would add`, `added`, `saved`, `queued`, `exists`, `failed`, `not sent`
  - direct downloads of file links into the download folder
- **CLI (shipped, v0.2):** preview (`-n`, `--offline`), confirm (`-i`), `--json`, stable
  exit codes.
- **TUI and web GUI (shipped, v0.2):**
  - paste, drop or upload input
  - preview with a checkbox per torrent
  - edit category, tags, save path and paused per torrent
  - pick from qBittorrent's existing categories and tags, and see free disk space and
    default save path
  - add, showing each torrent's result as it happens
  - watch the torrents just added (progress, speed, state) until they finish
  - a local history of past batches: what was given, what was added, what failed
- **Stack (delegated, confirmed):**
  - The core stays Python standard library only.
  - The web GUI is served by the standard library (`qbfeed web`): static HTML, CSS and
    plain JavaScript shipped in the package, no build step.
  - The TUI uses Textual as an optional extra (`qbfeed[tui]`, `qbfeed tui`).
- **Network reach:** the web GUI listens on 127.0.0.1 by default. Listening on the home
  network is opt-in and requires its own web login. The qBittorrent password never
  reaches the browser.
- **Privacy:** URL query strings, which can hold private tracker passkeys, are hidden
  unless the user asks to see a source. History is stored locally, readable only by the
  user, and can be cleared.
- **Not in scope:** searching indexers, saving `.torrent` files to disk (links are read in
  memory only, for size and file lists), and managing torrents beyond the ones it added:
  for those it offers start, stop, remove with files kept, and choosing their files before
  they start (owner rulings, 2026-12-16); no move, delete-with-files or priority controls.
- **Terminology:**
  - torrent, magnet link, `.torrent` link, info hash, batch
  - category and tags, written as qBittorrent writes them
  - "save path", not "download folder", in settings

## Brand Commitments

- The name is **qbfeed**, always lowercase.
- **The look (owner, 2026-12-16):** "unicorn rainbow road" colored, textured and themed.
  The web GUI renders it as a sheet of holographic unicorn stickers (lilac printed
  backing, foil-ringed panels, one foil sticker silhouette per state), chosen on the
  decision page. Usability stays on par with or better than qBittorrent's own GUI, and the
  look never costs a state its shape-plus-word reading.
- Voice: plain, specific and calm. Say what happened and what to do next, with no
  marketing words.
- qbfeed is independent of qBittorrent. It never uses qBittorrent's logo, icon or visual
  identity, and never presents itself as qBittorrent.
- Responsible use: qbfeed adds only what its input contains, and the docs ask users to
  download only content they have the right to.

## Evidence on Hand

- Legal test torrents used in docs and demos:
  - Blender Foundation films under Creative Commons: Big Buck Bunny `dd8255ec…`, Sintel
    `08ada5a7…`
  - Debian's official netinst `.torrent`
- Real CLI output captured against qBittorrent 5.2.3 (`docs/GUIDE.md`).
- There are no logos, screenshots, user quotes or usage numbers; none are to be invented.

## Product Principles

1. **Show before doing.** Every surface previews what will change in qBittorrent before
   it changes anything.
2. **The input is the user's.** Keep the options it carries. Never guess a category or
   rename a torrent unless asked.
3. **qBittorrent manages; qbfeed feeds.** Watch what was added, and leave everything else
   to qBittorrent.
4. **Safe by default.** Loopback only, passkeys hidden, credentials never in the browser,
   and network mode only by choice with its own login.
5. **One engine, one vocabulary.** The CLI, TUI and web GUI say the same thing about the
   same torrent.

## Accessibility & Inclusion

- **Web GUI:** WCAG 2.2 AA. It is fully usable by keyboard, works with a screen reader,
  and works at phone widths.
- **TUI:** fully keyboard-driven, with mouse optional.
- **Status:** always shown as a word. Colour is never the only carrier, and `NO_COLOR` is
  honoured.
