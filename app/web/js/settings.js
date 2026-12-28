// Settings: what to look for, where the search looks, the assistant, and your data.
import { S, act, button, choice, clock, copy, date, field, h, head, kept, link, plural, tabs, tick, toast } from "./core.js";
import { connect } from "./connect.js";
import { progress, searchButton } from "./parts.js";
import { criteria, wishText } from "./wishes.js";

const TABS = [["search", "What I look for"], ["sources", "Companies and sources"], ["assistant", "Assistant"], ["data", "Look and data"]];
const redraw = () => window.dispatchEvent(new Event("redraw"));
export const title = () => "Settings";

export function render([tab]) {
  const now = TABS.some((t) => t[0] === tab) ? tab : "search";
  return h("div", head("Settings", now === "search" ? `${wishText(S.d.profile)}.` : "", ["search", "sources"].includes(now) && searchButton()), ["search", "sources"].includes(now) && S.d.search.running && progress(), tabs("Part of the settings", TABS, now, "#/settings/"), h("div.leaf.forms", { search, sources, assistant: connect, data }[now]()));
}

const save = async (changes) => { if (await act("profile", { changes })) toast("Saved."); };
const number = (label, value, low, high, put, hint) => field(label, value, (v) => save(put(Number(v))), { type: "number", min: low, max: high, hint });

function search() {
  const s = S.d.profile.search || {};
  return [criteria(S.d.profile, (changes) => act("profile", { changes })),
    h("section", h("h2", "How much"), h("div.grid", number("New postings per search", s.new_per_day ?? 40, 1, 200, (v) => ({ search: { new_per_day: v } }), "The best ones first"), number("Of these, startups at most", s.startups_per_day ?? 15, 0, 200, (v) => ({ search: { startups_per_day: v } })),
      number("Applications I want to send each week", S.d.profile.goal_per_week ?? 5, 0, 99, (v) => ({ goal_per_week: v })), number("Minutes of a sending session", S.d.profile.session_minutes ?? 15, 1, 180, (v) => ({ session_minutes: v })))),
    h("section", h("h2", "When"), tick("Search by itself once a day while the app is open", s.every_day !== false, (on) => save({ search: { every_day: on } })),
      h("details", h("summary", "Search also when the app is closed"), h("p", "Let your computer run this command once a day, in the folder of the app. It searches, lets a connected model do what is waiting, and saves a backup."),
        h("p.command", `${S.d.command} routine`), h("div.row", button("Copy the command", (e) => copy(`${S.d.command} routine`, e.target, "The command is copied."), "small"), button("Copy the folder", (e) => copy(S.d.program, e.target, "The path is copied."), "small")),
        h("p.soft", "On Windows use the Task Scheduler, on macOS and Linux cron. An assistant with scheduled tasks can run it too.")))];
}

const F = { url: "", busy: false, problem: "" };
function sources() {
  const x = S.d.sources || { list: [], followed: [] };
  const last = (s) => (s.last && s.last.problem ? h("span.bad", `Not read last time: ${s.last.problem}.`) : s.last && s.last.time ? h("span.soft", `${plural(s.last.read || 0, "posting")} on ${date(s.last.time)}`) : h("span.soft", s.on ? "Not read yet" : ""));
  const follow = async () => {
    Object.assign(F, { busy: true, problem: "" }), redraw();
    const r = await act("follow", { url: F.url });
    Object.assign(F, { busy: false }, r ? { url: "" } : {});
    if (r) toast(`Every search now reads ${r.name}. ${r.total ? `${plural(r.total, "posting")} there, ${r.suitable} for you.` : "It has no postings at the moment."}`);
    redraw();
  };
  return [h("section", h("h2", "Companies I follow"), h("p", "Paste the link to a company's careers page or to one of its postings. Every search then reads all of its postings."),
    h("form.with", { onsubmit: (e) => (e.preventDefault(), follow()) }, h("input", { type: "url", value: F.url, required: true, placeholder: "https://", "aria-label": "Link to a careers page", oninput: (e) => (F.url = e.target.value) }), h("button.btn.primary", { disabled: F.busy }, F.busy ? "Looking at it" : "Follow this company")),
    x.followed.length > 0 && h("ul.sources", x.followed.map((f) => h("li", h("div", h("b", f.name || f.slug), h("span", link(f.url, f.system)), f.problem && h("span.bad", `Not read last time: ${f.problem}.`)), button("Stop following", async () => { if (await act("unfollow", { platform: f.platform, slug: f.slug })) toast(`${f.name || f.slug} is no longer read.`); }, "small"))))),
  h("section", h("h2", "Where the search looks"), h("p.soft", `The app knows the careers pages of ${x.companies} companies and reads these lists besides. It switches on the lists that fit your fields and places, and you can change that.`),
    h("ul.sources", x.list.map((s) => h("li", tick(s.name, s.on, (on) => act("profile", { changes: { search: { sources: { [s.id]: on } } } }), s.about), h("div", last(s), s.chosen && h("button.link", { type: "button", onclick: () => act("profile", { changes: { search: { sources: { [s.id]: null } } } }) }, "Let the app decide"))))),
    h("p.soft", "LinkedIn, Indeed and similar sites do not let programs read them. On the Find page, “Other job sites” opens their search with your words filled in."))];
}

function data() {
  const look = kept.get("look"), set = (v) => { kept.set("look", v); v ? (document.documentElement.dataset.look = v) : delete document.documentElement.dataset.look; redraw(); };
  return [h("section", h("h2", "Look"), choice("Look", [["", "Like my system"], ["light", "Light"], ["dark", "Dark"]], look, set)),
    h("section", h("h2", "Your data"), h("p", "Everything is in one folder on this computer. Git ignores it, so it is never part of the code that you share."), h("p.command", S.d.folder), h("div.row", button("Open the folder", () => act("show", {}, { quiet: true })), h("a.btn", { href: "/api/export", download: "" }, "Download a backup")),
      h("p.soft", "The app also saves a small backup every day and keeps the last 14. To move to another computer, start the app there and choose “Restore a backup” on its first page. The key of a connected model is not part of a backup.")),
    h("section", h("h2", "Calendar"), h("p", "All open deadlines, assessments and to-dos as one file for Google Calendar, Outlook or Apple Calendar."), h("div.row", h("a.btn", { href: "/api/calendar", download: "" }, "Download the dates"))),
    h("section", h("h2", "What leaves this computer"), h("ul.why", h("li", "The search asks job sites for their public lists. It sends them nothing about you."), h("li", "A connected assistant gets the posting and your CV without your name and contact details, when you leave something to it or when it prepares what you saved."), h("li", "Nothing else. The app never sends an application, an email or a message."))),
    h("p.soft", `Version ${S.d.version}`, (S.d.state.searches || [])[0] && `. Last search ${clock(S.d.state.searches[0].time)}`, ".")];
}
