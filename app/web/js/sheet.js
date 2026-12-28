// The copy sheet: every value a form may ask for. One press copies it. It can float above other windows.
import { S, copy, fill, h, marked, toast } from "./core.js";

const done = new Map(); // application id -> labels copied since the page was opened
export const windows = () => [document, S.beside && S.beside.document].filter(Boolean);

export function sheet(appId, groups) {
  const copied = done.get(appId) || done.set(appId, new Set()).get(appId), rows = new Map();
  const press = (r, text, key) => async (e) => {
    if (!(await copy(text, e.currentTarget.closest(".copy")))) return;
    copied.add(key);
    windows().forEach((doc) => doc.querySelectorAll(".sheet").forEach((x) => x.dataset.app === appId && x.dispatchEvent(new Event("copied"))));
  };
  const row = (g, r) => {
    const key = `${g.title}/${r.label}`;
    const el = h("div.copy", { class: r.long ? "long" : "", data: { find: `${r.label} ${r.value}`.toLowerCase() } },
      h("button.main", { type: "button", onclick: press(r, r.value, key), title: r.long ? r.value : "Copy" }, h("span", r.label), h("b", r.long ? marked(r.value) : r.value)),
      r.alt.length > 0 && h("div.alts", r.alt.map((x) => h("button", { type: "button", onclick: press(r, x, key), title: "Copy this form" }, x))));
    return rows.set(key, el), el;
  };
  const total = h("small"), body = h("div.rows", groups.map((g) => h("section", h("h3", g.title), g.rows.map((r) => row(g, r)))));
  const mark = () => (rows.forEach((el, key) => el.classList.toggle("copied", copied.has(key))), fill(total, copied.size > 0 && `${copied.size} copied`));
  const find = h("input", { type: "search", placeholder: "Find a field", "aria-label": "Find a field", oninput: () => {
    const words = find.value.toLowerCase().split(/\s+/).filter(Boolean);
    body.querySelectorAll(".copy").forEach((el) => (el.hidden = !words.every((w) => el.dataset.find.includes(w))));
    body.querySelectorAll("section").forEach((s) => (s.hidden = !s.querySelector(".copy:not([hidden])")));
  } });
  mark();
  return h("div.sheet", { data: { app: appId }, oncopied: mark }, h("div.sheet-top", find, total), body);
}

// ---------------------------------------------------------------- the small window
/** Whether this browser can keep a window on top of all others: Chrome and Edge can. */
export const onTop = "documentPictureInPicture" in window;

/** Opens the small window, only after a press. Without a window on top a normal one takes its place, except when you did not ask for it (only). */
export async function openSmall(title, only) {
  const normal = () => (only ? null : window.open("", "copy-sheet", "popup,width=400,height=760")), before = S.beside;
  let w;
  try { w = onTop ? await documentPictureInPicture.requestWindow({ width: 400, height: 760 }) : normal(); } catch { w = normal(); }
  if (w && before && before !== w) before.close();
  if (!w) return void (only || toast("The browser blocked the small window. Allow pop-ups for this page.", { bad: true }));
  const doc = w.document, look = document.documentElement.dataset.look;
  doc.title = title, doc.documentElement.lang = "en";
  if (look) doc.documentElement.dataset.look = look;
  if (!doc.querySelector("link")) doc.head.append(Object.assign(doc.createElement("link"), { rel: "stylesheet", href: location.origin + "/style.css" }));
  doc.body.className = "floating";
  S.beside = w;
  w.addEventListener("pagehide", () => S.beside === w && ((S.beside = null), window.dispatchEvent(new Event("redraw"))));
  return w;
}
window.addEventListener("pagehide", () => S.beside && S.beside.close()); // its buttons need this page

/** Shows something in the small window until you close it. */
export async function float(title, build) {
  const w = await openSmall(title);
  if (w) w.document.body.replaceChildren(h("h1", title), build());
  return w;
}
