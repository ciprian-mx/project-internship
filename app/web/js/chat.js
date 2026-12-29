// The agent: say what you want done, see what it changed, and take it back. A pad at the right edge of every page.
import { S, again, button, date, dialog, due, fill, get, grade, h, kept, post, toast } from "./core.js";
import { connected, goOnWith, join, near, signInAgain } from "./connect.js";
import { prose } from "./assistant.js";
import * as applications from "./applications.js";
import * as find from "./find.js";

const WIDE = matchMedia("(min-width: 1480px)"); // from there on it stands beside the page, before that it lies on top of it
const EXAMPLES = ["Remove the 20 postings that fit me least", "Prepare the three best ones from startups", "Which ones close in the next two weeks?", "Never show me anything from … again", "I got this email: …"];
const C = { open: false, loaded: false, messages: [], ready: [], rev: "", busy: false, step: "", since: 0 };
const drawn = new Map(), went = new Set(); // what is on the pad, so that only what changed is drawn again, and the pages that it has opened

// ---------------------------------------------------------------- the pad
const words = h("textarea", { rows: 1, placeholder: "What should be done?", "aria-label": "What should be done?", oninput: () => (grow(), foot()),
  onkeydown: (e) => e.key === "Enter" && !e.shiftKey && !e.isComposing && (e.preventDefault(), send(words.value.trim())) });
const press = button("Send", () => (press.textContent === "Stop" ? stop() : send(words.value.trim())), "primary");
const top = h("header"), talk = h("div.talk", { role: "log", "aria-label": "Conversation", tabindex: "0" }), step = h("p.step"), more = h("details.orders");
export const pad = h("aside.chat", { "aria-label": "Agent", tabindex: "-1", hidden: true, onkeydown: (e) => e.key === "Escape" && !words.value && close() }, top, talk, h("footer", step, more, h("div.with", words, press)));

const grow = () => { words.style.height = "auto"; words.style.height = `${Math.min(words.scrollHeight + 2, 190)}px`; };
const foot = () => {
  press.textContent = C.busy && !words.value.trim() ? "Stop" : "Send";
  press.classList.toggle("primary", press.textContent === "Send");
};

export function open(quiet) {
  C.open = true;
  kept.set("chat", WIDE.matches ? "1" : "");
  pad.hidden = false;
  document.getElementById("app").classList.add("talking");
  refresh();
  if (quiet !== true) words.focus();
  showLauncher();
}
/** Ctrl+I: opens it, goes to it, and closes it again from inside. */
export const toggle = () => (C.open && pad.contains(document.activeElement) ? close() : open());
function close(stay) {
  C.open = false;
  if (stay !== true) kept.set("chat", "");
  pad.hidden = true;
  document.getElementById("app").classList.remove("talking");
  showLauncher();
  const l = document.querySelector(".tell");
  if (l && stay !== true) l.focus();
}
/** It stays open where there is room for it beside the page. */
export const start = () => kept.get("chat") && WIDE.matches && open(true);

/** What opens it, in the navigation of every page. While the pad is closed it also says what the agent is doing. */
export const launcher = () => h("button.tell", { type: "button", "aria-expanded": String(C.open), title: "Ctrl+I", onclick: () => (C.open ? words.focus() : open()) },
  C.busy ? h("span.busy", C.step || "Working") : [h("span", "Tell the agent"), h("kbd", "Ctrl I")]);
const showLauncher = () => { const l = document.querySelector(".tell"); if (l) l.replaceWith(launcher()); };

// ---------------------------------------------------------------- the conversation
async function refresh() {
  try {
    take(await get("/api/chat"));
  } catch (e) {
    if (!e.offline) toast(e.message, { bad: true });
  }
}

function take(r) {
  const last = r.messages[r.messages.length - 1] || {}, fresh = C.loaded && !C.messages.some((m) => m.id === last.id && !m.working);
  Object.assign(C, { loaded: true, messages: r.messages, ready: r.ready, rev: r.rev, busy: r.busy });
  now(r);
  paint();
  if (!last.go || last.working || went.has(last.id)) return fresh && last.by === "agent" && !last.working;
  went.add(last.id);
  if (fresh) (location.hash = last.go), aside();
  return false;
}

const now = (a) => { if (a.step !== C.step) Object.assign(C, { step: a.step, since: Date.now() }); };

/** Called whenever the app has looked at its state: draws only what is new. */
export async function sync() {
  const a = S.d.agent || {}, was = C.busy;
  C.busy = !!a.busy;
  now(a);
  if (a.rev !== C.rev && (C.open || was || C.busy)) {
    try {
      const news = take(await get("/api/chat")), last = C.messages[C.messages.length - 1] || {};
      if (news && !C.open && !C.busy) toast(last.problem || (last.text || "").split("\n")[0].slice(0, 140) || ((last.did || [])[0] || {}).text || "Done.", { bad: !!last.problem, action: open, label: "Look" });
    } catch { /* it is asked for again in a moment */ }
  } else paintStep();
  if (was !== C.busy || C.busy) showLauncher(), foot();
}
export const busy = () => C.busy;

function paintStep() {
  const s = Math.round((Date.now() - C.since) / 1000), text = `${C.step || "Thinking"}${s > 9 && C.step === "Thinking" ? ` for ${s} seconds` : ""}`;
  if (!C.busy) return void fill(step);
  if (step.textContent !== text) fill(step, h("span.busy", text));
}

function paint() {
  const low = talk.scrollHeight - talk.scrollTop - talk.clientHeight < 80, end = C.messages.length - 1, before = end >= 0 && drawn.get(C.messages[end].id);
  again(top, () => [h("h2", "Agent"), h("span.soft", connected() || (S.d.demo ? "" : "not connected yet")), C.messages.length > 0 && button("New chat", clear, "small"), h("button.x", { type: "button", "aria-label": "Close", onclick: close }, "×")]);
  if (!C.messages.length) drawn.clear(), fill(talk, intro());
  else if (!drawn.size) fill(talk);
  const ids = new Set(C.messages.map((m) => m.id));
  for (const [id, x] of drawn) if (!ids.has(id)) x.el.remove(), drawn.delete(id);
  C.messages.forEach((m, i) => {
    const last = i === end && !C.busy, key = JSON.stringify([m, last]), old = drawn.get(m.id);
    if (!old || old.key !== key) {
      const el = message(m, last);
      if (old) old.el.replaceWith(el);
      drawn.set(m.id, { el, key });
    }
    const el = drawn.get(m.id).el;
    if (talk.children[i] !== el) talk.insertBefore(el, talk.children[i] || null);
  });
  const was = more.open;
  fill(more, C.messages.length > 0 && C.ready.length > 0 && [h("summary", "Ready-made orders"), orders()]);
  more.open = was;
  more.hidden = !more.childElementCount;
  paintStep(), foot();
  if (low || !before) talk.scrollTop = C.messages.length ? talk.scrollHeight : 0;
}

const orders = () => h("ul", C.ready.map((r) => h("li", h("button", { type: "button", onclick: () => ((more.open = false), send("", r.id)) }, h("b", r.text), r.note && h("small", r.note)))));

const intro = () => h("div.hello",
  h("p", "Say what you want done, and it does it: with your postings, your applications, your to-do list and your settings."),
  h("p.soft", "You can undo every change. It never sends anything."),
  C.ready.length > 0 && h("div.orders", orders()),
  !S.d.demo && [h("p", C.ready.length ? "Or say it in your own words, for example:" : "For example:"), h("ul.examples", EXAMPLES.map((x) => h("li", h("button.link", { type: "button", onclick: () => example(x) }, x))))]);

function example(text) {
  words.value = text;
  grow(), foot(), words.focus();
  const gap = text.indexOf("…");
  if (gap >= 0) words.setSelectionRange(gap, gap + 1);
}

function message(m, last) {
  if (m.by === "you") return h("div.you", m.text.length < 900 ? m.text : [h("span", `${m.text.slice(0, 420).replace(/\s+\S*$/, "")}…`), h("details", h("summary", "The whole text"), m.text)]);
  return h("div.it", m.text && prose(m.text), (m.did || []).map(deed), m.stopped && m.text !== "Stopped." && h("p.soft", "You stopped it here."),
    m.problem && [h("p.bad", m.problem), last && h("div.row", m.sign_in && connected() && button(`Sign in to ${connected()}`, signInAgain, "small primary"), button("Try again", () => deliver("chat_again"), "small"))]);
}

/** What it changed: a slip with the names, the way there and the way back. */
function deed(s) {
  const link = (text, onclick) => h("button.link", { type: "button", onclick }, text);
  const undo = async (e) => { e.target.disabled = true; await deliver("chat_undo", { id: s.id }); await refresh(); if (!pad.contains(document.activeElement)) pad.focus(); };
  return h("div.did", { class: s.undone ? "undone" : "" }, h("b", s.text), s.about && h("small", s.about),
    s.rows ? h("ul.hits", s.rows.map(hit)) : (s.names || []).length > 0 && h("ul.names", s.names.map((n) => h("li", n)), s.more > 0 && h("li", `and ${s.more} more`)),
    s.note && h("p", s.note), s.stays && h("p", s.stays),
    (s.show || s.undo) && h("div.row", s.show && !s.undone && link(s.rows ? `Show all, ${s.more} more` : s.show.id ? "Open" : s.show.ids ? "Show them" : "Show", () => show(s)), s.undo && (s.undone ? h("span.soft", "Undone") : link("Undo", undo))));
}

/** A line of a list, with the way to its page. */
function hit(x) {
  const post = x.list === "postings", first = x.list === "tasks" ? x.title : x.company, second = x.list === "tasks" ? x.company : x.title || "No role yet";
  return h("li", h("a", { href: post ? `#/find/${x.id}` : x.list === "tasks" ? (x.app ? `#/app/${x.app}` : "#/today") : `#/app/${x.id}`, onclick: aside }, h("b", first), second && h("span", second),
    (x.place || x.date) && h("small", [x.place, x.place && x.date && ", ", x.date && (post ? `closes ${date(x.date)}` : ["due ", due(x.date)])])), x.fit !== undefined && grade({ rated: { total: x.fit, sure: x.sure } }));
}

function show(s) {
  const to = s.show, list = { find, applications }[to.page];
  if (list && to.ids) list.show(to.ids, to.title || [s.text, s.about].filter(Boolean).join(" "));
  const hash = `#/${to.page}${to.id ? `/${to.id}` : ""}${to.id && to.tab ? `/${to.tab}` : ""}`;
  location.hash === hash ? window.dispatchEvent(new Event("redraw")) : (location.hash = hash);
  aside();
}
/** Where it lies on top of the page, it makes room for what it shows. */
const aside = () => WIDE.matches || close(true);

// ---------------------------------------------------------------- saying something
async function deliver(name, body) {
  try {
    const r = await post(name, body);
    if (r.messages) take(r), (talk.scrollTop = talk.scrollHeight);
    if (r.busy) window.dispatchEvent(new Event("look"));
    return true;
  } catch (e) {
    toast(e.message, { bad: true });
  }
}
const stop = () => deliver("chat_stop");
const clear = async () => { await deliver("chat_clear"); words.focus(); };

async function send(text, ready = "") {
  if (!text && !ready) return words.focus();
  if (S.d.demo && !ready) return toast("Nobody can read this in the demo. Press one of the ready-made orders, they work without an assistant.");
  const go = async () => {
    if ((await deliver("chat", { text, ready, at: location.hash })) && !ready) (words.value = ""), grow(), foot();
  };
  const needs = ready ? ready === "week" && S.d.helper !== "folder" && !S.d.demo : true; // somebody who can write, or read
  if (needs && !connected()) return first(go);
  await go();
}

/** Nobody is connected yet: connect, and then what you wrote is done. */
function first(then) {
  const p = near(), end = () => d.close();
  goOnWith([], () => (end(), then()));
  const d = dialog(p ? `Connect ${p.name} once` : "Who should read this?", h("div.ask",
    p ? [h("p", `${p.name} is on this computer and can do this with your plan. Connect it, and it begins at once.`), join(p.id)]
      : [h("p", "The agent needs a model that understands you. Connect ChatGPT, Claude, Gemini or a model on your computer once. What you wrote stays here until then."),
        S.d.helper === "folder" && h("p.soft", "Or say it to your assistant in the folder of this app, which can do the same."), h("div.row", h("a.btn.primary", { href: "#/settings/assistant", onclick: end }, "Connect an assistant"))]),
  () => [button("Cancel", end)]);
  d.addEventListener("close", () => goOnWith([], null));
}
