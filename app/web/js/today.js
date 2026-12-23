// Today: what to do next, how the week is going, and what is new. Also the page with all tips.
import { S, act, button, date, days, due, grade, h, head, kept, list, plural, toast, when } from "./core.js";
import { progress, searchButton, setDone } from "./parts.js";
import { isOpen, request } from "./assistant.js";
import { gapsInProfile } from "./profile.js";

const stage = { oa: "Do the assessment", interview: "Prepare the interview", offer: "Answer the offer" };

/** What is still missing before an application can go out. */
export function missing(a) {
  const out = [];
  if (!a.role) out.push("find a posting");
  if (a.gaps) out.push(`fill ${plural(a.gaps, "gap")} in the letter`);
  else if (a.letter && !a.words) out.push("write the letter");
  if (!a.cv) out.push("choose a CV");
  return out;
}

export function todo() {
  const items = [];
  for (const a of S.d.apps) {
    const day = [a.due, a.deadline].filter(Boolean).sort()[0] || "";
    if (a.status === "wish" && day) {
      const left = missing(a);
      const text = [a.opens > S.d.today && `opens on ${date(a.opens)}`, a.next || (left.length ? list(left) : "ready to send")].filter(Boolean).join(", ");
      items.push({ day, title: a.company, text: `${a.role}: ${text}`, href: `#/app/${a.id}`, deadline: a.deadline === day });
    } else if (stage[a.status]) {
      items.push({ day: day || "9999", title: a.company, text: `${stage[a.status]}${a.next ? ": " + a.next : ""}`, href: `#/app/${a.id}`, hot: true });
    }
  }
  for (const [id, t] of Object.entries(S.d.tasks)) {
    if (t.done) continue;
    const a = S.d.byId[t.app];
    items.push({ day: t.due || "9999", title: t.title, text: a ? `${a.company}${a.role ? ", " + a.role : ""}` : "", href: a ? `#/app/${a.id}` : "", task: id });
  }
  return items.sort((x, y) => x.day.localeCompare(y.day) || (y.hot ? 1 : 0) - (x.hot ? 1 : 0));
}

function headline(items) {
  const late = items.filter((x) => x.day < S.d.today);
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
    x.task ? h("input", { type: "checkbox", "aria-label": `Done: ${x.title}`, onchange: () => setDone(x.task, true) }) : h("span.square", { "aria-hidden": "true" }),
    h(x.href ? "a.what" : "div.what", x.href ? { href: x.href } : {}, h("b", x.title), x.text && h("span", x.text)),
    h("div.when", x.day === "9999" ? h("span.due", "no date") : due(x.day), x.deadline && h("small", "deadline")));
}

const open = { later: false };

export function render() {
  const items = todo();
  const groups = [["Late", (n) => n < 0], ["Today and tomorrow", (n) => n >= 0 && n <= 1], ["This week", (n) => n > 1 && n <= 7], ["Coming up", (n) => n > 7 && n <= 16]];
  const later = items.filter((x) => x.day === "9999" || days(x.day) > 16), dated = items.some((x) => x.day !== "9999");
  return h("div.columns",
    h("div",
      head(headline(items), "", items[0] && items[0].href && items[0].day !== "9999" && h("a.btn.primary", { href: items[0].href }, items[0].task ? "Open the application" : `Continue with ${items[0].title}`)),
      h("div.leaf",
        steps(),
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
    [searched, "Run the first search", S.d.search.running ? "It is running now." : "It takes a few minutes. After that the app searches once a day.", "#/find"], [S.d.apps.length > 0, "Save a posting you like", "The app then prepares letter, CV and answers with you.", "#/find"],
    [!!(S.d.assistant && S.d.assistant.name), "Connect an assistant, if you want", "ChatGPT, Gemini, Claude or a model on your computer writes the first drafts.", "#/settings/assistant"]];
  if (all.every((x) => x[0]) || (all.slice(0, 4).every((x) => x[0]) && S.d.apps.some((a) => a.applied))) return false;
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
    h("p", fresh.length ? [h("a", { href: "#/find" }, `Look at all ${fresh.length}`), can.length ? `. ${can.length} of them ${can.length === 1 ? "is" : "are"} clearly open to you.` : "."] : Object.keys(S.d.matches).length ? "You have looked through everything." : S.d.search.running ? "The best ones show up here when the search is done." : "Nothing yet. The first search takes a few minutes."),
    progress(), h("div", searchButton("")));
}

function assistant() {
  const done = S.d.requests.filter((r) => r.status === "done" && (r.done || "") >= S.d.today), rows = [...S.d.requests.filter(isOpen), ...done].slice(0, 3);
  return rows.length > 0 && h("section", h("h2", "Assistant"), h("ul.requests", rows.map((r) => request(r))));
}

// ---------------------------------------------------------------- tips
const about = (x) => [h("p", x.text), x.link && h("p", h("a", { href: x.link, target: "_blank", rel: "noreferrer" }, x.link_text || x.link.replace(/^https?:\/\/(www\.)?/, "").split("/")[0]))];
const plan = async (x) => { if (await act("task", { fields: { title: x.title, due: x.due || "" } })) toast("It is on the Today page."); };
function tip() {
  const x = S.d.ideas.find((i) => !i.done);
  return x && h("section", h("h2", "A tip"), h("p", h("b", x.title), h("br"), x.text.split(/(?<=[.?!])\s/).slice(0, 2).join(" ")), h("div.row", button("Done", () => act("idea", { id: x.id, done: true }), "small"), h("a", { href: "#/tips" }, "All tips")));
}

export const tips = {
  title: () => "Tips",
  render() {
    const row = (x) => h("li.tip", { class: x.done ? "done" : "" }, h("input", { type: "checkbox", checked: !!x.done, "aria-label": `Done: ${x.title}`, onchange: (e) => act("idea", { id: x.id, done: e.target.checked }) }),
      h("div", h("b", x.title), about(x), !x.done && h("button.link", { type: "button", "aria-label": `Make a task: ${x.title}`, onclick: () => plan(x) }, "Make it a task")));
    const open_ = S.d.ideas.filter((x) => !x.done), done = S.d.ideas.filter((x) => x.done);
    return h("div.slim", head("Tips", "Ways to raise your chances, the most useful first."), h("div.leaf", h("ul", open_.map(row)), done.length > 0 && h("details", h("summary", `Done (${done.length})`), h("ul", done.map(row)))));
  },
};

export const title = () => "Today";
