---
version: 1
slug: "src-qbfeed-web-static-index-html"
primary_target: "src/qbfeed/web/static/index.html"
related_targets: ["src/qbfeed/tui.py"]
---

# Surface brief: qbfeed web desk (and its TUI rendition)

- Scope: `qbfeed web` (local page served by the standard library) — tabs Add, Watching, History, Settings. The TUI (`qbfeed tui`, Textual) renders the same world in a terminal.
- Mode: Operate. Desktop and phone equally (user, 2026-12-15).
- Job: paste or drop anything → see every torrent found, with what qBittorrent already has → adjust per torrent → see size against free space → add → watch.
- Constraints (user): must not look like qBittorrent or its web front ends; Add always in reach without scrolling; size and free space always visible; LAN mode opt-in with its own login.
- Open decisions: none.

## Direction contract

THESIS: The batch is checked in like returns at a library circulation desk: one list, every torrent receives its own date stamp. Refuses the category default, a dark sidebar dashboard with blue badges that reads as one more qBittorrent skin.

OWN-WORLD: Bookcloth-green desk bar (#1f4d3f) over a cool grey-green ground (#eef2ef); white work surfaces with hairline rules; categories wear catalog-card class tints (salmon, blue, green, yellow, grey); status is a rubber-stamp impression in violet stamp ink (#5b3fa0), each state its own frame: dashed would add, double added, solid slate exists, struck red failed, dotted not sent, half-frame queued. System sans for interface, mono only for sizes, hashes and paths.

STORY: The visitor pastes or drops whatever they have and sees every torrent checked in on one list, marked new, already in qBittorrent, or invalid. They untick, recategorise, retag or repath rows, watch the selected size fill a bar against free space, press Add, and see each row stamped as qBittorrent answers. Watching follows what was just added; History keeps past batches.

FIRST VIEWPORT: Desktop 1440x900: 64px green desk bar (wordmark; tabs Add, Watching, History, Settings; connection and free space at right). A 392px paste column (textarea, category/tags/save path for all, Find torrents, last batch slip) beside the found-list card: heading with count and how it was read, table (include, torrent with source line, size with ramp mark, category picker in its card tint, tags, status stamp), and an Add bar pinned to the card bottom with selected count, budget bar against free space, Add paused, and the primary "Add N torrents". Phone 390: bar collapses to wordmark and tab strip, paste card first, rows stack, Add bar fixed to the viewport bottom. Signature move: on add, each row's stamp lands in two frames (90 ms step, no easing) and reads "ADDED · 15 DEC 14:02".

FORM: Grounded direction 4 of 7 (library circulation desk), seed: bc53b58f2cbff2a7. Raises: budget bar (j-card); state by frame form (spectrum rail); two-frame steps (tabbed manual); logarithmic size ramp (star chart); j/k focus with instant detail (one at a time); category picker wears its tint (park map).

FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
