// The copy sheet: every value a form may ask for. One press copies it. It can float above other windows.
import { copy, fill, h, marked, toast } from "./core.js";

const done = new Map(); // application id -> labels copied since the page was opened

export function sheet(appId, groups) {
  const copied = done.get(appId) || done.set(appId, new Set()).get(appId);
  const press = (r, text, key) => async (e) => {
    const row = e.currentTarget.closest(".copy");
    if (await copy(text, row)) copied.add(key), count();
  };
  const row = (g, r) => {
    const key = `${g.title}/${r.label}`;
    return h("div.copy", { class: `${copied.has(key) ? "copied" : ""} ${r.long ? "long" : ""}`, data: { find: `${r.label} ${r.value}`.toLowerCase() } },
      h("button.main", { type: "button", onclick: press(r, r.value, key), title: r.long ? r.value : "Copy" }, h("span", r.label), h("b", r.long ? marked(r.value) : r.value)),
      r.alt.length > 0 && h("div.alts", r.alt.map((x) => h("button", { type: "button", onclick: press(r, x, key), title: "Copy this form" }, x))));
  };
  const total = h("small");
  const count = () => fill(total, copied.size ? `${copied.size} copied` : "");
  const body = h("div", groups.map((g) => h("section", h("h3", g.title), g.rows.map((r) => row(g, r)))));
  const find = h("input", { type: "search", placeholder: "Find a field", "aria-label": "Find a field", oninput: () => {
    const words = find.value.toLowerCase().split(/\s+/).filter(Boolean);
    body.querySelectorAll(".copy").forEach((el) => (el.hidden = !words.every((w) => el.dataset.find.includes(w))));
    body.querySelectorAll("section").forEach((s) => (s.hidden = !s.querySelector(".copy:not([hidden])")));
  } });
  count();
  return h("div.sheet", h("div.sheet-top", find, total), body);
}

let floating = null;
const isFloating = () => floating && !floating.closed;

/** Opens the sheet in a small window that stays on top (Chrome and Edge) or in a normal small window. */
export async function float(title, build) {
  if (isFloating()) floating.close();
  try {
    floating = "documentPictureInPicture" in window ? await documentPictureInPicture.requestWindow({ width: 400, height: 760 }) : window.open("", "copy-sheet", "popup,width=400,height=760");
  } catch {
    floating = window.open("", "copy-sheet", "popup,width=400,height=760");
  }
  if (!floating) return toast("The browser blocked the small window. Allow pop-ups for this page.", { bad: true });
  const doc = floating.document;
  doc.title = title;
  doc.documentElement.lang = "en";
  if (!doc.querySelector("link")) doc.head.append(Object.assign(doc.createElement("link"), { rel: "stylesheet", href: location.origin + "/style.css" }));
  doc.body.className = "floating";
  doc.body.replaceChildren(h("h1", title), build());
  return floating;
}
