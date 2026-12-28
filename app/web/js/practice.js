// Practice for an assessment or an interview: what it is and when, a plan up to that day, and questions to answer out loud.
import { S, act, button, copy, date, days, dialog, due, field, fill, h, kept, link, plural, post, toast, when } from "./core.js";
import { isBusy, isOpen, leave } from "./assistant.js";
import { who } from "./connect.js";
import { bell } from "./session.js";

const redraw = () => window.dispatchEvent(new Event("redraw"));
const RATES = [[1, "Not yet"], [2, "Okay"], [3, "Good"]], SPEAK = 120;
const P = {}; // application id, or "" for what every interview asks -> {now: the question in front of you, help: its tips are open, all: the list is open}
const at = (id) => (P[id] = P[id] || {});

// ---------------------------------------------------------------- the clock, and your own voice
/** {end: when two minutes are over}, {media, id: the question} while it records, {url, id} to listen to it. A recording stays in this tab and is gone when you leave the page. */
let clock = null, recording = null, tape = null;
const left = () => Math.max(0, Math.ceil((clock.end - Date.now()) / 1000));
const time = () => `${Math.floor(left() / 60)}:${String(left() % 60).padStart(2, "0")}`;
setInterval(() => {
  if (!clock) return;
  document.querySelectorAll(".count").forEach((el) => (el.textContent = time()));
  if (!left()) stop(), bell(1), toast("Two minutes are over. How did it go?");
}, 250);
function begin() {
  clock = { end: Date.now() + SPEAK * 1000 }, bell(0), redraw();
}
function stop() {
  clock = null;
  if (recording) recording.media.stop();
  redraw();
}
async function record(id) {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true }), media = new MediaRecorder(stream), parts = [];
    media.ondataavailable = (e) => parts.push(e.data);
    media.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      if (recording) (forget(), (tape = { id, url: URL.createObjectURL(new Blob(parts, { type: media.mimeType })) }));
      recording = null, redraw();
    };
    media.start(), (recording = { media, id }), begin();
  } catch (e) {
    toast(e.name === "NotFoundError" ? "This computer has no microphone." : "The browser does not let the app use the microphone. You can allow it beside the address bar.", { bad: true });
  }
}
const forget = () => tape && (URL.revokeObjectURL(tape.url), (tape = null));
window.addEventListener("hashchange", () => {
  if (/practice/.test(location.hash)) return;
  const media = recording && recording.media;
  (clock = null), (recording = null), forget(), media && media.stop();
});

// ---------------------------------------------------------------- one question after the other
/** The questions of an application, or with id "" of every interview: v is the answer of /api/practice. */
export function trainer(v, id) {
  const p = at(id), all = v.questions, x = all.find((q) => q.id === p.now) || all.find((q) => q.id === v.order[0]), good = all.filter((q) => q.rate > 1).length;
  if (!x) return h("section", h("h2", "Questions"), adding(id));
  const next = () => ((p.now = v.order[(v.order.indexOf(x.id) + 1) % v.order.length]), (p.help = false), (clock = null), redraw());
  const rate = async (n) => { (p.now = ""), (p.help = false); if (clock) stop(); await act("practice", { id, question: x.id, rate: n }); };
  return h("section.trainer", { data: { of: id } }, h("div.bar-title", h("h2", "Questions"), h("span.soft", `${good} of ${all.length} go well`)),
    h("div.question", h("p.soft", v.groups[x.group], x.rate && `. Last time: ${RATES[x.rate - 1][1].toLowerCase()}`), h("p.ask-you", x.q),
      h("div.row", clock ? [h("b.count", time()), button("Stop", stop)] : [button("Answer out loud, 2 minutes", begin, "primary"), navigator.mediaDevices && window.MediaRecorder && button("Record yourself", () => record(x.id))], recording && h("span.rec", "Recording")),
      tape && tape.id === x.id && !clock && h("p.with", h("audio", { controls: true, src: tape.url }), h("small.soft", "Only in this tab, until you leave the page.")),
      h("details", { open: !!p.help, ontoggle: (e) => (p.help = e.target.open) }, h("summary", "What helps"), h("p", x.tip), x.lines && x.lines.length > 0 && h("ul.why", x.lines.map((t) => h("li", t)))),
      typed(x, id), x.say && h("div.aside", h("p", h("b", "About your answer: "), x.say)),
      h("div.row.rate", h("span", "How did it go?"), RATES.map(([n, t]) => button(t, () => rate(n), "small")), h("span.apart", button("Another one", next, "small")))),
    everything(v, id, x), adding(id));
}

/** Your answer in a few words. It is saved while you type. */
function typed(x, id) {
  let timer = 0;
  const el = field("The main points of your answer", x.a, null, { rows: 3, placeholder: "A few words are enough. You will say it, not read it." }), area = el.querySelector("textarea");
  const save = async () => {
    clearTimeout(timer);
    if (area.value.trim() === (x.a || "")) return;
    x.a = area.value.trim();
    await post("practice", { id, question: x.id, text: x.a }).catch((e) => toast(e.message, { bad: true }));
  };
  area.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(save, 700); });
  area.addEventListener("blur", save);
  return el;
}

function everything(v, id, x) {
  const p = at(id), pick = (q) => ((p.now = q.id), (p.help = false), redraw(), show(id));
  const drop = async (q) => {
    const own = q.group === "own", back = own ? { id, add: q.q, tip: q.tip } : { id, question: q.id, skip: false };
    if (q.id === x.id) p.now = "";
    if ((await act("practice", own ? { id, forget: q.id } : { id, question: q.id, skip: true })) !== undefined) toast("It is off the list.", { action: () => act("practice", back) });
  };
  return h("details", { open: !!p.all, ontoggle: (e) => (p.all = e.target.open) }, h("summary", `All ${v.questions.length} questions`),
    Object.entries(v.groups).map(([key, name]) => [name, v.questions.filter((q) => q.group === key)]).filter(([, list]) => list.length).map(([name, list]) => [h("h3", name),
      h("ul.questions", list.map((q) => h("li", { class: q.id === x.id ? "on" : "" }, h("button.pickup", { type: "button", onclick: () => pick(q) }, q.q), q.rate && h(`small.r${q.rate}`, RATES[q.rate - 1][1]), h("button.link", { type: "button", "aria-label": `Not for me: ${q.q}`, onclick: () => drop(q) }, "Remove"))))]));
}

function adding(id) {
  const add = async (e) => {
    e.preventDefault();
    const text = e.target.elements.q.value.trim();
    e.target.reset();
    if (text && (await act("practice", { id, add: text }))) toast("It is on the list.");
  };
  return h("form.quick", { onsubmit: add }, h("input", { name: "q", placeholder: "Add a question that they asked, or might ask", "aria-label": "Your question", required: true, autocomplete: "off" }), h("button.btn", "Add"));
}

const show = (id, part = ".trainer") => requestAnimationFrame(() => { const el = document.querySelector(part); if (el) el.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); });

/** What an assistant can add. */
export function helpers(v, id) {
  const asked = (kind) => S.d.requests.some((r) => r.kind === kind && (r.app || "") === id && isOpen(r) && (isBusy(r) || !r.problem)), n = v.questions.filter((q) => q.a).length, a = S.d.byId[id];
  return h("div.row", a && !asked("interview") && button(`Let ${who()} add questions for this team`, () => leave("interview", { app: a })), n > 0 && !asked("feedback") && button(`Let ${who()} look at ${n === 1 ? "my answer" : `my ${n} answers`}`, () => leave("feedback", { app: a })));
}

export const toAsk = (v) => h("section.to-ask", h("h2", "What you can ask them"), h("ul.why", v.ask.map((x) => h("li", x))), h("div.row", button("Copy", (e) => copy(v.ask.join("\n"), e.target), "small")));

// ---------------------------------------------------------------- what it is and when
/** The dialog for a new invitation, or to correct what the app thinks it is. */
function invitation(a, v, fresh) {
  const about = h("small"), kind = h("select", { onchange: () => tell() }, [["oa", "Tests"], ["interview", "Conversations"]].map(([stage, name]) => h("optgroup", { label: name }, v.kinds.filter((k) => k[2] === stage).map(([key, text]) => h("option", { value: key }, text)))));
  const tell = () => fill(about, v.kinds.find((k) => k[0] === kind.value)[3]);
  kind.value = v.kind, tell();
  const day = field(["portfolio", "case", "talk"].includes(v.kind) ? "When is it?" : "When is it, or until when can you do it?", fresh ? "" : a.due, null, { type: "date", min: S.d.today });
  const where = field("Link to the test or the call", fresh ? "" : v.link, null, { type: "url", placeholder: "https://" });
  dialog(fresh ? `${a.company} invited you` : "What is it, and when?", [h("label.field", h("span", "What is it?"), kind, about), day, where, fresh && h("p.soft", "Or ", h("a", { href: `#/mail/${a.id}`, onclick: (e) => e.target.closest("dialog").close() }, "paste their email"), ", and the app fills this in.")], (close) => [button("Cancel", close), button("Save", async () => {
    if (await act("round", { id: a.id, kind: kind.value, due: day.querySelector("input").value, link: where.querySelector("input").value.trim(), new: !!fresh })) close(), fresh && toast("Your plan is ready.");
  }, "primary")]);
}

async function done(a) {
  const r = await act("over", { id: a.id });
  if (r) toast("Well done. The app reminds you to ask in two weeks.", { action: () => act("over", { id: a.id, before: r.before, task: r.task && r.task.id }) });
}

const label = (day) => (!day ? "no date" : days(day) === 0 ? "today" : days(day) === 1 ? "tomorrow" : date(day));

function plan(a, v) {
  const go = (s) => {
    if (s.go === "ask") return show(a.id, ".to-ask");
    const first = v.order.find((id) => v.questions.find((q) => q.id === id).group === s.go);
    if (first) at(a.id).now = first;
    redraw(), show(a.id);
  };
  const tick = (s, on) => act("practice", { id: a.id, step: s.id, done: on });
  const row = (s) => h("li.todo", { class: s.done ? "is-done" : "" }, s.when === "day" ? h("span.square", { "aria-hidden": "true" }) : h("input", { type: "checkbox", checked: !!s.done, "aria-label": `Done: ${s.do}`, onchange: (e) => tick(s, e.target.checked) }),
    h("div.what", h("b", s.do), !s.done && h("span", s.text), !s.done && (s.link || s.go !== undefined) && h("span", s.link ? link(s.link[1], s.link[0]) : h("button.link", { type: "button", onclick: () => go(s) }, s.go === "ask" ? "See the questions" : "To the questions"))),
    h("div.when", s.done ? h("small", "done") : [h("span.due", { class: s.day === S.d.today ? "soon" : "" }, label(s.day)), s.min > 0 && h("small", plural(s.min, "minute"))], s.when === "day" && button("I did it", () => done(a), days(a.due || "9999") <= 0 ? "small sent" : "small")));
  return h("section", h("h2", "Your plan"), h("ul.todos", v.steps.map(row)), v.more.length > 0 && h("details", h("summary", `If there is time left (${v.more.length})`), h("ul.todos", v.more.map(row))));
}

/** The sheet “Practice” of an application that was sent. */
export function sheet(a, v) {
  const waiting = a.waits, talk = ["oa", "interview"].includes(a.status) && !waiting, past = a.due && days(a.due) < 0;
  return [h("section", talk ? [h("div.bar-title", h("h2", v.name, a.due && h("span.soft", ` ${past ? "was " : ""}${when(a.due)}`)), button("Change", () => invitation(a, v), "small")), h("p.soft", v.about),
      v.link && h("p", link(v.link, a.status === "oa" ? "Open the test" : "Open the link from the invitation"), h("span.soft", ` on ${new URL(v.link).hostname.replace(/^www\./, "")}.${a.status === "oa" ? " Only when you are ready, because some tests begin at once." : ""}`)),
      past ? h("div.aside", h("p", `The date has passed. Did you do it?`), h("div.row", button("I did it", () => done(a), "small sent"), button("It is on another day", () => invitation(a, v), "small")))
        : !a.due && h("div.aside", h("p", "Without a date the plan has one step for each day."), h("div.row", button("Set the date", () => invitation(a, v), "small")))]
    : waiting ? [h("div.bar-title", h("h2", "It is their turn"), button("They invited me again", () => invitation(a, v, true), "primary")), h("p", `You did it ${when(waiting)}. Write down below what they asked while you still remember it. It helps with the next one.`)]
      : a.status === "applied" && [h("div.bar-title", h("h2", "Before the invitation"), button("They invited me", () => invitation(a, v, true), "primary")), h("p", "When they invite you to a test or a conversation, say here what it is and when. You get a plan up to that day. The questions below you can practise any time.")]),
  talk && plan(a, v), trainer(v, a.id), helpers(v, a.id), toAsk(v)];
}

/** What the tab says: how far you are. */
export const state = (a) => (a.waits ? ["", "Their turn"] : a.practice ? [a.practice.done === a.practice.all ? "ok" : "", `${a.practice.done} of ${a.practice.all} steps`] : ["", "Get ready"]);

/** Everything with an assessment or an interview ahead, for the page Improve. */
export function overview(v) {
  const on = S.d.apps.filter((a) => a.practice).sort((x, y) => (x.due || "9999").localeCompare(y.due || "9999"));
  return h("div.columns", h("div.leaf", h("section", h("h2", "Coming up"), on.length > 0 ? h("ul.todos", on.map((a) => h("li.todo", h("a.what", { href: `#/app/${a.id}/practice` }, h("b", a.company), h("span", `${a.practice.name}, ${a.practice.done} of ${plural(a.practice.all, "step")} done`)), h("div.when", a.due ? due(a.due) : h("span.due", "no date")))))
      : h("p", "No assessment and no interview at the moment. When a company invites you, open its application and press “They invited me”. You get a plan up to that day.")),
    v ? [trainer(v, ""), helpers(v, "")] : h("p.empty", "Loading.")),
  h("aside", h("section", h("h2", "What every interview asks"), h("p", "Your answers to these questions count for all applications, so you prepare them only once.")), v && toAsk(v)));
}
