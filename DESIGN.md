---
name: qbfeed
description: Paste anything with links in it, see every torrent as a sticker on one sheet, add them to qBittorrent.
colors:
  pink: "#ff8fc7"
  butter: "#ffd36e"
  mint: "#8ef0c8"
  sky: "#8ccfff"
  lilac: "#c6a4ff"
  ground: "#f7f2ff"
  panel: "#ffffff"
  panel-2: "#fbf8ff"
  sheet: "#f3edff"
  ink: "#2a2150"
  mute: "#544a7a"
  hint: "#655c8a"
  line: "#e6ddf7"
  edge: "#8f82b8"
  focus: "#6d4ad6"
  wash: "#efe7ff"
  bad: "#9b1c4f"
  bad-wash: "#ffe8f1"
  warn: "#7a4d00"
  good: "#1d6b4f"
  on-ink: "#ffffff"
  tint-none: "#f1ecfa"
  tint-1: "#ffe0ef"
  tint-2: "#fff0c8"
  tint-3: "#d8f8ea"
  tint-4: "#ddf0ff"
  tint-5: "#ece2ff"
  tint-6: "#ffe6d6"
  night-ground: "#17122d"
  night-panel: "#221b3d"
  night-panel-2: "#1d1736"
  night-sheet: "#1a1432"
  night-ink: "#f3eeff"
  night-mute: "#c6bce8"
  night-hint: "#b4a9d8"
  night-line: "#3a3060"
  night-edge: "#8a7cc0"
  night-focus: "#c6a4ff"
  night-wash: "#2f2652"
  night-bad: "#ff9cc2"
  night-bad-wash: "#3d1a2f"
  night-warn: "#ffd36e"
  night-good: "#8ef0c8"
  night-on-ink: "#17122d"
  night-tint-none: "#2b2349"
  night-tint-1: "#4a2440"
  night-tint-2: "#45391c"
  night-tint-3: "#1d4338"
  night-tint-4: "#1d3a52"
  night-tint-5: "#352a5c"
  night-tint-6: "#4a2f22"
typography:
  brand:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "21px"
    fontWeight: 800
    letterSpacing: "-0.01em"
  heading-1:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "22px"
    fontWeight: 800
    lineHeight: 1.25
    letterSpacing: "-0.01em"
  heading-2:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "20px"
    fontWeight: 800
    lineHeight: 1.25
    letterSpacing: "-0.01em"
  heading-3:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    lineHeight: 1.25
  body:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
  row-name:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    lineHeight: 1.45
  button:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "14px"
    fontWeight: 700
  label:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "13px"
    fontWeight: 700
  stamp:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "12px"
    fontWeight: 800
    lineHeight: 1.1
    letterSpacing: "0.06em"
  numeric:
    fontFamily: "Nunito, ui-rounded, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "13px"
    fontWeight: 700
    fontFeature: "\"tnum\" 1"
  mono:
    fontFamily: "ui-monospace, SF Mono, Menlo, Consolas, monospace"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  xs: "7px"
  sm: "10px"
  md: "12px"
  lg: "14px"
  xl: "16px"
  panel: "20px"
  veil: "24px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  panel: "22px"
  xl: "24px"
  bar: "64px"
  bar-phone: "56px"
components:
  button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "40px"
  button-small:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 12px"
    height: "32px"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    typography: "{typography.button}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "40px"
  button-add:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
    rounded: "{rounded.lg}"
    padding: "0 22px"
    height: "48px"
  button-find:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    height: "46px"
  button-danger:
    backgroundColor: "{colors.bad}"
    textColor: "{colors.panel}"
    rounded: "{rounded.md}"
    height: "40px"
  chip:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "30px"
  chip-on:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.on-ink}"
  file-chip:
    backgroundColor: "{colors.wash}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    height: "30px"
  input:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "8px 12px"
    height: "40px"
  panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "22px 24px"
  sticker-row:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.row-name}"
    rounded: "{rounded.md}"
    padding: "10px 12px"
  sticker-row-hover:
    backgroundColor: "{colors.panel-2}"
  sticker-row-focus:
    backgroundColor: "{colors.wash}"
  status-stamp:
    textColor: "{colors.ink}"
    typography: "{typography.stamp}"
    size: "26px"
  category-pill:
    backgroundColor: "{colors.tint-none}"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.pill}"
    height: "34px"
  count-badge:
    backgroundColor: "{colors.wash}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 7px"
  kbd:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.mute}"
    rounded: "{rounded.xs}"
    padding: "1px 6px"
  addbar:
    backgroundColor: "{colors.panel}"
    padding: "14px 24px 16px"
  top-bar:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    height: "{spacing.bar}"
---

# Design System: qbfeed

## Overview

**Creative North Star: "The Holographic Sticker Sheet"**

A batch is a sheet of holographic unicorn stickers. Everything qbfeed finds in the pasted text becomes a white die-cut sticker on lilac backing paper, and adding a batch places each sticker with a foil shine. The world is the owner's pinned "unicorn rainbow road" look, rendered as stickers rather than as neon: pastel foil is a material with an edge, a sheen and a peel, not a background wash.

The foil is one five-hue gradient (pink, butter, mint, sky, lilac) and it is spent narrowly: as the 2px ring around every panel and dialog, the underline of the current tab, the size ramp, the budget and progress fills, the status marks, and, at full strength, only on the row being placed. Everything that carries words is ink on white gloss, so the sheet stays calm and legible at operating density. The same foil runs unchanged on the night-lilac backing in dark mode.

The world refuses the category default (a grey torrent table with blue badges, anything that reads as qBittorrent) and the predictable opposite (a dark neon dashboard). It is independent of qBittorrent's identity by construction.

**Key Characteristics:**
- Lilac backing sheet with a faint printed field of stars, dots and hearts; glitter flecks only in the page margins.
- White glossy panels with a 2px holographic ring edge and a soft lift.
- Every found item is a die-cut sticker row with the same anatomy whatever its state.
- Status is a foil sticker with a white die-cut border, one silhouette per state, always beside its word.
- One rounded family, Nunito, for every label, number and heading; tabular numerals.
- The full rainbow appears on one row at a time: the one being sent.

## Colors

Pastel foil hues as edge and mark, ink violet for every word, lilac paper underneath.

### Primary
- **Ink Violet** (#2a2150; night #f3eeff): all text, the primary and Add buttons' fill, the selected chip. The one strong colour on the page.
- **Holographic Foil** (pink #ff8fc7, butter #ffd36e, mint #8ef0c8, sky #8ccfff, lilac #c6a4ff): composed as a 110deg linear gradient (`--foil`) for underlines, ramps, fills and the sending edge, and as a conic ring from 210deg (`--ring`) for panel, dialog and primary-button rims. The same five hues and stops (0, 28%, 52%, 76%, 100%) fill the status marks through the shared `#foil` SVG gradient and the app icon.

### Neutral
- **Sticker Backing** (#f7f2ff; night #17122d): the page ground, printed with the `--print` pattern of stars, dots and hearts at 16% (night 10%) lilac.
- **Gloss White** (#ffffff; night #221b3d): panels, sticker rows, inputs, the top bar and the Add bar.
- **Pearl** (#fbf8ff; night #1d1736): the textarea, row hover, row details and History cards.
- **Sheet Lilac** (#f3edff; night #1a1432): the sticker-sheet band inside the found panel, under the same print.
- **Lilac Wash** (#efe7ff; night #2f2652): the focused row, the bulk bar, counts, file chips and file-picker hover.
- **Muted Violet** (#544a7a; night #c6bce8) and **Hint Violet** (#655c8a; night #b4a9d8): secondary text and placeholders.
- **Hairline** (#e6ddf7; night #3a3060) for row and section borders; **Die Edge** (#8f82b8; night #8a7cc0) for control borders.
- **Focus Violet** (#6d4ad6; night #c6a4ff): the 3px focus outline, caret, checkbox accent and the drop veil's dashed border.

### Status
- **Bad** (#9b1c4f on Bad Wash #ffe8f1; night #ff9cc2 on #3d1a2f): failed and invalid words, the banner, notices, destructive buttons.
- **Warn** (#7a4d00; night #ffd36e): the not-sent stub and stopped downloads.
- **Good** (#1d6b4f; night #8ef0c8): confirmation notes.
- **Category Tints** (tint-none #f1ecfa and tint-1 to tint-6: blush, cream, mint, sky, lavender, peach, each with a night value): the background of a category pill, chosen by a stable hash of the category name so one category keeps one tint everywhere.

### Named Rules
**The One Foil Rule.** There is one foil: five hues, one order, one set of stops. It is the panel ring, the tab underline, the size ramp, the budget and progress fill, the status marks and the sending edge. Never add a sixth hue, re-order the stops, or introduce a second gradient.

**The Ink Carries Words Rule.** Text is ink, muted or hint violet, or a status colour, never a foil hue on white. The pastels are for edges, marks and fills only.

**The Rainbow On One Row Rule.** The full foil edge and sheen belong to the row being sent, and to no other row at the same time.

## Typography

**Body, Heading and Label Font:** Nunito (variable 400 to 800, self-hosted under the SIL OFL as latin and latin-ext woff2), falling back to ui-rounded and system-ui. Its rounded terminals match the die-cut stickers; weight, not a second face, makes hierarchy.

**Mono:** the system monospace stack, only for raw text the user brings: the paste textarea, a row's source link, and the save path field.

### Hierarchy
- **Brand** (800, 21px, -0.01em; 19px on phones): the wordmark beside the foil tile icon.
- **Heading 1** (800, 22px, 1.25, -0.01em): the login card title only.
- **Heading 2** (800, 20px, 1.25, -0.01em): panel and dialog titles ("Paste anything with links in it", "Found 3 torrents").
- **Heading 3** (800, 15px): settings sections and dialog sub-heads.
- **Body** (400, 15px, 1.45; 16px under 860px): everything else.
- **Row Name** (800, body size, clamped to two lines): the name on a sticker row.
- **Button** (700, 14px; 15px on Add and Find): buttons, category pills, tab links.
- **Label** (700, 13px): form labels, chips, link buttons, row meta; hints and meta at 400 in muted or hint violet.
- **Stamp** (800, 12px, 1.1, 0.06em, uppercase): the word on a status sticker. Used only there.
- **Numeric** (700, 13px, tabular numerals): sizes, percentages, counts and budget figures. All numbers use tabular figures.

### Named Rules
**The One Rounded Voice Rule.** Every label, number and heading is Nunito. Monospace is reserved for text the user pasted or a path they type; it never labels the interface.

## Layout

The desktop frame is a max-width 1680px column under a sticky 64px top bar (white, hairline bottom border). The Add view is a two-column grid: a 360px paste panel (320px under 1180px), sticky at the bar height plus 16px, beside the found panel, with a 24px gap. The found panel fills the viewport height (100vh minus the bar and 40px) and is a column of head, scrolling sticker sheet and pinned Add bar.

Panels pad 22px to 24px; the sticker sheet is an edge-to-edge band of the panel (sheet lilac under the print) rather than a box inside it, padded 4px 22px 12px. Sticker rows sit in a separated table with 8px between rows and fixed columns (tick 46px, size 118px, category 156px, tags 150px, status 236px). Spacing steps are 6, 8, 12, 16 and 24px.

Under 1180px the tags column folds into each row's details and the details grid drops from three columns to two.

**Phones (860px and below):** the bar shortens to 56px and stops being sticky; tabs become a full-width 44px scrolling row. The view becomes one column. After Find, the paste panel collapses to a one-line slip with an Edit button. Each sticker row becomes a 14px-radius card in a three-area grid (tick column; name; size and status; category). The Add bar is fixed to the bottom with the safe-area inset, laid out as budget above, then Add stopped, Stop and Add; main keeps 140px of bottom padding so the last sticker clears it, and the bar is hidden until there is a batch. Body type rises to 16px, checkboxes to 24px, links to a 32px target, and keyboard hints are hidden on devices without hover.

## Elevation & Depth

Depth is physical and shallow: paper on paper. Panels lift off the backing; stickers sit on the sheet with a contact shadow; marks have a die-cut drop shadow. Nothing floats far.

**Shadow Vocabulary:**
- **Lift** (`0 2px 0 rgba(42,33,80,0.06), 0 12px 26px -16px rgba(42,33,80,0.3)`; night `0 2px 0 rgba(0,0,0,0.25), 0 14px 28px -16px rgba(0,0,0,0.7)`): panels, dialogs, the skip link.
- **Shadow** (`0 1px 0 rgba(42,33,80,0.05), 0 2px 4px -1px rgba(42,33,80,0.16)`; night darker): button hover and History batch cards.
- **Sticker contact** (`0 2px 3px -2px rgba(42,33,80,0.28)`): every sticker row on the sheet.
- **Die-cut** (`drop-shadow(0 1px 1.4px rgba(42,33,80,0.4))`): filled status marks; the brand tile uses `drop-shadow(0 1px 1.5px rgba(42,33,80,0.3))`.
- **Peel** (`drop-shadow(-2px 2px 2px rgba(42,33,80,0.28))`): the lifted corner on the sending row.
- **Phone Add bar** (`0 -8px 24px -12px rgba(42,33,80,0.35)`): the fixed bar casting upward.

### Named Rules
**The Paper Depth Rule.** Shadows are short and violet-tinted (ink at low alpha, black in dark). A panel lifts at most the Lift shadow; there are no floating cards and no glow.

## Shapes

Everything is rounded, from the 7px key cap to the 999px pill, and the corner grows with the object: 10px small controls, 12px buttons, inputs and sticker rows, 14px the Add and Find buttons and phone cards, 16px fieldsets, banners and History cards, 20px panels and dialogs, 24px the drop veil. Borders are 1.5px on controls and chips, 1px hairlines on rows, 2px foil on panel rims.

**Status sticker silhouettes** (16-unit viewBox, foil-filled with a 2.1 white stroke painted under the fill, so every mark has a white die-cut border):
- **Would add:** a rounded square drawn open, a dashed outline slot (nothing placed yet).
- **Added:** a five-point star.
- **Saved:** a heart.
- **Exists:** a round sticker with its tick cut out.
- **Queued:** a cloud.
- **Sending:** a small dot, pulsing.
- **Downloading:** a down arrow.
- **Failed:** a sticker torn in two.
- **Invalid:** a stub with a zigzag torn foot, filled with Bad Wash and stroked in Bad.
- **Not sent:** a ticket stub with notched sides, drawn open with a dashed Warn outline.

### Named Rules
**The One Silhouette Per State Rule.** Each state has its own shape, and the shape always travels with its word. Colour is never the only carrier.

**The Nothing Disappears Rule.** A row keeps one anatomy whatever its state. A status change restyles its own row in place; a failed or stopped row keeps its torn sticker where it was.

## Components

### Panels and dialogs
A glossy card with a holographic rim. White fill on the padding box over the conic foil ring on a 2px transparent border, 20px radius, the Lift shadow. Dialogs share the same treatment (24px padding, max 620px) over a 45% night-lilac backdrop.

### Buttons
Soft sticker buttons. Quiet buttons are white with a 1.5px die-edge border, 12px radius, 40px tall, 700 weight; on hover they rise 1px with the Shadow, on press they settle back with no shadow; disabled is 50% opacity. Small buttons are 32px with a 10px radius. **Primary** buttons are ink-filled with the foil ring as a 2px rim and white text; inline key caps sit in translucent white. **Add** is the primary at 48px (46px on phones), 14px radius, 0 22px padding; while a batch is sending it stays fully opaque as the live readout ("2 of 3"), not a disabled control. **Find** is white with a 2px ink border, 46px, 14px radius. **Danger** is Bad-filled; quiet danger is white with Bad text and border. **Link** buttons are 700, 13px, underlined at 1.5px, the underline turning focus violet on hover.

### Chips
Pill filters with counts. 30px pills, 1.5px hairline border, 700 13px; the count sits in muted violet. Selected is ink-filled with white text. Hover darkens the border to die edge.

### Status stamps
The foil sticker mark (26px in the table, 22px in Watching, 20px in History summaries) followed by its word in the Stamp style. Failed and invalid words are Bad, not sent is Warn. Added and saved carry the time they landed ("ADDED · 02:33 AM").

### Sticker rows
White die-cut stickers on the sheet: 12px radius, hairline border, sticker-contact shadow, 10px 12px cells. Hover goes to Pearl; keyboard focus goes to Lilac Wash with a focus-violet border. Unticked rows mute the name. Rows that cannot be edited show a small hairline dot in place of the checkbox. The name is Row Name weight over a meta line (kind, line number, Details, Show source) and, when shown, the source link in mono. Size carries a foil ramp, 6px tall, whose width grows logarithmically from 4px at 1 MiB to 56px at 100 GiB. Category is a pill tinted by its stable category tint; tags are a borderless dashed field that reveals its border on row hover or focus.

### The Add bar
Always in reach at the foot of the found panel: the budget sentence (selected size against free space, ink bold figures, Bad when over) above a 6px track whose fill is the foil (butter when near, Bad when over), then Add stopped, Stop while running, and Add.

### Inputs and the file picker
Inputs and selects are white with a 1.5px die-edge border, 12px radius, 40px min height; selects draw their own chevron. Filter and list-tool selects are 34px pills. The paste textarea is Pearl, mono 13px/1.6, 220px tall. **Choose files** is a quiet button wrapping a visually hidden file input. Chosen files appear as Lilac Wash pill chips with a round remove button. A torrent's file picker is a 14px-radius hairline box of checkbox rows (name with its folder in hint violet, tabular size), each hovering to Lilac Wash; a magnet still waiting for its list shows a dashed die-edge box with a spinner.

### Top bar and tabs
White 64px bar: the foil tile icon and wordmark, tabs at 700 in muted violet, the current tab in ink with a 4px foil underline rounded on top, and the connection status at right (a 9px dot, host and free space). A Watching count rides in a Lilac Wash badge.

### Signature: the sticker being placed
The row with `tr.row.sending` shows the whole world at once. Its border turns to a 3px foil edge (the foil gradient on the border box under a white padding box); a translucent pink-butter-mint-sky band at about 40% alpha sweeps across it at 105deg, 300% wide, every 1.4s; and its top-right corner peels: a 30px triangle split at 225deg into the backing colour and the pale pastel back of the sticker (#fff3fa, #eaf9ff, #f1e8ff), lifted with the Peel shadow. On phones the edge and the peel move to the card itself. Its status mark is the pulsing sending dot. When the result arrives, the row restyles in place and its new sticker **settles in two short steps**: from 1.35 scale and -14deg to rest over 220ms in `steps(2, end)`, a slap-down rather than a glide.

## Do's and Don'ts

### Do:
- **Do** keep the five foil hues in one order (pink, butter, mint, sky, lilac) and use the shared `--foil`, `--ring` and `#foil` sources for every rim, ramp, fill and mark.
- **Do** give every panel and dialog the 2px foil ring over white with the Lift shadow and a 20px radius.
- **Do** put every status in its sticker silhouette beside its word, using the shapes in this file; a new state gets a new silhouette.
- **Do** keep text in ink, muted or hint violet, with Bad, Warn and Good for status words only.
- **Do** use Nunito for every interface word and tabular numerals for every number.
- **Do** restyle a row in place when its state changes and keep failed and not-sent rows on the sheet.
- **Do** keep glitter flecks in the outer margins of the page, never behind text.
- **Do** keep Add reachable: pinned to the found panel on desktop, fixed to the bottom with the safe-area inset on phones.
- **Do** honour reduced motion: animations collapse to a single 1ms frame and the sending sheen stops; the foil edge and peel stay as the still signal.

### Don't:
- **Don't** make anything look like qBittorrent: no grey torrent table, no blue status badges, no use of its logo or identity.
- **Don't** turn the world into a dark neon dashboard; dark mode is night-lilac paper with the same pastel foil.
- **Don't** set text in a foil pastel on white, or fill a text-bearing surface opaquely with the foil.
- **Don't** show the full foil edge and sheen on more than the one row being sent.
- **Don't** add a second display face or use monospace for interface labels.
- **Don't** remove, hide or reorder a row because it failed or was stopped.
- **Don't** use colour alone for state; the word and the silhouette always come with it.
