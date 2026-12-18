---
version: 1
slug: "src-qbfeed-web-static-index-html"
primary_target: "src/qbfeed/web/static/index.html"
related_targets: ["src/qbfeed/tui"]
---

# Surface brief: qbfeed web (and its TUI rendition)

- Scope: `qbfeed web` (local page served by the standard library): tabs Add, Watching, History, Settings. The TUI (`qbfeed tui`, Textual) renders the same world in a terminal where it can.
- Mode: Operate. Desktop and phone equally (user, 2026-12-15).
- Job: paste or drop anything → see every torrent and file link found, checked against qBittorrent, with sizes and file lists read in → tick, edit, choose files → see size against free space → add → watch, start, stop or remove what was added.
- Constraints (user): must not look like qBittorrent; Add always in reach; size and free space always visible; usability on par with or better than qBittorrent's own GUI (2026-12-16); LAN mode opt-in with its own login.
- Pinned look (user, 2026-12-16): "completely reimagine the colors and make the qbfeed theme basically 'unicorn rainbow road' colored, textured, and themed". Chosen rendition on the decision page: Holographic stickers.
- Open decisions: none.

## Direction contract

THESIS: A batch is a sheet of holographic unicorn stickers: everything found is a sticker on lilac backing, and adding places it with a foil shine. Refuses the category default (a grey torrent table with blue badges) and the predictable opposite (a dark neon dashboard).

OWN-WORLD: Lilac sticker-backing ground (#f7f2ff) printed with a faint tile of tiny sparkles, dots and hearts (amended at build: the first diagonal rule read as generic stripes to the detector); white glossy panels with a 2px holographic ring edge (pink #ff8fc7, butter #ffd36e, mint #8ef0c8, sky #8ccfff, lilac #c6a4ff); ink #2a2150 text, muted #544a7a; rows are white die-cut stickers with a soft 0 2px shadow; status is a foil sticker with a white die-cut border, one silhouette per state (dashed slot, star, heart, round with tick, torn in two, cloud, stub); glitter flecks only in margins. One rounded family, Nunito, self-hosted, tabular numerals. Dark: night-lilac backing (#17122d), the same foil.

STORY: The visitor pastes or drops whatever they have and sees every torrent and file as a sticker on one sheet, sizes filling in as links are read, already-there ones unticked. They filter, sort, tick in bulk, set a category for many, choose files inside a torrent (a magnet waits in qBittorrent for its list), press Add or ⇧⌘↵, and watch each sticker get placed. Watching starts, stops or removes what was added; History keeps every sheet.

FIRST VIEWPORT: Desktop 1440x900: 64px top bar in pale bar foil with ink text (owner ruling, round 3, "bolder surfaces"; it replaced the white bar with a foil underline): foil wordmark tile; tabs Add, Watching, History, Settings with the current one a white sticker with a foil rim; connection and free space at right; over the lilac sheet and its rainbow road. A 360px paste panel (textarea, Choose files, Try an example, For every torrent, Find) beside the found panel: count and how it was read, stamp-filter chips with counts, a sticker table (tick, name with source line, size with ramp, category, tags, status sticker), and the Add bar pinned to its foot (budget against free space, Add stopped, Stop when running, primary ink button with a holographic rim). Phone 390: the paste panel collapses to a slip after Find, rows stack as stickers, Add bar fixed at the bottom. Signature move: the row being placed shows a peeled corner and a foil sheen sweeping across it; when it lands its sticker settles in two short steps.

FORM: Holographic sticker sheet, my grounded list position 1, chosen on the decision page as the pick over the assigned direction (position 5, unicorn carousel), seed:08b789b48ab7c5df. Raises carried from the round: nothing disappears, a failed or stopped row keeps its torn sticker in place (ticket wallet); a status change restyles its own row in place (split-flap); the full rainbow only on the row being placed (orienteering); one type family for every label, number and heading (plate section); one row anatomy whatever the state (botanical folio); one foil gradient is the edge, the progress track and the current-tab mark (zoo map).

FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
