// Improve: what works for you, which skills are missing, practice for tests and interviews, and tips.
import { S, act, button, date, get, h, head, kept, list, load, plural, post, select, tabs, toast } from "./core.js";
import * as today from "./today.js";
import { leave, request } from "./assistant.js";
import { who } from "./connect.js";
import { overview } from "./practice.js";

const redraw = () => window.dispatchEvent(new Event("redraw"));
const TABS = [["works", "What works for you"], ["skills", "Skill gaps"], ["practice", "Practice"], ["tips", "Tips"]];

/** What the app works out only when you look at it. The last answer stays on the page until the new one is there. */
const known = {};
export function worked(name) {
  const k = (known[name] = known[name] || {});
  if (k.stamp !== S.d.stamp) {
    k.stamp = S.d.stamp;
    get("/api/" + name).then((data) => ((k.data = data), redraw())).catch((e) => toast(e.message, { bad: true }));
  }
  return k.data;
}

export const title = () => "Improve";
export function render([tab, ...rest]) {
  const now = TABS.some(([key]) => key === tab) ? tab : "works", body = { works, skills, practice: () => overview(worked("practice")), tips: () => today.tipList() }[now](rest);
  return [head("Improve", ""), tabs("Parts of this page", TABS, now, "#/improve/"), body];
}

// ---------------------------------------------------------------- what works for you
const share = (n, all) => `${all ? Math.round((100 * n) / all) : 0}%`;
/** One line with a bar: how much of the whole it is. The numbers stand beside it, so the bar is only for the eye. */
const bar = (name, n, all, says, kind = "", more) => h("li", { class: kind }, h("span.name", name), h("span.track", { "aria-hidden": "true" }, h("i", { style: `width:${share(n, all)}` })), h("span.says", says), more);

function works() {
  const r = worked("results");
  if (!r) return h("div.leaf", h("p.empty", "Counting."));
  if (!r.sent) return h("div.leaf", h("p.empty", "Here you will see which applications get answers: with which CV, in which field, and how soon you applied. It begins with the first one that you send."));
  const found = r.stands_out.map((key) => r.compare.find((c) => c.key === key)), most = r.compare.find((c) => c.enough) || [...r.compare].sort((a, b) => a.unknown - b.unknown)[0] || {}, key = r.compare.some((c) => c.key === kept.get("compare")) ? kept.get("compare") : r.stands_out[0] || most.key, now = r.compare.find((c) => c.key === key);
  return h("div.columns.works", h("div.leaf",
    h("section", h("h2", found.length ? "What stands out" : "Nothing stands out yet"),
      found.length ? h("ul.found", found.map(stands)) : h("p", `${plural(r.counted, "application")} can be compared so far. A difference shows when at least five on each side were answered or have waited for three weeks.`)),
    now && h("section", h("div.with", h("h2", "Compare by"), select("Compare by", r.compare.map((c) => [c.key, c.name]), key, (v) => (kept.set("compare", v), redraw()))), h("ul.bars", now.groups.map(line)),
      now.unknown > 0 && h("p.soft", `Not known for ${plural(now.unknown, "application")}.`)),
    h("section", h("h2", "Sent each week"), columns(r))),
  h("aside",
    h("section", h("h2", "So far"), h("ul.bars.sofar", r.steps.map(([name, n]) => bar(name, n, r.sent, n))), r.days && h("p.soft", `Half of the answers came within ${plural(r.days.median, "day")}.`)),
    missing(r), late(r),
    h("details", h("summary", "How this counts"), h("p.soft", "“Further” means an assessment, an interview or an offer, also when you were turned down later. What still waits and is younger than three weeks is not compared yet. Nothing is called clear when chance alone does the same in more than one of a hundred cases."))));
}

const stands = (c) => {
  const b = c.best;
  return h("li", h("b", `${c.name}: ${b.group}`), h("p", `${b.far} of ${b.n} got further, all others ${b.other_far} of ${b.other_n}. `, h("span.soft", b.sure === "clear" ? (b.better ? "This is clear. Do more of it." : "This is clear. Spend your time elsewhere, or change something here.") : "This is a hint. It can still be chance.")));
};
const line = (g) => bar(g.name, g.further, g.counted, [`${g.further} of ${g.counted}`, g.waiting > 0 && h("small", ` +${g.waiting} new`)], g.counted < 5 ? "few" : "");

/** One envelope for each application, a stack for each week, and a line where your goal is. */
function columns(r) {
  const most = Math.max(r.goal, ...r.weeks.map((w) => w.sent), 4), unit = Math.min(14, 130 / most), name = (w) => date(w.week).replace(/^\w+ /, "");
  return h("figure.weeks", h("div.plot", { style: `height:${Math.ceil(most * unit) + 18}px` }, r.goal > 0 && h("span.goal", { style: `bottom:${r.goal * unit}px` }, h("small", `goal ${r.goal}`)),
    r.weeks.map((w, i) => h("div.week", { title: `Week of ${date(w.week)}: ${w.sent} sent` }, (w.sent === Math.max(...r.weeks.map((x) => x.sent)) || i === 11) && w.sent > 0 && h("b", w.sent), h("div.stack", { style: `--unit:${unit}px` }, Array.from({ length: w.sent }, () => h("i")))))),
  h("div.axis", { "aria-hidden": "true" }, r.weeks.map((w, i) => h("span", i === 11 ? "this week" : i % 3 === 0 ? name(w) : ""))),
  h("details", h("summary", "As a table"), h("table.small", h("thead", h("tr", h("th", "Week of"), h("th", "Sent"))), h("tbody", [...r.weeks].reverse().map((w) => h("tr", h("td", date(w.week)), h("td", w.sent)))))));
}

/** Small gaps in your own notes that hide an answer: when it was sent, and with which CV. */
function missing(r) {
  const some = (ids) => ids.map((id) => S.d.byId[id]).filter(Boolean), when = some(r.missing.applied), cv = S.d.cvs.length > 1 ? some(r.missing.cv) : [];
  const row = (a, control) => h("label", h("span", h("b", a.company), a.role), control);
  return (when.length > 0 || cv.length > 0) && h("section.gaps", h("h2", "Tell the app more"), h("p.soft", "The more it knows, the more it can compare."),
    when.length > 0 && h("details", { open: when.length < 6 }, h("summary", `When did you send ${when.length === 1 ? "this one" : `these ${when.length}`}?`), when.slice(0, 8).map((a) => row(a, h("input", { type: "date", max: S.d.today, "aria-label": `${a.company}: sent on`, onchange: (e) => e.target.value && act("app", { id: a.id, changes: { applied: e.target.value } }) })))),
    cv.length > 0 && h("details", h("summary", `Which CV did ${cv.length === 1 ? "this one" : `these ${cv.length}`} get?`), cv.slice(0, 8).map((a) => row(a, select(`${a.company}: CV`, [["", "Choose"], ...S.d.cvs.map((c) => [c.name, c.label || c.name])], "", (v) => v && act("app", { id: a.id, changes: { cv: v } }))))));
}

function late(r) {
  const all = r.late.map((x) => [S.d.byId[x.id], x.days]).filter(([a]) => a), some = all.filter(([, n]) => n <= 75);
  return some.length > 0 && h("section", h("h2", "Waiting for over three weeks"), h("ul.best", some.slice(0, 5).map(([a, n]) => h("li", h("span.days", n), h("a", { href: `#/app/${a.id}` }, h("b", a.company), h("span", a.role))))), h("p.soft", "The number says for how many days. Small companies often react to a short question, large ones rarely."));
}

// ---------------------------------------------------------------- skill gaps
let idea = 0, all = false;
const setProfile = (changes) => act("profile", { changes });
/** Takes a skill into your list, or out of this page. */
async function settle(key, name, text) {
  const before = S.d.profile[key] || [];
  if (await setProfile({ [key]: [...before, name] })) toast(text, { action: () => setProfile({ [key]: before }) });
}

function skills() {
  const r = worked("skills");
  if (!r) return h("div.leaf", h("p.empty", "Comparing."));
  if (r.postings < 5) return h("div.leaf", h("p.empty", "Here you will see what the postings that suit you ask for and you do not show yet. The app needs at least five postings that it has read. ", h("a", { href: "#/find" }, "Go to the search"), "."));
  const p = r.projects[idea % (r.projects.length || 1)], asked = S.d.requests.find((x) => x.kind === "project" && x.status !== "cancelled"), learn = all ? r.learn : r.learn.slice(0, 6);
  return h("div.columns.skills", h("div.leaf",
    h("section", h("h2", r.learn.length ? "To learn, the most useful first" : "Nothing important is missing"),
      h("p.soft", `Counted in ${r.postings} postings that suit you apart from the skills${r.saved ? `. The ${r.saved} that you saved or sent count double` : ""}.`),
      learn.length > 0 && h("ul.bars.wants", learn.map((x) => want(x, r))), r.learn.length > learn.length && button(`Show ${r.learn.length - learn.length} more`, () => ((all = true), redraw()))),
    p && project(p, r, asked), asked && h("section", h("ul.requests", request(asked, { bare: true })))),
  h("aside",
    r.add.length > 0 && h("section", h("h2", "In your CV, but not on your list"), h("p.soft", "The score does not count them yet."), h("ul.quickwins", r.add.map((x) => h("li", h("span", x.name, h("small", ` asked for by ${x.asked}`)), button("Add", () => settle("skills", x.name, `${x.name} is on your list.`), "small"))))),
    r.show.length > 0 && h("section", h("h2", "On your list, but in no CV"), h("p.soft", "Whoever reads your CV does not see these. Name them where you used them."), h("ul.quickwins", r.show.map((x) => h("li", h("span", x.name, h("small", ` asked for by ${x.asked}`))))), h("a", { href: "#/profile/cvs" }, "Your CV versions")),
    !r.cvs && h("section", h("h2", "Your CV"), h("p.soft", S.d.cvs.length ? "The app cannot read the text of your CV, perhaps because it is a picture. A recruiter's program cannot read it either." : "Add a CV as PDF, and the app also checks whether it shows the skills on your list."), h("a", { href: "#/profile/cvs" }, S.d.cvs.length ? "Your CV versions" : "Add your CV")),
    r.skipped.length > 0 && h("details", h("summary", `Not for you (${r.skipped.length})`), h("ul.quickwins", r.skipped.map((x) => h("li", h("span", x), button("Take back", () => setProfile({ skip_skills: r.skipped.filter((y) => y !== x) }), "small")))))));
}

function want(x, r) {
  const one = (e) => h("a", { href: e.app ? `#/app/${e.app}` : `#/find/${e.match}` }, e.company);
  return bar(h("b", x.name), x.asked, r.postings, `${x.asked} of ${r.postings}`, "", h("div.more", h("p", [x.must && (x.must === x.asked ? "A requirement in all of them." : `A requirement in ${x.must}.`), x.near.length > 0 && `You know ${list(x.near)}, which is close.`, x.lift > 0 && `It would make ${plural(x.lift, "more posting", "more postings")} a strong match.`].filter(Boolean).join(" "),
    " For example ", x.examples.slice(0, 2).map((e, i) => [i > 0 && " and ", one(e)]), "."), h("div.row", button("I have this", () => settle("skills", x.name, `${x.name} is on your list. Make sure that a CV shows it too.`), "small"), button("Not for me", () => settle("skip_skills", x.name, `${x.name} is no longer counted here.`), "small"))));
}

function project(p, r, asked) {
  const begin = async () => {
    const got = await act("project", { id: p.id });
    if (got) toast("The four steps are on your list, with dates.", { label: "Undo", action: async () => { for (const id of got.tasks) await post("task_delete", { id }).catch(() => 0); await load(); } });
  };
  return h("section.project", h("h2", `One project that shows ${list(p.covers)}`), h("p", h("b", `${p.title}. `), `${p.what} About ${plural(p.days, "day")}.`), h("ol.how", p.steps.map((x) => h("li", x))),
    h("h3", "For your CV, once it is done"), h("blockquote", p.line.split(/(\[[^\]]+\])/).map((x) => (x.startsWith("[") ? h("mark", x) : x))),
    h("div.row", button("Put the steps on my list", begin, "primary"), r.projects.length > 1 && button("Another idea", () => ((idea += 1), redraw())), !(asked && asked.status !== "done") && button(`Let ${who()} think of one`, () => leave("project"))));
}
