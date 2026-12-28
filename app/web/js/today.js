// Today: what to do next, how the week is going, and what is new. Also the page with all tips.
import { S, act, button, date, days, due, grade, h, head, kept, link, list, load, plural, post, toast, when } from "./core.js";
import { folderButton, formButton, isOpened, markSent, progress, searchButton, setDone } from "./parts.js";
import { isBusy, isOpen, prepareMany, request } from "./assistant.js";
import { connected, who } from "./connect.js";
import { toWrite } from "./people.js";
import { gapsInProfile } from "./profile.js";
import { looked } from "./mail.js";
import { sessionButton } from "./session.js";

const stage = { oa: "Do the assessment", interview: "Prepare the interview", offer: "Answer the offer" };

const first = (a) => [a.due, a.deadline].filter(Boolean).sort()[0] || "";
/** Applications with nothing left to do but to send them, in the order of a sending session. */
const ready = () => S.d.session.ready.map((id) => S.d.byId[id]);

export function todo() {
  const items = [], done = new Set(ready());
  for (const a of S.d.apps) {
    const day = first(a), r = S.d.requests.find((x) => x.app === a.id && x.kind === "prepare" && isBusy(x));
    if (done.has(a)) continue;
    if (a.status === "wish" && day) {
      const text = [a.opens > S.d.today && `opens on ${date(a.opens)}`, a.next || (r ? `${connected()} prepares it` : a.left.length ? list(a.left) : "ready to send")].filter(Boolean).join(", ");
      items.push({ day, title: a.company, text: a.role ? `${a.role}: ${text}` : text, href: `#/app/${a.id}`, deadline: a.deadline === day });
    } else if (stage[a.status] && !a.waits) {
      items.push({ day: day || "9999", title: a.company, text: `${stage[a.status]}${a.next ? ": " + a.next : ""}`, href: `#/app/${a.id}`, hot: true });
      const now = a.practice ? a.practice.today : [];
      if (now.length) items.push({ day: S.d.today, title: `Practise for ${a.company}`, text: `${list(now.map((s, i) => (i ? s.do.charAt(0).toLowerCase() + s.do.slice(1) : s.do)))}, ${plural(now.reduce((n, s) => n + s.min, 0), "minute")}`, href: `#/app/${a.id}/practice`, calm: true });
    }
  }
  for (const [id, t] of Object.entries(S.d.tasks)) {
    if (t.done) continue;
    const a = S.d.byId[t.app];
    items.push({ day: t.due || "9999", title: t.title, text: a ? `${a.company}${a.role ? ", " + a.role : ""}` : "", href: a ? `#/app/${a.id}` : "", task: id });
  }
  for (const p of toWrite()) items.push({ day: p.next, title: `Write to ${p.name}`, text: p.state === "written" ? `${p.company}: no answer so far` : p.company, href: `#/people/${p.id}` });
  for (const address of S.d.look) items.push({ day: S.d.today, title: `Look into ${address}`, text: "Did a company write? Copy the email and paste it here.", href: "#/mail", inbox: address, calm: true });
  return items.sort((x, y) => x.day.localeCompare(y.day) || (y.hot ? 1 : 0) - (x.hot ? 1 : 0));
}

function headline(all, out) {
  const items = all.filter((x) => !x.calm); // practice is on the list, but it is not a deadline
  const late = items.filter((x) => x.day < S.d.today);
  if (out.length && !late.some((x) => x.hot)) return out.length === 1 ? `${out[0].company} is ready to send.` : `${out.length} applications are ready to send.`;
  const next = items.find((x) => x.day >= S.d.today && x.day !== "9999");
  if (late.length > 1) return `${late.length} things are late. Start with ${late[0].title}.`;
  if (late.length) return `${late[0].title} is late.`;
  if (!next) return S.d.apps.length ? "Nothing is due. A good day to look for new ones." : "Welcome. Let us find you an internship.";
  const n = days(next.day);
  const same = items.filter((x) => x.day === next.day).length;
  const what = same > 1 ? `${next.title} and ${plural(same - 1, "more thing", "more things")} are` : `${next.title} is`;
  return n > 7 ? `Nothing is due this week. ${what} next, on ${date(next.day)}.` : `${what} due ${when(next.day)}.`;
}

function row(x) {
  return h("li.todo", { class: x.day < S.d.today ? "is-late" : "" },
    x.task || x.inbox ? h("input", { type: "checkbox", "aria-label": `Done: ${x.title}`, onchange: () => (x.task ? setDone(x.task, true) : looked(x.inbox)) }) : h("span.square", { "aria-hidden": "true" }),
    h(x.href ? "a.what" : "div.what", x.href ? { href: x.href } : {}, h("b", x.title), x.text && h("span", x.text)),
    h("div.when", x.day === "9999" ? h("span.due", "no date") : due(x.day), x.deadline && h("small", "deadline")));
}

const open = { later: false };

/** One application that only waits for you to send it. */
const outgoing = (a) => h("li.todo.out", h("a.what", { href: `#/app/${a.id}` }, h("b", a.company), h("span", [a.role, first(a) && [", ", a.deadline === first(a) ? "it closes " : "you wanted to send it ", due(first(a))]])),
  h("div.row", a.form_url && formButton(a, isOpened(a) ? "Open the form again" : "Open the form", "small"), isOpened(a) && a.pack.length > 0 && folderButton(a, "small"), button("Mark as sent", () => markSent({ ...a }), isOpened(a) ? "small sent" : "small")));

export function render() {
  const items = todo(), out = ready();
  const groups = [["Late", (n) => n < 0], ["Today and tomorrow", (n) => n >= 0 && n <= 1], ["This week", (n) => n > 1 && n <= 7], ["Coming up", (n) => n > 7 && n <= 16]];
  const later = items.filter((x) => x.day === "9999" || days(x.day) > 16), dated = items.some((x) => x.day !== "9999");
  return h("div.columns",
    h("div",
      head(headline(items, out), "", out.length > 0 && sessionButton("primary"), !out.length && items[0] && items[0].href && items[0].day !== "9999" && h("a.btn.primary", { href: items[0].href }, items[0].task ? "Open the application" : `Continue with ${items[0].title}`)),
      h("div.leaf",
        steps(),
        out.length > 0 && h("section", h("h2", "Ready to send"), h("ul.todos", out.slice(0, 5).map(outgoing)), out.length > 5 && h("p", h("a", { href: "#/session" }, `And ${out.length - 5} more`))),
        groups.map(([name, test]) => {
          const rows = items.filter((x) => x.day !== "9999" && test(days(x.day)));
          return rows.length > 0 && h("section", h("h2", name), h("ul.todos", rows.map(row)));
        }),
        later.length > 0 && h("details", { open: open.later, ontoggle: (e) => (open.later = e.target.open) }, h("summary", `Later (${later.length})`), h("ul.todos", later.map(row))),
        h("section", !items.length && h("p.soft", "What you save from the search shows up here, with the next thing to do."), h("form.quick", { onsubmit: addTask }, h("input", { name: "title", placeholder: "Add a task", "aria-label": "New task", required: true, autocomplete: "off" }),
          h("input", { name: "due", type: "date", "aria-label": "Due" }), h("button.btn", "Add"))),
        dated && h("p.soft", h("a", { href: "/api/calendar", download: "" }, "Put these dates into your calendar")))),
    h("aside", week(), news(), assistant(), tip()));
}

async function addTask(e) {
  e.preventDefault();
  const f = new FormData(e.target);
  await act("task", { fields: { title: f.get("title"), due: f.get("due") || "" } });
}

/** The first steps, until they are done or put away. */
function steps() {
  if (kept.get("steps") === "hidden") return false;
  const left = gapsInProfile(), searched = (S.d.state.searches || []).length > 0;
  const all = [[S.d.cvs.length > 0, "Add your CV", "The app copies it into every application.", "#/profile/cvs"], [!left.length, "Complete your details", left.length ? `Still open: ${list(left.slice(0, 4))}${left.length > 4 ? " and more" : ""}.` : "", "#/profile/me"],
    [searched, "Run the first search", S.d.search.running ? "It is running now." : "It takes a few minutes. After that the app searches once a day.", "#/find"],
    [!!S.d.helper, "Connect an assistant", "ChatGPT, Claude, Gemini or a model on your computer writes the letters and answers, adapts your CV and makes the files. You can also do without.", "#/settings/assistant"],
    [S.d.apps.length > 0, "Save a posting you like", S.d.helper ? `${who()} then prepares everything, and you read it and send it.` : "The app then collects what its form asks and what you need for it.", "#/find"]];
  if (all.every((x) => x[0]) || (all.every((x, i) => x[0] || i === 3) && S.d.apps.some((a) => a.applied))) return false;
  const next = all.findIndex((x) => !x[0]);
  return h("section.steps", h("div.bar-title", h("h2", "First steps"), h("button.link", { type: "button", onclick: () => (kept.set("steps", "hidden"), window.dispatchEvent(new Event("redraw"))) }, "Hide")),
    h("ol", all.map(([ok, name, text, href], i) => h("li", { class: ok ? "ok" : i === next ? "next" : "" }, h("a", { href }, name), !ok && text && h("span", text)))));
}

function week() {
  const monday = new Date(S.d.today + "T12:00:00");
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const from = monday.toISOString().slice(0, 10);
  const sent = S.d.apps.filter((a) => a.applied && a.applied >= from).length;
  const goal = S.d.profile.goal_per_week || 0;
  const total = S.d.apps.filter((a) => a.applied && a.status !== "wish").length;
  const count = (s) => S.d.apps.filter((a) => s.includes(a.status)).length;
  if (!goal && !total) return false;
  return h("section", h("h2", "This week"),
    h("div.stamps", { role: "img", "aria-label": goal ? `${sent} of ${goal} sent` : `${sent} sent` }, Array.from({ length: Math.max(goal, sent) }, (_, i) => h("i", { class: i < sent ? "on" : "" }))),
    h("p", goal ? `${sent} of ${goal} applications sent.` : `${plural(sent, "application")} sent.`),
    total > 0 && h("p.soft", `So far: ${total} sent, ${count(["oa", "interview", "offer"])} in assessments or interviews, ${count(["rejected"])} rejected.`));
}

function news() {
  const fresh = Object.entries(S.d.matches).map(([id, m]) => ({ id, ...m })).filter((m) => m.state === "new" && m.kind !== "research" && m.fit && ["open", "check"].includes(m.fit.verdict)), can = fresh.filter((m) => m.fit.verdict === "open");
  const best = (can.length ? can : fresh).sort((a, b) => (b.rated ? b.rated.total : 0) - (a.rated ? a.rated.total : 0)).slice(0, 3);
  return h("section", h("h2", "New postings"),
    best.length > 0 && h("ul.best", best.map((m) => h("li", grade(m), h("a", { href: `#/find/${m.id}` }, h("b", m.company), h("span", m.title))))),
    connected() && can.length > 0 && button(best.length === 1 ? `Let ${connected()} prepare it` : `Let ${connected()} prepare these ${best.length}`, () => take(best), "primary"),
    h("p", fresh.length ? [h("a", { href: "#/find" }, `Look at all ${fresh.length}`), can.length ? `. ${can.length} of them ${can.length === 1 ? "is" : "are"} clearly open to you.` : "."] : Object.keys(S.d.matches).length ? "You have looked through everything." : S.d.search.running ? "The best ones show up here when the search is done." : "Nothing yet. The first search takes a few minutes."),
    progress(), h("div", searchButton("")));
}

/** Saves new postings and leaves them to the assistant. */
async function take(postings) {
  for (const m of postings) {
    const a = await post("match_save", { id: m.id }).catch((e) => toast(e.message, { bad: true }));
    if (a && (S.d.profile.auto || {}).saved === false) await post("request", { kind: "prepare", app: a.id }).catch(() => 0);
  }
  await load();
  toast(`${connected()} prepares ${list(postings.map((m) => m.company))}.`, { action: () => (location.hash = "#/assistant"), label: "Look" });
}

function assistant() {
  const now = (S.d.desk || {}).request, waiting = S.d.requests.filter(isOpen).reverse(), done = S.d.requests.filter((r) => r.status === "done" && (r.done || "") >= S.d.today), n = S.d.unprepared.length;
  const rows = [...waiting.filter((r) => r.id === now), ...waiting.filter((r) => r.id !== now), ...done], more = rows.length - 3;
  if (!rows.length && (n < 2 || S.d.demo)) return false;
  return h("section", h("h2", "Assistant"), rows.length > 0 && h("ul.requests", rows.slice(0, 3).map((r) => request(r))), more > 0 && h("p", h("a", { href: "#/assistant" }, `${more} more`)),
    n > 1 && !S.d.demo && [h("p", `${n} applications have no letter yet.`), button(`Leave them to ${who()}`, prepareMany)]);
}

// ---------------------------------------------------------------- tips
const about = (x) => [h("p", x.text), x.link && h("p", link(x.link, x.link_text || x.link.replace(/^https?:\/\/(www\.)?/, "").split("/")[0]))];
const plan = async (x) => { if (await act("task", { fields: { title: x.title, due: x.due || "" } })) toast("It is on the Today page."); };
function tip() {
  const x = S.d.ideas.find((i) => !i.done);
  return x && h("section", h("h2", "A tip"), h("p", h("b", x.title), h("br"), x.text.split(/(?<=[.?!])\s/).slice(0, 2).join(" ")), h("div.row", button("Done", () => act("idea", { id: x.id, done: true }), "small"), h("a", { href: "#/improve/tips" }, "All tips")));
}

/** All tips, for the page Improve. */
export function tipList() {
  const row = (x) => h("li.tip", { class: x.done ? "done" : "" }, h("input", { type: "checkbox", checked: !!x.done, "aria-label": `Done: ${x.title}`, onchange: (e) => act("idea", { id: x.id, done: e.target.checked }) }),
      h("div", h("b", x.title), about(x), !x.done && h("button.link", { type: "button", "aria-label": `Make a task: ${x.title}`, onclick: () => plan(x) }, "Make it a task")));
  const open_ = S.d.ideas.filter((x) => !x.done), done = S.d.ideas.filter((x) => x.done);
  return h("div.slim", h("div.leaf", h("ul", open_.map(row)), done.length > 0 && h("details", h("summary", `Done (${done.length})`), h("ul", done.map(row)))));
}

export const title = () => "Today";
