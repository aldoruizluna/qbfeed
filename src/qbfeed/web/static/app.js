"use strict";
/* qbfeed web. No framework: state, a safe element helper, one renderer per view. Every
   piece of text that came from pasted input is set as text, never parsed as HTML. */

const TOKEN = document.querySelector('meta[name="qbfeed-token"]').content;
const $ = (selector, root = document) => root.querySelector(selector);
const TINTS = ["--t-salmon", "--t-blue", "--t-green", "--t-yellow", "--t-lilac", "--t-sand"];
const LABELS = {
  would_add: "Would add", added: "Added", queued: "Queued", exists: "Exists",
  failed: "Failed", invalid: "Invalid", not_sent: "Not sent", sending: "Sending…",
};
const EXAMPLE = [
  "Free films from the Blender Foundation (Creative Commons), and Debian's installer:",
  "",
  "magnet:?xt=urn:btih:dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c&dn=Big+Buck+Bunny",
  "magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel",
  "https://cdimage.debian.org/debian-cd/current/amd64/bt-cd/debian-13.8.0-amd64-netinst.iso.torrent",
].join("\n");

const state = {
  status: null,
  view: "add",
  files: [],
  batch: null, // { id, items, flavors, ignored, checked, check_error }
  selected: new Set(),
  open: new Set(),
  edits: {},
  focus: -1,
  adding: false,
  stop: false,
  watchTimer: null,
  added: 0,
};

/* ---------- helpers ---------- */

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "style") el.setAttribute("style", value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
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
  return Math.round(4 + Math.min(Math.log10(mib) / 5, 1) * 60);
}

function tint(category) {
  if (!category) return "var(--t-none)";
  let hash = 0;
  for (const ch of category) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return `var(${TINTS[hash % TINTS.length]})`;
}

function stampText(status, stamped) {
  if (status === "added" && stamped) {
    const when = new Date(stamped * 1000);
    const day = when.toLocaleDateString(undefined, { day: "numeric", month: "short" });
    const time = when.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    return `Added · ${day} ${time}`;
  }
  return LABELS[status] || status;
}

function stamp(status, stamped, lands) {
  return h("span", { class: `stamp ${status}${lands ? " lands" : ""}`, text: stampText(status, stamped) });
}

function plural(count, one, many) { return `${count} ${count === 1 ? one : many}`; }

function say(text) { $("#live").textContent = text; }

function showBanner(title, hint) {
  $("#banner-title").textContent = title;
  $("#banner-hint").textContent = hint || "";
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
  if (state.view === "settings") renderSettings();
  return state.status;
}

function host(url) {
  try { return new URL(url).host; } catch { return url; }
}

function renderConnection(problem) {
  const conn = $("#conn");
  const qb = state.status && state.status.qbittorrent;
  conn.classList.toggle("ok", Boolean(qb && qb.ok));
  conn.classList.toggle("bad", !qb || !qb.ok);
  if (qb && qb.ok) {
    const free = formatSize(qb.free_space);
    $("#conn-text").textContent = `qBittorrent ${qb.version} · ${host(qb.url)}${free ? ` · ${free} free` : ""}`;
    conn.title = "Connection details";
  } else {
    const reason = problem || (qb && qb.error && qb.error.short) || "not connected";
    $("#conn-text").textContent = `qBittorrent: ${reason}`;
    conn.title = (qb && qb.error && qb.error.hint) || "";
  }
  updateBudget();
}

function showLogin() {
  state.view = "login";
  for (const view of document.querySelectorAll(".view")) view.hidden = view.dataset.view !== "login";
  for (const link of document.querySelectorAll(".tabs a")) link.removeAttribute("aria-current");
  $("#login-password").focus();
}

function route() {
  const wanted = (location.hash || "#add").slice(1);
  const view = ["add", "watching", "history", "settings"].includes(wanted) ? wanted : "add";
  state.view = view;
  for (const section of document.querySelectorAll(".view")) section.hidden = section.dataset.view !== view;
  for (const link of document.querySelectorAll(".tabs a")) {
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

function fillDefaults() {
  const qb = (state.status && state.status.qbittorrent) || {};
  const defaults = (state.status && state.status.defaults) || {};
  const select = $("#d-category");
  const current = select.value;
  select.replaceChildren(
    h("option", { value: "@input", text: "From the input" }),
    h("option", { value: "", text: "No category" }),
    ...Object.keys(qb.categories || {}).sort().map((name) => h("option", { value: name, text: name })),
  );
  if (current) select.value = current;
  else if (defaults.category) select.value = defaults.category;
  $("#tag-list").replaceChildren(...(qb.tags || []).map((tag) => h("option", { value: tag })));
  if (!$("#d-tags").value && defaults.tags && defaults.tags.length) $("#d-tags").value = defaults.tags.join(", ");
  $("#d-save").placeholder = defaults.save_path || qb.default_save_path || "qBittorrent's default";
  if (defaults.paused) $("#d-paused").checked = true;
}

function readFiles(fileList) {
  const reads = [...fileList].map((file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ name: file.name, data: String(reader.result).split(",")[1] || "" });
    reader.onerror = () => reject(new Error(`${file.name} could not be read`));
    reader.readAsDataURL(file);
  }));
  return Promise.all(reads).then((files) => {
    state.files.push(...files);
    const list = $("#file-list");
    list.hidden = state.files.length === 0;
    list.replaceChildren(
      plural(state.files.length, "file", "files") + ": ",
      state.files.map((f) => f.name).join(", "),
      " ",
      h("button", { type: "button", class: "link", text: "Remove", onclick: () => { state.files = []; list.hidden = true; } }),
    );
  });
}

async function findTorrents(event) {
  if (event) event.preventDefault();
  if (state.adding) return;
  const text = $("#input").value;
  if (!text.trim() && !state.files.length) {
    $("#input").focus();
    say("Paste some text or choose .torrent files first.");
    return;
  }
  const category = $("#d-category").value;
  const defaults = {
    tags: $("#d-tags").value,
    save_path: $("#d-save").value,
    paused: $("#d-paused").checked,
  };
  if (category !== "@input") defaults.category = category;
  const button = $("#find");
  button.disabled = true;
  button.firstChild.textContent = "Finding… ";
  try {
    const result = await api("POST", "/api/find", { text, files: state.files, defaults });
    showBatch(result);
    hideBanner();
  } catch (error) {
    showBanner(error.message, "");
  } finally {
    button.disabled = false;
    button.firstChild.textContent = "Find torrents ";
  }
}

function showBatch(result) {
  state.batch = result;
  state.selected = new Set(result.items.filter((i) => i.status === "would_add").map((i) => i.id));
  state.open = new Set();
  state.edits = {};
  state.focus = result.items.length ? 0 : -1;
  renderList();
  const count = result.items.filter((i) => i.status !== "invalid").length;
  say(count ? `Found ${plural(count, "torrent", "torrents")}.` : "No torrents found.");
}

/* ---------- the found list ---------- */

function categoryNames(item) {
  const qb = (state.status && state.status.qbittorrent) || {};
  const names = new Set(Object.keys(qb.categories || {}));
  if (item.category) names.add(item.category);
  return [...names].sort();
}

function editValue(item, key) {
  const edits = state.edits[item.id] || {};
  return key in edits ? edits[key] : item[key];
}

function setEdit(item, key, value) {
  state.edits[item.id] = { ...(state.edits[item.id] || {}), [key]: value };
}

function renderList() {
  const batch = state.batch;
  const items = batch ? batch.items : [];
  const valid = items.filter((i) => i.status !== "invalid");
  $("#empty").hidden = Boolean(batch);
  $("#found").hidden = !batch || !items.length;
  $("#select-new").hidden = !valid.some((i) => i.status === "would_add");
  if (!batch) return;

  const flavors = batch.flavors.length ? batch.flavors.join(", ") : "plain text";
  if (!items.length) {
    $("#list-title").textContent = batch.blank ? "Nothing to read" : "No torrents found";
    $("#list-meta").textContent = batch.blank ? "" : `read as ${flavors}`;
    $("#empty").hidden = false;
  } else {
    $("#list-title").textContent = valid.length ? `Found ${plural(valid.length, "torrent", "torrents")}` : "Nothing to add";
    $("#list-meta").textContent = `read as ${flavors}${batch.checked ? " · checked against qBittorrent" : ""}`;
  }
  const notice = $("#list-notice");
  notice.hidden = !batch.check_error;
  if (batch.check_error) notice.textContent = `Couldn't check what qBittorrent already has: ${batch.check_error.short}.`;

  $("#rows").replaceChildren(...items.flatMap((item, index) => renderRow(item, index)));
  renderIgnored();
  updateBudget();
}

function renderRow(item, index) {
  const off = !state.selected.has(item.id);
  const invalid = item.status === "invalid";
  const label = item.display_name;
  const include = h("input", {
    type: "checkbox", checked: !off, disabled: invalid || state.adding,
    "aria-label": `Include ${label}`,
    onchange: (e) => { toggle(item, e.target.checked); },
  });
  const sourceLine = h("span", { class: "origin" },
    `${{ magnet: "magnet", url: ".torrent link", file: ".torrent file" }[item.kind] || item.kind} · ${item.origin}`,
    invalid ? null : h("button", {
      type: "button", class: "link", "aria-expanded": String(state.open.has(item.id)),
      text: state.open.has(item.id) ? "Hide details" : "Details", onclick: () => toggleMore(item),
    }),
    item.kind === "url" || item.kind === "magnet"
      ? h("button", { type: "button", class: "link", text: "Show source", onclick: (e) => revealSource(item, e.target) })
      : null);
  const name = h("td", { class: "c-name" }, h("span", { class: "name", text: editValue(item, "rename") || label }), sourceLine);
  const sizeText = formatSize(item.size);
  const size = h("td", { class: "c-size size" }, sizeText
    ? [sizeText, h("span", { class: "ramp", style: `width:${rampWidth(item.size)}px`, "aria-hidden": "true" })]
    : h("span", { class: "unknown", text: "unknown" }));
  const category = editValue(item, "category") || "";
  const select = h("select", {
    class: "cat", "aria-label": `Category for ${label}`, disabled: invalid || state.adding,
    style: `--tint:${tint(category)}`,
    onchange: (e) => { setEdit(item, "category", e.target.value); e.target.style.setProperty("--tint", tint(e.target.value)); },
  }, h("option", { value: "", text: "No category" }),
  ...categoryNames(item).map((n) => h("option", { value: n, text: n, selected: n === category })));
  const tags = h("input", {
    class: "tags-input", list: "tag-list", value: (editValue(item, "tags") || []).join(", "),
    "aria-label": `Tags for ${label}`, disabled: invalid || state.adding, autocomplete: "off",
    onchange: (e) => setEdit(item, "tags", e.target.value.split(",").map((t) => t.trim()).filter(Boolean)),
  });
  const status = h("td", { class: "c-status" }, stamp(item.status, item.stamped, item.lands),
    item.detail ? h("span", { class: `detail${["failed", "invalid", "not_sent"].includes(item.status) ? " bad" : ""}`, text: item.detail }) : null);
  item.lands = false;
  const row = h("tr", {
    class: `row${off ? " off" : ""}${index === state.focus ? " focus" : ""}`,
    "data-id": item.id, tabindex: index === state.focus ? "0" : "-1",
    "aria-label": `${label}, ${stampText(item.status)}`,
    onfocus: () => { state.focus = index; markFocus(); },
  },
  h("td", { class: "c-inc" }, include), name, size,
  h("td", { class: "c-cat" }, select), h("td", { class: "c-tags" }, tags), status);
  const rows = [row];
  if (state.open.has(item.id) && !invalid) rows.push(renderMore(item, label));
  return rows;
}

function renderMore(item, label) {
  const qb = (state.status && state.status.qbittorrent) || {};
  return h("tr", { class: "more" }, h("td", { colspan: "6" }, h("div", { class: "grid3" },
    h("div", {}, h("label", { for: `sp-${item.id}`, text: "Save path" }),
      h("input", { id: `sp-${item.id}`, class: "mono", value: editValue(item, "save_path") || "",
        placeholder: qb.default_save_path || "qBittorrent's default", autocomplete: "off",
        onchange: (e) => setEdit(item, "save_path", e.target.value) })),
    h("div", {}, h("label", { for: `rn-${item.id}`, text: "Name in qBittorrent" }),
      h("input", { id: `rn-${item.id}`, value: editValue(item, "rename") || "", placeholder: label, autocomplete: "off",
        onchange: (e) => { setEdit(item, "rename", e.target.value); } })),
    h("div", { class: "more-tags" }, h("label", { for: `tg-${item.id}`, text: "Tags" }),
      h("input", { id: `tg-${item.id}`, list: "tag-list", value: (editValue(item, "tags") || []).join(", "),
        autocomplete: "off", onchange: (e) => setEdit(item, "tags", e.target.value.split(",").map((x) => x.trim()).filter(Boolean)) })),
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: Boolean(editValue(item, "paused")),
      onchange: (e) => setEdit(item, "paused", e.target.checked) }), "Paused"))));
}

async function revealSource(item, button) {
  try {
    const result = await api("GET", `/api/source?batch=${encodeURIComponent(state.batch.batch)}&id=${encodeURIComponent(item.id)}`);
    button.replaceWith(h("span", { class: "source", text: result.source }));
  } catch (error) { showBanner(error.message); }
}

function renderIgnored() {
  const ignored = state.batch.ignored || {};
  const parts = [];
  if (ignored.duplicates) parts.push(plural(ignored.duplicates, "duplicate", "duplicates"));
  if (ignored.web_links) parts.push(`${plural(ignored.web_links, "web link that doesn't look like a torrent", "web links that don't look like torrents")}`);
  if (ignored.bad_magnets) parts.push(`${plural(ignored.bad_magnets, "magnet link", "magnet links")} without a BitTorrent hash`);
  const line = $("#ignored");
  line.hidden = !parts.length;
  line.textContent = parts.length ? `Ignored: ${parts.join("; ")}.` : "";
}

function toggle(item, on) {
  if (item.status === "invalid" || state.adding) return;
  if (on) state.selected.add(item.id); else state.selected.delete(item.id);
  const row = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (row) {
    row.classList.toggle("off", !on);
    row.querySelector("input[type=checkbox]").checked = on;
  }
  updateBudget();
}

function markFocus() {
  const rows = [...document.querySelectorAll("#rows tr.row")];
  rows.forEach((row, index) => {
    row.classList.toggle("focus", index === state.focus);
    row.tabIndex = index === state.focus ? 0 : -1;
  });
}

function moveFocus(step) {
  const rows = [...document.querySelectorAll("#rows tr.row")];
  if (!rows.length) return;
  state.focus = Math.max(0, Math.min(rows.length - 1, state.focus + step));
  markFocus();
  rows[state.focus].focus();
  rows[state.focus].scrollIntoView({ block: "nearest" });
}

function focusedItem() {
  return state.batch && state.batch.items[state.focus];
}

function chosenItems() {
  return state.batch ? state.batch.items.filter((i) => state.selected.has(i.id)) : [];
}

function updateBudget() {
  const chosen = chosenItems();
  const button = $("#add");
  const text = $("#budget-text");
  const fill = $("#budget-fill");
  if (state.adding) return;
  button.disabled = !chosen.length;
  button.textContent = chosen.length ? `Add ${plural(chosen.length, "torrent", "torrents")}` : "Add torrents";
  const known = chosen.reduce((sum, i) => sum + (i.size || 0), 0);
  const unknown = chosen.filter((i) => !i.size).length;
  const qb = (state.status && state.status.qbittorrent) || {};
  const free = qb.free_space;
  if (!chosen.length) {
    text.textContent = free ? `Nothing selected · ${formatSize(free)} free` : "Nothing selected";
    fill.style.width = "0";
    fill.className = "fill";
    return;
  }
  const extra = known && unknown ? ` + ${unknown} of unknown size` : "";
  const parts = [h("b", { text: `${chosen.length} selected · ${known ? formatSize(known) : "size not known yet"}${extra}` })];
  let share = 0;
  if (free) {
    share = known / free;
    if (share > 1) parts.push(" ", h("span", { class: "over", text: `${formatSize(known - free)} more than the ${formatSize(free)} free` }));
    else if (known && !unknown) parts.push(` of ${formatSize(free)} free`);
    else parts.push(` · ${formatSize(free)} free`);
  }
  text.replaceChildren(...parts);
  fill.style.width = `${Math.min(share, 1) * 100}%`;
  fill.className = `fill${share > 1 ? " over" : share > 0.9 ? " warn" : ""}`;
}

/* ---------- adding ---------- */

async function addTorrents() {
  if (state.adding) { state.stop = true; return; }
  const chosen = chosenItems().filter((i) => i.status === "would_add" || i.status === "not_sent" || i.status === "failed" || i.status === "exists");
  if (!chosen.length) return;
  state.adding = true;
  state.stop = false;
  const button = $("#add");
  button.classList.add("stop");
  button.disabled = false;
  const paused = $("#paused-all").checked;
  const notSent = [];
  const counts = {};
  let done = 0;
  hideBanner();
  for (const item of chosen) {
    if (state.stop) { notSent.push(item); continue; }
    button.textContent = `Stop · ${done + 1} of ${chosen.length}`;
    $("#budget-text").textContent = `Adding ${done + 1} of ${chosen.length}…`;
    item.status = "sending";
    item.detail = "";
    refreshRow(item);
    const edits = { ...(state.edits[item.id] || {}) };
    if (paused) edits.paused = true;
    try {
      const result = await api("POST", "/api/add", { batch: state.batch.batch, id: item.id, edits });
      Object.assign(item, { status: result.status, detail: result.detail, stamped: result.stamped, lands: true });
      counts[result.status] = (counts[result.status] || 0) + 1;
      if (["added", "queued", "exists"].includes(result.status)) { state.selected.delete(item.id); state.added += 1; }
    } catch (error) {
      const qb = error.info && error.info.qbittorrent;
      item.status = "not_sent";
      item.detail = "";
      notSent.push(item);
      showBanner(error.message, qb ? qb.hint : "");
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
  button.classList.remove("stop");
  const summary = Object.entries(counts).map(([status, n]) => `${(LABELS[status] || status).toLowerCase()} ${n}`).join(" · ");
  say(`Done: ${summary}.`);
  renderList();
  const text = $("#budget-text");
  text.replaceChildren(h("b", { text: `Done: ${summary}.` }), " ", h("a", { href: "#watching", text: "Watch them" }));
  updateWatchCount();
  renderSlip();
}

function refreshRow(item) {
  const index = state.batch.items.indexOf(item);
  const old = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (!old) return;
  const [row] = renderRow(item, index);
  old.replaceWith(row);
  row.scrollIntoView({ block: "nearest" });
}

function updateWatchCount() {
  const badge = $("#watch-count");
  badge.hidden = !state.added;
  badge.textContent = state.added ? String(state.added) : "";
}

/* ---------- watching ---------- */

const STATES = {
  downloading: "downloading", forcedDL: "downloading", metaDL: "getting details", forcedMetaDL: "getting details",
  stalledDL: "waiting for peers", queuedDL: "queued", checkingDL: "checking", checkingUP: "checking",
  checkingResumeData: "checking", pausedDL: "stopped", stoppedDL: "stopped", uploading: "seeding",
  forcedUP: "seeding", stalledUP: "seeding", queuedUP: "queued", pausedUP: "complete", stoppedUP: "complete",
  moving: "moving", error: "error", missingFiles: "files missing", unknown: "unknown",
};

function eta(seconds) {
  if (!seconds || seconds >= 8640000) return "—";
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  const hours = Math.floor(seconds / 3600);
  return hours < 48 ? `${hours} h ${Math.round((seconds % 3600) / 60)} min` : `${Math.round(hours / 24)} days`;
}

async function renderWatch() {
  if (document.visibilityState === "hidden") return;
  let data;
  try { data = await api("GET", "/api/watch"); } catch (error) {
    $("#watch-meta").textContent = `Can't reach qBittorrent: ${error.message}`;
    return;
  }
  const rows = data.torrents || [];
  $("#watch-empty").hidden = rows.length > 0;
  $("#watch-table").hidden = rows.length === 0;
  $("#watch-meta").textContent = rows.length ? "What you added here, as qBittorrent reports it, every 2 seconds." : "";
  $("#watch-rows").replaceChildren(...rows.map((t) => {
    const progress = Math.round((t.progress || 0) * 1000) / 10;
    const word = STATES[t.state] || t.state || "unknown";
    return h("tr", {},
      h("td", {}, h("span", { class: "name", text: t.name || t.hash }), t.category ? h("span", { class: "origin", text: t.category }) : null),
      h("td", {}, h("div", { class: "prog", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(progress), "aria-label": `${t.name} progress` },
        h("div", { class: "track" }, h("div", { class: `fill${progress >= 100 ? " done" : ""}`, style: `width:${progress}%` })),
        h("span", { text: `${progress}%` }))),
      h("td", { class: `state${word === "error" || word === "files missing" ? " err" : ""}`, text: word }),
      h("td", { class: "num mono", text: t.dlspeed ? `${formatSize(t.dlspeed)}/s` : "—" }),
      h("td", { class: "num", text: progress >= 100 ? "done" : eta(t.eta) }),
      h("td", { class: "num mono", text: formatSize(t.size) || "—" }));
  }));
}

/* ---------- history ---------- */

function when(seconds) {
  const date = new Date(seconds * 1000);
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return sameDay ? `Today ${time}` : `${date.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} ${time}`;
}

async function renderHistory() {
  let data;
  try { data = await api("GET", "/api/history"); } catch (error) { showBanner(error.message); return; }
  const batches = data.batches || [];
  $("#history-empty").hidden = batches.length > 0;
  $("#history-clear").hidden = batches.length === 0;
  $("#history-meta").textContent = batches.length ? `${plural(batches.length, "batch", "batches")}, newest first, kept on this computer.` : "";
  $("#batches").replaceChildren(...batches.map((batch) => {
    const details = h("table", { hidden: true },
      h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "Torrent" }), h("th", { scope: "col", text: "Category" }), h("th", { scope: "col", text: "Status" }))),
      h("tbody", {}, batch.results.map((r) => h("tr", {},
        h("td", {}, h("span", { class: "name", text: r.display_name || r.name || r.source })),
        h("td", { text: r.category || "—" }),
        h("td", {}, stamp(r.status, batch.finished), r.detail ? h("span", { class: "detail", text: r.detail }) : null)))));
    const toggleButton = h("button", { type: "button", class: "link", "aria-expanded": "false", text: "Show torrents",
      onclick: (e) => { details.hidden = !details.hidden; e.target.setAttribute("aria-expanded", String(!details.hidden)); e.target.textContent = details.hidden ? "Show torrents" : "Hide torrents"; } });
    return h("li", { class: "batch" },
      h("div", { class: "batch-head" },
        h("time", { datetime: new Date(batch.started * 1000).toISOString(), text: when(batch.started) }),
        h("span", { class: "meta", text: `${batch.surface === "tui" ? "terminal" : batch.surface === "web" ? "this page" : batch.surface} · ${plural(batch.results.length, "torrent", "torrents")}` }),
        h("span", { class: "actions" }, toggleButton,
          batch.reloadable ? h("button", { type: "button", class: "link", text: "Load again", onclick: () => reloadBatch(batch) }) : null,
          h("button", { type: "button", class: "link danger", text: "Delete", "aria-label": `Delete the batch from ${when(batch.started)}`, onclick: () => deleteBatch(batch) }))),
      h("div", { class: "stamps" }, Object.entries(batch.counts).map(([status, n]) => h("span", { class: `stamp ${status}`, text: `${LABELS[status] || status} ${n}` }))),
      details);
  }));
}

async function reloadBatch(batch) {
  try {
    const result = await api("POST", "/api/history/reload", { id: batch.id });
    location.hash = "#add";
    showBatch(result);
  } catch (error) { showBanner(error.message); }
}

async function deleteBatch(batch) {
  if (!(await confirmDialog("Delete this batch?", `The batch from ${when(batch.started)} is removed from the history. Nothing changes in qBittorrent.`, "Delete"))) return;
  try { await api("POST", "/api/history/delete", { id: batch.id }); } catch (error) { showBanner(error.message); }
  renderHistory();
}

async function clearHistory() {
  if (!(await confirmDialog("Forget all history?", "Every batch is removed from this computer. Nothing changes in qBittorrent.", "Forget all"))) return;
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
  slip.replaceChildren(h("span", { text: `Last batch · ${when(last.started)}` }),
    ...Object.entries(last.counts).map(([status, n]) => h("span", { class: `stamp ${status}`, text: `${LABELS[status] || status} ${n}` })));
}

/* ---------- settings ---------- */

function renderSettings() {
  const status = state.status;
  if (!status) return;
  const qb = status.qbittorrent || {};
  const rows = (pairs) => pairs.flatMap(([term, value]) => [h("dt", { text: term }), h("dd", {}, value)]);
  $("#settings-conn").replaceChildren(...rows([
    ["Address", h("code", { text: qb.url || "—" })],
    ["Login", qb.ok ? (qb.user ? `as ${qb.user}` : "no login (qBittorrent lets this computer in)") : "—"],
    ["qBittorrent", qb.ok ? `${qb.version} (WebAPI ${qb.webapi})` : (qb.error ? `${qb.error.message} ${qb.error.hint || ""}` : "—")],
    ["Default save path", h("code", { text: qb.default_save_path || "—" })],
    ["Free space", formatSize(qb.free_space) || "—"],
  ]));
  const d = status.defaults || {};
  $("#settings-defaults").replaceChildren(...rows([
    ["Category", d.category || "from the input"],
    ["Tags", d.tags && d.tags.length ? d.tags.join(", ") : "none"],
    ["Save path", d.save_path ? h("code", { text: d.save_path }) : "qBittorrent's default"],
    ["Paused", d.paused ? "yes" : "no"],
  ]));
  $("#settings-config").replaceChildren("Change these and the qBittorrent address in ", h("code", { text: status.config }),
    ", or with QBT_URL, QBT_USERNAME and QBT_PASSWORD. The qBittorrent password never reaches this page.");
  $("#settings-web").replaceChildren(...rows([
    ["Reach", status.lan ? "this computer and your network (web password required)" : "this computer only"],
    ["Version", `qbfeed ${status.version}`],
  ]));
  $("#settings-history").replaceChildren("Batches are kept in ", h("code", { text: status.history }),
    ", readable only by you. Sources can hold private tracker passkeys; forget the history to remove them. ",
    h("button", { type: "button", class: "link danger", text: "Forget all history", onclick: clearHistory }));
}

async function testConnection() {
  const result = $("#test-result");
  result.textContent = "Testing…";
  const status = await loadStatus(true);
  const qb = status && status.qbittorrent;
  result.textContent = qb && qb.ok ? `Connected to qBittorrent ${qb.version}.` : `Not connected: ${qb && qb.error ? qb.error.short : "no answer"}.`;
}

/* ---------- keyboard ---------- */

function onKey(event) {
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") { findTorrents(event); return; }
  if (event.key === "Escape" && state.adding) { state.stop = true; return; }
  const typing = event.target.closest("input, textarea, select, [contenteditable]");
  if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key === "?") { $("#keys").showModal(); return; }
  if (state.view !== "add" || !state.batch) return;
  const item = focusedItem();
  switch (event.key) {
    case "j": case "ArrowDown": event.preventDefault(); moveFocus(1); break;
    case "k": case "ArrowUp": event.preventDefault(); moveFocus(-1); break;
    case " ": if (item && event.target.closest("tr.row")) { event.preventDefault(); toggle(item, !state.selected.has(item.id)); } break;
    case "e": if (item && item.status !== "invalid") { event.preventDefault(); toggleMore(item); } break;
    case "a": event.preventDefault(); selectAllNew(); break;
    default: break;
  }
}

function toggleMore(item) {
  if (state.open.has(item.id)) state.open.delete(item.id); else state.open.add(item.id);
  renderList();
  const row = document.querySelector(`tr.row[data-id="${item.id}"]`);
  if (row) row.focus();
}

function selectAllNew() {
  if (!state.batch || state.adding) return;
  for (const item of state.batch.items) if (item.status === "would_add") state.selected.add(item.id);
  renderList();
}

/* ---------- start ---------- */

function start() {
  $("#find-form").addEventListener("submit", findTorrents);
  $("#files").addEventListener("change", (e) => { readFiles(e.target.files).catch((err) => showBanner(err.message)); e.target.value = ""; });
  $("#example").addEventListener("click", () => { $("#input").value = EXAMPLE; $("#input").focus(); });
  $("#add").addEventListener("click", addTorrents);
  $("#paused-all").addEventListener("change", updateBudget);
  $("#select-new").addEventListener("click", selectAllNew);
  $("#banner-close").addEventListener("click", hideBanner);
  $("#history-clear").addEventListener("click", clearHistory);
  $("#test-conn").addEventListener("click", testConnection);
  const drop = $("#drop");
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    if (e.dataTransfer.files.length) readFiles(e.dataTransfer.files).catch((err) => showBanner(err.message));
    else if (e.dataTransfer.getData("text")) $("#input").value += e.dataTransfer.getData("text");
  });
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("POST", "/api/login", { password: $("#login-password").value });
      $("#login-password").value = "";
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
    api("GET", "/api/watch").then((data) => { state.added = (data.torrents || []).length; updateWatchCount(); }).catch(() => {});
    setInterval(() => loadStatus(), 30000);
  });
}

start();
