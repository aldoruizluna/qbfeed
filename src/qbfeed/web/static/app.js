"use strict";
/* qbfeed web. No framework: state, a safe element helper, one renderer per view. Every
   piece of text that came from pasted input is set as text, never parsed as HTML.
   Styles are set through the CSSOM (never a style attribute), as the page's CSP requires.
   Re-renders keep the keyboard where it was: controls carry a data-k key, rows a data-id. */

const TOKEN = document.querySelector('meta[name="qbfeed-token"]').content;
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const NARROW = window.matchMedia("(max-width: 860px)");
const GUIDE = "https://github.com/aldoruizluna/qbfeed/blob/main/docs/GUIDE.md#16-the-browser-interface";
const TINTS = ["--t-1", "--t-2", "--t-3", "--t-4", "--t-5", "--t-6"];
const SVG = "http://www.w3.org/2000/svg";
const SENDING_AT_LEAST = 900; // ms the sticker being placed stays in view, so the eye can follow it
const LABELS = {
  would_add: "Would add", held: "Held", added: "Added", saved: "Saved", queued: "Queued", exists: "Exists",
  failed: "Failed", invalid: "Invalid", not_sent: "Not sent", sending: "Sending", downloading: "Downloading",
  problem: "Problem", unticked: "Not ticked", reading: "Reading",
};
const MEANING = {
  would_add: "Not added yet. Ticked rows are added when you press Add.",
  held: "Waiting in qBittorrent, stopped, so its size and files can be read. It starts when you add it, and is taken back out if you don't.",
  added: "qBittorrent accepted it.",
  saved: "qbfeed downloaded the file into your download folder.",
  queued: "Accepted, but qBittorrent is still getting its details.",
  exists: "Already in qBittorrent, or already in the download folder. Nothing was sent.",
  failed: "Refused, or the file could not be downloaded. The reason is under it.",
  invalid: "Not a torrent. Nothing can be done with it.",
  not_sent: "Stopped before it was sent. Add it again to send it.",
  sending: "Being sent right now.",
  downloading: "qbfeed is downloading it.",
  problem: "This link couldn't be read; the reason is under it. Try again reads it again. Ticked, it is still sent as it is.",
  unticked: "Not ticked: it stays out when you press Add. Tick it to add it.",
  reading: "Reading the link again.",
};
// One silhouette per state, so a state reads by its shape as well as its word and colour.
const SHAPES = {
  // the dashed outline of the star that lands when it is added: nothing placed yet
  would_add: "M8 1.2l2 4.2 4.6.6-3.4 3.2.9 4.6L8 11.6l-4.1 2.2.9-4.6L1.4 6l4.6-.6z",
  // a bookmark: set aside, not placed yet
  held: "M4.2 1.6h7.6a1.2 1.2 0 0 1 1.2 1.2v11.6L8 11.2l-5 3.2V2.8a1.2 1.2 0 0 1 1.2-1.2z",
  added: "M8 1.2l2 4.2 4.6.6-3.4 3.2.9 4.6L8 11.6l-4.1 2.2.9-4.6L1.4 6l4.6-.6z",
  saved: "M8 14.2s-5.8-3.5-5.8-7.5C2.2 4.4 3.9 2.8 5.9 2.8c.9 0 1.7.4 2.1 1.1.4-.7 1.2-1.1 2.1-1.1 2 0 3.7 1.6 3.7 3.9 0 4-5.8 7.5-5.8 7.5z",
  // a round sticker with its tick cut out
  exists: "M8 1.4a6.6 6.6 0 1 0 0 13.2A6.6 6.6 0 0 0 8 1.4zM4.8 8.2l1.1-1.1 1.6 1.6 3.5-3.6 1.1 1.1-4.6 4.7z",
  // torn in two
  failed: "M1.6 3h5.7l-1 2.4 1.4 2.1-1.4 2.4 1.2 2.1-.6 2.4H1.6zM9.6 2.4h4.9v10.9H9.5l.8-2.4-1.3-2 1.4-2.5-1.5-2.1z",
  invalid: "M2 2.5h12v6.8l-2 1.6-2-1.6-2 1.6-2-1.6-2 1.6-2-1.6z",
  queued: "M4.6 12.9h7.1a2.8 2.8 0 0 0 .3-5.6 3.8 3.8 0 0 0-7.2-1 3.3 3.3 0 0 0-.2 6.6z",
  // a ticket stub with notched sides
  not_sent: "M1.8 4h12.4v2.1a1.9 1.9 0 0 0 0 3.8V12H1.8V9.9a1.9 1.9 0 0 0 0-3.8z",
  sending: "M8 4.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7z",
  downloading: "M7 2h2v7.2l2.6-2.6 1.4 1.4L8 13 3 8l1.4-1.4L7 9.2z",
  // Watching only: giving back, finished, held still
  seeding: "M7 13h2V5.8l2.6 2.6L13 7 8 2 3 7l1.4 1.4L7 5.8z",
  complete: "M8 1.3l6.2 6.7L8 14.7 1.8 8z",
  stopped: "M3.4 2.4h3.4v11.2H3.4zM9.2 2.4h3.4v11.2H9.2z",
};
SHAPES.problem = SHAPES.failed; // can't be read yet: torn, like a refusal
// Left out: an empty round slot, unlike the star-shaped slot of a row that will be added.
SHAPES.unticked = "M8 2.2a5.8 5.8 0 1 1 0 11.6A5.8 5.8 0 0 1 8 2.2z";
SHAPES.reading = "M4 1.8h8v2.6L9.3 8 12 11.6v2.6H4v-2.6L6.7 8 4 4.4z"; // an hourglass: being read again
const OPEN_FRAME = new Set(["would_add", "not_sent", "unticked"]); // drawn as an outline, not a sticker
const STAMP_ORDER = ["added", "queued", "saved", "downloading", "exists", "held", "would_add", "not_sent", "failed", "invalid"];
const CHIPS = [
  ["all", "Listed", null],
  ["would_add", "Would add", ["would_add", "held"]],
  ["sent", "Added", ["added", "queued", "sending"]],
  ["saved", "Saved", ["saved", "downloading"]],
  ["exists", "Exists", ["exists"]],
  ["problems", "Problems", ["failed", "invalid", "not_sent"]],
];
const WATCH_CHIPS = [["all", "All"], ["active", "Downloading"], ["waiting", "Waiting"], ["stopped", "Stopped"], ["done", "Done"], ["problem", "Problems"]];
const EXAMPLE = [
  "Free films from the Blender Foundation (Creative Commons), and Debian's installer:",
  "",
  "magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny",
  "magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel",
  "https://cdimage.debian.org/debian-cd/current/amd64/bt-cd/debian-13.8.0-amd64-netinst.iso.torrent",
  "",
  "A direct link to a file, which qbfeed downloads itself:",
  "https://www.debian.org/logos/openlogo-nd-100.png",
].join("\n");
const REMEMBER = "qbfeed.defaults";
const PATHS = "qbfeed.paths";
const DENSITY = "qbfeed.density";

const state = {
  status: null,
  view: "add",
  files: [],
  batch: null, // { batch, items, flavors, ignored, checked, check_error, blank, probing, lines, fileCount }
  selected: new Set(),
  edits: {}, // row id -> edits sent with that row
  manual: {}, // row id -> Set of fields the user changed on that row
  memory: {}, // item key -> { edits, manual, selected }, kept across a new Find
  openId: null,
  focus: -1, // index into the visible rows
  anchor: null, // the row a shift-click range starts from
  filter: "all",
  query: "",
  sort: { key: null, dir: 1 },
  adding: false,
  stop: false,
  result: null, // the "Done" line, kept until the selection changes
  counts: null,
  reviewed: true,
  jobs: new Map(), // download job id -> item, while their downloads run
  jobTimer: null,
  batchTimer: null,
  extraCats: new Set(), // categories named here; qBittorrent creates them on Add
  space: new Map(), // save path -> { free, at, loading }
  watchTimer: null,
  watchRows: [],
  watchView: [], // the rows as shown, in order
  watchEls: new Map(), // hash -> its <tr>, updated in place
  watchSelected: new Set(),
  watchFilter: "all",
  watchFocus: 0,
  watchSort: "added",
  watchDir: -1,
  bulkDone: "", // what the bulk bar last did, said until the ticks change
  watchQuery: "",
  noticeTimer: null,
};

/* ---------- helpers ---------- */

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "style") for (const [prop, v] of Object.entries(value)) el.style.setProperty(prop, v);
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

function setText(el, text) { if (el && el.textContent !== text) el.textContent = text; }

function put(el, ...children) {
  // replaceChildren, but like h(): a missing child is left out instead of printed as "null".
  el.replaceChildren(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
}

function mark(status) {
  // A sticker is two layers: the white die-cut, then the foil face with a fine ink edge.
  const svg = document.createElementNS(SVG, "svg");
  const open = OPEN_FRAME.has(status);
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", `mark${open ? " open" : ""}`);
  for (const layer of open ? ["face"] : ["cut", "face"]) {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", SHAPES[status] || SHAPES.sending);
    path.setAttribute("fill-rule", "evenodd");
    path.setAttribute("class", layer);
    svg.append(path);
  }
  return svg;
}

async function api(method, path, body) {
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Qbfeed-Token": TOKEN },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data = null;
  try { data = await response.json(); } catch { data = null; }
  if (!response.ok) {
    const error = new Error((data && data.error && data.error.message) || `HTTP ${response.status}`);
    error.status = response.status;
    error.info = (data && data.error) || {};
    if (error.info.login) showLogin();
    throw error;
  }
  return data;
}

function connectionError(error) {
  // qBittorrent unreachable, or the list gone from the server: one place for it, at the top.
  return Boolean(error.info && error.info.qbittorrent) || error.status === 502 || error.status === 410;
}

function formatSize(size) {
  if (!size) return null;
  let value = size;
  for (const unit of ["B", "KiB", "MiB", "GiB", "TiB"]) {
    if (value < 1024 || unit === "TiB") {
      return unit === "B" || unit === "KiB" || value >= 100
        ? `${Math.round(value)} ${unit}` : `${value.toFixed(1)} ${unit}`;
    }
    value /= 1024;
  }
  return `${size} B`;
}

function rampWidth(size) {
  // A fixed logarithmic ramp: 1 MiB is a dot, 100 GiB fills it.
  const mib = Math.max(size / 1048576, 1);
  return Math.round(4 + Math.min(Math.log10(mib) / 5, 1) * 52);
}

function tint(category) {
  if (!category) return "var(--t-none)";
  let hash = 0;
  for (const ch of category) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return `var(${TINTS[hash % TINTS.length]})`;
}

function clock(seconds) {
  const when = new Date(seconds * 1000);
  const time = when.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  if (when.toDateString() === new Date().toDateString()) return time;
  return `${when.toLocaleDateString(undefined, { day: "numeric", month: "short" })} ${time}`;
}

function stampWord(status, stamped) {
  if ((status === "added" || status === "saved") && stamped) return `${LABELS[status]} · ${clock(stamped)}`;
  return LABELS[status] || status;
}

function stamp(status, { stamped, lands, count } = {}) {
  // Every sticker carries its word: a state reads by shape, word and colour together.
  return h("span", { class: `stamp ${status}${lands ? " lands" : ""}`, title: MEANING[status] || "" },
    mark(status), h("span", { class: "w", text: stampWord(status, stamped) }),
    count !== undefined ? h("span", { class: "n", text: String(count) }) : null);
}

function plural(count, one, many) { return `${count} ${count === 1 ? one : many}`; }

function countPhrase(items) {
  const files = items.filter((i) => i.kind === "download").length;
  const torrents = items.length - files;
  const parts = [];
  if (torrents) parts.push(plural(torrents, "torrent", "torrents"));
  if (files) parts.push(plural(files, "file", "files"));
  return parts.join(" and ");
}

function shortPath(path, max = 34) {
  if (!path || path.length <= max) return path || "";
  const keep = max - 1;
  return `${path.slice(0, Math.ceil(keep * 0.4))}…${path.slice(-Math.floor(keep * 0.6))}`;
}

function folderLabel(path, max = 24) {
  // The end of a folder path is the part people recognise: "…/webdev/downloads".
  if (!path || path.length <= max) return path || "";
  const parts = path.split("/").filter(Boolean);
  let tail = parts.pop() || path;
  while (parts.length && parts[parts.length - 1].length + tail.length + 3 <= max) tail = `${parts.pop()}/${tail}`;
  return `…/${tail}`;
}

function breakable(text) {
  // Long names break after dots, dashes and underscores, never inside a word.
  const parts = String(text).split(/(?<=[._\-/])/);
  return parts.flatMap((part, i) => (i ? [h("wbr"), part] : [part]));
}

function nameParts(label) {
  // Long names keep their end in view (episode, version, extension); the middle gives way.
  const text = String(label);
  if (text.length <= 24) return [h("span", { class: "head", text })];
  const window = text.slice(-20, -5);
  let sep = -1;
  for (const found of window.matchAll(/[._\- ([]/g)) sep = found.index;
  const start = sep >= 0 ? text.length - 20 + sep : text.length - 12;
  return [h("span", { class: "head", text: text.slice(0, start) }), h("span", { class: "tail", text: text.slice(start) })];
}

function say(text) { $("#live").textContent = text; }

function delay(ms) { return new Promise((resolve) => { setTimeout(resolve, ms); }); }

function showBanner(title, hint) {
  $("#banner-title").textContent = title;
  $("#banner-hint").textContent = hint || "";
  $("#banner-hint").hidden = !hint;
  $("#banner").hidden = false;
}

function hideBanner() { $("#banner").hidden = true; }

function confirmDialog(title, text, action, kind = "danger") {
  const dialog = $("#confirm");
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text;
  $("#confirm-ok").textContent = action;
  $("#confirm-ok").className = `btn ${kind}`; // red only for what can't be taken back
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok"), { once: true });
  });
}

function focusKey() {
  // Where the keyboard is, as a row and a control key, so a re-render can put it back.
  const el = document.activeElement;
  if (!el || el === document.body) return null;
  const row = el.closest("tr[data-id], tr[data-hash]");
  if (!row) return null;
  return { id: row.dataset.id, hash: row.dataset.hash, k: el.dataset.k || null };
}

function restoreFocus(key) {
  if (!key) return;
  const active = document.activeElement;
  if (active && active !== document.body && document.contains(active)) return; // nothing was lost
  const row = key.id
    ? document.querySelector(`tr[data-id="${CSS.escape(key.id)}"]`)
    : document.querySelector(`tr[data-hash="${CSS.escape(key.hash)}"]`);
  if (!row) return;
  const target = key.k ? row.querySelector(`[data-k="${CSS.escape(key.k)}"]`) : null;
  (target && !target.disabled ? target : row).focus({ preventScroll: true });
}

function qb() { return (state.status && state.status.qbittorrent) || {}; }
function dl() { return (state.status && state.status.downloads) || {}; }
function modern() {
  const parts = String(qb().webapi || "0").split(".").map((n) => parseInt(n, 10) || 0);
  return parts[0] > 2 || (parts[0] === 2 && (parts[1] || 0) >= 11);
}
function stopWord() { return modern() ? "stopped" : "paused"; }

/* ---------- remembered choices: defaults, save paths, density ---------- */

function defaultsBasis() { return JSON.stringify((state.status && state.status.defaults) || {}); }

function remembered() {
  // What this browser used last holds until Settings changes; then Settings wins everywhere.
  try {
    const last = JSON.parse(localStorage.getItem(REMEMBER) || "{}") || {};
    return state.status && last.basis !== defaultsBasis() ? {} : last;
  } catch { return {}; }
}

function rememberDefaults() {
  try {
    localStorage.setItem(REMEMBER, JSON.stringify({
      category: $("#d-category").value, tags: $("#d-tags").value, save_path: $("#d-save").value,
      basis: defaultsBasis(),
    }));
  } catch { /* private browsing: nothing is remembered, nothing breaks */ }
}

function useSettingsDefaults() {
  // After Settings is saved, the Add form starts from it at once.
  const d = (state.status && state.status.defaults) || {};
  const select = $("#d-category");
  select.replaceChildren(...categoryOptions(d.category || "", { asFound: true }));
  select.value = d.category || "@input";
  $("#d-tags").value = (d.tags || []).join(", ");
  $("#d-save").value = d.save_path || "";
  if (!state.adding) $("#paused-all").checked = Boolean(d.paused);
  rememberDefaults();
  defaultsChanged();
}

function recentPaths() {
  try {
    const paths = JSON.parse(localStorage.getItem(PATHS) || "[]");
    return Array.isArray(paths) ? paths.filter((p) => typeof p === "string" && p) : [];
  } catch { return []; }
}

function rememberPath(path) {
  if (!path) return;
  try { localStorage.setItem(PATHS, JSON.stringify([path, ...recentPaths().filter((p) => p !== path)].slice(0, 8))); } catch { /* not kept */ }
  fillPaths();
}

function fillPaths() {
  // Save paths to pick from: the ones used lately, qBittorrent's default and its categories' folders.
  const info = qb();
  const paths = new Set(recentPaths());
  if (info.default_save_path) paths.add(info.default_save_path);
  for (const path of Object.values(info.categories || {})) if (path) paths.add(path);
  $("#path-list").replaceChildren(...[...paths].map((p) => h("option", { value: p })));
}

function setDensity(compact) {
  document.body.classList.toggle("compact", compact);
  $("#density").setAttribute("aria-pressed", String(compact));
  try { localStorage.setItem(DENSITY, compact ? "compact" : "comfortable"); } catch { /* not kept */ }
}

/* ---------- categories ---------- */

function categoryOptions(current, { keep, asFound } = {}) {
  const names = new Set([...Object.keys(qb().categories || {}), ...state.extraCats]);
  const defaults = (state.status && state.status.defaults) || {};
  if (defaults.category) names.add(defaults.category);
  if (current && !current.startsWith("@")) names.add(current);
  return [
    keep ? h("option", { value: "@keep", text: keep }) : null,
    asFound ? h("option", { value: "@input", text: "As found in the input" }) : null,
    h("option", { value: "", text: "No category" }),
    ...[...names].sort((a, b) => a.localeCompare(b)).map((n) => h("option", { value: n, text: n })),
    h("option", { value: "@new", text: "New category…" }),
  ].filter(Boolean);
}

function categoryPath(category) {
  return category && !category.startsWith("@") ? ((qb().categories || {})[category] || "") : "";
}

function validCategory(name) {
  return Boolean(name) && !name.includes("\\") && !name.startsWith("/") && !name.endsWith("/") && !name.includes("//");
}

function askCategory() {
  const dialog = $("#new-cat");
  $("#new-cat-name").value = "";
  $("#new-cat-error").textContent = "";
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      const name = $("#new-cat-name").value.trim();
      if (dialog.returnValue !== "ok" || !validCategory(name)) { resolve(null); return; }
      state.extraCats.add(name);
      resolve(name);
    }, { once: true });
  });
}

function rememberPrevious(event) { event.target.dataset.prev = event.target.value; }

async function categoryChosen(select, apply, extras = {}) {
  let value = select.value;
  if (value === "@new") {
    const name = await askCategory();
    if (!name) {
      // Back to what it was before "New category…" was picked.
      const prev = select.dataset.prev;
      select.value = prev && prev !== "@new" ? prev : select.options[0].value;
      select.focus();
      return;
    }
    value = name;
    select.replaceChildren(...categoryOptions(value, extras));
    select.value = value;
    select.focus();
  }
  select.dataset.prev = value;
  apply(value);
}

/* ---------- status and navigation ---------- */

async function loadStatus(fresh) {
  try {
    state.status = await api("GET", `/api/status${fresh ? "?fresh=1" : ""}`);
  } catch (error) {
    if (error.status === 401) return null;
    state.status = null;
    renderConnection(error.message);
    return null;
  }
  renderConnection();
  fillDefaults();
  fillPaths();
  $("#paused-label").textContent = `Add ${stopWord()}`;
  if (state.view === "settings") renderSettings();
  return state.status;
}

function host(url) {
  try { return new URL(url).host; } catch { return url; }
}

function renderConnection(problem) {
  const conn = $("#conn");
  const info = qb();
  conn.classList.toggle("ok", Boolean(info.ok));
  conn.classList.toggle("bad", !info.ok);
  if (info.ok) {
    const full = `qBittorrent ${info.version} · ${host(info.url)}`;
    const free = formatSize(info.free_space);
    $("#conn-host").textContent = full;
    $("#conn-free").textContent = free ? `${free} free` : "";
    conn.title = free ? `${full} · ${free} free` : full;
    conn.setAttribute("aria-label", `Connected: ${conn.title}. Connection details`);
  } else {
    const reason = problem || (info.error && info.error.short) || "not connected";
    $("#conn-host").textContent = `qBittorrent: ${reason}`;
    $("#conn-free").textContent = "";
    conn.title = (info.error && info.error.hint) || "";
    conn.setAttribute("aria-label", `qBittorrent: ${reason}. Connection details`);
  }
  if (state.batch) renderHead();
  updateBudget();
}

function showLogin() {
  state.view = "login";
  document.body.classList.add("login");
  for (const view of $$(".view")) view.hidden = view.dataset.view !== "login";
  $("#login-password").focus();
}

function route() {
  if (document.body.classList.contains("login") && state.view === "login") return;
  const wanted = (location.hash || "#add").slice(1);
  const view = ["add", "watching", "history", "settings"].includes(wanted) ? wanted : "add";
  if (view !== state.view) hideBanner(); // a problem belongs to the view it happened in
  state.view = view;
  for (const section of $$(".view")) section.hidden = section.dataset.view !== view;
  for (const link of $$(".tabs a")) {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = view === "add" ? "qbfeed" : `${view[0].toUpperCase()}${view.slice(1)} · qbfeed`;
  clearInterval(state.watchTimer);
  settleNotice();
  if (view === "watching") { renderWatch(); state.watchTimer = setInterval(renderWatch, 2000); }
  if (view === "history") renderHistory();
  if (view === "settings") renderSettings();
}

/* ---------- the paste card ---------- */

function fillDefaults() {
  const info = qb();
  const defaults = (state.status && state.status.defaults) || {};
  const last = remembered();
  const select = $("#d-category");
  if (document.activeElement !== select) {
    const current = select.value || last.category;
    select.replaceChildren(...categoryOptions(current, { asFound: true }));
    if (current !== undefined && current !== "@new" && [...select.options].some((o) => o.value === current)) select.value = current;
    else if (defaults.category) select.value = defaults.category;
    select.dataset.prev = select.value;
  }
  $("#tag-list").replaceChildren(...(info.tags || []).map((tag) => h("option", { value: tag })));
  if (!$("#d-tags").value) $("#d-tags").value = last.tags !== undefined ? last.tags : (defaults.tags || []).join(", ");
  if (!$("#d-save").value && last.save_path) $("#d-save").value = last.save_path;
  $("#d-save").placeholder = `default: ${categoryPath(select.value) || defaults.save_path || info.default_save_path || "qBittorrent's own"}`;
  if (defaults.paused && !state.batch) $("#paused-all").checked = true;
}

function defaultsChanged() {
  // The defaults apply at Find. Rows already found change through the bar above the list.
  rememberDefaults();
  $("#d-save").placeholder = `default: ${categoryPath($("#d-category").value) || qb().default_save_path || "qBittorrent's own"}`;
}

function renderFileChips() {
  const list = $("#file-list");
  list.hidden = state.files.length === 0;
  list.replaceChildren(...state.files.map((file) => h("span", { class: "chip file-chip" },
    h("span", { text: file.name }),
    h("button", { type: "button", class: "x", "aria-label": `Remove ${file.name}`,
      onclick: () => { state.files = state.files.filter((f) => f !== file); renderFileChips(); } }))));
}

function readFiles(fileList) {
  const reads = [...fileList].map((file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ name: file.name, data: String(reader.result).split(",")[1] || "" });
    reader.onerror = () => reject(new Error(`${file.name} could not be read`));
    reader.readAsDataURL(file);
  }));
  return Promise.all(reads).then((files) => {
    const names = new Set(files.map((f) => f.name));
    state.files = [...state.files.filter((f) => !names.has(f.name)), ...files];
    renderFileChips();
  });
}

function takeFiles(fileList) {
  if (location.hash !== "#add" && location.hash !== "") location.hash = "#add";
  readFiles(fileList).then(() => findTorrents()).catch((err) => showBanner(err.message));
}

async function pasteClipboard() {
  try {
    const text = await navigator.clipboard.readText();
    if (!text.trim()) { $("#paste-note").textContent = "The clipboard is empty."; return; }
    $("#input").value = text;
    $("#paste-note").textContent = "";
    findTorrents();
  } catch {
    $("#paste-note").textContent = `The browser didn't let this page read the clipboard. Click the box and press ${IS_MAC ? "⌘V" : "Ctrl+V"}.`;
    $("#input").focus();
  }
}

function itemKey(item) {
  return item.info_hash || `${item.kind}:${item.display_name}:${item.origin}`;
}

function keepEdits() {
  // Edits, ticks and choices survive a new Find for the rows that come back.
  if (!state.batch) return;
  for (const item of state.batch.items) {
    if (!editable(item)) continue;
    state.memory[itemKey(item)] = {
      edits: state.edits[item.id], manual: state.manual[item.id], selected: state.selected.has(item.id),
    };
  }
}

function releaseHeld(batch) {
  // Magnets held for their file lists go back out of qBittorrent when their list is left.
  if (!batch || !batch.items.some((i) => i.status === "held")) return;
  api("POST", "/api/release", { batch: batch.batch }).catch(() => { /* the server releases at Add too */ });
}

async function findTorrents(event, anyFile = false) {
  if (event) event.preventDefault();
  if (state.adding) return;
  const text = $("#input").value;
  if (!text.trim() && !state.files.length) {
    $("#input").focus();
    $("#paste-note").textContent = "Paste some text or drop a file first.";
    return;
  }
  const category = $("#d-category").value;
  const defaults = { tags: $("#d-tags").value, save_path: $("#d-save").value };
  if (category !== "@input" && category !== "@new") defaults.category = category;
  rememberDefaults();
  rememberPath(defaults.save_path);
  const button = $("#find");
  button.disabled = true;
  button.querySelector(".label").textContent = "Finding…";
  try {
    const result = await api("POST", "/api/find", { text, files: state.files, defaults, any_file: anyFile });
    result.anyFile = anyFile;
    result.lines = text.trim() ? text.trim().split("\n").length : 0;
    result.fileCount = state.files.length;
    keepEdits();
    releaseHeld(state.batch);
    showBatch(result);
    hideBanner();
    $("#paste-note").textContent = "";
  } catch (error) {
    // A file that can't be read is dropped, so the next Find works.
    const bad = state.files.find((f) => error.message.startsWith(`${f.name} `));
    if (bad) { state.files = state.files.filter((f) => f !== bad); renderFileChips(); }
    showBanner(error.message, bad ? `${bad.name} was taken off the list.` : "");
  } finally {
    button.disabled = false;
    button.querySelector(".label").textContent = "Find";
  }
}

function showBatch(result, { from } = {}) {
  clearTimeout(state.batchTimer);
  state.batch = result;
  state.bulkDone = ""; // the bar speaks for this list only
  $("#bulk-cat").value = "@keep";
  $("#bulk-tags").value = "";
  $("#bulk-save").value = "";
  for (const item of result.items) item.foundThere = item.status === "exists";
  state.selected = new Set();
  state.edits = {};
  state.manual = {};
  const reachable = qb().ok !== false;
  for (const item of result.items) {
    const kept = state.memory[itemKey(item)];
    if (kept && item.status === "would_add") {
      if (kept.edits) state.edits[item.id] = kept.edits;
      if (kept.manual) state.manual[item.id] = kept.manual;
      if (kept.selected) state.selected.add(item.id);
    } else if (item.status === "would_add" && (reachable || item.kind === "download")) {
      state.selected.add(item.id);
    }
  }
  result.from = from || null;
  state.openId = null;
  state.focus = result.items.length ? 0 : -1;
  state.filter = "all";
  state.query = "";
  $("#list-filter").value = "";
  state.result = null;
  state.reviewed = !NARROW.matches;
  fold(true);
  renderList();
  const found = result.items.filter((i) => i.status !== "invalid");
  say(found.length ? `Found ${countPhrase(found)}.` : "Nothing found.");
  if (NARROW.matches) $("#list-title").scrollIntoView({ block: "start" });
  const first = $("#rows tr.row");
  if (first) first.focus({ preventScroll: true });
  else $("#list-title").focus({ preventScroll: true });
  if (result.probing) pollBatch();
}

function fold(on) {
  // After Find the paste card folds away and the list takes the whole width.
  $(".view-add").classList.toggle("folded", on && Boolean(state.batch));
  $("#paste-edit").hidden = !(on && state.batch);
  $("#paste-new").hidden = !(on && state.batch);
  $("#paste-back").hidden = on || !state.batch;
  if (state.batch && !on) setText($("#paste-back"), `Back to the list (${plural(chosenItems().filter(editable).length, "row", "rows")} ticked)`);
  $("#defaults-note").textContent = state.batch && !on
    ? "These apply at the next Find. To change rows already found, tick them and use the bar above the list." : "";
}

function newPaste() {
  $("#input").value = "";
  state.files = [];
  renderFileChips();
  expandPaste();
}

function expandPaste() {
  fold(false);
  if (NARROW.matches) $("#find-form").scrollIntoView({ block: "start" });
  $("#input").focus({ preventScroll: NARROW.matches });
}

async function pollBatch() {
  clearTimeout(state.batchTimer);
  if (!state.batch) return;
  const wanted = state.batch.batch;
  let data;
  try { data = await api("GET", `/api/batch?batch=${encodeURIComponent(wanted)}`); } catch (error) {
    if (error.status !== 410) state.batchTimer = setTimeout(pollBatch, 3000);
    return;
  }
  if (!state.batch || state.batch.batch !== wanted) return;
  const finished = Boolean(state.batch.probing && !data.probing);
  state.batch.probing = data.probing; // first, so the rows drawn below know reading is over
  mergeRows(data.items || [], finished);
  const waiting = state.batch.items.some((i) => i.fetching);
  if (data.probing || waiting) state.batchTimer = setTimeout(pollBatch, waiting ? 1500 : 700);
}

const signature = (i) => JSON.stringify([i.size, i.name, i.file_count, i.status, i.fetching, i.detail, i.problem]);

function mergeRows(rows, all = false) {
  let refold = false; // a row found to be already there leaves the list for the fold line
  for (const row of rows) {
    const item = state.batch.items.find((i) => i.id === row.id);
    if (!item) continue;
    const before = signature(item);
    for (const key of ["size", "name", "display_name", "files", "file_count", "info_hash", "held", "fetching"]) {
      if (row[key] !== undefined) item[key] = row[key];
    }
    if (["would_add", "exists", "held"].includes(item.status)) {
      if (row.status !== item.status) {
        item.status = row.status;
        if (row.status === "exists") { state.selected.delete(item.id); refold = refold || folded(item); }
      }
      item.detail = row.detail || "";
      // A link that can't be read is left out until it can be.
      if (row.problem && !item.problem) state.selected.delete(item.id);
      item.problem = row.problem || "";
    }
    if (all || signature(item) !== before) refreshRow(item);
  }
  if (refold && state.filter === "all") { renderList(); return; }
  renderHead();
  updateBudget();
}

/* ---------- the found list ---------- */

function editable(item) {
  // Not added yet, held, stopped before it was sent, or refused: all can be sent (again).
  return ["would_add", "held", "not_sent", "failed"].includes(item.status);
}

function problemOf(item) { return item.problem || item.clientProblem || ""; }

// Found already there before anything was sent: folded into one line under the list.
// A row that turns out to exist only when it is sent keeps its place.
function folded(item) { return item.status === "exists" && item.foundThere && !item.stamped; }

function categoryNamesSignature() {
  return [...Object.keys(qb().categories || {}), ...state.extraCats].sort().join("|");
}

function editValue(item, key) {
  const edits = state.edits[item.id] || {};
  return key in edits ? edits[key] : item[key];
}

function setEdit(item, key, value) {
  state.edits[item.id] = { ...(state.edits[item.id] || {}), [key]: value };
  if (!state.manual[item.id]) state.manual[item.id] = new Set();
  state.manual[item.id].add(key);
}

function chipOf(item) {
  if (problemOf(item) && editable(item)) return "problems";
  for (const [key, , statuses] of CHIPS) if (statuses && statuses.includes(item.status)) return key;
  return "all";
}

function visibleItems() {
  if (!state.batch) return [];
  const query = state.query.trim().toLowerCase();
  let items = state.batch.items.filter((item) => (state.filter === "all" ? !folded(item) : chipOf(item) === state.filter)
    && (!query || (editValue(item, "rename") || item.display_name || "").toLowerCase().includes(query)));
  if (state.sort.key) {
    const value = state.sort.key === "size" ? (i) => chosenSize(i) || -1 : (i) => (i.display_name || "").toLowerCase();
    items = [...items].sort((a, b) => (value(a) > value(b) ? 1 : value(a) < value(b) ? -1 : 0) * state.sort.dir);
  }
  return items;
}

function syncChips(box, defs, counts, total, current, pick) {
  // Chips are updated in place, so polling never takes the keyboard off one.
  for (const [key, label] of defs) {
    let chip = box.querySelector(`[data-chip="${key}"]`);
    if (!chip) {
      chip = h("button", { type: "button", class: "chip", "data-chip": key, onclick: () => pick(key) }, label, h("span", { class: "n" }));
      box.append(chip);
    }
    const n = key === "all" ? total : counts[key] || 0;
    chip.hidden = key !== "all" && !n && current !== key;
    chip.classList.toggle("on", current === key);
    chip.setAttribute("aria-pressed", String(current === key));
    setText(chip.querySelector(".n"), String(n));
  }
}

function renderHead() {
  const batch = state.batch;
  if (!batch) return;
  const items = batch.items;
  const valid = items.filter((i) => i.status !== "invalid");
  const flavors = batch.flavors.length ? batch.flavors.join(", ") : "plain text";
  if (!items.length) {
    setText($("#list-title"), batch.blank ? "Nothing to read" : "Nothing found");
  } else {
    setText($("#list-title"), valid.length ? `Found ${countPhrase(valid)}` : "Nothing to add");
  }
  const read = [batch.lines ? plural(batch.lines, "line", "lines") : "", batch.fileCount ? plural(batch.fileCount, "file", "files") : ""]
    .filter(Boolean).join(" and ");
  const meta = batch.from ? `loaded from History · ${batch.from}` : `${read ? `${read} ` : ""}read as ${flavors}`;
  const extra = batch.checked ? " · checked against qBittorrent" : "";
  const reading = batch.probing ? " · reading links for sizes…" : "";
  setText($("#list-meta"), items.length || !batch.blank ? `${meta}${extra}${reading}` : "");
  const counts = {};
  for (const item of items) counts[chipOf(item)] = (counts[chipOf(item)] || 0) + 1;
  $("#chips").hidden = items.length < 2;
  const listed = items.filter((i) => !folded(i)).length; // the rows under "All"; the rest are folded
  syncChips($("#chips"), CHIPS, counts, listed, state.filter, (key) => { state.filter = key; state.focus = 0; renderList(); });
  setText($("#bulk-done"), state.bulkDone || "");
  $("#list-filter-wrap").hidden = items.length < 5;
  const sizeless = items.filter((i) => i.kind === "magnet" && i.info_hash && !i.size && i.status === "would_add" && !i.fetching);
  const fetchAll = $("#fetch-all");
  fetchAll.hidden = state.adding || sizeless.length < 2 || !modern() || !qb().ok;
  setText(fetchAll, `Get sizes for ${plural(sizeless.length, "magnet", "magnets")}`);
  $("#fetch-note").hidden = fetchAll.hidden;
  const asking = items.filter((i) => i.fetching).length;
  $("#fetch-wait").hidden = !asking;
  setText($("#fetch-wait"), `asking peers for ${plural(asking, "file list", "file lists")}…`);
  $("#phone-tools").hidden = items.length < 2 || state.adding;
  $("#phone-sort").value = state.sort.key ? state.sort.key : "";
  const show = $("#phone-show");
  if (document.activeElement !== show) {
    put(show, CHIPS.filter(([key]) => key === "all" || counts[key] || state.filter === key).map(([key, label]) =>
      h("option", { value: key, text: `${label} (${key === "all" ? listed : counts[key] || 0})` })));
    show.value = state.filter;
  }
  // The bar stays put while rows are ticked and unticked, so nothing under the pointer moves.
  const ticked = chosenItems().filter((i) => editable(i) && i.kind !== "download");
  const torrentRows = items.filter((i) => editable(i) && i.kind !== "download").length;
  $("#bulk").hidden = torrentRows < 2 && !state.adding;
  $("#bulk").classList.toggle("idle", !ticked.length);
  const shown = new Set(visibleItems().map((i) => i.id));
  const hiddenTicked = ticked.filter((i) => !shown.has(i.id)).length;
  setText($("#bulk-count"), ticked.length
    ? `For the ${plural(ticked.length, "ticked torrent", "ticked torrents")}${hiddenTicked ? ` (${hiddenTicked} not shown)` : ""}`
    : "No torrent ticked");
  for (const control of $$("#bulk select, #bulk input, #bulk-clear-tags")) control.disabled = !ticked.length || state.adding;
  const bulkCat = $("#bulk-cat");
  if (document.activeElement !== bulkCat && bulkCat.dataset.sig !== categoryNamesSignature()) {
    bulkCat.replaceChildren(...categoryOptions(null, { keep: "Category…" }));
    bulkCat.dataset.sig = categoryNamesSignature();
    bulkCat.value = "@keep";
  }
  const selectable = visibleItems().filter(editable);
  const all = $("#select-all");
  const on = selectable.filter((i) => state.selected.has(i.id)).length;
  all.checked = selectable.length > 0 && on === selectable.length;
  all.indeterminate = on > 0 && on < selectable.length;
  all.disabled = state.adding || !selectable.length;
  const phoneAll = $("#phone-all");
  phoneAll.checked = all.checked;
  phoneAll.indeterminate = all.indeterminate;
  phoneAll.disabled = all.disabled;
}

function renderList() {
  const batch = state.batch;
  const items = batch ? batch.items : [];
  const key = focusKey();
  $(".view-add").classList.toggle("has-batch", Boolean(batch));
  $("#empty").hidden = Boolean(batch && items.length);
  $("#found").hidden = !batch || !items.length;
  $("#nothing").hidden = !batch || items.length > 0;
  $("#first-run").hidden = Boolean(batch);
  if (!batch) return;
  renderHead();
  if (!items.length) renderNothing();
  const notice = $("#list-notice");
  const offline = qb().ok === false;
  notice.hidden = !batch.check_error && !offline;
  if (batch.check_error) notice.textContent = `Couldn't check what qBittorrent already has: ${batch.check_error.short}.`;
  else if (offline) notice.textContent = "qBittorrent can't be reached, so torrents are unticked. Files can still be downloaded.";
  for (const th of $$("#found th[data-sort]")) {
    const sortKey = th.dataset.sort;
    th.setAttribute("aria-sort", state.sort.key === sortKey ? (state.sort.dir > 0 ? "ascending" : "descending") : "none");
  }
  const visible = visibleItems();
  const kept = state.focusId ? visible.findIndex((i) => i.id === state.focusId) : -1;
  if (kept >= 0) state.focus = kept; // the same row, wherever filtering put it
  state.focus = Math.min(Math.max(state.focus, 0), Math.max(visible.length - 1, 0));
  $("#rows").replaceChildren(...visible.flatMap((item, index) => renderRow(item, index)));
  const onlyFolded = !visible.length && state.filter === "all" && items.some(folded);
  $("#found").hidden = !items.length || onlyFolded;
  $("#filtered-out").hidden = visible.length > 0 || !items.length || onlyFolded;
  renderAlready(onlyFolded);
  renderIgnored();
  updateBudget();
  observeReview();
  restoreFocus(key);
}

function renderNothing() {
  const batch = state.batch;
  const flavors = batch.flavors.length ? batch.flavors.join(", ") : "plain text";
  const read = batch.lines ? `${plural(batch.lines, "line", "lines")} read as ${flavors}` : `the input, read as ${flavors}`;
  $("#nothing-text").textContent = batch.blank
    ? "That was empty. Paste text, drop a file, or choose one."
    : `No magnet, .torrent or file links in ${read}.`;
}

function kindText(item) {
  return { magnet: "magnet", url: ".torrent link", file: ".torrent file", download: "link to a file" }[item.kind] || item.kind;
}

function filesLine(item) {
  if (!item.file_count) return null;
  const skipped = (editValue(item, "skip_files") || []).length;
  const text = skipped ? `${item.file_count - skipped} of ${plural(item.file_count, "file", "files")}` : plural(item.file_count, "file", "files");
  if (!editable(item) || state.adding || item.kind === "download") return h("span", { class: "files-count", text });
  return h("button", { type: "button", class: "files-count", text, "data-k": "files",
    "aria-label": `${text}: choose which`, onclick: () => { if (state.openId !== item.id) toggleMore(item, true); } });
}

function sizeCell(item, label, tab) {
  const bytes = chosenSize(item);
  if (bytes) {
    const partial = item.size && bytes !== item.size;
    return h("span", { class: "size-wrap", title: partial ? `${formatSize(bytes)} of ${formatSize(item.size)}` : null },
      h("span", { class: "size" }, h("span", { text: formatSize(bytes) }),
        h("span", { class: "ramp", style: { width: `${rampWidth(bytes)}px` }, "aria-hidden": "true" })),
      partial ? h("span", { class: "size-of",
        text: formatSize(bytes) === formatSize(item.size) ? `${formatSize(item.size - bytes)} left out` : `of ${formatSize(item.size)}` }) : null);
  }
  if (item.fetching) return h("span", { class: "unknown asking", title: "Asking peers for its file list" }, h("span", { class: "spinner", "aria-hidden": "true" }), "asking…");
  const reading = item.retrying || (state.batch.probing && (item.kind === "url" || item.kind === "download") && !item.problem);
  if (reading) return h("span", { class: "unknown", text: "reading…" });
  if (item.status === "exists") return h("span", { class: "unknown", text: item.kind === "download" ? "in your folder" : "in qBittorrent" });
  if (item.kind === "magnet" && item.status === "would_add" && item.info_hash && modern() && qb().ok && !state.adding) {
    return h("button", { type: "button", class: "link", tabindex: tab, "data-k": "getsize", text: "Get size",
      "aria-label": `Get size: ${label}`,
      title: "It waits in qBittorrent, stopped, until its file list arrives. If you don't add it, it is taken back out.",
      onclick: () => fetchFiles(item) });
  }
  return h("span", { class: "unknown", text: item.kind === "magnet" ? "after adding" : "unknown" });
}

function renderRow(item, index) {
  const off = !state.selected.has(item.id);
  const canEdit = editable(item) && !state.adding;
  const isFocus = index === state.focus;
  const tab = isFocus ? "0" : "-1";
  const file = item.kind === "download";
  const label = editValue(item, "rename") || item.display_name;
  const sending = item.status === "sending" || Boolean(item.showUntil && Date.now() < item.showUntil);
  const problem = sending ? "" : problemOf(item);
  const shown = sending ? "sending" : item.retrying ? "reading" : problem && editable(item) ? "problem"
    : item.status === "would_add" && off ? "unticked" : item.status;
  const include = editable(item)
    ? h("input", {
      type: "checkbox", checked: !off, disabled: state.adding || isGone(item), tabindex: tab, "data-k": "inc",
      "aria-label": `Include ${label}`, title: isGone(item) ? "The link is gone; Try again first" : null,
      onclick: (e) => { toggle(item, e.target.checked, e.shiftKey); },
    })
    : null;
  const open = state.openId === item.id;
  const showDetails = canEdit && !file;
  const origin = h("span", { class: "origin" },
    h("span", { text: `${kindText(item)} · ${item.origin}` }), filesLine(item),
    showDetails ? h("button", {
      type: "button", class: "link", tabindex: tab, "data-k": "details", "aria-expanded": String(open), "aria-controls": `more-${item.id}`,
      text: open ? "Hide details" : "Details", onclick: () => toggleMore(item, true),
    }) : null,
    item.kind !== "file" && item.status !== "invalid"
      ? h("button", { type: "button", class: "link", tabindex: tab, "data-k": "source", "aria-expanded": "false",
        text: "Show source", onclick: (e) => toggleSource(item, e.target) })
      : null);
  const name = h("td", { class: "c-name" },
    h("div", { class: "name-line" }, h("span", { class: "name", title: label }, nameParts(label)), origin));
  const size = h("td", { class: "c-size", "data-label": "Size" }, sizeCell(item, label, tab));
  let categoryCell;
  let tagsCell;
  if (file) {
    const folder = dl().dir || "your downloads";
    categoryCell = h("td", { class: "c-cat", "data-label": "To" }, h("span", { class: "to-folder", title: folder }, "to ", breakable(folderLabel(folder, 16))));
    tagsCell = h("td", { class: "c-tags" });
  } else if (!canEdit) {
    const category = editValue(item, "category") || "";
    categoryCell = h("td", { class: "c-cat", "data-label": "Category" },
      category ? h("span", { class: "cat-text", style: { "--tint": tint(category) }, text: category }) : null);
    tagsCell = h("td", { class: "c-tags" }, h("span", { class: "tags-text", text: (editValue(item, "tags") || []).join(", ") }));
  } else {
    const category = editValue(item, "category") || "";
    const select = h("select", {
      class: "cat", "aria-label": `Category for ${label}`, tabindex: tab, "data-k": "cat",
      style: { "--tint": tint(category) }, onfocus: rememberPrevious, title: category || "No category",
      onchange: (e) => categoryChosen(e.target, (v) => {
        setEdit(item, "category", v);
        e.target.style.setProperty("--tint", tint(v));
        e.target.title = v || "No category";
      }),
    }, categoryOptions(category));
    select.value = category;
    const ownPath = editValue(item, "save_path");
    categoryCell = h("td", { class: "c-cat", "data-label": "Category" }, select,
      ownPath ? h("span", { class: "to-path", title: ownPath }, "to ", breakable(folderLabel(ownPath, 18))) : null);
    tagsCell = h("td", { class: "c-tags" }, h("input", {
      class: "tags-input", list: "tag-list", value: (editValue(item, "tags") || []).join(", "), placeholder: "+ tag",
      title: (editValue(item, "tags") || []).join(", ") || null,
      "aria-label": `Tags for ${label}`, autocomplete: "off", tabindex: tab, "data-k": "tags",
      onchange: (e) => setEdit(item, "tags", e.target.value.split(",").map((t) => t.trim()).filter(Boolean)),
    }));
  }
  const bad = ["failed", "invalid", "not_sent"].includes(shown) || Boolean(problem);
  let detail = gone(problem).trim() || (sending ? "" : item.detail);
  if (!detail && item.status === "exists") detail = file ? "already in the download folder" : "already in qBittorrent";
  if (item.status === "held" && off && !sending && !problem) detail = "not ticked: taken back out of qBittorrent at Add";
  const actions = rowActions(item, label, tab);
  const status = h("td", { class: "c-status" },
    stamp(shown, { stamped: item.stamped, lands: item.lands && !sending }),
    detail || actions ? h("span", { class: "note" }, detail ? h("span", { class: `detail${bad ? " bad" : ""}`, text: detail, title: detail }) : null, actions) : null);
  if (!sending) item.lands = false;
  const row = h("tr", {
    class: `row${off ? " off" : ""}${isFocus ? " focus" : ""}${sending ? " sending" : ""}${editable(item) ? "" : " final"}${problem ? " problem" : ""}${item.status === "held" && !sending ? " held" : ""}`,
    "data-id": item.id, tabindex: tab,
    "aria-label": [label, formatSize(chosenSize(item)) || "size not known yet",
      editable(item) ? (off ? "not ticked" : "ticked") : null,
      shown === "unticked" ? null : `${stampWord(shown)}${problem ? `: ${problem}` : ""}`]
      .filter(Boolean).join(", "),
    onfocusin: () => { const at = visibleItems().indexOf(item); state.focusId = item.id; if (at >= 0 && state.focus !== at) { state.focus = at; markFocus(); } },
  },
  h("td", { class: "c-inc", onclick: (e) => { if (e.target === e.currentTarget && include && !include.disabled) include.click(); } }, include),
  name, size, categoryCell, tagsCell, status);
  const rows = [row];
  if (open && showDetails) rows.push(renderMore(item, label));
  return rows;
}

function isGone(item) { return /the server answered (404|410)\b/.test(problemOf(item)); }

function gone(problem) {
  // A link that is gone says so first; the server's own words follow.
  return problem.replace(/the server answered (404|410) ([^·]*?)\s*(?=·|$)/, "the link is gone ($1 $2), so it can't be added ");
}

function rowActions(item, label, tab) {
  if (state.adding) return null;
  const actions = [];
  if (problemOf(item) && editable(item) && (item.kind === "url" || item.kind === "download")) {
    actions.push(h("button", { type: "button", class: "link", tabindex: tab, "data-k": "retry", text: "Try again",
      "aria-label": `Try again: ${label}`, onclick: () => retryProbe(item) }));
  }
  if (item.status === "held" && !item.fetching) {
    actions.push(h("button", { type: "button", class: "link", tabindex: tab, "data-k": "release", text: "Take back out",
      "aria-label": `Take back out: ${label}`, onclick: () => releaseOne(item) }));
  }
  return actions.length ? h("span", { class: "row-acts" }, actions) : null;
}

function renderMore(item, label) {
  const tagsValue = (editValue(item, "tags") || []).join(", ");
  const splitTags = (value) => value.split(",").map((x) => x.trim()).filter(Boolean);
  const paused = editValue(item, "paused");
  const startSelect = h("select", { id: `st-${item.id}`, "data-k": "st",
    onchange: (e) => { const v = e.target.value; setEdit(item, "paused", v === "bar" ? undefined : v === "stopped"); } },
  h("option", { value: "bar", text: `As the Add bar says (${$("#paused-all").checked ? stopWord() : "start"})`, selected: paused === undefined || paused === null }),
  h("option", { value: "start", text: "Start downloading", selected: paused === false }),
  h("option", { value: "stopped", text: `Stay ${stopWord()}`, selected: paused === true }));
  const category = editValue(item, "category");
  return h("tr", { class: "more", id: `more-${item.id}`, "data-id": `${item.id}:more` }, h("td", { colspan: "6" },
    h("div", { class: "grid3" },
      h("div", {}, h("label", { for: `sp-${item.id}`, text: "Save path" }),
        h("input", { id: `sp-${item.id}`, class: "mono", list: "path-list", "data-k": "sp", value: editValue(item, "save_path") || "",
          placeholder: `default: ${categoryPath(category) || qb().default_save_path || "qBittorrent's own"}`, autocomplete: "off",
          onchange: (e) => { setEdit(item, "save_path", e.target.value); updateBudget(); } })),
      h("div", {}, h("label", { for: `rn-${item.id}`, text: "Name in qBittorrent" }),
        h("input", { id: `rn-${item.id}`, "data-k": "rn", value: editValue(item, "rename") || "", placeholder: label, autocomplete: "off",
          onchange: (e) => { setEdit(item, "rename", e.target.value); } })),
      h("div", {}, h("label", { for: `st-${item.id}`, text: "After adding" }), startSelect),
      h("div", { class: "more-tags" }, h("label", { for: `tg-${item.id}`, text: "Tags" }),
        h("input", { id: `tg-${item.id}`, "data-k": "tg", list: "tag-list", value: tagsValue, autocomplete: "off",
          onchange: (e) => setEdit(item, "tags", splitTags(e.target.value)) }))),
    filePicker(item)));
}

function filePicker(item) {
  if (item.file_count) {
    const files = item.files || [];
    const skip = new Set(editValue(item, "skip_files") || []);
    const first = files.length > 1 ? files[0].path.split("/")[0] : "";
    const root = first && files.every((f) => f.path.startsWith(`${first}/`)) ? `${first}/` : "";
    const keptSize = files.reduce((sum, f) => sum + (skip.has(f.path) ? 0 : f.size), 0);
    const summary = h("p", { class: "files-summary" },
      `${files.length - skip.size} of ${plural(item.file_count, "file", "files")} · ${formatSize(keptSize) || "0 B"}`,
      skip.size === files.length ? h("span", { class: "bad", text: " · choose at least one" }) : null);
    const setSkip = (next) => { setEdit(item, "skip_files", [...next]); refreshRow(item); updateBudget(); };
    return h("div", { class: "picker" },
      h("div", { class: "picker-head" }, h("strong", { text: "Files" }), root ? h("span", { class: "hint", text: `in ${root}` }) : null, summary,
        h("button", { type: "button", class: "link", "data-k": "files-all", text: "All", onclick: () => setSkip(new Set()) }),
        h("button", { type: "button", class: "link", "data-k": "files-none", text: "None", onclick: () => setSkip(new Set(files.map((f) => f.path))) })),
      h("ul", { class: "picker-files" }, files.map((f) => {
        const shownPath = f.path.slice(root.length);
        const slash = shownPath.lastIndexOf("/");
        return h("li", {}, h("label", { class: "check", title: f.path },
          h("input", { type: "checkbox", checked: !skip.has(f.path), "data-k": `file:${f.path}`,
            onchange: (e) => { const next = new Set(skip); if (e.target.checked) next.delete(f.path); else next.add(f.path); setSkip(next); } }),
          h("span", { class: "fname" }, slash > 0 ? h("span", { class: "dir", text: shownPath.slice(0, slash + 1) }) : null,
            breakable(shownPath.slice(slash + 1))),
          h("span", { class: "fsize", text: formatSize(f.size) || "0 B" })));
      })),
      item.file_count > files.length ? h("p", { class: "hint", text: `${item.file_count - files.length} more files are not listed here.` }) : null);
  }
  if (item.kind !== "magnet") return null;
  if (item.fetching) return h("p", { class: "picker-wait" }, h("span", { class: "spinner", "aria-hidden": "true" }), "Getting the file list from peers. This magnet waits in qBittorrent, stopped, until you add it.");
  if (!modern()) return h("p", { class: "hint", text: "Choosing a magnet's files before it starts needs qBittorrent 5 or later." });
  return h("p", { class: "picker-ask" },
    h("button", { type: "button", class: "btn quiet", "data-k": "choose", text: "Get size and files", onclick: () => fetchFiles(item) }),
    h("span", { class: "hint", text: "It waits in qBittorrent, stopped, so the list can arrive. It starts when you add it, and is taken back out if you don't." }));
}

function applyRow(item, row) {
  Object.assign(item, {
    status: row.status, detail: row.detail, held: row.held, fetching: row.fetching, files: row.files,
    file_count: row.file_count, size: row.size, problem: row.problem || "", clientProblem: "",
  });
  if (row.status === "exists") state.selected.delete(item.id);
}

function rowProblem(item, error) {
  if (connectionError(error)) { showBanner(error.message, (error.info.qbittorrent || {}).hint); return; }
  item.clientProblem = error.message;
  refreshRow(item);
  renderHead();
}

async function fetchFiles(item) {
  item.clientProblem = "";
  try {
    const row = await api("POST", "/api/files/fetch", { batch: state.batch.batch, id: item.id, edits: state.edits[item.id] || {} });
    applyRow(item, row);
    refreshRow(item);
    renderHead();
    updateBudget();
    pollBatch();
  } catch (error) { rowProblem(item, error); }
}

async function fetchAllSizes() {
  const button = $("#fetch-all");
  button.disabled = true;
  const edits = {};
  for (const item of state.batch.items) if (state.edits[item.id]) edits[item.id] = state.edits[item.id];
  try {
    const data = await api("POST", "/api/files/fetch-all", { batch: state.batch.batch, edits });
    for (const row of data.items || []) {
      const item = state.batch.items.find((i) => i.id === row.id);
      if (item) applyRow(item, row);
    }
    renderList();
    pollBatch();
    const first = state.batch.items.find((i) => i.status === "held");
    const row = first && document.querySelector(`tr.row[data-id="${first.id}"]`);
    if (row && (document.activeElement === document.body || !document.contains(document.activeElement))) row.focus();
  } catch (error) {
    showBanner(error.message, (error.info.qbittorrent || {}).hint);
  } finally { button.disabled = false; }
}

async function releaseOne(item) {
  try { await api("POST", "/api/release", { batch: state.batch.batch, ids: [item.id] }); } catch (error) { rowProblem(item, error); return; }
  Object.assign(item, { status: "would_add", held: false, fetching: false, detail: "" });
  refreshRow(item);
  renderHead();
  updateBudget();
  say(`${item.display_name} was taken back out of qBittorrent.`);
}

async function retryProbe(item) {
  item.problem = "";
  item.clientProblem = "";
  item.retrying = true;
  refreshRow(item);
  const began = Date.now();
  try {
    const row = await api("POST", "/api/probe", { batch: state.batch.batch, id: item.id });
    await delay(Math.max(0, 600 - (Date.now() - began))); // long enough to see it was asked again
    item.retrying = false;
    applyRow(item, row);
    if (item.problem) item.problem = `${item.problem} · asked again ${clock(Date.now() / 1000)}`;
    if (!item.problem && item.status === "would_add") state.selected.add(item.id);
  } catch (error) {
    item.retrying = false;
    rowProblem(item, error);
  }
  refreshRow(item);
  renderHead();
  updateBudget();
}

async function toggleSource(item, button) {
  const shown = button.nextElementSibling && button.nextElementSibling.classList.contains("source");
  if (shown) {
    button.nextElementSibling.remove();
    button.textContent = "Show source";
    button.setAttribute("aria-expanded", "false");
    return;
  }
  try {
    const result = await api("GET", `/api/source?batch=${encodeURIComponent(state.batch.batch)}&id=${encodeURIComponent(item.id)}`);
    button.after(h("span", { class: "source", text: result.source }));
    button.textContent = "Hide source";
    button.setAttribute("aria-expanded", "true");
  } catch (error) { rowProblem(item, error); }
}

function renderAlready(onlyFolded) {
  const rows = state.filter === "all" ? state.batch.items.filter(folded) : [];
  const shownThere = state.batch.items.filter((i) => i.status === "exists" && !folded(i) && !i.stamped).length;
  const box = $("#already");
  box.hidden = !rows.length;
  if (!rows.length) return;
  if (onlyFolded) box.open = true; // nothing else to show: the line opens itself
  const where = (i) => i.detail || (i.kind === "download" ? "already in the download folder" : "already in qBittorrent");
  put(box,
    h("summary", {}, mark("exists"), ` Already there: ${countPhrase(rows)}. Nothing is sent for ${rows.length === 1 ? "it" : "them"}.`,
      shownThere ? ` ${plural(shownThere, "more is", "more are")} in the list, found while reading.` : ""),
    h("ul", {}, rows.map((i) => h("li", {}, h("span", { class: "name-line", text: i.display_name }), h("span", { class: "hint", text: ` · ${where(i)}` })))),
    h("button", { type: "button", class: "link", text: "Show them as rows",
      onclick: () => { state.filter = "exists"; state.focus = 0; renderList(); } }));
}

function renderIgnored() {
  const ignored = state.batch.ignored || {};
  const parts = [];
  if (ignored.duplicates) parts.push(plural(ignored.duplicates, "duplicate", "duplicates"));
  if (ignored.web_links) parts.push(plural(ignored.web_links, "web page link", "web page links"));
  if (ignored.bad_magnets) parts.push(`${plural(ignored.bad_magnets, "magnet link", "magnet links")} without a BitTorrent hash`);
  const box = $("#ignored");
  box.hidden = !parts.length;
  if (!parts.length) return;
  const links = ignored.links || [];
  const warnings = state.batch.warnings || [];
  put(box,
    h("summary", { text: `Ignored: ${parts.join("; ")}.` }),
    h("ul", {}, links.map((link) => h("li", { class: "mono", text: link })), warnings.map((w) => h("li", { text: w }))),
    ignored.web_links && !state.batch.anyFile
      ? h("button", { class: "btn quiet", type: "button", text: "Download the web links as files",
        title: "Find again, treating every web link as a file to download. Web pages are refused.",
        onclick: () => findTorrents(null, true) })
      : null);
}

function toggle(item, on, range) {
  if (!editable(item) || state.adding) return;
  const visible = visibleItems();
  const targets = range && state.anchor
    ? (() => {
      const a = visible.findIndex((i) => i.id === state.anchor);
      const b = visible.indexOf(item);
      return a < 0 ? [item] : visible.slice(Math.min(a, b), Math.max(a, b) + 1);
    })()
    : [item];
  for (const target of targets) {
    if (!editable(target)) continue;
    if (on) state.selected.add(target.id); else state.selected.delete(target.id);
    refreshRow(target);
  }
  state.anchor = item.id;
  state.result = null;
  state.bulkDone = "";
  renderHead();
  updateBudget();
}

function setAll(on) {
  if (state.adding || !state.batch) return;
  for (const item of visibleItems()) {
    if (!editable(item) || (on && isGone(item))) continue;
    if (on) state.selected.add(item.id); else state.selected.delete(item.id);
  }
  state.result = null;
  renderList();
}

function markFocus() {
  $$("#rows tr.row").forEach((row, index) => {
    const isFocus = index === state.focus;
    row.classList.toggle("focus", isFocus);
    row.tabIndex = isFocus ? 0 : -1;
    for (const control of row.querySelectorAll("input, select, button")) control.tabIndex = isFocus ? 0 : -1;
  });
}

function moveFocus(step) {
  const items = visibleItems();
  if (!items.length) return;
  state.focus = Math.max(0, Math.min(items.length - 1, state.focus + step));
  const item = items[state.focus];
  if (state.openId && editable(item) && item.kind !== "download") {
    state.openId = item.id; // the details follow the focus, one at a time
    renderList();
  } else {
    markFocus();
  }
  const row = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (row) { row.focus(); row.scrollIntoView({ block: "nearest" }); }
}

function focusedItem() { return visibleItems()[state.focus]; }

function chosenSize(item) {
  // A torrent with files left out counts only the files it keeps.
  const skip = new Set(editValue(item, "skip_files") || []);
  if (!skip.size || !item.files || !item.files.length) return item.size || 0;
  return item.files.reduce((sum, f) => sum + (skip.has(f.path) ? 0 : f.size), 0);
}

function chosenItems() {
  return state.batch ? state.batch.items.filter((i) => state.selected.has(i.id)) : [];
}

function observeReview() {
  if (state.reviewed) return;
  const first = $("#rows tr.row");
  if (!first || !("IntersectionObserver" in window)) { state.reviewed = true; return; }
  const watcher = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) { state.reviewed = true; watcher.disconnect(); updateBudget(); }
  });
  watcher.observe(first);
}

function savePathOf(item) {
  const own = editValue(item, "save_path");
  if (own) return own;
  return categoryPath(editValue(item, "category")) || qb().default_save_path || "";
}

function freeAt(path) {
  // qBittorrent reports its default folder's free space; other folders are asked for once in a while.
  const base = qb().default_save_path;
  if (!path || path === base) return qb().free_space || null;
  const known = state.space.get(path);
  if (known && (known.loading || Date.now() - known.at < 30000)) return known.free;
  state.space.set(path, { free: known ? known.free : undefined, at: known ? known.at : 0, loading: true });
  api("GET", `/api/space?path=${encodeURIComponent(path)}`)
    .then((r) => { state.space.set(path, { free: r.free, at: Date.now() }); updateBudget(); })
    .catch(() => { state.space.set(path, { free: null, at: Date.now() }); });
  return known ? known.free : undefined;
}

function updateBudget() {
  const chosen = chosenItems().filter(editable);
  const add = $("#add");
  const stop = $("#stop");
  const text = $("#budget-text");
  const fill = $("#budget-fill");
  const torrents = chosen.filter((i) => i.kind !== "download");
  const files = chosen.filter((i) => i.kind === "download");
  $("#paused-wrap").hidden = !torrents.length && !state.adding;
  $("#paused-all").disabled = state.adding;
  stop.hidden = !state.adding && !state.jobs.size;
  stop.textContent = state.adding ? "Stop" : `Stop ${plural(state.jobs.size, "download", "downloads")}`;
  if (state.adding) return;
  if (!state.reviewed && chosen.length) {
    add.disabled = false;
    add.querySelector(".label").textContent = `Review ${plural(chosen.length, "row", "rows")}`;
  } else {
    add.disabled = !chosen.length;
    add.querySelector(".label").textContent = chosen.length ? `Add ${countPhrase(chosen)}` : "Add";
  }
  if (state.result && !chosen.length) {
    text.replaceChildren(h("b", { text: state.result }), " ", h("a", { href: "#watching", text: "Watch them" }));
    fill.style.setProperty("width", "0");
    return;
  }
  if (!chosen.length) {
    const free = qb().free_space;
    text.textContent = free ? `Nothing ticked · ${formatSize(free)} free in qBittorrent` : "Nothing ticked";
    fill.style.setProperty("width", "0");
    fill.className = "fill";
    return;
  }
  const parts = [];
  let share = 0;
  if (torrents.length) {
    const known = torrents.reduce((sum, i) => sum + chosenSize(i), 0);
    const unknown = torrents.filter((i) => !chosenSize(i)).length;
    parts.push(h("b", { text: `${plural(torrents.length, "torrent", "torrents")} · ${known ? formatSize(known) : "size not known yet"}${known && unknown ? ` known, ${plural(unknown, "size", "sizes")} not known yet` : ""}` }));
    const needs = new Map();
    for (const item of torrents) needs.set(savePathOf(item), (needs.get(savePathOf(item)) || 0) + chosenSize(item));
    const places = [...needs.entries()].map(([path, need]) => ({ path, need, free: freeAt(path) }));
    const measured = places.filter((p) => typeof p.free === "number" && p.free > 0);
    if (places.length === 1 && measured.length === 1) {
      const { need, free } = measured[0];
      share = need / free;
      if (share > 1) parts.push(" ", h("span", { class: "over", text: `${formatSize(need - free)} more than the ${formatSize(free)} free` }));
      else if (need) parts.push(` · ${share < 0.001 ? "<0.1" : (share * 100).toFixed(1)}% of ${formatSize(free)} free`);
      else parts.push(` · ${formatSize(free)} free`);
    } else {
      for (const place of measured) {
        share = Math.max(share, place.need / place.free);
        parts.push(" · ", place.need > place.free
          ? h("span", { class: "over", text: `${formatSize(place.need - place.free)} too much for ${shortPath(place.path, 22)}` })
          : `${formatSize(place.free)} free in ${shortPath(place.path, 22)}`);
      }
      if (measured.length < places.length) parts.push(h("span", { class: "muted", text: measured.length ? " · free space unknown elsewhere" : " · free space unknown for that folder" }));
    }
  }
  if (files.length) {
    const known = files.reduce((sum, i) => sum + (i.size || 0), 0);
    const where = folderLabel(dl().dir || "your downloads", 28);
    const room = dl().free_space ? `, ${formatSize(dl().free_space)} free there` : "";
    if (parts.length) parts.push(h("br"));
    parts.push(h("b", { text: `${plural(files.length, "file", "files")}${known ? ` · ${formatSize(known)}` : ""}` }), ` to ${where}${room}`);
  }
  const shownNow = new Set(visibleItems().map((i) => i.id));
  const hidden = chosen.filter((i) => !shownNow.has(i.id) && !folded(i)).length;
  if (hidden) parts.push(h("br"), h("span", { class: "muted", text: `${plural(hidden, "ticked row is", "ticked rows are")} not shown by the filter, and will be added too.` }));
  const unread = chosen.filter((i) => problemOf(i)).length;
  if (unread) {
    parts.push(h("br"), h("span", { class: "over", text: `${plural(unread, "ticked link", "ticked links")} could not be read (see Problems)` }));
  }
  text.replaceChildren(...parts);
  fill.style.setProperty("width", `${Math.min(share, 1) * 100}%`);
  fill.className = `fill${share > 1 ? " over" : share > 0.9 ? " warn" : share > 0 && share < 0.02 ? " tiny" : ""}`;
}

/* ---------- adding ---------- */

async function addTorrents() {
  if (state.adding || !state.batch) return;
  if (Date.now() - (state.reviewedAt || 0) < 700) return; // the same thumb, a moment ago, pressed Review
  if (!state.reviewed) {
    state.reviewed = true;
    state.reviewedAt = Date.now();
    const first = $("#rows tr.row");
    if (first) { first.scrollIntoView({ block: "center" }); first.focus({ preventScroll: true }); }
    updateBudget();
    return;
  }
  const order = visibleItems();
  const chosen = chosenItems().filter(editable)
    .sort((x, y) => (order.indexOf(x) + 1 || 1e9) - (order.indexOf(y) + 1 || 1e9)); // as on screen
  const empty = chosen.find((i) => i.file_count && (editValue(i, "skip_files") || []).length >= i.file_count);
  if (empty) {
    empty.clientProblem = "Choose at least one of its files, or untick it.";
    state.openId = empty.id;
    renderList();
    const row = document.querySelector(`tr.row[data-id="${empty.id}"]`);
    if (row) { row.scrollIntoView({ block: "center" }); row.focus({ preventScroll: true }); }
    return;
  }
  if (!chosen.length) return;
  state.adding = true;
  state.stop = false;
  state.result = null;
  state.openId = null;
  document.body.classList.add("sending");
  const add = $("#add");
  add.disabled = true;
  renderList();
  const barPaused = $("#paused-all").checked;
  const notSent = [];
  const counts = {};
  state.counts = counts;
  let failure = "";
  let done = 0;
  hideBanner();
  updateBudget();
  // One sticker is placed at a time and held long enough to follow; a long batch holds each one less.
  const hold = Math.max(150, Math.min(SENDING_AT_LEAST, 6000 / chosen.length));
  for (const item of chosen) {
    if (state.stop) { notSent.push(item); continue; }
    add.querySelector(".label").textContent = `${NARROW.matches ? "" : "Adding "}${done + 1} of ${chosen.length}…`;
    $("#budget-text").textContent = `Sending ${item.display_name}`;
    $("#budget-fill").style.setProperty("width", `${(done / chosen.length) * 100}%`);
    item.status = "sending";
    item.detail = "";
    item.clientProblem = "";
    item.showUntil = Date.now() + hold;
    refreshRow(item);
    const edits = { ...(state.edits[item.id] || {}) };
    if (edits.paused === undefined || edits.paused === null) { if (barPaused) edits.paused = true; else delete edits.paused; }
    if (edits.save_path) rememberPath(edits.save_path);
    try {
      const result = await api("POST", "/api/add", { batch: state.batch.batch, id: item.id, edits });
      Object.assign(item, { status: result.status, detail: result.detail, stamped: result.stamped, lands: true, held: false, fetching: false });
      const counted = result.job ? "downloading" : result.status;
      counts[counted] = (counts[counted] || 0) + 1;
      if (result.job) { state.jobs.set(result.job, item); item.status = "downloading"; }
      state.selected.delete(item.id);
    } catch (error) {
      item.status = "not_sent";
      item.detail = error.message; // the reason stays on the row it belongs to
      notSent.push(item);
      failure = error.message;
      if (connectionError(error)) showBanner(error.message, (error.info.qbittorrent || {}).hint);
      state.stop = true;
    }
    await delay(Math.max(0, item.showUntil - Date.now()));
    refreshRow(item);
    renderHead();
    done += 1;
  }
  for (const item of notSent) {
    state.selected.add(item.id); // ready to send again with one press of Add
    item.status = "not_sent";
    item.detail = item.detail || (failure ? "not sent: adding stopped at the problem above" : "stopped before it was sent");
    refreshRow(item);
    counts.not_sent = (counts.not_sent || 0) + 1;
  }
  try {
    await api("POST", "/api/finish", { batch: state.batch.batch, not_sent: notSent.map((i) => i.id) });
  } catch { /* the history is a convenience; the torrents were added either way */ }
  // The Done line comes once the last sticker has settled, never while rows still say Sending.
  await delay(Math.max(0, ...chosen.map((i) => (i.showUntil || 0) - Date.now())) + 40);
  for (const item of state.batch.items) if (item.status === "held") Object.assign(item, { status: "would_add", held: false, fetching: false, detail: "" });
  state.adding = false;
  document.body.classList.remove("sending");
  state.result = `${summaryLine(counts)}${failure ? ` Stopped at: ${failure}` : ""}`;
  say(state.result);
  renderList();
  updateWatchCount();
  renderSlip();
  if (state.jobs.size) followDownloads();
  const watch = $("#budget-text a");
  if (watch && (document.activeElement === document.body || !document.contains(document.activeElement))) watch.focus();
}

function summaryLine(counts) {
  const parts = Object.entries(counts).filter(([, n]) => n > 0)
    .sort(([a], [b]) => STAMP_ORDER.indexOf(a) - STAMP_ORDER.indexOf(b))
    .map(([status, n]) => `${(LABELS[status] || status).toLowerCase()} ${n}`);
  return `Done: ${parts.join(" · ")}.`;
}

function refreshRow(item) {
  const old = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (!old) return;
  const oldMore = old.nextElementSibling && old.nextElementSibling.classList.contains("more") ? old.nextElementSibling : null;
  const active = document.activeElement;
  const typing = active && active.matches("input:not([type=checkbox]), select, textarea")
    && (old.contains(active) || (oldMore && oldMore.contains(active)));
  const [row, more] = renderRow(item, visibleItems().indexOf(item));
  if (typing) {
    // Never pull a box out from under the typing: only the size and the sticker change.
    for (const cls of ["c-size", "c-status"]) old.querySelector(`td.${cls}`).replaceWith(row.querySelector(`td.${cls}`));
    old.className = row.className;
    return;
  }
  const key = focusKey();
  const list = oldMore && oldMore.querySelector(".picker-files");
  const scrolled = list ? list.scrollTop : 0;
  old.replaceWith(row);
  if (oldMore) oldMore.remove();
  if (more) {
    row.after(more);
    const fresh = more.querySelector(".picker-files");
    if (fresh) fresh.scrollTop = scrolled;
  }
  restoreFocus(key);
  if (state.adding && item.status === "sending") row.scrollIntoView({ block: "nearest" });
}

function followDownloads() {
  clearTimeout(state.jobTimer);
  updateBudget();
  if (!state.jobs.size) return;
  state.jobTimer = setTimeout(async () => {
    let data;
    try { data = await api("GET", "/api/watch"); } catch { followDownloads(); return; }
    for (const row of data.torrents || []) {
      const item = state.jobs.get(row.hash);
      if (!item) continue;
      if (["saved", "exists", "failed", "not_sent"].includes(row.state)) {
        Object.assign(item, { status: row.state, detail: row.detail, stamped: Date.now() / 1000, lands: true });
        state.jobs.delete(row.hash);
        say(`${item.display_name}: ${stampWord(row.state).toLowerCase()}.`);
        if (state.result && state.counts) {
          state.counts.downloading = Math.max(0, (state.counts.downloading || 0) - 1);
          state.counts[row.state] = (state.counts[row.state] || 0) + 1;
          state.result = summaryLine(state.counts);
        }
      } else if (row.state === "downloading") {
        const pct = row.progress !== null && row.progress !== undefined ? `${Math.floor(row.progress * 100)}% · ` : "";
        item.detail = `${pct}${formatSize(row.received) || "0 B"}${row.size ? ` of ${formatSize(row.size)}` : ""}`;
      }
      refreshRow(item);
    }
    renderHead();
    if (!state.jobs.size) renderSlip();
    followDownloads();
  }, 1000);
}

async function stopEverything() {
  if (state.adding) { state.stop = true; say("Stopping after the one being sent."); return; }
  for (const job of state.jobs.keys()) {
    try { await api("POST", "/api/download/stop", { job }); } catch { /* keep stopping the rest */ }
  }
  say("Stopping downloads; partial files are kept so adding them again resumes.");
}

async function updateWatchCount() {
  try {
    const data = await api("GET", "/api/watch");
    state.watchRows = newestOnly(data.torrents || []);
  } catch { return; }
  updateBadge();
}

/* ---------- watching ---------- */

const WORDS = {
  downloading: ["downloading", "active"], forcedDL: ["downloading", "active"],
  metaDL: ["getting the file list", "waiting"], forcedMetaDL: ["getting the file list", "waiting"],
  stalledDL: ["waiting for peers", "waiting"], queuedDL: ["in qBittorrent's queue", "waiting"],
  checkingDL: ["checking", "waiting"], checkingUP: ["checking", "waiting"], checkingResumeData: ["checking", "waiting"],
  pausedDL: ["paused", "stopped"], stoppedDL: ["stopped", "stopped"],
  uploading: ["seeding", "done"], forcedUP: ["seeding", "done"], stalledUP: ["seeding", "done"],
  queuedUP: ["complete", "done"], pausedUP: ["complete, paused", "done"], stoppedUP: ["complete, stopped", "done"],
  moving: ["moving", "waiting"], error: ["error", "problem"], missingFiles: ["files missing", "problem"],
  queued: ["waiting", "waiting"], saved: ["saved", "done"], exists: ["already there", "done"],
  failed: ["failed", "problem"], not_sent: ["stopped", "stopped"],
};
const SEEDING = new Set(["uploading", "forcedUP", "stalledUP"]);

function watchGroup(t) { return (WORDS[t.state] || ["", "waiting"])[1]; }
function watchWord(t) { return (WORDS[t.state] || [t.state || "unknown"])[0]; }
function isStopped(t) {
  const s = t.state || "";
  return watchGroup(t) === "stopped" || s.startsWith("paused") || s.startsWith("stopped");
}

function eta(seconds) {
  if (!seconds || seconds >= 8640000) return "—";
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  const hours = Math.floor(seconds / 3600);
  return hours < 48 ? `${hours} h ${Math.round((seconds % 3600) / 60)} min` : `${Math.round(hours / 24)} days`;
}

function watchMark(t, group) {
  // The same silhouette as the Add list for the same meaning, and one of its own for each other state.
  if (t.state === "exists") return "exists";
  if (t.state === "saved") return "saved";
  if (t.state === "not_sent") return "not_sent";
  if (SEEDING.has(t.state)) return "seeding";
  if (group === "done") return "complete";
  return { active: "downloading", waiting: "queued", stopped: "stopped", problem: "failed" }[group] || "queued";
}

function speed(value) { return value ? `${formatSize(Math.round(value))}/s` : "—"; }

// Watching's orders: how to read the value, and the direction it starts in.
const STATE_RANK = { active: 0, waiting: 1, stopped: 2, problem: 3, done: 4 };
const WATCH_SORTS = {
  added: [(t) => t.added_on || 0, -1],
  progress: [(t) => t.progress ?? 2, 1],
  name: [(t) => (t.name || "").toLowerCase(), 1],
  state: [(t) => STATE_RANK[watchGroup(t)] ?? 9, 1],
  down: [(t) => t.dlspeed || 0, -1],
  up: [(t) => t.upspeed || 0, -1],
  eta: [(t) => (t.eta && t.eta < 8640000 ? t.eta : Infinity), 1],
  size: [(t) => t.size || 0, -1],
};

const SORT_WORDS = {
  added: ["Newest first", "Oldest first"], progress: ["Least done first", "Most done first"],
  name: ["Name, A to Z", "Name, Z to A"], state: ["State", "State, reversed"],
  down: ["Fastest down", "Slowest down"], up: ["Fastest up", "Slowest up"],
  eta: ["Soonest done", "Latest done"], size: ["Largest first", "Smallest first"],
};

function sortWatch(key, flip) {
  state.watchDir = flip && state.watchSort === key ? -state.watchDir : WATCH_SORTS[key][1];
  state.watchSort = key;
  const select = $("#watch-sort");
  for (const option of select.options) {
    const [usual, reversed] = SORT_WORDS[option.value];
    option.textContent = option.value === key && state.watchDir !== WATCH_SORTS[key][1] ? reversed : usual;
  }
  select.value = key;
  renderWatch();
}

function syncWatchPhone(counts, total) {
  // On a phone the chips fold into one "Show" menu beside a "Tick all" box.
  $("#watch-phone").hidden = total < 2;
  const show = $("#watch-show");
  if (document.activeElement === show) return;
  put(show, WATCH_CHIPS.filter(([key]) => key === "all" || counts[key] || state.watchFilter === key)
    .map(([key, label]) => h("option", { value: key, text: `${label} (${key === "all" ? total : counts[key] || 0})` })));
  show.value = state.watchFilter;
}

function watchNotice(text, action, bad = false) {
  const box = $("#watch-notice");
  clearTimeout(state.noticeTimer);
  box.hidden = false;
  box.classList.toggle("bad", bad);
  const button = action ? h("button", { type: "button", class: "btn quiet small", text: action.label,
    onclick: () => { box.hidden = true; renderWatchBulk(); action.run(); } }) : null;
  put(box, h("span", { text }), button,
    h("button", { type: "button", class: "x", "aria-label": "Dismiss", onclick: () => { box.hidden = true; renderWatchBulk(); } }));
  say(text); // it stays until it is dismissed or the next action replaces it
  renderWatchBulk();
  return button;
}

async function torrentAction(action, hashes) {
  if (!hashes.length) return;
  const names = state.watchRows.filter((t) => hashes.includes(t.hash)).map((t) => t.name || t.hash);
  const what = names.length === 1 ? names[0] : plural(hashes.length, "torrent", "torrents");
  try {
    await api("POST", `/api/torrents/${action}`, { hashes });
  } catch (error) { watchNotice(`${what}: ${error.message}`, null, true); return; }
  if (action === "remove") {
    for (const hash of hashes) state.watchSelected.delete(hash);
    const them = hashes.length === 1 ? "it" : "they";
    const undo = watchNotice(`Removed ${what} from qBittorrent. What ${them} downloaded stays on disk.`, { label: "Undo", run: () => undoRemove(hashes, what) });
    await renderWatch();
    if (document.activeElement === document.body || !document.contains(document.activeElement)) undo.focus();
    return;
  } else {
    say(`${what}: ${action === "start" ? "started" : "stopped"}.`);
  }
  renderWatch();
}

async function undoRemove(hashes, what) {
  let back = 0;
  let problem = "";
  for (const hash of hashes) {
    try {
      const result = await api("POST", "/api/torrents/readd", { hash });
      if (["added", "queued", "exists"].includes(result.status)) back += 1; else problem = result.detail || result.status;
    } catch (error) { problem = error.message; }
  }
  if (back === hashes.length) {
    watchNotice(`${what} ${hashes.length === 1 ? "is" : "are"} back in qBittorrent. It checks what is already on disk, then carries on.`);
  } else {
    watchNotice(`${back} of ${hashes.length} came back. ${problem}`, null, true);
  }
  await renderWatch();
  // The keyboard goes back to the first torrent that came back.
  const row = state.watchEls.get(hashes[0]);
  if (row) { state.watchFocus = state.watchView.findIndex((t) => t.hash === hashes[0]); markWatchFocus(); row.focus(); }
}

function watchActions(t) {
  const name = t.name || t.hash;
  if (t.kind === "download") {
    return ["downloading", "queued"].includes(t.state)
      ? [h("button", { type: "button", class: "btn quiet small", "data-k": "toggle", text: "Stop", "aria-label": `Stop downloading ${name}`,
        onclick: () => api("POST", "/api/download/stop", { job: t.hash }).then(renderWatch, (e) => watchNotice(e.message, null, true)) })]
      : [];
  }
  return [
    isStopped(t)
      ? h("button", { type: "button", class: "btn quiet small", "data-k": "toggle", text: "Start", "aria-label": `Start ${name}`, onclick: () => torrentAction("start", [t.hash]) })
      : h("button", { type: "button", class: "btn quiet small", "data-k": "toggle", text: "Stop", "aria-label": `Stop ${name}`, onclick: () => torrentAction("stop", [t.hash]) }),
    h("button", { type: "button", class: "btn quiet small remove", "data-k": "remove", text: "Remove", "aria-label": `Remove ${name} from qBittorrent`, onclick: () => torrentAction("remove", [t.hash]) }),
  ];
}

function buildWatchRow(t) {
  const tr = h("tr", { "data-hash": t.hash, tabindex: "-1",
    onfocusin: () => {
      const at = state.watchView.findIndex((r) => r.hash === t.hash);
      if (at >= 0 && at !== state.watchFocus) { state.watchFocus = at; markWatchFocus(); }
    } });
  const cells = {
    inc: h("td", { class: "c-inc" }),
    name: h("td", { class: "c-name" }),
    prog: h("td", { class: "c-prog", "data-label": "Progress" }),
    state: h("td", { class: "c-state", "data-label": "State" }),
    down: h("td", { class: "num c-down", "data-label": "Down" }),
    up: h("td", { class: "num c-up", "data-label": "Up" }),
    eta: h("td", { class: "num c-eta", "data-label": "Time left" }),
    size: h("td", { class: "num c-size", "data-label": "Size" }),
    added: h("td", { class: "num c-added", "data-label": "Added" }),
    act: h("td", { class: "c-act" }),
  };
  if (t.kind !== "download") {
    cells.inc.append(h("input", { type: "checkbox", "data-k": "inc", tabindex: "-1", "aria-label": `Tick ${t.name || t.hash}`,
      onclick: (e) => tickWatch(t.hash, e.target.checked) }));
  }
  tr.append(...Object.values(cells));
  tr.cells_ = cells;
  tr.sig_ = {};
  return tr;
}

function numberCell(cell, text) {
  setText(cell, text);
  cell.classList.toggle("nil", text === "—"); // empty values leave the phone card
}

function updateWatchRow(tr, t, index) {
  const c = tr.cells_;
  const sig = tr.sig_;
  const file = t.kind === "download";
  const name = t.name || t.hash;
  const group = watchGroup(t);
  const progress = t.progress === null || t.progress === undefined ? null : Math.round(t.progress * 1000) / 10;
  const done = progress !== null && progress >= 100;
  const isFocus = index === state.watchFocus;
  const ticked = state.watchSelected.has(t.hash);
  tr.className = `w-${group}${ticked ? " ticked" : ""}${isFocus ? " focus" : ""}`;
  tr.tabIndex = isFocus ? 0 : -1;
  tr.setAttribute("aria-label", `${name}, ${watchWord(t)}${progress !== null ? `, ${progress}%` : ""}`);
  const box = c.inc.firstChild;
  if (box) { box.checked = ticked; box.tabIndex = isFocus ? 0 : -1; }
  const saving = ["downloading", "queued"].includes(t.state);
  const nameSig = `${name}|${t.category || ""}|${file ? saving : ""}`;
  if (sig.name !== nameSig) {
    sig.name = nameSig;
    const where = file
      ? h("span", { text: saving ? "file qbfeed is saving" : "file in your download folder" })
      : t.category ? h("span", { class: "cat-text", style: { "--tint": tint(t.category) }, text: t.category }) : null;
    put(c.name, h("div", { class: "name-line" },
      h("span", { class: "name", title: name }, nameParts(name)), where ? h("span", { class: "origin" }, where) : null));
  }
  if (progress === null) {
    if (sig.prog !== "none") { sig.prog = "none"; c.prog.replaceChildren(h("span", { class: "unknown" })); }
    setText(c.prog.firstChild, formatSize(t.received) ? `${formatSize(t.received)} so far` : "—");
  } else {
    if (sig.prog !== "bar") {
      sig.prog = "bar";
      c.prog.replaceChildren(h("div", { class: "prog", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-label": `${name} progress` },
        h("div", { class: "track" }, h("div", { class: "fill" })), h("span", { class: "pct" })));
    }
    const bar = c.prog.firstChild;
    bar.setAttribute("aria-valuenow", String(progress));
    const fill = bar.querySelector(".fill");
    fill.style.setProperty("width", `${progress}%`);
    fill.classList.toggle("done", done);
    setText(bar.querySelector(".pct"), `${progress}%`);
  }
  const word = watchWord(t);
  const detail = t.detail && file && !saving ? t.detail : "";
  const stateSig = `${t.state}|${detail}`;
  if (sig.state !== stateSig) {
    sig.state = stateSig;
    put(c.state, h("span", { class: `state-word ${group}` }, mark(watchMark(t, group)), h("span", { text: word })),
      detail ? h("span", { class: "detail", text: detail }) : null);
  }
  const still = !file && isStopped(t); // a stopped torrent moves nothing, whatever was last reported
  numberCell(c.down, still ? "—" : speed(t.dlspeed));
  numberCell(c.up, file || still ? "—" : speed(t.upspeed));
  let left = file || still ? "—" : eta(t.eta);
  if (file && t.size && t.dlspeed && t.received !== undefined) left = eta(Math.round((t.size - t.received) / t.dlspeed));
  numberCell(c.eta, done ? "done" : left);
  numberCell(c.size, formatSize(t.size) || "—");
  numberCell(c.added, t.added_on ? clock(t.added_on) : "—");
  const actSig = file ? `f|${saving}` : `t|${isStopped(t)}`;
  if (sig.act !== actSig) { sig.act = actSig; c.act.replaceChildren(...watchActions(t)); }
  for (const control of c.act.querySelectorAll("button")) control.tabIndex = isFocus ? 0 : -1;
}

async function renderWatch() {
  if (document.visibilityState === "hidden") return;
  if (state.view !== "watching") { clearInterval(state.watchTimer); state.watchTimer = null; return; }
  let data;
  try { data = await api("GET", "/api/watch"); } catch (error) {
    $("#watch-meta").textContent = `Can't reach qBittorrent: ${error.message}`;
    return;
  }
  state.watchRows = newestOnly(data.torrents || []);
  updateBadge();
  const all = state.watchRows;
  const counts = {};
  for (const t of all) counts[watchGroup(t)] = (counts[watchGroup(t)] || 0) + 1;
  for (const hash of [...state.watchSelected]) if (!all.some((t) => t.hash === hash)) state.watchSelected.delete(hash);
  const query = state.watchQuery.trim().toLowerCase();
  const [value] = WATCH_SORTS[state.watchSort] || WATCH_SORTS.added;
  const compare = (x, y) => (x > y ? 1 : x < y ? -1 : 0);
  const order = (a, b) => compare(value(a), value(b)) * state.watchDir
    || compare((a.name || "").toLowerCase(), (b.name || "").toLowerCase()) || (b.added_on || 0) - (a.added_on || 0);
  const rows = all.filter((t) => (state.watchFilter === "all" || watchGroup(t) === state.watchFilter)
    && (!query || (t.name || "").toLowerCase().includes(query))).sort(order);
  state.watchView = rows;
  for (const th of $$("#watch-table th[data-wsort]")) {
    const on = th.dataset.wsort === state.watchSort;
    th.setAttribute("aria-sort", on ? (state.watchDir > 0 ? "ascending" : "descending") : "none");
  }
  syncWatchPhone(counts, all.length);
  $("#watch-empty").hidden = all.length > 0;
  $("#watch-table").hidden = all.length === 0;
  $("#watch-tools").hidden = all.length < 2;
  $("#watch-filtered").hidden = rows.length > 0 || !all.length;
  setText($("#watch-meta"), all.length ? `${plural(all.length, "item", "items")} · ${counts.active || 0} downloading · updated every 2 seconds` : "");
  syncChips($("#watch-chips"), WATCH_CHIPS, counts, all.length, state.watchFilter, (key) => { state.watchFilter = key; state.watchFocus = 0; renderWatch(); });
  const key = focusKey();
  const body = $("#watch-rows");
  state.watchFocus = Math.min(Math.max(state.watchFocus, 0), Math.max(rows.length - 1, 0));
  const seen = new Set();
  rows.forEach((t, index) => {
    let tr = state.watchEls.get(t.hash);
    if (!tr) { tr = buildWatchRow(t); state.watchEls.set(t.hash, tr); }
    updateWatchRow(tr, t, index);
    seen.add(t.hash);
    if (body.children[index] !== tr) body.insertBefore(tr, body.children[index] || null);
  });
  for (const [hash, tr] of state.watchEls) if (!seen.has(hash)) { tr.remove(); state.watchEls.delete(hash); }
  restoreFocus(key);
  renderWatchBulk();
}

function renderWatchBulk() {
  // Always in place once there are torrents to tick, so ticking never moves the rows.
  const ticked = state.watchRows.filter((t) => state.watchSelected.has(t.hash));
  const torrents = state.watchRows.filter((t) => t.kind !== "download").length;
  $("#watch-bulk").hidden = torrents < 2 && $("#watch-notice").hidden;
  $("#watch-bulk").classList.toggle("idle", !ticked.length);
  setText($("#watch-bulk-count"), ticked.length ? `For the ${ticked.length} ticked` : "None ticked");
  const stopped = ticked.filter(isStopped).length;
  $("#watch-start").disabled = !stopped;
  $("#watch-stop").disabled = !ticked.length || stopped === ticked.length;
  $("#watch-remove").disabled = !ticked.length;
  $("#watch-clear").hidden = !ticked.length;
  const tickable = state.watchView.filter((t) => t.kind !== "download");
  const on = tickable.filter((t) => state.watchSelected.has(t.hash)).length;
  const all = $("#watch-all");
  all.checked = tickable.length > 0 && on === tickable.length;
  all.indeterminate = on > 0 && on < tickable.length;
  all.disabled = !tickable.length;
  const phoneAll = $("#watch-phone-all");
  phoneAll.checked = all.checked;
  phoneAll.indeterminate = all.indeterminate;
  phoneAll.disabled = all.disabled;
}

function settleNotice() {
  const box = $("#watch-notice");
  if (!box.hidden && !box.querySelector(".btn")) { box.hidden = true; renderWatchBulk(); }
}

function tickWatch(hash, on) {
  settleNotice();
  if (on) state.watchSelected.add(hash); else state.watchSelected.delete(hash);
  const tr = state.watchEls.get(hash);
  if (tr) {
    tr.classList.toggle("ticked", on);
    const box = tr.cells_.inc.firstChild;
    if (box) box.checked = on;
  }
  renderWatchBulk();
}

function tickAllWatch(on) {
  for (const t of state.watchView) if (t.kind !== "download") tickWatch(t.hash, on);
}

function markWatchFocus() {
  state.watchView.forEach((t, index) => {
    const tr = state.watchEls.get(t.hash);
    if (!tr) return;
    const isFocus = index === state.watchFocus;
    tr.classList.toggle("focus", isFocus);
    tr.tabIndex = isFocus ? 0 : -1;
    for (const control of tr.querySelectorAll("input, button")) control.tabIndex = isFocus ? 0 : -1;
  });
}

function moveWatchFocus(step) {
  if (!state.watchView.length) return;
  state.watchFocus = Math.max(0, Math.min(state.watchView.length - 1, state.watchFocus + step));
  markWatchFocus();
  const tr = state.watchEls.get(state.watchView[state.watchFocus].hash);
  if (tr) { tr.focus(); tr.scrollIntoView({ block: "nearest" }); }
}

function newestOnly(rows) {
  // A file added again shows once: its newest download.
  const newest = new Map();
  for (const row of rows) {
    const key = row.kind === "download" ? `file:${row.name}` : row.hash;
    const seen = newest.get(key);
    if (!seen || (row.added_on || 0) > (seen.added_on || 0)) newest.set(key, row);
  }
  return [...newest.values()];
}

function updateBadge() {
  const badge = $("#watch-count");
  const count = state.watchRows.length;
  badge.hidden = !count;
  badge.textContent = count ? String(count) : "";
  badge.closest("a").setAttribute("aria-label", count ? `Watching, ${count}` : "Watching");
}

/* ---------- history ---------- */

function when(seconds) {
  const date = new Date(seconds * 1000);
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return sameDay ? `Today ${time}` : `${date.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} ${time}`;
}

function countStamps(counts) {
  // Always in the same order, so batches can be compared at a glance.
  const rank = (status) => { const at = STAMP_ORDER.indexOf(status); return at < 0 ? 99 : at; };
  return Object.entries(counts).sort(([a], [b]) => rank(a) - rank(b)).map(([status, n]) => stamp(status, { count: n }));
}

async function renderHistory() {
  try { state.history = (await api("GET", "/api/history")).batches || []; } catch (error) { showBanner(error.message); return; }
  drawHistory();
}

function drawHistory() {
  // The batches as loaded, narrowed by the name filter without asking the server again.
  const everything = state.history || [];
  const query = $("#history-filter").value.trim().toLowerCase();
  const batches = query
    ? everything.filter((b) => b.results.some((r) => (r.display_name || r.name || r.source || "").toLowerCase().includes(query)))
    : everything;
  $("#history-empty").hidden = everything.length > 0;
  $("#history-clear").hidden = everything.length === 0;
  $("#history-filter-wrap").hidden = everything.length < 2;
  $("#history-filtered").hidden = !query || batches.length > 0;
  $("#history-meta").textContent = !everything.length ? ""
    : query ? `${batches.length} of ${plural(everything.length, "batch", "batches")} hold "${query}".`
      : `${plural(everything.length, "batch", "batches")}, newest first, kept on this computer.`;
  $("#batches").replaceChildren(...batches.map((batch) => {
    const at = when(batch.finished || batch.started); // when it was added, not when it was found
    const names = batch.results.map((r) => r.display_name || r.name || r.source);
    const sent = batch.results.filter((r) => ["added", "queued", "saved", "downloading"].includes(r.status));
    const there = batch.results.filter((r) => r.status === "exists").length;
    const left = batch.results.filter((r) => r.status === "not_sent").length;
    const total = sent.reduce((sum, r) => sum + (r.size || 0), 0);
    const nameOf = (r) => r.display_name || r.name || r.source || "";
    const rank = (r) => (query && nameOf(r).toLowerCase().includes(query) ? 0 : ["added", "queued", "saved"].includes(r.status) ? 1 : 2);
    const leading = [...batch.results].sort((a, b) => rank(a) - rank(b)).map(nameOf);
    const preview = leading.slice(0, 2).join(", ") + (leading.length > 2 ? ` +${leading.length - 2} more` : "");
    const details = h("table", { hidden: !(state.historyOpen || new Set()).has(batch.id), class: "batch-list" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Name" }), h("th", { scope: "col", text: "Size" }), h("th", { scope: "col", text: "Category / To" }), h("th", { scope: "col", text: "Status" }))),
      h("tbody", {}, batch.results.map((r) => h("tr", {},
        h("td", {}, h("span", { class: "name" }, breakable(r.display_name || r.name || r.source))),
        h("td", { class: "num", text: formatSize(r.size) || "—" }),
        h("td", { text: r.kind === "download" ? "to the download folder" : (r.category || "—") }),
        h("td", {}, stamp(r.status, { stamped: batch.finished }), r.detail ? h("span", { class: "detail", text: gone(r.detail).trim() }) : null)))));
    const toggleButton = h("button", { type: "button", class: "link", "aria-expanded": "false", text: "Show list", "aria-label": `Show list: ${preview}, ${at}`,
      onclick: (e) => {
        details.hidden = !details.hidden;
        state.historyOpen = state.historyOpen || new Set();
        if (details.hidden) state.historyOpen.delete(batch.id); else state.historyOpen.add(batch.id);
        e.target.setAttribute("aria-expanded", String(!details.hidden));
        e.target.textContent = details.hidden ? "Show list" : "Hide list";
        e.target.setAttribute("aria-label", `${e.target.textContent}: ${preview}, ${at}`);
      } });
    if (!details.hidden) {
      toggleButton.textContent = "Hide list";
      toggleButton.setAttribute("aria-expanded", "true");
      toggleButton.setAttribute("aria-label", `Hide list: ${preview}, ${at}`);
    }
    const surface = { tui: "terminal", web: "this page" }[batch.surface] || batch.surface;
    return h("li", { class: "batch" },
      h("div", { class: "batch-head" },
        h("time", { datetime: new Date(batch.started * 1000).toISOString(), text: at }),
        h("span", { class: "names", title: names.join(", "), text: preview }),
        h("span", { class: "meta", text: `${surface} · ${sent.length} sent${there ? ` · ${there} already there` : ""}${left ? ` · ${left} not sent` : ""}${total ? ` · ${formatSize(total)}` : ""}` }),
        h("span", { class: "actions" }, toggleButton,
          batch.reloadable ? h("button", { type: "button", class: "link", text: "Load again", "aria-label": `Load again: ${preview}, ${at}`, onclick: () => reloadBatch(batch) }) : null,
          h("button", { type: "button", class: "link danger", text: "Delete", "aria-label": `Delete: ${preview}, ${at}`, onclick: () => deleteBatch(batch) }))),
      h("div", { class: "stamps" }, countStamps(batch.counts)),
      details);
  }));
}

async function reloadBatch(batch) {
  const unsent = state.batch ? state.batch.items.filter((i) => editable(i) && state.selected.has(i.id)) : [];
  const held = unsent.filter((i) => i.status === "held").length;
  if (unsent.length && !(await confirmDialog("Load this batch instead?",
    `The ${plural(unsent.length, "row", "rows")} ticked on the Add tab ${unsent.length === 1 ? "is" : "are"} not added and will be replaced.`
      + (held ? ` ${plural(held, "magnet", "magnets")} held for ${held === 1 ? "its" : "their"} size ${held === 1 ? "goes" : "go"} back out of qBittorrent.` : ""),
    "Load batch", "primary"))) return;
  try {
    const result = await api("POST", "/api/history/reload", { id: batch.id });
    location.hash = "#add";
    $("#input").value = "";
    state.files = [];
    renderFileChips();
    releaseHeld(state.batch);
    restoreOptions(result, batch);
    showBatch(result, { from: when(batch.finished || batch.started) });
  } catch (error) { showBanner(error.message); }
}

function restoreOptions(result, batch) {
  // A batch loaded again comes back with the category, tags and save path it was added with.
  for (const item of result.items) {
    const was = batch.results.find((r) => (item.info_hash && r.info_hash === item.info_hash) || r.display_name === item.display_name);
    if (!was || item.kind === "download") continue;
    if (was.category) item.category = was.category;
    if (was.tags && was.tags.length) item.tags = was.tags;
    if (was.save_path) item.save_path = was.save_path;
  }
}

async function deleteBatch(batch) {
  if (!(await confirmDialog("Delete this batch?", `The batch from ${when(batch.started)} is removed from the history. Nothing changes in qBittorrent or in your files.`, "Delete"))) return;
  try { await api("POST", "/api/history/delete", { id: batch.id }); } catch (error) { showBanner(error.message); }
  renderHistory();
}

async function clearHistory() {
  if (!(await confirmDialog("Forget all history?", "Every batch is removed from this computer. Nothing changes in qBittorrent or in your files.", "Forget all"))) return;
  try { await api("POST", "/api/history/clear", {}); } catch (error) { showBanner(error.message); }
  renderHistory();
  renderSlip();
}

async function renderSlip() {
  let data;
  try { data = await api("GET", "/api/history"); } catch { return; }
  const last = (data.batches || [])[0];
  const slip = $("#slip");
  slip.hidden = !last;
  if (!last) return;
  slip.replaceChildren(h("a", { href: "#history", text: `Last batch · ${when(last.finished || last.started)}` }), h("span", { class: "stamps" }, countStamps(last.counts)));
}

/* ---------- settings ---------- */

function renderSettings() {
  const status = state.status;
  if (!status) return;
  const info = qb();
  const rows = (pairs) => pairs.flatMap(([term, value]) => [h("dt", { text: term }), h("dd", {}, value)]);
  $("#settings-conn").replaceChildren(...rows([
    ["Address", h("code", { text: info.url || "—" })],
    ["Login", info.ok ? (info.user ? `as ${info.user}` : "no login (qBittorrent lets this computer in)") : "—"],
    ["qBittorrent", info.ok ? `${info.version} (WebAPI ${info.webapi})` : (info.error ? `${info.error.message} ${info.error.hint || ""}` : "—")],
    ["Default save path", h("code", { text: info.default_save_path || "—" })],
    ["Free space", formatSize(info.free_space) || "—"],
  ]));
  fillSettingsForm();
  $("#settings-config").replaceChildren("Settings live in ", h("code", { text: status.config }),
    ". The qBittorrent address and login are changed there, or with QBT_URL, QBT_USERNAME and QBT_PASSWORD; ",
    "the qBittorrent password never reaches this page. The Add tab also remembers the category, tags and ",
    "save paths you used last, in this browser.");
  const from = { "--download-dir": "set by --download-dir", QBFEED_DOWNLOAD_DIR: "set by QBFEED_DOWNLOAD_DIR" }[dl().from];
  $("#settings-downloads").replaceChildren(...rows([
    ["Folder", [h("code", { text: dl().dir || "—" }), from ? h("span", { class: "hint", text: ` (${from})` }) : null]],
    ["Free space", formatSize(dl().free_space) || "—"],
  ]));
  $("#settings-web").replaceChildren(...rows([
    ["Reach", status.lan ? "this computer and your network (web password required)" : "this computer only"],
    ["Version", `qbfeed ${status.version}`],
    ["Guide", h("a", { href: GUIDE, target: "_blank", rel: "noopener", text: "How to use qbfeed" })],
  ]));
  $("#settings-history").replaceChildren("Batches are kept in ", h("code", { text: status.history }),
    ", readable only by you. Sources can hold private tracker passkeys; forget the history to remove them. ",
    h("button", { type: "button", class: "link danger", text: "Forget all history", onclick: clearHistory }));
}

function fillSettingsForm() {
  // The form shows what is saved, unless it is being edited.
  const form = $("#defaults-form");
  if (form.dataset.dirty) return;
  const d = (state.status && state.status.defaults) || {};
  const select = $("#s-category");
  put(select, categoryOptions(d.category || "", { asFound: true }));
  select.querySelector('option[value=""]')?.remove(); // the file can't say "no category"
  select.querySelector('option[value="@input"]').textContent = "As found in the input";
  select.value = d.category || "@input";
  select.dataset.prev = select.value;
  $("#s-tags").value = (d.tags || []).join(", ");
  $("#s-save").value = d.save_path || "";
  $("#s-save").placeholder = `default: ${qb().default_save_path || "qBittorrent's own"}`;
  $("#s-paused").checked = Boolean(d.paused);
  $("#s-paused-label").textContent = `Add torrents ${stopWord()}`;
  const flag = ["--download-dir", "QBFEED_DOWNLOAD_DIR"].includes(dl().from) ? dl().from : "";
  $("#s-dir").value = dl().from === "config" ? dl().dir || "" : "";
  $("#s-dir").placeholder = "default: ~/Downloads";
  $("#s-dir").placeholder = `in use: ${dl().dir || "~/Downloads"}`;
  $("#s-dir-note").textContent = flag ? `${flag} chose this folder for this run. Leave this empty to keep using it.` : "";
  delete $("#s-dir").dataset.edited;
}

async function saveSettings(event) {
  event.preventDefault();
  const form = $("#defaults-form");
  const note = $("#s-note");
  const button = $("#s-submit");
  button.disabled = true;
  note.classList.remove("bad");
  note.textContent = "Saving…";
  const body = {
    defaults: {
      category: $("#s-category").value.startsWith("@") ? "" : $("#s-category").value,
      tags: $("#s-tags").value,
      save_path: $("#s-save").value,
      paused: $("#s-paused").checked,
    },
  };
  if ($("#s-dir").dataset.edited) body.download_dir = $("#s-dir").value; // never a flag's folder by accident
  try {
    const result = await api("POST", "/api/settings", body);
    delete form.dataset.dirty;
    if (body.defaults.save_path) rememberPath(body.defaults.save_path);
    await loadStatus(true);
    useSettingsDefaults();
    note.textContent = result.note ? `Saved. ${result.note}` : "Saved.";
  } catch (error) {
    note.classList.add("bad");
    note.textContent = `Not saved: ${error.message}.`;
  } finally {
    button.disabled = false;
  }
}

async function testConnection() {
  const result = $("#test-result");
  result.textContent = "Testing…";
  const status = await loadStatus(true);
  const info = status && status.qbittorrent;
  result.textContent = info && info.ok ? `Connected to qBittorrent ${info.version}.` : `Not connected: ${info && info.error ? info.error.short : "no answer"}.`;
}

/* ---------- keyboard ---------- */

function keyTarget(event) { return event.target instanceof Element ? event.target : document.body; }

function onEscape(event) {
  if (document.querySelector("dialog[open]")) return; // a dialog closes itself
  const target = keyTarget(event);
  if (target.matches("#list-filter, #watch-filter, #history-filter")) {
    if (!target.value) { // an empty filter lets go, back to the row you were on; a full one is cleared by the browser
      target.blur();
      const row = state.view === "watching"
        ? state.watchEls.get((state.watchView[state.watchFocus] || {}).hash)
        : document.querySelector("#rows tr.row.focus");
      if (row) row.focus();
    }
    return;
  }
  if (state.view === "add" && state.batch) {
    if (state.openId) {
      if (target.matches("input, select")) target.blur(); // keep what was typed
      const item = state.batch.items.find((i) => i.id === state.openId);
      event.preventDefault();
      if (item) toggleMore(item); else { state.openId = null; renderList(); }
      return;
    }
    if (state.query) { state.query = ""; $("#list-filter").value = ""; renderList(); return; }
    if (state.adding) {
      if (Date.now() - (state.escAt || 0) < 3000) { state.escAt = 0; stopEverything(); return; }
      state.escAt = Date.now();
      $("#budget-text").textContent = "Press Esc again to stop adding.";
      say("Press Escape again to stop adding.");
    }
    return;
  }
  if (state.view === "watching" && state.watchQuery) {
    state.watchQuery = "";
    $("#watch-filter").value = "";
    renderWatch();
  } else if (state.view === "watching" && state.watchSelected.size) {
    tickAllWatch(false);
  }
}

function onKey(event) {
  const command = event.metaKey || event.ctrlKey;
  if (command && event.key === "Enter") {
    if (state.view !== "add" || state.view === "login") return;
    event.preventDefault();
    if (event.shiftKey) addTorrents(); else findTorrents();
    return;
  }
  if (event.key === "Escape") { onEscape(event); return; }
  const target = keyTarget(event);
  const typing = target.closest("input:not([type=checkbox]), textarea, select, [contenteditable]");
  if (typing || command || event.altKey) return;
  if (event.key === "?") { $("#keys").showModal(); return; }
  const inList = Boolean(target.closest("table"));
  if ((event.key === "ArrowDown" || event.key === "ArrowUp") && !inList) return; // arrows still scroll the page
  if (state.view === "watching") { watchKey(event); return; }
  if (state.view === "history" && event.key === "/" && !$("#history-filter-wrap").hidden) {
    event.preventDefault();
    $("#history-filter").focus();
    return;
  }
  if (state.view !== "add" || !state.batch) return;
  const item = focusedItem();
  switch (event.key) {
    case "j": case "ArrowDown": event.preventDefault(); moveFocus(1); break;
    case "k": case "ArrowUp": event.preventDefault(); moveFocus(-1); break;
    case " ":
      if (item && target.closest("tr.row") && editable(item)) {
        event.preventDefault();
        toggle(item, !state.selected.has(item.id), event.shiftKey);
      }
      break;
    case "e": if (item && editable(item) && item.kind !== "download") { event.preventDefault(); toggleMore(item); } break;
    case "a": event.preventDefault(); selectAllNew(); break;
    case "x": event.preventDefault(); setAll(false); break;
    case "/": if (!$("#list-filter-wrap").hidden) { event.preventDefault(); $("#list-filter").focus(); } break;
    default: break;
  }
}

function watchKey(event) {
  const t = state.watchView[state.watchFocus];
  const target = keyTarget(event);
  switch (event.key) {
    case "j": case "ArrowDown": event.preventDefault(); moveWatchFocus(1); break;
    case "k": case "ArrowUp": event.preventDefault(); moveWatchFocus(-1); break;
    case " ":
      if (t && t.kind !== "download" && target.closest("tr[data-hash]")) {
        event.preventDefault();
        tickWatch(t.hash, !state.watchSelected.has(t.hash));
      }
      break;
    case "a": {
      event.preventDefault();
      const tickable = state.watchView.filter((w) => w.kind !== "download");
      tickAllWatch(!tickable.every((w) => state.watchSelected.has(w.hash)));
      break;
    }
    case "x": event.preventDefault(); tickAllWatch(false); break;
    case "Delete": case "Backspace": {
      const hashes = state.watchSelected.size ? [...state.watchSelected] : t && t.kind !== "download" ? [t.hash] : [];
      if (hashes.length) { event.preventDefault(); torrentAction("remove", hashes); } // Undo backs it
      break;
    }
    case "p": {
      const picked = state.watchSelected.size ? state.watchRows.filter((w) => state.watchSelected.has(w.hash)) : t && t.kind !== "download" ? [t] : [];
      if (picked.length) { event.preventDefault(); torrentAction(picked.every(isStopped) ? "start" : "stop", picked.map((w) => w.hash)); }
      break;
    }
    case "/": if (!$("#watch-tools").hidden) { event.preventDefault(); $("#watch-filter").focus(); } break;
    default: break;
  }
}

function toggleMore(item, fromButton = false) {
  state.openId = state.openId === item.id ? null : item.id;
  renderList();
  const row = document.querySelector(`tr.row[data-id="${item.id}"]`);
  const button = row && row.querySelector('[data-k="details"]');
  if (fromButton && button) button.focus({ preventScroll: true });
  else if (row) row.focus({ preventScroll: true });
  const more = document.getElementById(`more-${item.id}`);
  (more || row)?.scrollIntoView({ block: "nearest" });
}

function selectAllNew() {
  if (!state.batch || state.adding) return;
  const fresh = visibleItems().filter((i) => editable(i) && !problemOf(i));
  const allOn = fresh.every((i) => state.selected.has(i.id));
  for (const item of fresh) { if (allOn) state.selected.delete(item.id); else state.selected.add(item.id); }
  state.result = null;
  renderList();
}

function applyBulk(field, value) {
  let count = 0;
  for (const item of chosenItems()) {
    if (!editable(item) || item.kind === "download") continue;
    // Tags are added to what the input gave a row (qBittorrent's "Add tags"); only Clear empties them.
    const next = field === "tags" && value.length ? [...new Set([...(editValue(item, "tags") || []), ...value])] : value;
    setEdit(item, field, next);
    count += 1;
  }
  if (field === "save_path") rememberPath(value);
  let what;
  if (field === "tags") what = value.length ? `Tags ${value.join(", ")} added` : "Tags cleared";
  else if (field === "category") what = value ? `Category ${value}` : "No category";
  else what = value ? `Save path ${shortPath(value, 30)}` : "qBittorrent's save path";
  state.bulkDone = `${what} set on ${plural(count, "torrent", "torrents")}.`;
  say(state.bulkDone);
  renderList();
}

/* ---------- start ---------- */

function start() {
  const enter = IS_MAC ? "⌘↵" : "Ctrl+↵";
  const addKey = IS_MAC ? "⇧⌘↵" : "Ctrl+Shift+↵";
  for (const kbd of $$(".k-enter")) kbd.textContent = enter;
  for (const kbd of $$(".k-add")) kbd.textContent = addKey;
  for (const legend of $$(".stamp")) {
    const status = [...legend.classList].find((c) => SHAPES[c]);
    if (status && !legend.querySelector("svg")) { legend.prepend(mark(status)); legend.title = legend.title || MEANING[status]; }
  }
  try { setDensity(localStorage.getItem(DENSITY) === "compact"); } catch { setDensity(false); }
  $("#density").addEventListener("click", () => setDensity(!document.body.classList.contains("compact")));
  $("#find-form").addEventListener("submit", findTorrents);
  $("#files").addEventListener("change", (e) => { takeFiles(e.target.files); e.target.value = ""; });
  $("#example").addEventListener("click", () => { $("#input").value = EXAMPLE; $("#input").focus(); });
  if (navigator.clipboard && navigator.clipboard.readText && window.isSecureContext) {
    $("#paste-clip").hidden = false;
    $("#paste-clip").addEventListener("click", pasteClipboard);
  }
  $("#paste-edit").addEventListener("click", expandPaste);
  $("#paste-new").addEventListener("click", newPaste);
  $("#paste-back").addEventListener("click", () => { fold(true); $("#list-title").focus(); });
  $("#bulk-clear-tags").addEventListener("click", () => applyBulk("tags", []));
  $("#add").addEventListener("click", addTorrents);
  $("#stop").addEventListener("click", stopEverything);
  $("#paused-all").addEventListener("change", updateBudget);
  $("#select-all").addEventListener("change", (e) => setAll(e.target.checked));
  $("#fetch-all").addEventListener("click", fetchAllSizes);
  $("#phone-all").addEventListener("change", (e) => setAll(e.target.checked));
  $("#phone-show").addEventListener("change", (e) => { state.filter = e.target.value; state.focus = 0; renderList(); });
  const touch = window.matchMedia("(hover: none)");
  const filterHints = () => {
    for (const id of ["#list-filter", "#watch-filter", "#history-filter"]) $(id).placeholder = touch.matches ? "Filter by name" : "Filter by name  /";
  };
  filterHints();
  touch.addEventListener("change", filterHints);
  $("#phone-sort").addEventListener("change", (e) => {
    const sortKey = e.target.value || null;
    state.sort = { key: sortKey, dir: sortKey === "size" ? -1 : 1 };
    renderList();
  });
  $("#bulk-more").addEventListener("click", (e) => {
    const open = !$("#bulk").classList.contains("open");
    $("#bulk").classList.toggle("open", open);
    e.target.setAttribute("aria-expanded", String(open));
    if (open) $("#bulk-cat").focus();
  });
  $("#bulk-cat").addEventListener("focus", rememberPrevious);
  $("#bulk-cat").addEventListener("change", (e) => {
    if (e.target.value === "@keep") return;
    categoryChosen(e.target, (v) => { applyBulk("category", v); e.target.value = "@keep"; }, { keep: "Category…" });
  });
  $("#bulk-tags").addEventListener("change", (e) => { applyBulk("tags", e.target.value.split(",").map((t) => t.trim()).filter(Boolean)); e.target.value = ""; });
  $("#bulk-save").addEventListener("change", (e) => { applyBulk("save_path", e.target.value.trim()); e.target.value = ""; });
  $("#list-filter").addEventListener("input", (e) => { state.query = e.target.value; state.focus = 0; renderList(); });
  for (const th of $$("#found th[data-sort] button")) {
    th.addEventListener("click", () => {
      const sortKey = th.closest("th").dataset.sort;
      state.sort = state.sort.key === sortKey ? { key: sortKey, dir: -state.sort.dir } : { key: sortKey, dir: sortKey === "size" ? -1 : 1 };
      renderList();
    });
  }
  $("#d-category").addEventListener("focus", rememberPrevious);
  $("#d-category").addEventListener("change", (e) => categoryChosen(e.target, defaultsChanged, { asFound: true }));
  for (const id of ["#d-tags", "#d-save"]) $(id).addEventListener("change", defaultsChanged);
  $("#new-cat-cancel").addEventListener("click", () => $("#new-cat").close("cancel"));
  $("#new-cat form").addEventListener("submit", (e) => {
    const name = $("#new-cat-name").value.trim();
    if (e.submitter && e.submitter.value === "ok" && !validCategory(name)) {
      e.preventDefault();
      $("#new-cat-error").textContent = name
        ? "A category name can't hold a backslash, two slashes in a row, or start or end with a slash."
        : "Give the category a name.";
      $("#new-cat-name").focus();
    }
  });
  $("#watch-sort").addEventListener("change", (e) => sortWatch(e.target.value, false));
  for (const button of $$("#watch-table th[data-wsort] button")) {
    button.addEventListener("click", () => sortWatch(button.closest("th").dataset.wsort, true));
  }
  $("#watch-filter").addEventListener("input", (e) => { state.watchQuery = e.target.value; state.watchFocus = 0; renderWatch(); });
  $("#watch-all").addEventListener("change", (e) => tickAllWatch(e.target.checked));
  for (const action of ["start", "stop", "remove"]) {
    $(`#watch-${action}`).addEventListener("click", () => torrentAction(action, [...state.watchSelected]));
  }
  $("#watch-clear").addEventListener("click", () => tickAllWatch(false));
  $("#banner-close").addEventListener("click", hideBanner);
  $("#history-clear").addEventListener("click", clearHistory);
  $("#history-filter").addEventListener("input", drawHistory);
  $("#test-conn").addEventListener("click", testConnection);
  $("#defaults-form").addEventListener("submit", saveSettings);
  $("#s-dir").addEventListener("input", (e) => { e.target.dataset.edited = "1"; });
  $("#watch-phone-all").addEventListener("change", (e) => tickAllWatch(e.target.checked));
  $("#watch-show").addEventListener("change", (e) => { state.watchFilter = e.target.value; state.watchFocus = 0; renderWatch(); });
  $("#defaults-form").addEventListener("input", (e) => { e.currentTarget.dataset.dirty = "1"; $("#s-note").textContent = ""; });
  $("#s-category").addEventListener("focus", rememberPrevious);
  $("#s-category").addEventListener("change", (e) => {
    $("#defaults-form").dataset.dirty = "1";
    categoryChosen(e.target, () => {}, { asFound: true });
  });
  $("#keys-open").addEventListener("click", () => $("#keys").showModal());
  // A file dropped anywhere on the page is read and searched at once.
  let dragDepth = 0;
  const carriesFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  const veil = (on) => document.body.classList.toggle("dropping", on);
  document.addEventListener("dragenter", (e) => {
    if (!carriesFiles(e) || state.adding) return;
    dragDepth += 1;
    veil(true);
  });
  document.addEventListener("dragleave", (e) => {
    if (!carriesFiles(e)) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) veil(false);
  });
  document.addEventListener("dragover", (e) => { if (carriesFiles(e)) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    dragDepth = 0;
    veil(false);
    if (e.dataTransfer.files.length) {
      e.preventDefault();
      if (!state.adding) takeFiles(e.dataTransfer.files);
    } else if (e.target === $("#input")) {
      return; // text dropped on the box: the browser inserts it
    } else if (e.dataTransfer.getData("text")) {
      e.preventDefault();
      $("#input").value += (($("#input").value && !$("#input").value.endsWith("\n")) ? "\n" : "") + e.dataTransfer.getData("text");
    }
  });
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("POST", "/api/login", { password: $("#login-password").value });
      $("#login-password").value = "";
      document.body.classList.remove("login");
      state.view = "";
      route();
      await loadStatus();
      renderSlip();
    } catch (error) { $("#login-error").textContent = error.message; }
  });
  // Leaving the page takes held magnets back out of qBittorrent.
  window.addEventListener("pagehide", () => {
    const batch = state.batch;
    if (!batch || !batch.items.some((i) => i.status === "held")) return;
    fetch("/api/release", {
      method: "POST", keepalive: true, credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Qbfeed-Token": TOKEN },
      body: JSON.stringify({ batch: batch.batch }),
    }).catch(() => { /* the server also releases at Add */ });
  });
  document.addEventListener("keydown", onKey);
  document.addEventListener("visibilitychange", () => { if (state.view === "watching") renderWatch(); });
  window.addEventListener("hashchange", route);
  route();
  loadStatus().then(() => {
    renderSlip();
    updateWatchCount();
    setInterval(() => { loadStatus(); if (state.view !== "watching") updateWatchCount(); }, 30000);
  });
}

start();
