"use strict";
/* qbfeed web. No framework: state, a safe element helper, one renderer per view. Every
   piece of text that came from pasted input is set as text, never parsed as HTML.
   Styles are set through the CSSOM (never a style attribute), as the page's CSP requires. */

const TOKEN = document.querySelector('meta[name="qbfeed-token"]').content;
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const NARROW = window.matchMedia("(max-width: 860px)");
const GUIDE = "https://github.com/aldoruizluna/qbfeed/blob/main/docs/GUIDE.md#16-the-browser-interface";
const TINTS = ["--t-1", "--t-2", "--t-3", "--t-4", "--t-5", "--t-6"];
const SVG = "http://www.w3.org/2000/svg";
const LABELS = {
  would_add: "Would add", added: "Added", saved: "Saved", queued: "Queued", exists: "Exists",
  failed: "Failed", invalid: "Invalid", not_sent: "Not sent", sending: "Sending", downloading: "Downloading",
};
const MEANING = {
  would_add: "Not added yet. Ticked rows are added when you press Add.",
  added: "qBittorrent accepted it.",
  saved: "qbfeed downloaded the file into your download folder.",
  queued: "Accepted, but qBittorrent is still getting its details.",
  exists: "Already in qBittorrent, or already in the download folder. Nothing was sent.",
  failed: "Refused, or the file could not be downloaded. The reason is under it.",
  invalid: "Not a torrent. Nothing can be done with it.",
  not_sent: "Stopped before it was sent. Add it again to send it.",
  sending: "Being sent right now.",
  downloading: "qbfeed is downloading it.",
};
// One mark per state, so a state reads by its shape as well as its word and colour.
const SHAPES = {
  // a dashed slot: nothing placed yet
  would_add: "M4.6 2.4h6.8a2.2 2.2 0 0 1 2.2 2.2v6.8a2.2 2.2 0 0 1-2.2 2.2H4.6a2.2 2.2 0 0 1-2.2-2.2V4.6a2.2 2.2 0 0 1 2.2-2.2z",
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
};
const OPEN_FRAME = new Set(["would_add", "not_sent"]); // drawn as an outline, not filled
const CHIPS = [
  ["all", "All", null],
  ["would_add", "Would add", ["would_add"]],
  ["sent", "Added", ["added", "queued", "sending"]],
  ["saved", "Saved", ["saved", "downloading"]],
  ["exists", "Exists", ["exists"]],
  ["problems", "Problems", ["failed", "invalid", "not_sent"]],
];
const EXAMPLE = [
  "Free films from the Blender Foundation (Creative Commons), and Debian's installer:",
  "",
  "magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny",
  "magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel",
  "https://cdimage.debian.org/debian-cd/current/amd64/bt-cd/debian-13.8.0-amd64-netinst.iso.torrent",
  "",
  "A direct link to a file, which qbfeed downloads itself:",
  "https://download.blender.org/peach/bigbuckbunny_movies/BigBuckBunny_320x180.mp4",
].join("\n");
const REMEMBER = "qbfeed.defaults";

const state = {
  status: null,
  view: "add",
  files: [],
  batch: null, // { batch, items, flavors, ignored, checked, check_error, blank, probing }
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
  reviewed: true,
  jobs: new Map(), // download job id -> item, while their downloads run
  jobTimer: null,
  batchTimer: null,
  watchTimer: null,
  watchRows: [],
  watchSort: "newest",
  watchQuery: "",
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

function mark(status) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", `mark${OPEN_FRAME.has(status) ? " open" : ""}`);
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", SHAPES[status] || SHAPES.sending);
  path.setAttribute("fill-rule", "evenodd");
  svg.append(path);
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

function breakable(text) {
  // Long names break after dots, dashes and underscores, never inside a word.
  const parts = String(text).split(/(?<=[._\-/])/);
  return parts.flatMap((part, i) => (i ? [h("wbr"), part] : [part]));
}

function say(text) { $("#live").textContent = text; }

function showBanner(title, hint) {
  $("#banner-title").textContent = title;
  $("#banner-hint").textContent = hint || "";
  $("#banner-hint").hidden = !hint;
  $("#banner").hidden = false;
}

function hideBanner() { $("#banner").hidden = true; }

function confirmDialog(title, text, action) {
  const dialog = $("#confirm");
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text;
  $("#confirm-ok").textContent = action;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok"), { once: true });
  });
}

function qb() { return (state.status && state.status.qbittorrent) || {}; }
function dl() { return (state.status && state.status.downloads) || {}; }
function modern() {
  const parts = String(qb().webapi || "0").split(".").map((n) => parseInt(n, 10) || 0);
  return parts[0] > 2 || (parts[0] === 2 && (parts[1] || 0) >= 11);
}
function stopWord() { return modern() ? "stopped" : "paused"; }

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
  if (view === "watching") { renderWatch(); state.watchTimer = setInterval(renderWatch, 2000); }
  if (view === "history") renderHistory();
  if (view === "settings") renderSettings();
}

/* ---------- the paste card ---------- */

function remembered() {
  try { return JSON.parse(localStorage.getItem(REMEMBER) || "{}") || {}; } catch { return {}; }
}

function rememberDefaults() {
  try {
    localStorage.setItem(REMEMBER, JSON.stringify({
      category: $("#d-category").value, tags: $("#d-tags").value, save_path: $("#d-save").value,
    }));
  } catch { /* private browsing: nothing is remembered, nothing breaks */ }
}

function fillDefaults() {
  const info = qb();
  const defaults = (state.status && state.status.defaults) || {};
  const last = remembered();
  const select = $("#d-category");
  const current = select.value || last.category;
  select.replaceChildren(
    h("option", { value: "@input", text: "As found" }),
    h("option", { value: "", text: "No category" }),
    ...Object.keys(info.categories || {}).sort().map((name) => h("option", { value: name, text: name })),
  );
  if (current !== undefined && [...select.options].some((o) => o.value === current)) select.value = current;
  else if (defaults.category) select.value = defaults.category;
  $("#tag-list").replaceChildren(...(info.tags || []).map((tag) => h("option", { value: tag })));
  if (!$("#d-tags").value) $("#d-tags").value = last.tags !== undefined ? last.tags : (defaults.tags || []).join(", ");
  if (!$("#d-save").value && last.save_path) $("#d-save").value = last.save_path;
  $("#d-save").placeholder = categoryPath(select.value) || defaults.save_path || info.default_save_path || "qBittorrent's default";
  if (defaults.paused && !state.batch) $("#paused-all").checked = true;
}

function categoryPath(category) {
  return category && category !== "@input" ? ((qb().categories || {})[category] || "") : "";
}

function defaultsChanged(field) {
  rememberDefaults();
  $("#d-save").placeholder = categoryPath($("#d-category").value) || qb().default_save_path || "qBittorrent's default";
  if (!state.batch || state.adding) return;
  // Defaults changed after Find apply to the selected rows the user has not changed himself.
  const value = {
    category: $("#d-category").value,
    tags: $("#d-tags").value.split(",").map((t) => t.trim()).filter(Boolean),
    save_path: $("#d-save").value,
  }[field];
  if (field === "category" && value === "@input") return;
  let count = 0;
  for (const item of chosenItems()) {
    if (!editable(item) || item.kind === "download" || (state.manual[item.id] || new Set()).has(field)) continue;
    state.edits[item.id] = { ...(state.edits[item.id] || {}), [field]: value };
    count += 1;
  }
  $("#defaults-note").textContent = count ? `Applied to ${plural(count, "selected row", "selected rows")} you hadn't changed.` : "";
  renderList();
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

async function findTorrents(event, anyFile = false) {
  if (event) event.preventDefault();
  if (state.adding) return;
  const text = $("#input").value;
  if (!text.trim() && !state.files.length) {
    $("#input").focus();
    say("Paste some text or drop a file first.");
    return;
  }
  const category = $("#d-category").value;
  const defaults = { tags: $("#d-tags").value, save_path: $("#d-save").value };
  if (category !== "@input") defaults.category = category;
  rememberDefaults();
  const button = $("#find");
  button.disabled = true;
  button.querySelector(".label").textContent = "Finding…";
  try {
    const result = await api("POST", "/api/find", { text, files: state.files, defaults, any_file: anyFile });
    result.anyFile = anyFile;
    result.lines = text.trim() ? text.trim().split("\n").length : 0;
    keepEdits();
    showBatch(result);
    hideBanner();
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
  $("#defaults-note").textContent = "";
  renderList();
  const found = result.items.filter((i) => i.status !== "invalid");
  say(found.length ? `Found ${countPhrase(found)}.` : "Nothing found.");
  if (NARROW.matches) collapsePaste(result);
  const first = $("#rows tr.row");
  if (first) first.focus({ preventScroll: NARROW.matches });
  else $("#list-title").focus();
  if (result.probing) pollBatch();
}

function collapsePaste(result) {
  const lines = result.lines ? plural(result.lines, "line", "lines") : "";
  const files = state.files.length ? plural(state.files.length, "file", "files") : "";
  $("#paste-summary").textContent = ["Pasted", [lines, files].filter(Boolean).join(" and ")].join(" ");
  $("#find-form").classList.add("collapsed");
  $("#list-title").scrollIntoView({ block: "start" });
  $("#list-title").focus({ preventScroll: true });
}

function expandPaste() {
  $("#find-form").classList.remove("collapsed");
  $("#input").focus();
}

async function pollBatch() {
  clearTimeout(state.batchTimer);
  if (!state.batch) return;
  const wanted = state.batch.batch;
  let data;
  try { data = await api("GET", `/api/batch?batch=${encodeURIComponent(wanted)}`); } catch { return; }
  if (!state.batch || state.batch.batch !== wanted) return;
  mergeRows(data.items || []);
  state.batch.probing = data.probing;
  const waiting = state.batch.items.some((i) => i.fetching);
  if (data.probing || waiting) state.batchTimer = setTimeout(pollBatch, waiting ? 1500 : 700);
}

function mergeRows(rows) {
  for (const row of rows) {
    const item = state.batch.items.find((i) => i.id === row.id);
    if (!item) continue;
    const before = JSON.stringify([item.size, item.name, item.file_count, item.status, item.fetching]);
    for (const key of ["size", "name", "display_name", "files", "file_count", "info_hash", "held", "fetching"]) {
      if (row[key] !== undefined) item[key] = row[key];
    }
    const untouched = ["would_add", "exists"].includes(item.status);
    if (untouched && row.status !== item.status) {
      item.status = row.status;
      if (row.status === "exists") state.selected.delete(item.id);
    }
    if (row.held) { item.status = "queued"; item.detail = row.detail; }
    if (JSON.stringify([item.size, item.name, item.file_count, item.status, item.fetching]) !== before) refreshRow(item);
  }
  renderHead();
  updateBudget();
}

/* ---------- the found list ---------- */

function editable(item) {
  return item.status === "would_add" || Boolean(item.held && item.status === "queued");
}

function categoryNames(item) {
  const names = new Set(Object.keys(qb().categories || {}));
  if (item.category) names.add(item.category);
  return [...names].sort();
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
  for (const [key, , statuses] of CHIPS) if (statuses && statuses.includes(item.status)) return key;
  return "all";
}

function visibleItems() {
  if (!state.batch) return [];
  const query = state.query.trim().toLowerCase();
  let items = state.batch.items.filter((item) => (state.filter === "all" || chipOf(item) === state.filter)
    && (!query || (editValue(item, "rename") || item.display_name || "").toLowerCase().includes(query)));
  if (state.sort.key) {
    const value = state.sort.key === "size" ? (i) => i.size || -1 : (i) => (i.display_name || "").toLowerCase();
    items = [...items].sort((a, b) => (value(a) > value(b) ? 1 : value(a) < value(b) ? -1 : 0) * state.sort.dir);
  }
  return items;
}

function renderHead() {
  const batch = state.batch;
  if (!batch) return;
  const items = batch.items;
  const valid = items.filter((i) => i.status !== "invalid");
  const flavors = batch.flavors.length ? batch.flavors.join(", ") : "plain text";
  if (!items.length) {
    $("#list-title").textContent = batch.blank ? "Nothing to read" : "Nothing found";
  } else {
    $("#list-title").textContent = valid.length ? `Found ${countPhrase(valid)}` : "Nothing to add";
  }
  const meta = batch.from ? `loaded from History · ${batch.from}` : `read as ${flavors}`;
  const extra = batch.checked ? " · checked against qBittorrent" : "";
  const reading = batch.probing ? " · reading links for sizes…" : "";
  $("#list-meta").textContent = items.length || !batch.blank ? `${meta}${extra}${reading}` : "";
  const counts = {};
  for (const item of items) counts[chipOf(item)] = (counts[chipOf(item)] || 0) + 1;
  $("#chips").hidden = items.length < 2;
  $("#chips").replaceChildren(...CHIPS.filter(([key]) => key === "all" || counts[key]).map(([key, label]) =>
    h("button", { type: "button", class: `chip${state.filter === key ? " on" : ""}`, "aria-pressed": String(state.filter === key),
      onclick: () => { state.filter = key; state.focus = 0; renderList(); } },
    label, h("span", { class: "n", text: String(key === "all" ? items.length : counts[key]) }))));
  $("#list-filter-wrap").hidden = items.length < 8;
  const chosen = chosenItems().filter(editable);
  const bulk = chosen.filter((i) => i.kind !== "download");
  $("#bulk").hidden = state.adding || bulk.length < 2;
  $("#bulk-count").textContent = `${bulk.length} selected`;
  const bulkCat = $("#bulk-cat");
  bulkCat.replaceChildren(h("option", { value: "@keep", text: "Category…" }), h("option", { value: "", text: "No category" }),
    ...Object.keys(qb().categories || {}).sort().map((n) => h("option", { value: n, text: n })));
  bulkCat.value = "@keep";
  const selectable = visibleItems().filter(editable);
  const all = $("#select-all");
  const ticked = selectable.filter((i) => state.selected.has(i.id)).length;
  all.checked = selectable.length > 0 && ticked === selectable.length;
  all.indeterminate = ticked > 0 && ticked < selectable.length;
  all.disabled = state.adding || !selectable.length;
}

function renderList() {
  const batch = state.batch;
  const items = batch ? batch.items : [];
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
    const key = th.dataset.sort;
    th.setAttribute("aria-sort", state.sort.key === key ? (state.sort.dir > 0 ? "ascending" : "descending") : "none");
  }
  const visible = visibleItems();
  state.focus = Math.min(Math.max(state.focus, 0), Math.max(visible.length - 1, 0));
  $("#rows").replaceChildren(...visible.flatMap((item, index) => renderRow(item, index)));
  $("#filtered-out").hidden = visible.length > 0 || !items.length;
  renderIgnored();
  updateBudget();
  observeReview();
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

function renderRow(item, index) {
  const off = !state.selected.has(item.id);
  const canEdit = editable(item) && !state.adding;
  const isFocus = index === state.focus;
  const tab = isFocus ? "0" : "-1";
  const file = item.kind === "download";
  const label = editValue(item, "rename") || item.display_name;
  const include = editable(item)
    ? h("input", {
      type: "checkbox", checked: !off, disabled: state.adding, tabindex: tab, "aria-label": `Include ${label}`,
      onclick: (e) => { toggle(item, e.target.checked, e.shiftKey); },
    })
    : null;
  const open = state.openId === item.id;
  const showDetails = canEdit && !file;
  const fileCount = item.file_count ? h("span", { class: "files-count", text: plural(item.file_count, "file", "files") }) : null;
  const origin = h("span", { class: "origin" },
    h("span", { text: `${kindText(item)} · ${item.origin}` }), fileCount,
    showDetails ? h("button", {
      type: "button", class: "link", tabindex: tab, "aria-expanded": String(open), "aria-controls": `more-${item.id}`,
      text: open ? "Hide details" : "Details", onclick: () => toggleMore(item),
    }) : null,
    item.kind !== "file" && item.status !== "invalid"
      ? h("button", { type: "button", class: "link", tabindex: tab, "aria-expanded": "false",
        text: "Show source", onclick: (e) => toggleSource(item, e.target) })
      : null);
  const name = h("td", { class: "c-name" }, h("span", { class: "name", title: label }, breakable(label)), origin);
  const sizeText = formatSize(item.size);
  let sizeNote = "unknown";
  if (!sizeText) {
    if (state.batch.probing && (item.kind === "url" || file)) sizeNote = "reading…";
    else if (item.status === "exists") sizeNote = "in qBittorrent";
    else if (item.kind === "magnet") sizeNote = item.fetching ? "fetching…" : "after adding";
  }
  const size = h("td", { class: "c-size", "data-label": "Size" }, sizeText
    ? h("span", { class: "size" }, h("span", { text: sizeText }), h("span", { class: "ramp", style: { width: `${rampWidth(item.size)}px` }, "aria-hidden": "true" }))
    : h("span", { class: "unknown", text: sizeNote }));
  let categoryCell;
  let tagsCell;
  if (file) {
    const folder = dl().dir || "your downloads";
    categoryCell = h("td", { class: "c-cat", "data-label": "To" }, h("span", { class: "to-folder", title: folder, text: `to ${shortPath(folder, 26)}` }));
    tagsCell = h("td", { class: "c-tags" });
  } else if (!canEdit) {
    const category = editValue(item, "category") || "";
    categoryCell = h("td", { class: "c-cat", "data-label": "Category" },
      category ? h("span", { class: "cat-text", style: { "--tint": tint(category) }, text: category }) : h("span", { class: "unknown", text: "none" }));
    tagsCell = h("td", { class: "c-tags" }, h("span", { class: "tags-text", text: (editValue(item, "tags") || []).join(", ") }));
  } else {
    const category = editValue(item, "category") || "";
    const select = h("select", {
      class: "cat", "aria-label": `Category for ${label}`, tabindex: tab,
      style: { "--tint": tint(category) },
      onchange: (e) => { setEdit(item, "category", e.target.value); e.target.style.setProperty("--tint", tint(e.target.value)); },
    }, h("option", { value: "", text: "No category" }),
    ...categoryNames(item).map((n) => h("option", { value: n, text: n, selected: n === category })));
    categoryCell = h("td", { class: "c-cat", "data-label": "Category" }, select);
    tagsCell = h("td", { class: "c-tags" }, h("input", {
      class: "tags-input", list: "tag-list", value: (editValue(item, "tags") || []).join(", "), placeholder: "+ tag",
      "aria-label": `Tags for ${label}`, autocomplete: "off", tabindex: tab,
      onchange: (e) => setEdit(item, "tags", e.target.value.split(",").map((t) => t.trim()).filter(Boolean)),
    }));
  }
  const problem = ["failed", "invalid", "not_sent"].includes(item.status);
  const status = h("td", { class: "c-status" }, stamp(item.status, { stamped: item.stamped, lands: item.lands }),
    item.detail ? h("span", { class: `detail${problem ? " bad" : ""}`, text: item.detail }) : null);
  item.lands = false;
  const row = h("tr", {
    class: `row${off ? " off" : ""}${isFocus ? " focus" : ""}${item.status === "sending" ? " sending" : ""}${editable(item) ? "" : " final"}`,
    "data-id": item.id, tabindex: tab,
    "aria-label": `${label}, ${stampWord(item.status)}`,
    onfocusin: () => { const at = visibleItems().indexOf(item); if (at >= 0 && state.focus !== at) { state.focus = at; markFocus(); } },
  },
  h("td", { class: "c-inc" }, include), name, size, categoryCell, tagsCell, status);
  const rows = [row];
  if (open && showDetails) rows.push(renderMore(item, label));
  return rows;
}

function renderMore(item, label) {
  const tagsValue = (editValue(item, "tags") || []).join(", ");
  const splitTags = (value) => value.split(",").map((x) => x.trim()).filter(Boolean);
  const paused = editValue(item, "paused");
  const startSelect = h("select", { id: `st-${item.id}`,
    onchange: (e) => { const v = e.target.value; setEdit(item, "paused", v === "bar" ? undefined : v === "stopped"); } },
  h("option", { value: "bar", text: `As the Add bar says (${$("#paused-all").checked ? stopWord() : "start"})`, selected: paused === undefined || paused === null }),
  h("option", { value: "start", text: "Start downloading", selected: paused === false }),
  h("option", { value: "stopped", text: `Stay ${stopWord()}`, selected: paused === true }));
  const category = editValue(item, "category");
  return h("tr", { class: "more", id: `more-${item.id}` }, h("td", { colspan: "6" },
    h("div", { class: "grid3" },
      h("div", {}, h("label", { for: `sp-${item.id}`, text: "Save path" }),
        h("input", { id: `sp-${item.id}`, class: "mono", value: editValue(item, "save_path") || "",
          placeholder: categoryPath(category) || qb().default_save_path || "qBittorrent's default", autocomplete: "off",
          onchange: (e) => setEdit(item, "save_path", e.target.value) })),
      h("div", {}, h("label", { for: `rn-${item.id}`, text: "Name in qBittorrent" }),
        h("input", { id: `rn-${item.id}`, value: editValue(item, "rename") || "", placeholder: label, autocomplete: "off",
          onchange: (e) => { setEdit(item, "rename", e.target.value); } })),
      h("div", {}, h("label", { for: `st-${item.id}`, text: "After adding" }), startSelect),
      h("div", { class: "more-tags" }, h("label", { for: `tg-${item.id}`, text: "Tags" }),
        h("input", { id: `tg-${item.id}`, list: "tag-list", value: tagsValue, autocomplete: "off",
          onchange: (e) => setEdit(item, "tags", splitTags(e.target.value)) }))),
    filePicker(item)));
}

function filePicker(item) {
  if (item.file_count) {
    const files = item.files || [];
    const skip = new Set(editValue(item, "skip_files") || []);
    const keptSize = files.reduce((sum, f) => sum + (skip.has(f.path) ? 0 : f.size), 0);
    const summary = h("p", { class: "files-summary" },
      `${files.length - skip.size} of ${plural(item.file_count, "file", "files")} · ${formatSize(keptSize) || "0 B"}`,
      skip.size === files.length ? h("span", { class: "bad", text: " · choose at least one" }) : null);
    const setSkip = (next) => { setEdit(item, "skip_files", [...next]); refreshRow(item); updateBudget(); };
    return h("div", { class: "picker" },
      h("div", { class: "picker-head" }, h("strong", { text: "Files" }), summary,
        h("button", { type: "button", class: "link", text: "All", onclick: () => setSkip(new Set()) }),
        h("button", { type: "button", class: "link", text: "None", onclick: () => setSkip(new Set(files.map((f) => f.path))) })),
      h("ul", { class: "picker-files" }, files.map((f) => {
        const slash = f.path.lastIndexOf("/");
        return h("li", {}, h("label", { class: "check" },
          h("input", { type: "checkbox", checked: !skip.has(f.path),
            onchange: (e) => { const next = new Set(skip); if (e.target.checked) next.delete(f.path); else next.add(f.path); setSkip(next); } }),
          h("span", { class: "fname" }, slash > 0 ? h("span", { class: "dir", text: f.path.slice(0, slash + 1) }) : null,
            breakable(f.path.slice(slash + 1))),
          h("span", { class: "fsize", text: formatSize(f.size) || "0 B" })));
      })),
      item.file_count > files.length ? h("p", { class: "hint", text: `${item.file_count - files.length} more files are not listed here.` }) : null);
  }
  if (item.kind !== "magnet") return null;
  if (item.fetching) return h("p", { class: "picker-wait" }, h("span", { class: "spinner", "aria-hidden": "true" }), "Getting the file list from peers. This magnet is in qBittorrent, stopped until you add it.");
  if (!modern()) return h("p", { class: "hint", text: "Choosing a magnet's files before it starts needs qBittorrent 5 or later." });
  return h("p", { class: "picker-ask" },
    h("button", { type: "button", class: "btn quiet", text: "Choose its files…", onclick: () => fetchFiles(item) }),
    h("span", { class: "hint", text: " It goes into qBittorrent stopped, so the file list can arrive; it starts when you add it." }));
}

async function fetchFiles(item) {
  try {
    const row = await api("POST", "/api/files/fetch", { batch: state.batch.batch, id: item.id, edits: state.edits[item.id] || {} });
    Object.assign(item, { status: row.status, detail: row.detail, held: row.held, fetching: row.fetching, files: row.files, file_count: row.file_count });
    if (row.status === "exists") state.selected.delete(item.id);
    refreshRow(item);
    pollBatch();
  } catch (error) {
    showBanner(error.message, (error.info.qbittorrent || {}).hint);
  }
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
  } catch (error) { showBanner(error.message); }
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
  box.replaceChildren(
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
    const row = document.querySelector(`tr.row[data-id="${target.id}"]`);
    if (row) {
      row.classList.toggle("off", !on);
      const box = row.querySelector("input[type=checkbox]");
      if (box) box.checked = on;
    }
  }
  state.anchor = item.id;
  state.result = null;
  renderHead();
  updateBudget();
}

function setAll(on) {
  if (state.adding) return;
  for (const item of visibleItems()) if (editable(item)) { if (on) state.selected.add(item.id); else state.selected.delete(item.id); }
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

function updateBudget() {
  const chosen = chosenItems().filter(editable);
  const add = $("#add");
  const stop = $("#stop");
  const text = $("#budget-text");
  const fill = $("#budget-fill");
  stop.hidden = !state.adding && !state.jobs.size;
  stop.textContent = state.adding ? "Stop" : `Stop ${plural(state.jobs.size, "download", "downloads")}`;
  if (state.adding) return;
  if (!state.reviewed && chosen.length) {
    add.disabled = false;
    add.querySelector(".label").textContent = `Review ${chosen.length} ↓`;
  } else {
    add.disabled = !chosen.length;
    add.querySelector(".label").textContent = chosen.length ? `Add ${countPhrase(chosen)}` : "Add";
  }
  if (state.result && !chosen.length) {
    text.replaceChildren(h("b", { text: state.result }), " ", h("a", { href: "#watching", text: "Watch them" }));
    fill.style.setProperty("width", "0");
    return;
  }
  const torrents = chosen.filter((i) => i.kind !== "download");
  const files = chosen.filter((i) => i.kind === "download");
  const free = qb().free_space;
  if (!chosen.length) {
    text.textContent = free ? `Nothing selected · ${formatSize(free)} free in qBittorrent` : "Nothing selected";
    fill.style.setProperty("width", "0");
    fill.className = "fill";
    return;
  }
  const parts = [];
  let share = 0;
  if (torrents.length) {
    const known = torrents.reduce((sum, i) => sum + chosenSize(i), 0);
    const unknown = torrents.filter((i) => !i.size).length;
    const extra = known && unknown ? ` + ${unknown} of unknown size` : "";
    parts.push(h("b", { text: `${plural(torrents.length, "torrent", "torrents")} · ${known ? formatSize(known) : "size not known yet"}${extra}` }));
    if (free) {
      share = known / free;
      if (share > 1) parts.push(" ", h("span", { class: "over", text: `${formatSize(known - free)} more than the ${formatSize(free)} free` }));
      else if (known) parts.push(` · ${share < 0.001 ? "<0.1" : (share * 100).toFixed(1)}% of ${formatSize(free)} free`);
      else parts.push(` · ${formatSize(free)} free`);
      const base = qb().default_save_path;
      const elsewhere = torrents.some((i) => { const p = editValue(i, "save_path"); return p && p !== base; });
      if (elsewhere && base) parts.push(h("span", { class: "muted", text: ` (free space known for ${shortPath(base, 24)} only)` }));
    }
  }
  if (files.length) {
    const known = files.reduce((sum, i) => sum + (i.size || 0), 0);
    const where = shortPath(dl().dir || "your downloads", 28);
    const room = dl().free_space ? `, ${formatSize(dl().free_space)} free there` : "";
    if (parts.length) parts.push(h("br"));
    parts.push(h("b", { text: `${plural(files.length, "file", "files")}${known ? ` · ${formatSize(known)}` : ""}` }), ` to ${where}${room}`);
  }
  text.replaceChildren(...parts);
  fill.style.setProperty("width", `${Math.min(share, 1) * 100}%`);
  fill.className = `fill${share > 1 ? " over" : share > 0.9 ? " warn" : share > 0 && share < 0.02 ? " tiny" : ""}`;
}

/* ---------- adding ---------- */

async function addTorrents() {
  if (state.adding || !state.batch) return;
  if (!state.reviewed) {
    state.reviewed = true;
    const first = $("#rows tr.row");
    if (first) { first.scrollIntoView({ block: "center" }); first.focus({ preventScroll: true }); }
    updateBudget();
    return;
  }
  const order = visibleItems();
  const chosen = chosenItems().filter(editable)
    .sort((x, y) => (order.indexOf(x) + 1 || 1e9) - (order.indexOf(y) + 1 || 1e9)); // as on screen
  const empty = chosen.find((i) => i.file_count && (editValue(i, "skip_files") || []).length >= i.file_count);
  if (empty) { showBanner(`Choose at least one file of ${empty.display_name}.`, "Open its Details to tick a file, or untick the row."); return; }
  if (!chosen.length) return;
  state.adding = true;
  state.stop = false;
  state.result = null;
  document.body.classList.add("sending");
  const add = $("#add");
  add.disabled = true;
  renderHead();
  for (const row of $$("#rows tr.row")) for (const control of row.querySelectorAll("input, select")) control.disabled = true;
  const barPaused = $("#paused-all").checked;
  const notSent = [];
  const counts = {};
  state.counts = counts;
  let done = 0;
  hideBanner();
  updateBudget();
  for (const item of chosen) {
    if (state.stop) { notSent.push(item); continue; }
    add.querySelector(".label").textContent = `${NARROW.matches ? "" : "Adding "}${done + 1} of ${chosen.length}…`;
    $("#budget-text").textContent = `Sending ${item.display_name}`;
    $("#budget-fill").style.setProperty("width", `${(done / chosen.length) * 100}%`);
    item.status = "sending";
    item.detail = "";
    refreshRow(item);
    const edits = { ...(state.edits[item.id] || {}) };
    if (edits.paused === undefined || edits.paused === null) { if (barPaused) edits.paused = true; else delete edits.paused; }
    try {
      const result = await api("POST", "/api/add", { batch: state.batch.batch, id: item.id, edits });
      Object.assign(item, { status: result.status, detail: result.detail, stamped: result.stamped, lands: true, held: false, fetching: false });
      const counted = result.job ? "downloading" : result.status;
      counts[counted] = (counts[counted] || 0) + 1;
      if (result.job) { state.jobs.set(result.job, item); item.status = "downloading"; }
      state.selected.delete(item.id);
    } catch (error) {
      const qbInfo = error.info && error.info.qbittorrent;
      item.status = "not_sent";
      item.detail = "";
      notSent.push(item);
      showBanner(error.message, qbInfo ? qbInfo.hint : "");
      state.stop = true;
    }
    refreshRow(item);
    done += 1;
  }
  for (const item of notSent) {
    item.status = "not_sent";
    item.detail = item.detail || (state.stop ? "stopped before it was sent" : "");
    refreshRow(item);
    counts.not_sent = (counts.not_sent || 0) + 1;
  }
  try {
    await api("POST", "/api/finish", { batch: state.batch.batch, not_sent: notSent.map((i) => i.id) });
  } catch { /* the history is a convenience; the torrents were added either way */ }
  state.adding = false;
  document.body.classList.remove("sending");
  state.result = summaryLine(counts);
  say(state.result);
  renderList();
  updateWatchCount();
  renderSlip();
  if (state.jobs.size) followDownloads();
}

function summaryLine(counts) {
  const parts = Object.entries(counts).filter(([, n]) => n > 0)
    .map(([status, n]) => `${(LABELS[status] || status).toLowerCase()} ${n}`);
  return `Done: ${parts.join(" · ")}.`;
}

function refreshRow(item) {
  const old = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (!old) return;
  if (old.contains(document.activeElement) && document.activeElement.matches("input:not([type=checkbox]), select")) return;
  const index = visibleItems().indexOf(item);
  const [row, more] = renderRow(item, index);
  const oldMore = old.nextElementSibling && old.nextElementSibling.classList.contains("more") ? old.nextElementSibling : null;
  old.replaceWith(row);
  if (oldMore) oldMore.remove();
  if (more) row.after(more);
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
  const badge = $("#watch-count");
  const count = state.watchRows.length;
  badge.hidden = !count;
  badge.textContent = count ? String(count) : "";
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

function eta(seconds) {
  if (!seconds || seconds >= 8640000) return "—";
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  const hours = Math.floor(seconds / 3600);
  return hours < 48 ? `${hours} h ${Math.round((seconds % 3600) / 60)} min` : `${Math.round(hours / 24)} days`;
}

function watchMark(t, group) {
  // The same silhouette as the Add sheet for the same state: one shape per state.
  if (t.state === "exists") return "exists";
  if (t.state === "saved") return "saved";
  return { active: "downloading", waiting: "queued", stopped: "not_sent", problem: "failed", done: "added" }[group] || "queued";
}

function speed(value) { return value ? `${formatSize(Math.round(value))}/s` : "—"; }

async function torrentAction(action, torrent) {
  if (action === "remove" && !(await confirmDialog(`Remove ${torrent.name} from qBittorrent?`,
    "It disappears from qBittorrent's list. Whatever it already downloaded stays on disk.", "Remove"))) return;
  try {
    await api("POST", `/api/torrents/${action}`, { hashes: [torrent.hash] });
    say(`${torrent.name}: ${{ start: "started", stop: "stopped", remove: "removed from qBittorrent" }[action]}.`);
  } catch (error) { showBanner(error.message, (error.info.qbittorrent || {}).hint); }
  renderWatch();
}

function watchActions(t) {
  if (t.kind === "download") {
    return t.state === "downloading" || t.state === "queued"
      ? h("button", { type: "button", class: "btn quiet small", text: "Stop", "aria-label": `Stop downloading ${t.name}`,
        onclick: () => api("POST", "/api/download/stop", { job: t.hash }).then(renderWatch) })
      : null;
  }
  const [, group] = WORDS[t.state] || ["", "waiting"];
  const stopped = group === "stopped" || (t.state || "").startsWith("paused") || (t.state || "").startsWith("stopped");
  return [
    stopped
      ? h("button", { type: "button", class: "btn quiet small", text: "Start", "aria-label": `Start ${t.name}`, onclick: () => torrentAction("start", t) })
      : h("button", { type: "button", class: "btn quiet small", text: "Stop", "aria-label": `Stop ${t.name}`, onclick: () => torrentAction("stop", t) }),
    h("button", { type: "button", class: "btn quiet small danger", text: "Remove", "aria-label": `Remove ${t.name} from qBittorrent`, onclick: () => torrentAction("remove", t) }),
  ];
}

async function renderWatch() {
  if (document.visibilityState === "hidden") return;
  let data;
  try { data = await api("GET", "/api/watch"); } catch (error) {
    $("#watch-meta").textContent = `Can't reach qBittorrent: ${error.message}`;
    return;
  }
  state.watchRows = newestOnly(data.torrents || []);
  updateBadge();
  const query = state.watchQuery.trim().toLowerCase();
  const order = {
    newest: (a, b) => (b.added_on || 0) - (a.added_on || 0),
    progress: (a, b) => (a.progress ?? 2) - (b.progress ?? 2),
    name: (a, b) => (a.name || "").localeCompare(b.name || ""),
    size: (a, b) => (b.size || 0) - (a.size || 0),
  }[state.watchSort];
  const rows = state.watchRows.filter((t) => !query || (t.name || "").toLowerCase().includes(query)).sort(order);
  const total = state.watchRows.length;
  $("#watch-empty").hidden = total > 0;
  $("#watch-table").hidden = total === 0;
  $("#watch-tools").hidden = total < 2;
  const active = state.watchRows.filter((t) => (WORDS[t.state] || [])[1] === "active").length;
  $("#watch-meta").textContent = total ? `${plural(total, "item", "items")} · ${active} downloading · updated every 2 seconds` : "";
  $("#watch-rows").replaceChildren(...rows.map((t) => {
    const file = t.kind === "download";
    const progress = t.progress === null || t.progress === undefined ? null : Math.round(t.progress * 1000) / 10;
    const [word, group] = WORDS[t.state] || [t.state || "unknown", "waiting"];
    const done = progress !== null && progress >= 100;
    return h("tr", { class: `w-${group}` },
      h("td", { class: "c-name" }, h("span", { class: "name", title: t.name || t.hash }, breakable(t.name || t.hash)),
        h("span", { class: "origin", text: file ? (["downloading", "queued"].includes(t.state) ? "file qbfeed is saving" : "file in your download folder") : (t.category || "torrent") })),
      h("td", { class: "c-prog", "data-label": "Progress" }, progress === null
        ? h("span", { class: "unknown", text: formatSize(t.received) ? `${formatSize(t.received)} so far` : "—" })
        : h("div", { class: "prog", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(progress), "aria-label": `${t.name} progress` },
          h("div", { class: "track" }, h("div", { class: `fill${done ? " done" : ""}`, style: { width: `${progress}%` } })),
          h("span", { class: "pct", text: `${progress}%` }))),
      h("td", { class: "c-state", "data-label": "State" }, h("span", { class: `state-word ${group}` }, mark(watchMark(t, group)), h("span", { text: word })),
        t.detail && file && !["downloading", "queued"].includes(t.state) ? h("span", { class: "detail", text: t.detail }) : null),
      h("td", { class: "num", "data-label": "Down", text: speed(t.dlspeed) }),
      h("td", { class: "num", "data-label": "Up", text: file ? "—" : speed(t.upspeed) }),
      h("td", { class: "num", "data-label": "Time left", text: done ? "done" : file ? "—" : eta(t.eta) }),
      h("td", { class: "num", "data-label": "Size", text: formatSize(t.size) || "—" }),
      h("td", { class: "c-act" }, watchActions(t)));
  }));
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
  return Object.entries(counts).map(([status, n]) => stamp(status, { count: n }));
}

async function renderHistory() {
  let data;
  try { data = await api("GET", "/api/history"); } catch (error) { showBanner(error.message); return; }
  const batches = data.batches || [];
  $("#history-empty").hidden = batches.length > 0;
  $("#history-clear").hidden = batches.length === 0;
  $("#history-meta").textContent = batches.length ? `${plural(batches.length, "batch", "batches")}, newest first, kept on this computer.` : "";
  $("#batches").replaceChildren(...batches.map((batch) => {
    const at = when(batch.started);
    const names = batch.results.map((r) => r.display_name || r.name || r.source);
    const total = batch.results.reduce((sum, r) => sum + (r.size || 0), 0);
    const preview = names.slice(0, 2).join(", ") + (names.length > 2 ? ` +${names.length - 2} more` : "");
    const details = h("table", { hidden: true, class: "batch-list" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Name" }), h("th", { scope: "col", text: "Size" }), h("th", { scope: "col", text: "Category" }), h("th", { scope: "col", text: "Status" }))),
      h("tbody", {}, batch.results.map((r) => h("tr", {},
        h("td", {}, h("span", { class: "name" }, breakable(r.display_name || r.name || r.source))),
        h("td", { class: "num", text: formatSize(r.size) || "—" }),
        h("td", { text: r.kind === "download" ? "file" : (r.category || "—") }),
        h("td", {}, stamp(r.status, { stamped: batch.finished }), r.detail ? h("span", { class: "detail", text: r.detail }) : null)))));
    const toggleButton = h("button", { type: "button", class: "link", "aria-expanded": "false", text: "Show list", "aria-label": `Show the list of the batch from ${at}`,
      onclick: (e) => { details.hidden = !details.hidden; e.target.setAttribute("aria-expanded", String(!details.hidden)); e.target.textContent = details.hidden ? "Show list" : "Hide list"; } });
    const surface = { tui: "terminal", web: "this page" }[batch.surface] || batch.surface;
    return h("li", { class: "batch" },
      h("div", { class: "batch-head" },
        h("time", { datetime: new Date(batch.started * 1000).toISOString(), text: at }),
        h("span", { class: "names", title: names.join(", "), text: preview }),
        h("span", { class: "meta", text: `${surface} · ${plural(batch.results.length, "item", "items")}${total ? ` · ${formatSize(total)}` : ""}` }),
        h("span", { class: "actions" }, toggleButton,
          batch.reloadable ? h("button", { type: "button", class: "link", text: "Load again", "aria-label": `Load the batch from ${at} again`, onclick: () => reloadBatch(batch) }) : null,
          h("button", { type: "button", class: "link danger", text: "Delete", "aria-label": `Delete the batch from ${at}`, onclick: () => deleteBatch(batch) }))),
      h("div", { class: "stamps" }, countStamps(batch.counts)),
      details);
  }));
}

async function reloadBatch(batch) {
  try {
    const result = await api("POST", "/api/history/reload", { id: batch.id });
    location.hash = "#add";
    $("#input").value = "";
    state.files = [];
    renderFileChips();
    showBatch(result, { from: when(batch.started) });
  } catch (error) { showBanner(error.message); }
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
  slip.replaceChildren(h("a", { href: "#history", text: `Last batch · ${when(last.started)}` }), h("span", { class: "stamps" }, countStamps(last.counts)));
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
  const d = status.defaults || {};
  $("#settings-defaults").replaceChildren(...rows([
    ["Category", d.category || "from the input"],
    ["Tags", d.tags && d.tags.length ? d.tags.join(", ") : "none"],
    ["Save path", d.save_path ? h("code", { text: d.save_path }) : "qBittorrent's default"],
    [stopWord()[0].toUpperCase() + stopWord().slice(1), d.paused ? "yes" : "no"],
  ]));
  $("#settings-config").replaceChildren("Change these and the qBittorrent address in ", h("code", { text: status.config }),
    ", or with QBT_URL, QBT_USERNAME and QBT_PASSWORD. The qBittorrent password never reaches this page. ",
    "The Add tab also remembers the category, tags and save path you used last, in this browser.");
  $("#settings-downloads").replaceChildren(...rows([
    ["Folder", h("code", { text: dl().dir || "—" })],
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

async function testConnection() {
  const result = $("#test-result");
  result.textContent = "Testing…";
  const status = await loadStatus(true);
  const info = status && status.qbittorrent;
  result.textContent = info && info.ok ? `Connected to qBittorrent ${info.version}.` : `Not connected: ${info && info.error ? info.error.short : "no answer"}.`;
}

/* ---------- keyboard ---------- */

function onKey(event) {
  const command = event.metaKey || event.ctrlKey;
  if (command && event.shiftKey && event.key === "Enter") { event.preventDefault(); if (state.view === "add") addTorrents(); return; }
  if (command && event.key === "Enter") { findTorrents(event); return; }
  if (event.key === "Escape" && state.adding) { stopEverything(); return; }
  const typing = event.target.closest("input:not([type=checkbox]), textarea, select, [contenteditable]");
  if (typing || command || event.altKey) return;
  if (event.key === "?") { $("#keys").showModal(); return; }
  if (state.view !== "add" || !state.batch) return;
  const item = focusedItem();
  switch (event.key) {
    case "j": case "ArrowDown": event.preventDefault(); moveFocus(1); break;
    case "k": case "ArrowUp": event.preventDefault(); moveFocus(-1); break;
    case " ":
      if (item && event.target.closest("tr.row") && editable(item)) {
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

function toggleMore(item) {
  state.openId = state.openId === item.id ? null : item.id;
  renderList();
  const row = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (row) row.focus();
}

function selectAllNew() {
  if (!state.batch || state.adding) return;
  const fresh = visibleItems().filter((i) => i.status === "would_add");
  const allOn = fresh.every((i) => state.selected.has(i.id));
  for (const item of fresh) { if (allOn) state.selected.delete(item.id); else state.selected.add(item.id); }
  state.result = null;
  renderList();
}

function applyBulk(field, value) {
  for (const item of chosenItems()) {
    if (!editable(item) || item.kind === "download") continue;
    setEdit(item, field, value);
  }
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
  $("#find-form").addEventListener("submit", findTorrents);
  $("#files").addEventListener("change", (e) => { takeFiles(e.target.files); e.target.value = ""; });
  $("#example").addEventListener("click", () => { $("#input").value = EXAMPLE; $("#input").focus(); });
  $("#paste-edit").addEventListener("click", expandPaste);
  $("#add").addEventListener("click", addTorrents);
  $("#stop").addEventListener("click", stopEverything);
  $("#paused-all").addEventListener("change", updateBudget);
  $("#select-all").addEventListener("change", (e) => setAll(e.target.checked));
  $("#bulk-cat").addEventListener("change", (e) => { if (e.target.value !== "@keep") applyBulk("category", e.target.value); });
  $("#bulk-tags").addEventListener("change", (e) => { applyBulk("tags", e.target.value.split(",").map((t) => t.trim()).filter(Boolean)); e.target.value = ""; });
  $("#bulk-clear").addEventListener("click", () => setAll(false));
  $("#list-filter").addEventListener("input", (e) => { state.query = e.target.value; state.focus = 0; renderList(); });
  for (const th of $$("#found th[data-sort] button")) {
    th.addEventListener("click", () => {
      const key = th.closest("th").dataset.sort;
      state.sort = state.sort.key === key ? { key, dir: -state.sort.dir } : { key, dir: key === "size" ? -1 : 1 };
      renderList();
    });
  }
  for (const [id, field] of [["#d-category", "category"], ["#d-tags", "tags"], ["#d-save", "save_path"]]) {
    $(id).addEventListener("change", () => defaultsChanged(field));
  }
  $("#watch-sort").addEventListener("change", (e) => { state.watchSort = e.target.value; renderWatch(); });
  $("#watch-filter").addEventListener("input", (e) => { state.watchQuery = e.target.value; renderWatch(); });
  $("#banner-close").addEventListener("click", hideBanner);
  $("#history-clear").addEventListener("click", clearHistory);
  $("#test-conn").addEventListener("click", testConnection);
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
