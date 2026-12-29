// The assistant: leaving something to it, seeing what it does, and what came out.
import { PASTE, S, act, button, clock, copy, dialog, field, fill, h, head, kept, link, load, plural, post, small, toast } from "./core.js";
import { connected, goOnWith, hand, join, near, signInAgain, who } from "./connect.js";
import { folderButton, formButton, isOpened, markSent, packButton } from "./parts.js";
import { aboutBookmark } from "./bookmark.js";

const CHATS = [["ChatGPT", "https://chatgpt.com/"], ["Gemini", "https://gemini.google.com/app"], ["Claude", "https://claude.ai/new"]];
const inFolder = (kind) => S.d.in_folder.includes(kind);
const desk = () => S.d.desk || {};
export const isOpen = (r) => r.status === "open" || r.status === "working";
/** The connected model does it now or next. */
export const isBusy = (r) => r.status === "working" || (r.status === "open" && r.by === "model" && !r.problem);
const close = (r) => act("request_close", { id: r.id });

// ---------------------------------------------------------------- leaving something to it
/** One press: the assistant does it. When none is connected yet, the app first helps with that, and then this goes on by itself. */
export async function leave(kind, { app, match, person = "", text = "", quiet } = {}) {
  const r = await act("request", { kind, app: app ? app.id : "", match: match ? match.id : "", person, text });
  if (!r) return;
  if (r.by !== "model") kept.get("wait") && S.d.helper === "folder" ? toast("It waits for your assistant in the folder of this app.", { action: () => connectFirst(r), label: "Begin now" }) : connectFirst(r);
  else if (!quiet && !location.hash.includes(r.person || r.app || "-")) toast(`${connected()} is on it.`, { action: () => (location.hash = "#/assistant"), label: "Look" });
  return r;
}

/** Nobody is connected yet: the shortest way to somebody who does these requests, and the ways without. */
function connectFirst(...all) {
  if (S.d.demo) return toast("Nobody answers in the demo. Start the app with your own data and connect an assistant.");
  const r = all[0], ids = all.map((x) => x.id), p = near(), end = () => d.close(), byHand = async (e) => { if (await copyQuestion(r, e.target, d.querySelector("form > .ask"))) d.querySelector("form > .row.end").remove(); };
  goOnWith(ids, end);
  const d = dialog(p ? `Connect ${p.name} once` : "Who should do it?", h("div.ask",
    p ? [h("p", `${p.name} is on this computer and can do this with your plan. Connect it, and it begins at once. From then on it also prepares by itself what you save.`), join(p.id)]
      : [h("p", "Connect ChatGPT, Claude, Gemini or a model on your computer once, and it begins at once. From then on it also prepares by itself what you save."), h("div.row", h("a.btn.primary", { href: "#/settings/assistant", onclick: end }, "Connect an assistant"))],
    h("p.soft", "Or do it without connecting: copy the question into any chat and paste the answer here. An assistant that works in the folder of this app can also do it later.")),
  () => [button("Cancel", async () => { end(); for (const x of all) await post("request_close", { id: x.id }).catch(() => 0); await load(); }, "danger"), button("Leave it for later", () => (kept.set("wait", "1"), end())), all.length < 2 && button("Copy the question", byHand)]);
  d.addEventListener("close", () => goOnWith(p ? [] : ids, null)); // on the settings page they still go on
}

/** Asks for something with a few words about it: for an application ({app}), a posting ({match}) or in general. */
export function ask(kind, { app, match } = {}) {
  const about = app || match, kinds = Object.entries(S.d.request_kinds).filter(([k]) => (app ? !["read", "message", "project", "feedback"].includes(k) : (match ? ["check", "other"] : ["other", "read", "project"]).includes(k)));
  const pick = field("What should be done?", kind, null, { options: kinds }), text = field("What to keep in mind", "", null, { rows: 3, placeholder: "For example: mention my robotics project, keep it under 200 words" });
  const select = pick.querySelector("select"), seen = h("pre", "Loading"), foot = h("div.row.end"), body = h("div.ask", pick, text);
  const value = () => ({ kind: select.value, app: app ? app.id : "", match: match ? match.id : "", text: text.querySelector("textarea").value.trim() });
  const ready = () => (select.value === "other" && !value().text ? toast("Write what you need.", { bad: true }) : true);
  const peek = h("details", { ontoggle: async (e) => { if (e.target.open) fill(seen, ((await act("prompt", value(), { quiet: true })) || {}).text || ""); } }, h("summary", "See what it is asked"), seen);
  body.append(peek);
  const send = () => ready() && (d.close(), leave(select.value, { app, match, text: value().text }));
  const byHand = async (e) => {
    const r = ready() && (await act("request", value(), { quiet: true }));
    if (r && (await copyQuestion(r, e.target, body))) foot.remove();
  };
  const paint = () => {
    peek.open = false;
    fill(foot, button("Cancel", () => d.close()), inFolder(select.value) ? [button("Copy the task", copyTask), handButton({ ...value(), get text() { return value().text; } }, "primary")]
      : [button("Copy the question", byHand), button(`Leave it to ${who()}`, send, "primary")]);
  };
  const copyTask = async (e) => { const p = await act("prompt", value(), { quiet: true }); if (p && (await copy(p.text, e.target))) d.close(), toast("Copied. Give it to the assistant that works in the folder of this app."); };
  select.addEventListener("change", paint);
  const d = dialog(about ? `${about.company}: ask for something` : "Ask for something", [body, foot], () => []);
  paint();
}

/** Opens the assistant itself in a terminal window, for what needs a browser and you beside it. */
export const handButton = (what, kind = "", text = `Do it with ${(hand() || {}).name}`) => hand() && button(text, async () => {
  const r = await act("hand", { id: what.id, kind: what.kind, app: what.app, text: what.text }, { quiet: true });
  if (r) toast(`${r.name} opens in its own window, in the folder of this app, and knows the task.`);
}, kind);

// ---------------------------------------------------------------- by hand, with any chat
/** Copies the question of a request and puts the place for the answer into box. */
async function copyQuestion(r, el, box) {
  const p = await act("prompt", { id: r.id }, { quiet: true });
  if (!p || !(await copy(p.text, el))) return false;
  await load();
  const d = box.closest("dialog"), area = h("textarea", { rows: 8, "aria-label": "The answer", placeholder: "Paste the whole answer here" });
  fill(box, h("p", "The question is copied. Paste it into a chat: ", CHATS.map(([n, u], i) => [i > 0 && (i === CHATS.length - 1 ? " or " : ", "), link(u, n)]), "."), area,
    h("div.row.end", button("Do it later", () => d.close()), button("Use this answer", async (e) => { if (await takeAnswer(r, area.value, e.target)) d.close(); }, "primary")));
  return true;
}

async function takeAnswer(r, text, el) {
  if (!text.trim()) return toast("Paste the answer first.", { bad: true });
  el.disabled = true;
  const got = await act("request_answer", { id: r.id, text });
  el.disabled = false;
  if (got) toast(got.changed && got.changed.length ? `Saved: ${made(got)}.` : "The answer is saved.");
  return got;
}

// ---------------------------------------------------------------- the slip on top of an application
export const WRITES = ["prepare", "letter", "answers", "cv"];
const DOES = { prepare: "is preparing this application", letter: "is writing the letter", answers: "is answering the questions of the form", cv: "is adapting your CV" };
const MADE = { letter: "the letter", answers: "the answers", cv: "the CV", pdf: "the PDF", message: "the message", interview: "new questions under Practice", feedback: "what it says about your answers, under Practice" };
const made = (r) => (r.changed || []).map((x) => MADE[x] || x).join(", ");
const marks = (steps) => h("ol.marks", steps.map(([name, state]) => h("li", { class: state, "aria-current": state === "now" ? "step" : null }, name)));

/** What is still left for you, each part as a link to the place where you do it. */
const PLACE = [[/letter$/, "letter"], [/CV$/, "cv"], [/(?:form|answers?)$/, "form"], [/./, "posting"]];
const leftFor = (a) => a.left.map((x) => [x, `#/app/${a.id}/${PLACE.find((p) => p[0].test(x))[1]}`]);

/** The files and answers that are ready for an application. */
function papers(a) {
  const n = (a.answers || []).filter((x) => (x.a || "").trim()).length;
  return (a.pack.length > 0 || n > 0) && h("ul.papers", a.pack.map((f) => h("li", h("a", { href: `/file/app/${a.id}/${encodeURIComponent(f)}`, target: "_blank" }, f))), n > 0 && h("li", h("a", { href: `#/app/${a.id}/form` }, plural(n, "answer"))));
}

/** What the last one to work on it said about the draft: what to check, what is missing. */
const said = (r) => r && [r.answer && h("p", h("b", `${r.name || "Your assistant"}: `), r.answer), r.result && h("details.said", h("summary", "Read more"), h("div.prose", prose(r.result)))];

/** How far an application is: what the assistant does at the moment, what is ready, what is left for you. main.js puts a new one in its place while something happens.
 *  alone is the sentence in which this company asks for applications without AI. */
export function slip(a, alone = "") {
  const name = connected(), d = desk(), box = (kind, title, kids, ...buttons) => h("section.slip", { class: kind, data: { app: a.id, alone } }, h("div", title && h("h2", title), kids), h("div.row", buttons));
  const asked = S.d.requests.filter((r) => r.app === a.id && WRITES.includes(r.kind)), r = asked.find(isOpen), last = asked.find((x) => x.status === "done"), cancel = r && button("Cancel", () => close(r));
  if (d.app === a.id && d.steps) return box("working", `${name} ${DOES[d.kind] || "is working on what you asked"}`, marks(d.steps), button("Stop", () => close({ id: d.request })));
  if (r && r.problem) return box("stuck", "This did not work", h("p", r.problem), (!a.fit || a.fit.verdict === "unread" || /text|posting/.test(r.problem)) && h("a.btn", { href: `#/app/${a.id}/posting` }, "Paste the text"), button("Try again", () => act("request_run", { id: r.id }), "primary"), cancel);
  if (r && isBusy(r)) {
    const first = S.d.requests.filter(isBusy).length - 1 - S.d.requests.filter(isBusy).findIndex((x) => x.id === r.id);
    return box("waiting", d.paused ? `${name} has to wait` : first ? `${name} does this after ${plural(first, "other thing")}` : `${name} does this next`, d.paused && h("p", first ? `Then it does ${plural(first, "other thing")} first.` : "As soon as it can go on, it does this first."), cancel);
  }
  if (r) return box("waiting", "This waits for your assistant", h("p", name ? "" : "The assistant in the folder of this app does it when you tell it: do my requests."), button(name ? `Leave it to ${name}` : "Begin now", () => (name ? act("request_run", { id: r.id }) : connectFirst(r)), "primary"), cancel);
  if (a.status !== "wish" || (a.fit && a.fit.verdict === "closed" && !a.checked)) return box("none", "", "");
  if (!a.left.length) {
    const open = isOpened(a), how = !a.form_url ? "Read everything once more and send it." : kept.get("bookmark") ? `Open the form, press “Internship app” in your bookmarks bar and then ${PASTE}. Read everything once more and send it.`
      : ["Open the form, read everything once more and send it. ", h("button.link", { type: "button", onclick: aboutBookmark }, "A bookmark can fill it in for you")];
    return box("ready", "Ready to send", [papers(a), h("p", open ? "The form is open in another tab. When you have sent it, say so here." : how), said(last)],
      a.form_url && (open ? [packButton(a, "Copy the answers again"), formButton(a, "Open the form again")] : formButton(a, "Open the form", "primary")), a.pack.length > 0 && folderButton(a), button("Mark as sent", () => markSent({ ...a }), "sent"));
  }
  const open = a.left.some((x) => /^(?:write|answer|choose)/.test(x)), begun = a.words > 0 || last;
  if (begun || alone) return box("left", "Left for you", [h("ul.links", leftFor(a).map(([t, href]) => h("li", h("a", { href }, t.charAt(0).toUpperCase() + t.slice(1))))), alone && h("p", `This company asks for applications that are written without AI: “${alone}”`), papers(a), said(last)],
    open && !alone && button(`Leave the rest to ${who()}`, () => leave("prepare", { app: a }), last ? "" : "primary"));
  return box("fresh", "Nothing is written yet", h("p", `${name || (near() ? near().name : "An assistant")} can read the posting and the form, write the letter, pick your CV, answer the questions and make the PDF files. You read everything and send it.`),
    button(`Leave it to ${who()}`, () => leave("prepare", { app: a }), "primary"), button("Say something first", () => ask("prepare", { app: a })));
}

// ---------------------------------------------------------------- one request, wherever it is shown
export function request(r, { bare } = {}) {
  const a = S.d.byId[r.app], m = r.match && S.d.matches[r.match], to = r.person && S.d.people[r.person], name = connected(), title = small(S.d.request_kinds[r.kind] || r.kind), folder = inFolder(r.kind), working = isBusy(r), now = desk().request === r.id;
  const paste = () => { const box = h("div.ask"), d = dialog("Copy and paste", box, () => []); copyQuestion(r, null, box).then((ok) => ok || d.close()); };
  const task = async (e) => { const p = await act("prompt", { id: r.id }, { quiet: true }); if (p) copy(p.text, e.target, "Copied. Give it to the assistant that works in the folder of this app."); };
  return h("li.request", { class: working ? "working" : r.status },
    h("p", h("b", bare ? S.d.request_kinds[r.kind] : [to ? h("a", { href: `#/people/${r.person}` }, to.name) : a ? h("a", { href: `#/app/${a.id}` }, a.company) : m ? h("a", { href: `#/find/${r.match}` }, m.company) : "General", ": ", title]), h("small", clock(r.done || r.created))),
    r.text && h("p.soft", r.text),
    now ? marks(desk().steps || []) : working && h("p.soft", desk().paused ? "Has to wait." : "Is next in line."),
    r.problem && r.status === "open" && h("p.bad", r.problem),
    r.status === "open" && !working && !r.problem && h("p.soft", folder ? "Needs an assistant with a browser, and you beside it." : "Waits for an answer."),
    r.answer && h("p", r.answer), r.changed && r.changed.length > 0 && h("p.good", `Ready: ${made(r)}`),
    !bare && a && a.left.length > 0 && S.d.requests.find((x) => x.app === r.app && WRITES.includes(x.kind)) === r && r.status === "done" && h("p", "Left for you: ", leftFor(a).map(([t, href], i) => [i > 0 && ", ", h("a", { href }, t)])),
    r.result && h("details", { open: !!bare && r.kind !== "other" }, h("summary", "Read the answer"), h("div.prose", prose(r.result))),
    isOpen(r) && h("div.row", !working && (folder ? [handButton(r, "small primary"), button("Copy the task", task, "small")]
      : [button(r.problem ? "Try again" : name ? `Leave it to ${name}` : "Begin now", () => (name ? act("request_run", { id: r.id }) : connectFirst(r)), "small primary"), button("Copy the question", paste, "small")]), button(now ? "Stop" : "Cancel", () => close(r), "small")));
}

/** The little Markdown that answers contain: headings, lists, bold. */
export function prose(text) {
  const bold = (s) => s.split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? h("b", x) : x)), out = [];
  let items = null;
  for (const line of text.split("\n").map((x) => x.trim())) {
    const item = line.match(/^(?:[-*]|\d+[.)])\s+(.*)/), title = line.match(/^#+\s+(.*)/);
    if (item) (items = items || (out.push(h("ul.why")), out[out.length - 1])).append(h("li", bold(item[1])));
    else if (line) (items = null), out.push(title ? h("h3", title[1]) : h("p", bold(line)));
  }
  return out;
}

// ---------------------------------------------------------------- many at once
/** Applications that nobody has begun: a list with ticks, and then they are done one after the other. */
export function prepareMany() {
  const all = S.d.unprepared.map((id) => S.d.byId[id]).filter(Boolean), name = who();
  const row = (a) => h("label.check", h("input", { type: "checkbox", value: a.id, checked: true }), h("span", h("b", a.company), h("small", [a.role, a.location].filter(Boolean).join(", "))));
  const list = h("div.picks", all.map(row)), ids = () => [...list.querySelectorAll("input:checked")].map((x) => x.value);
  const go = button(`Leave them to ${name}`, async () => {
    const picked = ids(), r = picked.length ? await act("prepare_all", { ids: picked }) : toast("Tick at least one.", { bad: true });
    if (!r) return;
    d.close();
    if (connected()) return toast(`${name} prepares ${plural(r.count, "application")}, one after the other.`);
    const waiting = S.d.requests.filter((x) => x.kind === "prepare" && x.status === "open" && picked.includes(x.app));
    if (waiting.length) connectFirst(...waiting);
  }, "primary");
  const d = dialog(`Leave them to ${name}`, [h("p", "These have no letter yet. They are done one after the other, the most urgent first, and each takes a few minutes. You can go on with something else, but the app has to stay open."),
    h("div.row", button("All", () => list.querySelectorAll("input").forEach((x) => (x.checked = true)), "small"), button("Only the first five", () => list.querySelectorAll("input").forEach((x, i) => (x.checked = i < 5)), "small")), list], (end) => [button("Cancel", end), go]);
}

// ---------------------------------------------------------------- when it has to wait
/** Why nothing goes on at the moment. It stands on top of every page. */
export function held() {
  const n = S.d.requests.filter(isBusy).length, d = desk();
  return d.paused && !S.d.demo && h("p.held", h("span", `${d.sign_in ? `You are not signed in to ${connected()}.` : d.paused} ${plural(n, "thing waits", "things wait")}${d.again ? ", and the app tries again by itself every half hour" : ""}.`),
    d.sign_in ? button(`Sign in to ${connected()}`, signInAgain, "primary") : button(d.again ? "Try now" : "Go on", () => act("desk_go"), "primary"));
}

/** Says when something is finished while you are on another page. */
let known = null;
export function news() {
  const done = S.d.requests.filter((r) => r.status === "done" && r.by === "model").map((r) => r.id), fresh = known && S.d.requests.find((r) => !known.has(r.id) && done.includes(r.id));
  known = new Set(done);
  if (!fresh || (fresh.app && location.hash.includes(fresh.app))) return;
  const a = S.d.byId[fresh.app], to = fresh.person && S.d.people[fresh.person];
  if (to) return location.hash.includes(fresh.person) ? undefined : toast(`The message to ${to.name} is written.`, { action: () => (location.hash = `#/people/${fresh.person}`), label: "Look" });
  if (a && !WRITES.includes(fresh.kind)) return toast(`${a.company}: ${fresh.name} is done.`, { action: () => (location.hash = `#/app/${a.id}${["interview", "feedback"].includes(fresh.kind) ? "/practice" : ""}`), label: "Look" });
  toast(a ? (a.left.length ? `${a.company}: ${fresh.name} is done. Left for you: ${a.left.join(", ")}.` : `${a.company} is ready to send.`) : `${fresh.name} answered.`, { action: () => (location.hash = a ? `#/app/${a.id}` : "#/assistant"), label: "Look" });
}

// ---------------------------------------------------------------- the page
export const title = () => "Assistant";
export function render() {
  const open = S.d.requests.filter(isOpen), done = S.d.requests.filter((r) => r.status === "done"), name = connected();
  const left = open.filter((r) => !isBusy(r) && !r.problem && !inFolder(r.kind)), order = [...open.filter((r) => r.id === desk().request), ...open.filter((r) => r.id !== desk().request).reverse()];
  return h("div.slim", head("Assistant", [name ? `${name} is connected. ` : near() ? `${near().name} is on this computer, but not connected yet. ` : "Nobody is connected yet. ", h("a", { href: "#/settings/assistant" }, name ? "Change what it does by itself" : "Connect")],
    name && left.length > 1 && button(`Leave all ${left.length} to ${name}`, async () => { for (const r of left) await post("request_run", { id: r.id }).catch(() => 0); await load(); }), button("Ask for something", () => ask("other"), left.length > 1 ? "" : "primary")),
  h("div.leaf", S.d.unprepared.length > 1 && !S.d.demo && h("p.with", `${S.d.unprepared.length} applications have no letter yet.`, button(`Leave them to ${who()}`, prepareMany)),
    open.length > 0 ? [h("h2", "Open"), h("ul.requests", order.map((r) => request(r)))] : h("p.empty", "Nothing is waiting. It can prepare whole applications, or do one part: the letter, your CV, the questions of a form, the interview."),
    done.length > 0 && [h("h2", "Done"), h("ul.requests", done.slice(0, 30).map((r) => request(r)))]));
}

/** The line at the foot of the navigation. */
export function status() {
  const name = connected(), open = S.d.requests.filter(isOpen), d = desk(), now = d.steps && d.steps.find((x) => x[1] === "now"), a = S.d.byId[d.app], problems = open.filter((r) => r.problem).length;
  return h("a.status", { href: "#/assistant", class: d.steps ? "busy" : d.paused || problems ? "bad" : "", "aria-current": location.hash.startsWith("#/assistant") ? "page" : null }, h("b", d.steps && a ? a.company : "Assistant"),
    h("span", d.steps ? (now ? now[0] : `${name} is working`) : d.paused ? (d.again ? "Has to wait a little" : "Has to wait for you") : problems ? `${plural(problems, "thing")} did not work` : open.length ? `${open.length} waiting` : name || "Not connected"));
}
