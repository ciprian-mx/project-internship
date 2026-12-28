// Helpers shared by every view: elements, requests, dates, copying and messages.
const token = document.querySelector('meta[name="token"]').content;

// ---------------------------------------------------------------- elements
export function h(spec, props, ...kids) {
  const [tag, ...classes] = spec.split(".");
  const el = document.createElement(tag || "div");
  if (classes.length) el.className = classes.join(" ");
  if (props !== undefined && (props === null || typeof props !== "object" || props.nodeType || Array.isArray(props))) {
    kids.unshift(props);
    props = {};
  }
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.classList.add(...String(v).split(" ").filter(Boolean));
    else if (k === "data") Object.assign(el.dataset, v);
    else if (k === "value" || k === "checked" || k === "disabled" || k === "open") continue;
    else el.setAttribute(k, v === true ? "" : v);
  }
  put(el, kids);
  for (const k of ["value", "checked", "disabled", "open"]) if (props && props[k] !== undefined && props[k] !== null) el[k] = props[k];
  return el;
}

function put(el, kids) {
  for (const k of kids.flat(9)) if (k !== undefined && k !== null && k !== false && k !== "") el.append(k.nodeType ? k : String(k));
}

export function fill(el, ...kids) {
  el.replaceChildren();
  put(el, kids);
  return el;
}

/** Fills el again and puts the keyboard focus back onto the same control. */
export function again(el, build) {
  const sign = (x) => x.tagName + (x.getAttribute("aria-label") || (x.tagName === "SELECT" ? "" : x.textContent)), all = () => [...el.querySelectorAll("a, button, input, select, textarea, summary")];
  const now = el.ownerDocument.activeElement, on = el.contains(now) && now !== el ? now : null, before = on ? all() : [], at = before.indexOf(on);
  const nth = on ? before.filter((x) => sign(x) === sign(on)).indexOf(on) : -1, caret = on && /^(search|text|url|password|tel)$/.test(on.type) ? on.selectionStart : null;
  fill(el, build());
  if (at < 0) return;
  const after = all(), to = after.filter((x) => sign(x) === sign(on))[nth] || after[Math.min(at, after.length - 1)];
  if (!to) return;
  to.focus({ preventScroll: true });
  if (caret !== null && to.type === on.type) to.setSelectionRange(caret, caret);
}

export const link = (href, text, props) => h("a", { href, target: "_blank", rel: "noreferrer", ...props }, text);
export const small = (s) => s.charAt(0).toLowerCase() + s.slice(1);
export const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
export const list = (items, and = " and ") => (items.length < 2 ? items.join("") : items.slice(0, -1).join(", ") + and + items[items.length - 1]);

// ---------------------------------------------------------------- requests to the app
/** d: all data. beside: the small window that stays on top of a form, see sheet.js. upload: the application whose files are in the folder to upload from. */
export const S = { d: null, online: true, beside: null, upload: "" };

async function send(path, options) {
  let r;
  try {
    r = await fetch(path, options);
  } catch {
    throw Object.assign(new Error("The app is not running. Start it again, this page reconnects by itself."), { offline: true });
  }
  const data = await r.json().catch(() => ({ error: "The app gave no readable answer." }));
  if (!r.ok) throw Object.assign(new Error(data.error || "That did not work."), { status: r.status });
  return data;
}

export const get = (path) => send(path);
export const post = (name, body) => send("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json", "X-Token": token }, body: JSON.stringify(body || {}) });
export const upload = (query, file) =>
  send("/api/upload?" + new URLSearchParams({ ...query, name: file.name }), { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-Token": token }, body: file });

/** The words for a key: named("fields", "ml") is "Machine learning and AI", named("places", "US") is "United States". */
let names = {};
export function named(kind, key) {
  const o = S.d.options, lists = { places: [["Remote", "Remote"], ["Other", "Anywhere else"], ...o.countries, ...o.groups], stages: S.d.statuses };
  names[kind] = names[kind] || Object.fromEntries(lists[kind] || o[kind]);
  return names[kind][key] || key;
}

/** Puts changes into an object the way the app does it: null takes an entry away. */
export function merge(o, changes) {
  for (const [k, v] of Object.entries(changes)) {
    if (v === null) delete o[k];
    else if (typeof v === "object" && !Array.isArray(v)) merge((o[k] = o[k] || {}), v);
    else o[k] = v;
  }
  return o;
}

/** What this browser remembers, such as how you sort a list. Nothing personal. */
export const kept = {
  get: (k) => { try { return localStorage.getItem(k) || ""; } catch { return ""; } },
  set: (k, v) => { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k); } catch { /* private window */ } },
};

const hooks = new Set();
export const onData = (fn) => hooks.add(fn);
export async function load() {
  const before = S.d && S.d.version;
  S.d = await get("/api/all");
  if (before && before !== S.d.version) location.reload(); // the app was updated and started again
  S.d.byId = Object.fromEntries((S.d.apps || []).map((a) => [a.id, a]));
  names = {};
  hooks.forEach((fn) => fn());
  return S.d;
}

/** Runs a change, shows a problem as a message, and reloads the data. Returns the answer or undefined. */
export async function act(name, body, { quiet } = {}) {
  try {
    const r = await post(name, body);
    if (!quiet) await load();
    return r;
  } catch (e) {
    toast(e.message, { bad: true });
  }
}

// ---------------------------------------------------------------- dates
const DAY = 864e5;
const at = (iso) => new Date(iso.slice(0, 10) + "T12:00:00");
export const days = (iso) => Math.round((at(iso) - at(S.d.today)) / DAY);
export function date(iso, long) {
  if (!iso) return "";
  const d = at(iso);
  const year = d.getFullYear() !== at(S.d.today).getFullYear() || long;
  return d.toLocaleDateString("en-GB", { weekday: long ? undefined : "short", day: "numeric", month: "short", year: year ? "numeric" : undefined }).replace(",", "");
}
export function when(iso) {
  const n = days(iso);
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  if (n === -1) return "yesterday";
  return n < 0 ? `${-n} days ago` : `in ${n} days`;
}
/** How long ago a posting went up: "5 days ago", "3 weeks ago". */
export function ago(iso) {
  const n = -days(iso);
  if (n < 1) return "today";
  if (n === 1) return "yesterday";
  return n < 14 ? `${n} days ago` : n < 60 ? `${Math.round(n / 7)} weeks ago` : `${Math.round(n / 30)} months ago`;
}
export function due(iso) {
  if (!iso) return "";
  const n = days(iso);
  return h("span.due", { class: n < 0 ? "late" : n <= 2 ? "near" : "", title: date(iso, true) }, n < 0 ? `${-n} ${n === -1 ? "day" : "days"} late` : n <= 13 ? when(iso) : date(iso));
}
export const clock = (stamp) => (stamp ? `${when(stamp)} at ${stamp.slice(11, 16)}` : "");

// ---------------------------------------------------------------- gaps: [what only you can write]
export const GAP = /\[(?!\s*\])(?=[^[\]]*\s|[^[\]]{12,})[^[\]\n]{3,400}\](?!\()/g;
/** The places in a text that need you: its gaps, and the words that the app found in none of your sources. */
export function spots(text, words = []) {
  const out = [...text.matchAll(GAP)].map((m) => ({ at: m.index, text: m[0], gap: true }));
  for (const w of words) for (let i = text.indexOf(w); i >= 0; i = text.indexOf(w, i + w.length)) if (!/\w/.test(text[i - 1] || "") && !/\w/.test(text[i + w.length] || "")) out.push({ at: i, text: w });
  return out.sort((x, y) => x.at - y.at).filter((x, i, all) => !i || x.at >= all[i - 1].at + all[i - 1].text.length);
}
export function marked(text, words) {
  const out = [];
  let last = 0;
  for (const s of spots(text || "", words)) {
    out.push(text.slice(last, s.at), h("mark", s.text));
    last = s.at + s.text.length;
  }
  out.push((text || "").slice(last));
  return out;
}

// ---------------------------------------------------------------- copying
const mac = /Mac|iPhone|iPad/.test(navigator.platform);
/** The keys for pasting, as they are called on this computer. */
export const PASTE = mac ? "⌘V" : "Ctrl+V";
export const BAR = mac ? "⌘ Shift B" : "Ctrl+Shift+B";
/** What to do with a copied path in the window in which a browser asks for a file. */
export const INTO = mac ? "press ⌘ Shift G, paste it and press Enter" : /Win/.test(navigator.platform) ? "paste it into “File name” and press Enter" : "press Ctrl+L, paste it and press Enter";

/** Copies text at once, without waiting for the browser: for a press that also opens another tab. */
export function copyNow(text, doc = document) {
  const t = doc.createElement("textarea"), on = doc.activeElement;
  t.value = text;
  t.style.cssText = "position:fixed;opacity:0";
  (doc.querySelector("dialog[open]") || doc.body).append(t); // behind an open dialog nothing can be selected
  t.select();
  const ok = doc.execCommand("copy");
  t.remove();
  if (on && on.focus) on.focus({ preventScroll: true });
  return ok;
}

/** Copies text. el is the element that was pressed: it can be in another window (the floating sheet). */
export async function copy(text, el, note) {
  const win = (el && el.ownerDocument.defaultView) || window;
  try {
    await win.navigator.clipboard.writeText(text);
  } catch {
    if (!copyNow(text, win.document)) return toast("The browser did not allow copying. Select the text and press Ctrl+C.", { bad: true });
  }
  if (el) {
    el.classList.remove("just");
    void el.offsetWidth;
    el.classList.add("copied", "just");
  }
  if (note) toast(note);
  return true;
}

// ---------------------------------------------------------------- messages and dialogs
/** A short message, with “Undo” when there is an action. It shows up where you are: in the page or in the small window beside a form. */
export function toast(text, { bad, action, label } = {}) {
  const doc = S.beside && (document.hidden || S.beside.document.hasFocus()) ? S.beside.document : document;
  let box = doc.getElementById("toasts");
  if (!box) doc.body.append((box = h("div", { id: "toasts", role: "status", "aria-live": "polite" })));
  const t = h("div.toast", { class: bad ? "bad" : "" }, h("span", text));
  const close = () => t.remove();
  if (action) t.append(h("button", { type: "button", onclick: () => (close(), action()) }, label || "Undo"));
  t.append(h("button.x", { type: "button", "aria-label": "Close", onclick: close }, "×"));
  box.append(t);
  while (box.children.length > 3) box.firstChild.remove();
  doc.defaultView.setTimeout(close, bad ? 12000 : action ? 9000 : 4000);
}

export function dialog(title, body, buttons, kind) {
  const d = h("dialog", { "aria-label": title, class: kind || "" });
  const close = () => d.close();
  const form = h("form", { method: "dialog", onsubmit: (e) => e.preventDefault() }, h("h2", title), body, h("div.row.end", buttons(close)));
  d.append(form);
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", (e) => e.target === d && close());
  document.body.append(d);
  d.showModal();
  return d;
}

export const button = (text, onclick, kind, props) => h("button.btn", { type: "button", class: kind || "", onclick, ...props }, text);

/** A labelled input. onsave runs when the value changed and the field is left. */
export function field(label, value, onsave, { type = "text", hint, options, rows, ...props } = {}) {
  let input;
  if (options) input = h("select", props, options.map(([v, t]) => h("option", { value: v }, t)));
  else if (rows) input = h("textarea", { rows, ...props });
  else input = h("input", { type, ...props });
  input.value = value ?? "";
  if (onsave) {
    let last = input.value;
    input.addEventListener("change", () => {
      if (input.value !== last) onsave((last = input.value), input);
    });
  }
  return h("label.field", h("span", label), input, hint && h("small", hint));
}

let made = 0;
/** A list of short entries. Enter or a comma adds what you wrote, the cross takes an entry away. */
export function tags(label, values, onsave, { hint, placeholder = "Add one", options, show = (x) => x, ...props } = {}) {
  let items = [...(values || [])];
  const id = options ? `list-${(made += 1)}` : null, box = h("div.tags"), input = h("input", { placeholder, list: id, "aria-label": `${label}: add`, autocomplete: "off", ...props });
  const put = (next) => { items = next; draw(); onsave(items); };
  const add = () => {
    const has = new Set(items.map((x) => x.toLowerCase())), more = input.value.split(/[,;\n]/).map((x) => x.trim()).filter((x) => x && !has.has(x.toLowerCase()) && has.add(x.toLowerCase()));
    input.value = "";
    if (more.length) put([...items, ...more]);
  };
  const draw = () => {
    box.querySelectorAll(".tag").forEach((x) => x.remove());
    input.before(...items.map((x) => h("span.tag", show(x), h("button", { type: "button", "aria-label": `Take away ${show(x)}`, onclick: () => (put(items.filter((y) => y !== x)), input.focus()) }, "×"))));
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || (e.key === "," && input.value.trim())) e.preventDefault(), add();
    if (e.key === "Backspace" && !input.value && items.length) put(items.slice(0, -1));
  });
  input.addEventListener("change", add);
  box.append(input);
  draw();
  return h("div.field", { role: "group", "aria-label": label }, h("span", label), box, options && h("datalist", { id }, options.map((x) => h("option", { value: x }))), hint && h("small", hint));
}

/** A row of index tabs on top of a sheet. go is the start of a link, or a function for what the page does itself. */
export function tabs(name, items, current, go) {
  const links = typeof go === "string";
  const row = h("nav.tabs", { "aria-label": name }, items.map(([key, text, n, extra]) =>
    h(links ? "a" : "button", { class: extra || "", ...(links ? { href: `${go}${key}`, "aria-current": key === current ? "page" : null } : { type: "button", "aria-pressed": String(key === current), onclick: () => go(key) }) },
      h("span", text), n !== undefined && n !== "" && h("b", n))));
  const on = row.children[items.findIndex((x) => x[0] === current)];
  requestAnimationFrame(() => on && row.scrollWidth > row.clientWidth && (row.scrollLeft = on.offsetLeft - 30)); // in a narrow window
  return row;
}

/** The top of a page: what it is, one line about it, and what you can do here. */
export const head = (title, about, ...actions) => h("header.head", h("div", h("h1", title), about && h("p", about)), actions.some(Boolean) && h("div.row", actions));

export const tick = (label, on, onsave, hint) => h("label.check", h("input", { type: "checkbox", checked: on, onchange: (e) => onsave(e.target.checked) }), h("span", label, hint && h("small", hint)));

export const choice = (name, options, value, onpick) =>
  h("div.choice", { role: "group", "aria-label": name }, options.map(([v, t, n]) =>
    h("button", { type: "button", "aria-pressed": String(v === value), onclick: () => onpick(v) }, t, n !== undefined && h("b", n))));

export const select = (label, options, value, onpick) =>
  h("select", { "aria-label": label, value, onchange: (e) => onpick(e.target.value) }, options.map(([v, t]) => h("option", { value: v }, t)));

/** "Sort by" with a choice that stays for the next time you open the app. */
export function sorter(name, options, usual, redraw) {
  const last = kept.get("sort-" + name), value = options.some((o) => o[0] === last) ? last : usual;
  return { value, el: h("label.sort", "Sort by", select("Sort by", options, value, (v) => (kept.set("sort-" + name, v), redraw()))) };
}

// ---------------------------------------------------------------- the score: how well a posting fits you
/** The number as a stamp: filled for a strong fit, dashed while it is only an estimate. */
export function grade(x, big) {
  const r = x.rated;
  if (!r) return false;
  const kind = r.total >= 80 ? "strong" : r.total >= 65 ? "fair" : "weak";
  return h("span.grade", { class: `${kind}${r.sure ? "" : " guess"}${big ? " big" : ""}`, title: r.sure ? `Fit ${r.total} of 100` : `Fit about ${r.total} of 100, an estimate until the app has read the posting` }, h("span.hide", r.sure ? "Fit " : "Fit about "), r.total);
}

/** The four parts behind the number, and your skills against the posting. */
export function fitParts(x) {
  const r = x.rated;
  if (!r) return false;
  const skills = (name, items) => items.length > 0 && h("p", h("b", name), " ", items.join(", "));
  return h("section.fit", h("h3", r.sure ? `How it fits you: ${r.total} of 100` : `How it fits you: about ${r.total} of 100`),
    h("dl.meters", r.parts.map(([name, n, of, text]) => h("div", h("dt", name), h("dd.bar", { role: "img", "aria-label": `${n} of ${of}` }, h("i", { style: `width:${Math.round((100 * n) / of)}%` })), h("dd.points", `${n} of ${of}`), h("dd.soft", text)))),
    skills("You have:", r.has), skills("Not on your list:", r.lacks), (r.has.length > 0 || r.lacks.length > 0) && h("a", { href: "#/profile/me" }, "Change your skills"));
}

// ---------------------------------------------------------------- the words for a posting's check
export const VERDICT = { open: "You can apply", check: "Check first", closed: "Closed to you", unread: "Not read yet" };
export function verdict(x) {
  const v = (x.fit && x.fit.verdict) || "unread";
  return h("span.verdict", { class: v }, x.state === "gone" ? "Offline" : VERDICT[v]);
}
export function facts(x) {
  const f = (x.fit && x.fit.facts) || {};
  const rows = [["Place", x.location], ["Level", f.Level], ["Length", f.Length], ["Dates", f.Dates || x.dates], ["Start", f.Start], ["Graduation", f.Graduation], ["Pay", f.Pay || x.pay],
    ["Opens", x.opens ? date(x.opens, true) : ""], ["Deadline", x.deadline || f.Deadline ? date(x.deadline || f.Deadline, true) : ""], ["Backed by", x.kind === "research" ? "" : x.tag], ["Posted", x.posted ? date(x.posted, true) : ""], ["Found on", x.source]];
  return h("dl.facts", rows.filter((r) => r[1]).map(([k, v]) => h("div", h("dt", k), h("dd", v))));
}
export function reasons(x) {
  const f = x.fit || {};
  return [f.why && f.why.length > 0 && h("ul.why", f.why.map((w) => h("li", w))), f.quote && h("blockquote", { title: "From the posting" }, f.quote)];
}
