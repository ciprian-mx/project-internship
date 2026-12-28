// The sending session: one application after the other, the best fit first, with a timer so that you stay with it.
import { S, act, ago, button, days, due, field, fill, get, grade, h, head, kept, marked, plural, toast, when } from "./core.js";
import { formButton, isOpened, noteSent, packButton } from "./parts.js";
import { isBusy, prepareMany } from "./assistant.js";
import { who } from "./connect.js";
import { aboutBookmark } from "./bookmark.js";

/** {began, minutes, end, pause: ms that were left, now, sent, later, over: the time was up, done}. The browser keeps it, so a reload does not stop the clock. */
let T = null;
try { T = JSON.parse(kept.get("session") || "null"); } catch { /* begin afresh */ }
if (T && Date.now() - T.began > 12 * 36e5) T = null;
const keep = () => kept.set("session", T ? JSON.stringify(T) : "");
const redraw = () => window.dispatchEvent(new Event("redraw"));

const left = () => (T.pause !== undefined ? T.pause : T.end - Date.now());
export const isOn = () => !!T && !T.done;
/** "12:41", and after the end how much longer it takes: "+2:10". */
function time() {
  const s = Math.ceil(left() / 1000), n = Math.abs(s);
  return `${s < 0 ? "+" : ""}${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
}
/** Minutes that went by, without the breaks. */
const spent = () => Math.max(1, Math.round((T.total - left()) / 6e4));

function start(minutes) {
  const n = Math.min(180, Math.max(1, Number(minutes) || 15));
  T = { began: Date.now(), total: n * 6e4, end: Date.now() + n * 6e4, now: "", sent: [], later: [] };
  bell(0), keep(), redraw();
}
function more(minutes) {
  T.total += minutes * 6e4, T.end = Math.max(T.end, Date.now()) + minutes * 6e4;
  if (T.pause !== undefined) T.pause = Math.max(0, T.pause) + minutes * 6e4;
  delete T.over, keep(), redraw();
}
function pause() {
  if (T.pause === undefined) T.pause = left();
  else (T.end = Date.now() + T.pause), delete T.pause;
  keep(), redraw();
}
async function finish() {
  T.minutes = spent(), T.pause = left(), T.done = Date.now();
  keep(), redraw();
  if (T.sent.length) await act("session", { sent: T.sent.length, minutes: T.minutes });
}
/** The summary has been read once you go to another page. */
export const leave = () => T && T.done && ((T = null), keep());

/** Two soft tones when the time is up. The browser only allows them after a press, so the start makes the player ready. */
let player = null;
export function bell(loud) {
  if (kept.get("bell") === "off") return;
  try {
    player = player || new AudioContext();
    if (player.state === "suspended") player.resume();
    [[0, 523], [0.32, 659]].forEach(([at, pitch]) => {
      const tone = player.createOscillator(), volume = player.createGain(), t = player.currentTime + at;
      tone.frequency.value = pitch, volume.gain.setValueAtTime(loud * 0.12, t), volume.gain.exponentialRampToValueAtTime(0.0001, t + 0.9);
      tone.connect(volume).connect(player.destination), tone.start(t), tone.stop(t + 1);
    });
  } catch { /* no sound on this computer */ }
}

setInterval(() => {
  const plain = document.title.replace(/^\+?\d+:\d\d \| /, "");
  if (!isOn()) return void (document.title !== plain && (document.title = plain));
  document.querySelectorAll(".clock").forEach((el) => el.textContent !== time() && (el.textContent = time()));
  document.querySelectorAll(".clock-bar i").forEach((el) => (el.style.width = share()));
  document.title = `${time()} | ${plain}`;
  if (left() <= 0 && !T.over) (T.over = true), keep(), bell(1), redraw(), location.hash.startsWith("#/session") || toast(`Time is up. You sent ${T.sent.length}.`, { action: () => (location.hash = "#/session"), label: "Back to the session" });
}, 1000);
const share = () => `${Math.min(100, Math.max(0, (100 * left()) / T.total))}%`;

/** The way back while you are on another page. */
export const rail = () => isOn() && h("a.running", { href: "#/session", "aria-current": location.hash.startsWith("#/session") ? "page" : null }, h("span", T.pause !== undefined ? "Session, paused" : "Sending session"), h("b.clock", time()));
/** "Start a sending session", or the way back into the one that runs. */
export const sessionButton = (kind = "") => h("a.btn", { href: "#/session", class: kind }, isOn() ? "Back to the session" : "Start a sending session");

// ---------------------------------------------------------------- which one is next
const waiting = () => S.d.session.ready.filter((id) => !T.sent.includes(id));
const queue = () => [...waiting().filter((id) => !T.later.includes(id)), ...T.later.filter((id) => waiting().includes(id))];
/** The one in front of you stays until you have decided about it, also when another one gets ready in the meantime. */
function current() {
  const a = S.d.byId[T.now];
  if (!a || a.status !== "wish") (T.now = queue()[0] || ""), keep();
  return S.d.byId[T.now];
}
const next = () => ((T.now = queue().find((id) => id !== T.now) || ""), keep());

async function sent(a) {
  T.sent.push(a.id), next();
  const back = () => {
    if (!T) return;
    T.sent = T.sent.filter((x) => x !== a.id), T.now = a.id;
    if (T.done) (T.end = Date.now() + T.pause), delete T.pause, delete T.done; // it was the last one, so the session was over
    keep(), redraw();
  };
  if (!(await noteSent(a, { undone: back }))) return back();
  if (!queue().length) finish();
}
function later(a) {
  T.later = [...T.later.filter((x) => x !== a.id), a.id], next(), redraw();
}
export async function drop(a) {
  const back = a.status;
  if (T && T.now === a.id) next();
  if (await act("app", { id: a.id, changes: { status: "withdrawn" }, log: "Let go" })) toast(`${a.company} is closed.`, { action: () => act("app", { id: a.id, changes: { status: back } }) });
}

// ---------------------------------------------------------------- the page
export const title = () => "Sending session";
export const render = () => (!T ? before() : T.done ? after() : during());

const why = (a) => [a.deadline ? ["closes ", due(a.deadline)] : a.due ? [days(a.due) < 0 ? "" : "due ", due(a.due)] : null, a.posted && `posted ${ago(a.posted)}`].filter(Boolean).flatMap((x, i) => (i ? [", ", x] : [x]));
const line = (a, ...rest) => h("li.todo", grade(a), h("a.what", { href: `#/app/${a.id}` }, h("b", a.company), h("span", a.role)), h("div.when", rest));
const pick = (ids) => ids.map((id) => S.d.byId[id]).filter(Boolean);

/** What only needs a little before it can go out, each with the way to it. */
function nearly(most) {
  const all = pick(S.d.session.nearly);
  return all.length > 0 && h("section", h("h2", "These need only a little"), h("ul.todos", all.slice(0, most).map((a) => h("li.todo", grade(a), h("a.what", { href: `#/app/${a.id}` }, h("b", a.company), h("span", [a.role, a.left.join(", ")].filter(Boolean).join(": ")))))));
}

function before() {
  const ready = pick(S.d.session.ready), old = S.d.session.old.filter(([id]) => S.d.byId[id]), last = (S.d.state.sessions || [])[0], n = S.d.unprepared.length, busy = S.d.requests.filter((r) => r.kind === "prepare" && isBusy(r)).length;
  const minutes = h("input", { type: "number", min: 1, max: 180, value: S.d.profile.session_minutes || 15, "aria-label": "Minutes", required: true });
  return h("div.columns.session", h("div",
    head(ready.length ? `${plural(ready.length, "application")} ready to send` : "Nothing is ready to send yet", ready.length ? "You go through them one by one, the best fit first. Only what closes today or tomorrow comes before that." : ""),
    h("div.leaf",
      ready.length > 0 ? h("section", h("ol.todos", ready.map((a) => line(a, h("small", why(a))))))
        : h("p", busy ? `${who()} is preparing ${plural(busy, "application")}. They show up here when they are done.` : n ? "An application is ready when its letter, its CV and the answers to its form are complete." : ["Save postings that you like from ", h("a", { href: "#/find" }, "Find"), " first."]),
      !ready.length && n > 0 && !busy && !S.d.demo && button(`Leave ${plural(n, "application")} to ${who()}`, prepareMany, "primary"),
      nearly(8),
      old.length > 0 && h("section", h("h2", "Let go of these?"), h("p.soft", "They only take your attention. What you let go is under Applications, Closed."), h("ul.todos", old.slice(0, 12).map(([id, text]) => {
        const a = S.d.byId[id];
        return h("li.todo", h("a.what", { href: `#/app/${id}` }, h("b", a.company), h("span", a.role), h("span", `${text}.`)), h("div.row", button("Let it go", () => drop(a), "small"), !text.startsWith("The deadline") && button("Keep it", () => act("app", { id, changes: { checked: true }, log: "Kept: you can still apply" }), "small")));
      })), old.length > 12 && h("p.soft", `And ${old.length - 12} more.`)))),
  h("aside", ready.length > 0 && h("form.begin", { onsubmit: (e) => (e.preventDefault(), start(minutes.value)) }, h("h2", "Set the timer"), h("label", minutes, h("span", "minutes")), h("button.btn.primary", "Start"),
    h("label.check", h("input", { type: "checkbox", checked: kept.get("bell") !== "off", onchange: (e) => kept.set("bell", e.target.checked ? "" : "off") }), "A soft sound at the end"), h("p.soft", "You can change the usual time in the ", h("a", { href: "#/settings/search" }, "settings"), ".")),
  last && h("section", h("h2", "Last time"), h("p", `${plural(last.sent, "application")} in ${plural(last.minutes, "minute")}, ${when(last.d)}.`))));
}

const envelopes = (done, all) => h("div.stamps", { role: "img", "aria-label": `${done} of ${all} sent` }, Array.from({ length: Math.min(all, 24) }, (_, i) => h("i", { class: i < done ? "on" : "" })));

function during() {
  const a = current(), rest = queue().filter((id) => id !== T.now), all = T.sent.length + rest.length + (a ? 1 : 0);
  if (!a) return nobody();
  return h("div.session", h("div.timer", h("b.clock", { role: "timer" }, time()), h("div.bar.clock-bar", h("i", { style: `width:${share()}` })), h("div.row", button(T.pause !== undefined ? "Go on" : "Pause", pause), button("Finish", finish))),
    T.over && h("div.aside", h("p", h("b", "Time is up. "), `You sent ${T.sent.length}. Finish the one you are on, or go on a little.`), h("div.row", button("5 more minutes", () => more(5), "small primary"), button("Finish", finish, "small"))),
    h("div.columns", h("div.leaf", one(a)),
      h("aside", h("section", h("h2", `${T.sent.length} of ${all} sent`), envelopes(T.sent.length, all)),
        a.notes && h("section", h("h2", "Your notes"), h("p", a.notes)),
        rest.length > 0 && h("section", h("h2", "After this"), h("ul.best", pick(rest).slice(0, 6).map((x) => h("li", grade(x), h("button.pickup", { type: "button", onclick: () => ((T.now = x.id), keep(), redraw()) }, h("b", x.company), h("span", x.role)))))))));
}

function nobody() {
  return h("div.session", head("That was all", `${plural(T.sent.length, "application")} sent. Nothing else is ready.`, button("Finish", finish, "primary")), h("div.leaf", nearly(8) || h("p.empty", "Nothing is waiting.")));
}

const seen = {}; // application -> what the app told about it, so that a new drawing does not begin empty
/** The application in front of you: what it is, the way to its form, and the letter to read once more. */
function one(a) {
  const text = h("div"), open = isOpened(a), mine = h("div");
  const show = (d) => {
    const files = a.pack.map((f) => [f, `/file/app/${a.id}/${encodeURIComponent(f)}`]), yours = ((d.app.form || {}).yours || []).slice(0, 6);
    fill(mine, files.length > 0 && h("ul.papers", files.map(([f, href]) => h("li", h("a", { href, target: "_blank" }, f)))), yours.length > 0 && h("p.soft", h("b", "Only you can answer: "), yours.join(", "), "."), d.no_ai && h("p.aside", `This company asks for applications that are written without AI: “${d.no_ai}”`));
    fill(text, d.letter.text.trim() ? h("div.paper", h("div", marked(d.letter.text))) : h("p.soft", "This application goes out without a letter."));
  };
  if (seen[a.id]) show(seen[a.id]);
  get("/api/app?id=" + encodeURIComponent(a.id)).then((d) => (JSON.stringify(seen[a.id]) === JSON.stringify(d) ? 0 : ((seen[a.id] = d), show(d)))).catch(() => 0);
  const fact = why(a), day = a.deadline || a.due;
  return [h("div.title", h("div", h("h1", a.company), h("p.where", h("b", a.role), a.location && `, ${a.location}`), fact.length > 0 && h("p", { class: day && days(day) < 2 ? "bad" : "soft" }, h("span.first", fact), ".")), grade(a, true)),
    a.left.length > 0 && h("p.aside", `Not ready any more: ${a.left.join(", ")}. `, h("a", { href: `#/app/${a.id}` }, "Complete it")),
    h("ol.how", h("li", a.words ? "Read the letter below once more. " : "Look over your files and answers once more. ", h("a", { href: `#/app/${a.id}/${a.words ? "letter" : "form"}` }, "Change something")),
      h("li", a.form_url ? ["Open the form. Your answers are copied with it", kept.get("bookmark") ? ", and “Internship app” in your bookmarks bar puts them in." : [", and ", h("button.link", { type: "button", onclick: aboutBookmark }, "a bookmark"), " can put them in."]] : "Send it the way the posting asks for."), h("li", "Look over everything there, press the last button yourself, and say here that it is sent.")),
    mine,
    h("div.row.deed", a.form_url && (open ? [formButton(a, "Open the form again"), packButton(a, "Copy the answers again")] : formButton(a, "Open the form", "primary")), button("Mark as sent", () => sent({ ...a }), "sent"), h("span.apart", queue().length > 1 && button("Later", () => later(a)), button("Let it go", () => drop({ ...a })))),
    text];
}

function after() {
  const out = T.sent.map((id) => S.d.byId[id]).filter(Boolean), goal = S.d.profile.goal_per_week || 0, monday = new Date(S.d.today + "T12:00:00");
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const week = S.d.apps.filter((a) => a.applied && a.applied >= monday.toISOString().slice(0, 10)).length;
  return h("div.slim.session", head(out.length ? `${plural(out.length, "application")} sent in ${plural(T.minutes, "minute")}` : "Session over", goal ? `${week} of ${goal} this week.` : "", h("a.btn", { href: "#/today" }, "Back to today"), S.d.session.ready.length > 0 && button("Start another one", () => ((T = null), keep(), redraw()), "primary")),
    h("div.leaf", out.length > 0 ? h("section", envelopes(out.length, out.length), h("ul.todos", out.map((a) => h("li.todo", h("a.what", { href: `#/app/${a.id}` }, h("b", a.company), h("span", a.role)), h("div.when", h("small", "Follow-up in two weeks")))))) : h("p", "Nothing went out this time. That is fine when you found something to correct."), nearly(6)));
}
