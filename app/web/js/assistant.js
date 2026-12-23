// The assistant: asking for something, the list of requests, and connecting a model.
import { S, act, button, clock, copy, dialog, field, fill, h, head, link, load, post, small, toast } from "./core.js";

const CHATS = [["ChatGPT", "https://chatgpt.com/"], ["Gemini", "https://gemini.google.com/app"], ["Claude", "https://claude.ai/new"]];
export const connected = () => (!S.d.demo && S.d.assistant && S.d.assistant.name) || "";
const inFolder = (kind) => S.d.in_folder.includes(kind);
export const isOpen = (r) => r.status === "open" || r.status === "working";
const isBusy = (r) => r.status === "working" || (r.status === "open" && r.by === "model" && !r.problem);
const redraw = () => window.dispatchEvent(new Event("redraw"));

// ---------------------------------------------------------------- asking
/** Asks for something about an application ({app}), a posting ({match}) or in general. */
export function ask(kind, { app, match } = {}) {
  const about = app || match, kinds = Object.entries(S.d.request_kinds).filter(([k]) => (app ? k !== "read" : match ? ["check", "other"].includes(k) : ["other", "read"].includes(k)));
  const pick = field("What should the assistant do?", kind, null, { options: kinds }), text = field("Anything to keep in mind", "", null, { rows: 3, placeholder: "For example: mention my robotics project, keep it under 200 words" });
  const select = pick.querySelector("select"), note = h("div"), seen = h("pre", "Loading"), foot = h("div.row.end"), body = h("div.ask", pick, text, note);
  const value = () => ({ kind: select.value, app: app ? app.id : "", match: match ? match.id : "", text: text.querySelector("textarea").value.trim() });
  const ready = () => (select.value === "other" && !value().text ? toast("Write what you need.", { bad: true }) : true);
  const peek = h("details", { ontoggle: async (e) => { if (e.target.open) fill(seen, ((await act("prompt", value(), { quiet: true })) || {}).text || ""); } }, h("summary", "See what is sent"), seen);
  body.append(peek);
  const send = async () => {
    const r = ready() && (await act("request", value()));
    if (r) d.close(), toast(r.by === "model" ? `${connected()} is working on it.` : "It waits on the Assistant page.", { action: () => (location.hash = "#/assistant"), label: "Look" });
  };
  const byHand = async (e) => {
    const r = ready() && (await act("request", value(), { quiet: true })), p = r && (await act("prompt", { id: r.id }, { quiet: true }));
    if (!p || !(await copy(p.text, e.target))) return;
    await load();
    if (inFolder(r.kind)) return d.close(), toast("Copied. Give it to the assistant that works in the folder of this app.");
    fill(body, pasteAnswer(r, () => d.close()));
    foot.remove();
  };
  const paint = () => {
    peek.open = false;
    const name = connected(), folder = inFolder(select.value);
    fill(note, folder ? h("p.soft", select.value === "fill" ? "This needs a browser and both of you. Copy the task into an assistant that works in the folder of this app, such as Claude Code, Codex or Antigravity." : "This needs an assistant that works in the folder of this app and has a browser.")
      : name ? h("p.soft", `${name} answers by itself. It gets the posting and your CV without your name and contact details.`)
        : h("p.soft", "Copy the question into any chat, then paste the answer back here. ", h("a", { href: "#/settings/assistant", onclick: () => d.close() }, "Connect a model"), " and this happens by itself."));
    fill(foot, button("Cancel", () => d.close()), name && !folder ? [button("Copy the question", byHand), button(`Ask ${name}`, send, "primary")] : [button("Leave it for later", send), button(folder ? "Copy the task" : "Copy the question", byHand, "primary")]);
  };
  select.addEventListener("change", paint);
  const d = dialog(about ? `${about.company}: ask the assistant` : "Ask the assistant", [body, foot], () => []);
  paint();
}

/** The second half of working by hand: open a chat, bring the answer back. */
function pasteAnswer(r, close) {
  const area = h("textarea", { rows: 8, "aria-label": "The answer", placeholder: "Paste the whole answer here" });
  return [h("p", "The question is copied. Paste it into a chat: ", CHATS.map(([n, u], i) => [i > 0 && (i === CHATS.length - 1 ? " or " : ", "), link(u, n)]), "."), area,
    h("div.row.end", button("Do it later", close), button("Use this answer", async (e) => { if (await takeAnswer(r, area.value, e.target)) close(); }, "primary"))];
}

async function takeAnswer(r, text, el) {
  if (!text.trim()) return toast("Paste the answer first.", { bad: true });
  el.disabled = true;
  const got = await act("request_answer", { id: r.id, text });
  el.disabled = false;
  if (got) toast(got.changed && got.changed.length ? `Saved: ${got.changed.join(", ")}.` : "The answer is saved.");
  return got;
}

// ---------------------------------------------------------------- one request, wherever it is shown
export function request(r, { bare } = {}) {
  const a = S.d.byId[r.app], m = r.match && S.d.matches[r.match], who = r.by === "model" ? r.name || connected() || "The model" : r.name || "";
  const title = small(S.d.request_kinds[r.kind] || r.kind), folder = inFolder(r.kind), working = isBusy(r);
  const again = async (e) => { const p = await act("prompt", { id: r.id }, { quiet: true }); if (p) copy(p.text, e.target, folder ? "Copied. Give it to the assistant in the folder." : "Copied. Paste it into any chat."); };
  const paste = () => { const d = dialog("Paste the answer", pasteAnswer(r, () => d.close()).slice(1), () => []); };
  return h("li.request", { class: working ? "working" : r.status },
    h("p", h("b", bare ? S.d.request_kinds[r.kind] : [a ? h("a", { href: `#/app/${a.id}` }, a.company) : m ? h("a", { href: `#/find/${r.match}` }, m.company) : "General", ": ", title]), h("small", clock(r.done || r.created))),
    r.text && h("p.soft", r.text),
    working && h("p.busy", `${who} is working on it. This takes a minute or two.`),
    r.problem && r.status === "open" && h("p.bad", r.problem),
    r.status === "open" && !working && !r.problem && h("p.soft", folder ? "Waits for an assistant in the folder of this app." : "Waits for an answer."),
    r.answer && h("p", r.answer), r.changed && r.changed.length > 0 && h("p.good", `Changed: ${r.changed.join(", ")}`),
    r.result && h("details", { open: !!bare && r.kind !== "other" }, h("summary", "Read the answer"), h("div.prose", prose(r.result))),
    isOpen(r) && h("div.row", !working && !folder && connected() && button(r.problem ? "Try again" : `Let ${connected()} do it`, () => act("request_run", { id: r.id }), "small primary"),
      !working && [button(folder ? "Copy the task" : "Copy the question", again, "small"), !folder && button("Paste the answer", paste, "small")], button("Cancel", () => act("request_close", { id: r.id }), "small")));
}

/** The little Markdown that answers contain: headings, lists, bold. */
function prose(text) {
  const bold = (s) => s.split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? h("b", x) : x)), out = [];
  let items = null;
  for (const line of text.split("\n").map((x) => x.trim())) {
    const item = line.match(/^(?:[-*]|\d+[.)])\s+(.*)/), title = line.match(/^#+\s+(.*)/);
    if (item) (items = items || (out.push(h("ul.why")), out[out.length - 1])).append(h("li", bold(item[1])));
    else if (line) (items = null), out.push(title ? h("h3", title[1]) : h("p", bold(line)));
  }
  return out;
}

// ---------------------------------------------------------------- the page
export const title = () => "Assistant";
export function render() {
  const open = S.d.requests.filter(isOpen), done = S.d.requests.filter((r) => r.status === "done"), name = connected();
  const left = S.d.requests.filter((r) => r.status === "open" && !r.by && !inFolder(r.kind));
  return h("div.slim", head("Assistant", [name ? `${name} is connected. ` : "No model is connected, so you copy questions into a chat and paste the answers back. ", h("a", { href: "#/settings/assistant" }, name ? "Change" : "Connect a model")],
    name && left.length > 1 && button(`Let ${name} do all ${left.length}`, async () => { for (const r of left) await act("request_run", { id: r.id }, { quiet: true }); await load(); }), button("Ask something", () => ask("other"), "primary")),
    h("div.leaf", open.length > 0 ? [h("h2", "Open"), h("ul.requests", open.map((r) => request(r)))] : h("p.empty", "Nothing is waiting. In an application, the assistant can write the letter, adapt your CV, answer the form's questions and prepare you for the interview."),
      done.length > 0 && [h("h2", "Done"), h("ul.requests", done.slice(0, 30).map((r) => request(r)))]));
}

/** The line at the foot of the navigation. */
export function status() {
  const name = connected(), open = S.d.requests.filter(isOpen), working = open.filter(isBusy).length, problems = open.filter((r) => r.problem).length;
  return h("a.status", { href: "#/assistant", class: problems ? "bad" : working ? "busy" : "", "aria-current": location.hash.startsWith("#/assistant") ? "page" : null }, h("b", "Assistant"),
    h("span", problems ? "Something went wrong" : working ? `${name} is working` : open.length ? `${open.length} waiting` : name || "Not connected"));
}

// ---------------------------------------------------------------- connecting a model (settings and first start)
const C = { pick: "", change: false, found: null, busy: false, problem: "", key: "", model: "", base: "", models: null, test: "" };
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
  const a = S.d.assistant || {}, now = S.d.providers.find((p) => p.id === a.provider);
  if (!C.found) look();
  if (now && !C.change) return connectedView(a, now);
  return h("div.connect", h("p", "An assistant writes drafts of letters, adapts your CV, answers a form's questions and gives a second opinion on a posting. You read and correct everything, and nothing is sent to a company without you."),
    GROUPS.map(([how, name, about]) => h("section", h("h2", name), h("p.soft", about), h("ul.offers", S.d.providers.filter((p) => p.how === how || (how === "key" && p.how === "address")).map(offer)))),
    h("section", h("h2", "Without connecting anything"), h("p", "Every request has a button that copies the question. Paste it into the chat you use, such as ChatGPT, Gemini or Claude, and paste the answer back.")),
    h("section", h("h2", "With an assistant in the folder"), h("p", "Claude Code, Codex, Antigravity and Cursor can open the folder of this app and work in it. The file AGENTS.md tells them how. Then write “do my requests” in their chat."),
      h("div.row", button("Copy the path of the folder", (e) => copy(S.d.program, e.target, "The path is copied.")), C.change && button("Keep what is connected", () => ((C.change = false), redraw())))));
}

function offer(p) {
  const ready = p.how === "program" || p.how === "local" ? (C.found || {})[p.id] : true, on = C.pick === p.id;
  const start = () => { Object.assign(C, { pick: on ? "" : p.id, problem: "", key: "", model: "", base: "", test: "" }); redraw(); };
  return h("li", { class: on ? "on" : "" }, h("div.offer", h("div", h("b", p.name), h("span", p.about)), ready ? button(on ? "Close" : "Connect", start) : (C.found || {}).looking ? h("span.soft", "Looking for it") : h("div.row", link(p.get, p.how === "local" ? "Get it" : "How to install it"), button("Look again", look, "small"))), on && form(p));
}

function form(p) {
  const keep = (k) => (e) => (C[k] = e.target.value.trim()), needsKey = p.how === "key" || p.how === "address";
  const go = async () => {
    Object.assign(C, { busy: true, problem: "" }), redraw();
    try {
      const r = await post("assistant", { provider: p.id, model: C.model, base: C.base, key: C.key });
      Object.assign(C, { pick: "", change: false, key: "", models: r.models });
      toast(`${r.assistant.name} is connected.`);
    } catch (e) {
      C.problem = e.message;
    }
    C.busy = false;
    await load();
    redraw();
  };
  return h("div.form", p.how === "program" && h("p.soft", "Sign in once: open a terminal, type ", h("b", p.login), " and follow it. After that the app can ask by itself."),
    p.how === "address" && field("Address", C.base, null, { type: "url", placeholder: "https://api.example.com/v1", oninput: keep("base") }),
    needsKey && field("Key", C.key, null, { type: "password", autocomplete: "off", placeholder: p.env ? "Found on this computer, leave this empty" : "Paste it here", oninput: keep("key"), hint: "It stays on this computer, is not part of a backup and never shows up on this page." }),
    needsKey && p.get && h("p", link(p.get, `Create a key at ${p.name}`)),
    p.how !== "local" && field("Model", C.model, null, { placeholder: p.model || (p.how === "address" ? "Name of the model" : "The usual one"), oninput: keep("model"), hint: p.how === "address" ? "" : "Leave it empty for the recommended one." }),
    C.problem && h("p.bad", { role: "alert" }, C.problem), h("div.row", button(C.busy ? "Trying it" : `Connect ${p.name}`, go, "primary", { disabled: C.busy || S.d.demo })), S.d.demo && h("p.soft", "The demo connects to nothing."));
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
    C.problem && h("p.bad", { role: "alert" }, C.problem), C.test && h("p.good", C.test),
    h("div.row", button(C.busy ? "Asking" : "Test it", test, "", { disabled: C.busy }), button("Use another one", () => ((C.change = true), redraw())), button("Disconnect", async () => { if (await act("assistant_off")) (C.models = null), toast(`${a.name} is disconnected${a.key ? " and its key is deleted" : ""}.`); }))),
  h("section", h("h2", "What it gets to see"), h("p", "Only what a request needs: the posting, the text of your CV, your answers and what you write. Your name, address, phone number, email, birthday and links are taken out first."), h("p", "Nothing goes out before you ask for something. ", p.how === "local" ? "This model runs on your computer, so nothing leaves it at all." : `Then ${a.name} receives it under its own terms.`)));
}
