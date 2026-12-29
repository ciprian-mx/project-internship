// Connecting an assistant, once: its own program on this computer, a key, or a model that runs here. And what it may do by itself.
import { S, act, button, copy, field, h, link, load, post, tick, toast } from "./core.js";

/** The name of the connected model, or "". */
export const connected = () => (!S.d.demo && S.d.assistant && S.d.assistant.name) || "";
const provider = (id) => S.d.providers.find((p) => p.id === id);
/** The program on this computer that could do it as soon as you connect it, or undefined. */
export const near = () => provider(S.d.hands[0]);
/** The program that can work in the folder of the app: the connected one, or else the first there is. */
export const hand = () => (S.d.hands.includes((S.d.assistant || {}).provider) ? provider(S.d.assistant.provider) : near());
/** Its name on a button. */
export const who = () => connected() || (near() || { name: "an assistant" }).name;

const C = { pick: "", change: false, found: null, busy: false, problem: "", key: "", model: "", base: "", models: null, test: "", at: "", step: "", turn: 0, then: [], done: null };
/** What goes on as soon as somebody is connected: the requests that you were about to make. */
export const goOnWith = (requests, done) => Object.assign(C, { then: requests, done });
/** Draws the page again, and the button in an open dialog, which is not part of the page. */
const redraw = () => {
  window.dispatchEvent(new Event("redraw"));
  document.querySelectorAll("dialog .join").forEach((el) => el.replaceWith(join(el.dataset.id)));
};

async function finished(r) {
  const done = C.done;
  Object.assign(C, { pick: "", change: false, key: "", at: "", step: "", problem: "", then: [], done: null, busy: false, models: r.models });
  toast(`${r.assistant.name} is connected.`);
  if (done) done();
  await load();
  redraw();
}

// ---------------------------------------------------------------- a program on this computer: one press
/** Connects a program. When it is not signed in yet, its own sign-in opens in a terminal window, and the app sees when that is done. */
export async function start(id) {
  const mine = (C.turn += 1), still = () => C.turn === mine, set = (x) => { Object.assign(C, x); redraw(); };
  set({ at: id, step: "trying", problem: "" });
  try {
    let now = await post("signed_in", { provider: id });
    if (!now.there) throw new Error(`${provider(id).name} is not on this computer any more. Install it again.`);
    if (now.signed_in === false) {
      await post("sign_in", { provider: id });
      if (still()) set({ step: "signing" });
      const end = Date.now() + 15 * 60e3;
      while (still() && now.signed_in === false) {
        await new Promise((r) => setTimeout(r, 2500));
        now = await post("signed_in", { provider: id });
        if (Date.now() > end) throw new Error("Nobody signed in for 15 minutes. Try it again.");
      }
      if (still()) set({ step: "trying" });
    }
    if (!still()) return;
    const r = await post("assistant", { provider: id, model: C.model, then: C.then });
    if (still()) await finished(r);
  } catch (e) {
    if (still()) set({ step: "", problem: e.message });
  }
}
const stop = () => { C.turn += 1; Object.assign(C, { at: "", step: "", problem: "" }); redraw(); };

/** The button for a program on this computer, and what happens after you pressed it. */
export function join(id) {
  const p = provider(id), on = C.at === id, box = (...kids) => h("div.join", { data: { id }, role: "status" }, kids);
  if (on && C.step === "signing") return box(h("p.busy", `Waiting for you to sign in to ${p.name}`), h("p", "A window with its sign-in is open, and your browser opens from there. The app never sees your password. When you are done, this goes on by itself."),
    h("div.row", button("Open the window again", () => post("sign_in", { provider: id }).catch((e) => toast(e.message, { bad: true }))), button("Cancel", stop)));
  if (on && C.step === "trying") return box(h("p.busy", `Trying ${p.name}. This takes a few seconds.`));
  return box(on && C.problem && h("p.bad", { role: "alert" }, C.problem), h("div.row", button(on ? "Try again" : `Connect ${p.name}`, () => start(id), "primary"), on && button("Cancel", stop)));
}

/** The connected program wants a new sign-in, and what waited for it goes on after that. */
export function signInAgain() {
  location.hash = "#/settings/assistant";
  C.model = S.d.assistant.model;
  start(S.d.assistant.provider);
}

// ---------------------------------------------------------------- the settings and the last step of the first start
const GROUPS = [["program", "With a plan you already have", "Your subscription does the work, through the maker's own program on this computer."],
  ["key", "With a key, paid by use", "You create a key on the maker's page and paste it here. The maker bills what you use."],
  ["local", "With a model on this computer", "Free, and nothing leaves the computer. It needs a strong machine."]];

async function look() {
  C.found = { looking: true };
  const r = await act("assistant_look", {}, { quiet: true });
  C.found = (r && r.found) || {};
  redraw();
}

export function connect() {
  const a = S.d.assistant || {}, now = provider(a.provider);
  if (!C.found) look();
  if (now && !C.change) return connectedView(a, now);
  return h("div.connect", h("p", "Connect an assistant once, and it does the writing: the letter, the answers for the form, your CV for each posting, all as finished files. You read everything and send it yourself."),
    GROUPS.map(([how, name, about]) => h("section", h("h2", name), h("p.soft", about), h("ul.offers", S.d.providers.filter((p) => p.how === how || (how === "key" && p.how === "address")).map(offer)))),
    S.d.helper === "folder" && byItself(),
    h("section", h("h2", "Without connecting anything"), h("p", "Every request has a button that copies the question. Paste it into the chat you use, such as ChatGPT, Gemini or Claude, and paste the answer back.")),
    h("section", h("h2", "With an assistant in the folder"), h("p", "Claude Code, Codex, Antigravity and Cursor can open the folder of this app and work in it. The file AGENTS.md tells them how. Then write “do my requests” in their chat."),
      h("div.row", button("Copy the path of the folder", (e) => copy(S.d.program, e.target, "The path is copied.")), C.change && button("Keep what is connected", () => ((C.change = false), redraw())))));
}

function offer(p) {
  const found = C.found || {}, near = p.how === "program" || p.how === "local", ready = !near || found[p.id], on = C.pick === p.id, going = C.at === p.id;
  const open = () => { Object.assign(C, { pick: on ? "" : p.id, problem: "", key: "", model: "", base: "" }); redraw(); };
  return h("li", { class: on || going ? "on" : "" }, h("div.offer", h("div", h("b", p.name), h("span", p.about)),
    going ? "" : ready ? button(on ? "Close" : "Connect", p.how === "program" ? () => ((C.model = ""), start(p.id)) : open, "", { disabled: S.d.demo || !!C.step })
      : found.looking ? h("span.soft", "Looking for it") : h("div.row", link(p.get, p.how === "local" ? "Get it" : "How to install it"), button("Look again", look, "small"))),
  going ? join(p.id) : on && form(p));
}

function form(p) {
  const keep = (k) => (e) => (C[k] = e.target.value.trim()), needsKey = p.how !== "local";
  const go = async () => {
    Object.assign(C, { busy: true, problem: "" }), redraw();
    try {
      return await finished(await post("assistant", { provider: p.id, model: C.model, base: C.base, key: C.key, then: C.then }));
    } catch (e) {
      C.problem = e.message;
    }
    C.busy = false;
    redraw();
  };
  return h("div.form",
    p.how === "address" && field("Address", C.base, null, { type: "url", placeholder: "https://api.example.com/v1", oninput: keep("base") }),
    needsKey && field("Key", C.key, null, { type: "password", autocomplete: "off", placeholder: p.env ? "Found on this computer, leave this empty" : "Paste it here", oninput: keep("key"), hint: "It stays on this computer, is not part of a backup and never shows up on this page." }),
    needsKey && p.get && h("p", link(p.get, `Create a key at ${p.name}`)),
    needsKey && field("Model", C.model, null, { placeholder: p.model || (p.how === "address" ? "Name of the model" : "The usual one"), oninput: keep("model"), hint: p.how === "address" ? "" : "Leave it empty for the recommended one." }),
    C.problem && h("p.bad", { role: "alert" }, C.problem), h("div.row", button(C.busy ? "Trying it" : `Connect ${p.name}`, go, "primary", { disabled: C.busy })));
}

function connectedView(a, p) {
  if (!C.models) (C.models = []), post("assistant_models").then((r) => ((C.models = r.models || []), redraw())).catch(() => 0);
  const use = async (model) => { C.busy = true, redraw(); if (await act("assistant", { provider: a.provider, model, base: a.base })) toast(`${a.name} now uses ${model || "its usual model"}.`); C.busy = false, redraw(); };
  const test = async () => {
    Object.assign(C, { busy: true, test: "", problem: "" }), redraw();
    try { const r = await post("assistant_test"); C.test = `It answered in ${r.seconds} ${r.seconds === 1 ? "second" : "seconds"}.`; } catch (e) { C.problem = e.message; }
    C.busy = false, redraw();
  };
  const many = C.models && C.models.length > 1;
  return h("div.connect", h("section", h("h2", `${a.name} is connected`), h("p", p.about),
    many ? field("Model", a.model, use, { options: [...(C.models.includes(a.model) ? [] : [[a.model, a.model || "The usual one"]]), ...C.models.map((m) => [m, m])] }) : a.model && h("p.soft", `Model: ${a.model}`),
    C.at ? join(C.at) : [C.problem && h("p.bad", { role: "alert" }, C.problem), C.test && h("p.good", C.test),
      h("div.row", button(C.busy ? "Asking" : "Test it", test, "", { disabled: C.busy }), button("Use another one", () => ((C.change = true), redraw())), button("Disconnect", async () => { if (await act("assistant_off")) (C.models = null), toast(`${a.name} is disconnected${a.key ? " and its key is deleted" : ""}.`); }))]),
  byItself(),
  h("section", h("h2", "What it gets to see"), h("p", "Only what a task needs: the posting, the text of your CV, your answers and what you write. In the chat with the agent also your lists of postings and applications, with your notes, and your to-do list. Your name, address, phone number, email, birthday and links are taken out first."),
    h("p", `It gets that when you leave something to it, and for the things that you switched on above. `, p.how === "local" ? "This model runs on your computer, so nothing leaves it at all." : `${a.name} receives it under its own terms.`)));
}

/** What the assistant may do without being asked each time. */
function byItself() {
  const auto = S.d.profile.auto || {}, name = connected() || "your assistant", save = async (x) => { if (await act("profile", { changes: { auto: x } })) toast("Saved."); };
  return h("section", h("h2", "What it does by itself"),
    tick("Prepare what I save", auto.saved !== false, (on) => save({ saved: on }), `When you save a posting, ${name} writes the letter and the answers for the form, picks your CV and makes the PDF files.`),
    tick("Adapt my CV to every posting", !!auto.cv, (on) => save({ cv: on }), "It picks and reorders what is in your CV and adds nothing. Otherwise it takes the version that fits best."),
    field("New postings that it picks and prepares each day", auto.daily || 0, (v) => save({ daily: Number(v) }), { type: "number", min: 0, max: 20, hint: "After the daily search it takes the best ones that are clearly open to you. With 0 only you pick." }),
    h("p.soft", "You read everything and send it yourself. The app never sends an application."));
}
