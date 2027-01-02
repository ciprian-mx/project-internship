// Find: go through what the search found. Left the list, right everything about one posting.
import { S, VERDICT, act, again, ago, button, clock, date, dialog, facts, fill, fitParts, get, grade, h, head, link, load, named, reasons, select, sorter, tabs, toast, verdict } from "./core.js";
import { progress, sameCompany, searchButton } from "./parts.js";
import { ask, leave, request } from "./assistant.js";
import { explain } from "./bookmark.js";
import { connected, who } from "./connect.js";
import { changeWishes, wishText } from "./wishes.js";

const F = { tab: "open", region: "", kind: "", text: "", more: false, picked: [], about: "", ...JSON.parse(sessionStorage.getItem("find") || "{}") };
let picked = new Set(F.picked);
const TABS = [
  ["picked", "From the agent", (m) => picked.has(m.id)],
  ["open", "You can apply", (m) => m.state === "new" && m.kind !== "research" && m.fit && m.fit.verdict === "open"],
  ["check", "Check first", (m) => m.state === "new" && m.kind !== "research" && m.fit && m.fit.verdict === "check"],
  ["unread", "Not read yet", (m) => m.state === "new" && m.kind !== "research" && (!m.fit || m.fit.verdict === "unread")],
  ["research", "Programmes", (m) => m.state === "new" && m.kind === "research"],
  ["closed", "Closed to you", (m) => m.state === "closed" || m.state === "gone"],
  ["dismissed", "Set aside", (m) => m.state === "dismissed"],
];
const FIRST = TABS[1]; // where the page begins
const HELP = {
  open: "The posting says that students like you can apply.",
  check: "The posting is silent about who can apply, or one point does not fit exactly.",
  research: "Research programmes at universities and labs. They open and close on fixed dates.",
  closed: "The app read these and found a reason why you cannot apply. Have a look if you think it is wrong.",
  dismissed: "What you set aside. It is forgotten after two weeks.",
};
const SORTS = [["fit", "Best fit"], ["posted", "Newest posting"], ["found", "Found last"], ["deadline", "Next deadline"], ["company", "Company"]];
const closes = (m) => m.deadline || (m.fit && m.fit.facts && m.fit.facts.Deadline) || "";
const total = (m) => (m.rated ? m.rated.total : 0);
const best = (a, b) => total(b) - total(a) || a.company.localeCompare(b.company);
const ORDER = {
  listed: (a, b) => F.picked.indexOf(a.id) - F.picked.indexOf(b.id), fit: best, posted: (a, b) => (b.posted || "").localeCompare(a.posted || "") || best(a, b), found: (a, b) => b.found.localeCompare(a.found) || best(a, b),
  deadline: (a, b) => (closes(a) || "9999").localeCompare(closes(b) || "9999") || best(a, b), company: (a, b) => a.company.localeCompare(b.company) || best(a, b),
};
let current = "", shown = [];
const open = { text: "", paste: "" }, texts = {}, drafts = {}; // the page is drawn again while the app reads postings, so what you opened or typed is kept here
const redraw = () => window.dispatchEvent(new Event("redraw"));

export const title = () => "Find";
/** Shows exactly these postings, on a tab of their own. about: what they are. */
export function show(ids, about) {
  Object.assign(F, { tab: ids.length ? "picked" : "open", picked: ids, about, text: "", region: "", kind: "" });
  picked = new Set(ids);
  current = "";
}

export function render([id]) {
  const all = Object.entries(S.d.matches).map(([k, m]) => ({ id: k, ...m }));
  const asked = id && all.find((m) => m.id === id);
  if (asked && id !== current) {
    current = id;
    if (F.tab !== "picked" || !picked.has(id)) F.tab = (TABS.slice(1).find((t) => t[2](asked)) || FIRST)[0];
    F.text = F.region = F.kind = "";
  }
  if (!all.some(TABS.find((t) => t[0] === F.tab)[2]) && !id) F.tab = (TABS.slice(1).find((t) => all.some(t[2])) || FIRST)[0];
  sessionStorage.setItem("find", JSON.stringify(F));
  const inTab = all.filter(TABS.find((t) => t[0] === F.tab)[2]);
  const words = F.text.toLowerCase().split(/\s+/).filter(Boolean);
  shown = inTab.filter((m) => (!F.region || m.region === F.region) && (!F.kind || m.kind === F.kind) && words.every((w) => `${m.company} ${m.title} ${m.location} ${m.tag}`.toLowerCase().includes(w)));
  const sort = F.tab === "picked" ? sorter("picked", [["listed", "As in the chat"], ...SORTS], "listed", redraw) : F.tab === "research" ? sorter("programmes", SORTS.slice(1), "deadline", redraw) : sorter("matches", SORTS, "fit", redraw);
  shown.sort(ORDER[sort.value]);
  if (!shown.some((m) => m.id === current)) current = shown.length ? shown[0].id : "";
  const few = !S.d.search.running && inTab.length && ["open", "check", "unread"].includes(F.tab) && all.filter((m) => m.state === "new" && m.kind !== "research").length < 12;
  const set = (k) => (v) => ((F[k] = v), redraw());
  const count = (k, v) => inTab.filter((m) => m[k] === v).length;
  const regions = [...new Set(inTab.map((m) => m.region).filter(Boolean))].sort((a, b) => count("region", b) - count("region", a));
  return h("div.find",
    head("Find internships", [wishText(S.d.profile), ". ", h("button.link", { type: "button", onclick: changeWishes }, "Change")], button("Other job sites", otherSites), searchButton()),
    progress(),
    tabs("Which postings", TABS.map(([k, t, test]) => [k, t, all.filter(test).length]).filter((t) => t[2] || t[0] === F.tab), F.tab, set("tab")),
    !all.length ? h("div.leaf", empty()) : h("div.leaf.split",
      h("div.list",
        h("div.filters", h("input", { type: "search", value: F.text, placeholder: "Filter by company, role or place", "aria-label": "Filter", oninput: (e) => { F.text = e.target.value; redraw(); } }), sort.el,
          regions.length > 1 && select("Place", [["", "All places"], ...regions.map((r) => [r, `${named("places", r)} (${count("region", r)})`])], F.region, set("region")),
          F.tab !== "research" && inTab.some((m) => m.kind === "startup") && select("Kind", [["", "All companies"], ["startup", "Startups"], ["job", "Other companies"]], F.kind, set("kind"))),
        h("ul.results", { "aria-label": "Postings" }, shown.map(row), !shown.length && h("li.empty", inTab.length ? "Nothing fits these filters." : "Nothing here."),
          few && h("li.empty", "Few postings fit what you look for. ", h("button.link", { type: "button", onclick: changeWishes }, "Add a place or a field of work")))),
      h("article.detail", { "aria-live": "polite" }, F.tab === "unread" ? reading() : F.tab === "picked" ? h("p.soft.help", F.about, ". ", h("button.link", { type: "button", onclick: () => (show([], ""), redraw()) }, "Close this list")) : HELP[F.tab] && h("p.soft.help", HELP[F.tab]), h("div.one", detail(shown.find((m) => m.id === current))))));
}

/** Before the first search is done. */
const empty = () => [h("h2", S.d.search.running ? "The first search is running" : "Nothing here yet"),
  h("p", S.d.search.running ? "It reads internship lists and the careers pages of hundreds of companies, which takes a few minutes. Then the app opens the postings one after the other and checks whether you can apply. You can leave this page." : "The search reads internship lists and the careers pages of hundreds of companies, and then opens the postings to check whether you can apply. The first time takes a few minutes."),
  h("div.row", !S.d.search.running && searchButton(), button("Change what I look for", changeWishes), button("Look at other job sites", otherSites))];

/** What happens with the postings that nobody has read yet. */
export function reading() {
  const s = S.d.search;
  if (s.running && s.reading) return h("div.reading", h("p", s.total ? `The app is reading postings: ${s.done} of ${s.total}. ` : "The app is starting to read. ", h("span.soft", "Sites with many employers go slowly, because they allow only a few requests at a time.")));
  if (s.running) return h("div.reading", h("p.soft", "The search is running. After that the app reads these postings."));
  const asked = S.d.requests.some((r) => r.kind === "read" && r.status === "open");
  return h("div.reading", h("p.soft", "The app reads these by itself while it is open. Some sites refuse programs: open the posting there and paste its text here."),
    h("div.row", button("Read them now", async () => { if (await act("search", { check_only: true }, { quiet: true })) await load(); }, "small"),
      asked ? h("a", { href: "#/assistant" }, "An assistant with a browser is asked to read them") : button("Let an assistant read them", () => ask("read"), "small")));
}

function row(m) {
  const mark = !["open", "check", "unread"].includes(F.tab) && m.kind !== "research";
  return h("li", { class: m.id === current ? "on" : "", data: { id: m.id } }, h("button", { type: "button", onclick: () => choose(m.id), "aria-current": m.id === current ? "true" : null },
    h("b", m.company), grade(m), h("span", m.title), h("small", h("i", m.location || named("places", m.region)), m.posted && h("i", `posted ${ago(m.posted)}`), closes(m) && h("i", `closes ${date(closes(m))}`), mark && verdict(m))));
}

function choose(id) {
  current = id;
  const root = document.querySelector(".find");
  root.querySelectorAll(".results li").forEach((li) => {
    const on = li.dataset.id === id;
    li.classList.toggle("on", on);
    if (li.firstChild.setAttribute) on ? li.firstChild.setAttribute("aria-current", "true") : li.firstChild.removeAttribute("aria-current");
    if (on) li.scrollIntoView({ block: "nearest" });
  });
  fill(root.querySelector(".one"), detail(shown.find((m) => m.id === id)));
  const box = root.querySelector(".detail");
  box.scrollTop = 0;
  if (matchMedia("(max-width: 860px)").matches) box.scrollIntoView({ block: "start" });
}

/** For a posting that the app could not read: when it tries again, and a place for the text. */
function pasteBox(m) {
  const f = m.fit || {}, area = h("textarea", { rows: 7, value: drafts[m.id] || "", placeholder: "Open the posting, select everything (Ctrl+A), copy it and paste it here", "aria-label": "Text of the posting",
    oninput: () => (drafts[m.id] = area.value) });
  const check = button("Check this text", async () => {
    const r = await act("match_text", { id: m.id, text: area.value });
    if (r) delete drafts[m.id], toast(r.state === "closed" ? `${m.company}: closed to you. ${r.fit.why[0]}.` : `${m.company} is checked.`, { action: () => (location.hash = `#/find/${m.id}`), label: "Look" });
  }, "primary");
  const by_hand = ["refused", "unclear", "limited"].includes(f.kind);
  return [!f.verdict && h("p", "The app has not opened this posting yet. It does so by itself while it is open."),
    f.again && !by_hand && f.again > `${S.d.today}T` && h("p.soft", `Next try: ${clock(f.again)}.`),
    by_hand ? h("div.paste", area, check) : h("details", { open: open.paste === m.id, ontoggle: (e) => (open.paste = e.target.open ? m.id : "") }, h("summary", "Paste its text yourself"), h("div.paste", area, check))];
}

/** The text of the posting, as the app read it. */
function fullText(m) {
  const box = h("pre", texts[m.id] || "Loading");
  const read = async (e) => {
    open.text = e.target.open ? m.id : "";
    if (!open.text || texts[m.id]) return;
    texts[m.id] = (await get("/api/text?id=" + encodeURIComponent(m.id)).catch(() => ({}))).text || "";
    fill(box, texts[m.id] || "The app did not keep the text of this posting. Open it instead.");
  };
  return h("details", { open: open.text === m.id, ontoggle: read }, h("summary", "Read the posting here"), box);
}

function detail(m) {
  if (!m) return [];
  const app = m.app && S.d.byId[m.app], read = m.fit && m.fit.verdict && m.fit.verdict !== "unread", v = (m.fit && m.fit.verdict) || "unread", asked = S.d.requests.filter((r) => r.match === m.id && r.status !== "cancelled").slice(0, 2);
  return [
    h("div.title", h("div", h("h2", m.title), h("p.where", h("b", m.company), h("br"), m.location)), grade(m, true)),
    h("div.row", m.state === "new" && button("Save and prepare", () => save(m), "primary", { title: "Key: S" }), app && h("a.btn.primary", { href: `#/app/${app.id}` }, "Open the application"),
      m.url && link(m.url, "Open the posting", { class: "btn", title: "Key: O" }),
      m.state === "new" && button("Not for me", () => dismiss(m), "", { title: "Key: X" }), m.state === "dismissed" && button("Put it back", () => act("match", { ids: [m.id], state: "new" })),
      m.state === "closed" && button("It is open to me", () => act("match", { ids: [m.id], state: "new" }))),
    sameCompany(m, m.app), m.kind !== "research" && h("p.verdict-line", { class: v }, m.state === "gone" ? "The posting is offline" : VERDICT[v]),
    ...(m.kind === "research" ? [h("ul.why", (m.why || []).map((w) => h("li", w)))] : reasons(m)), ...(m.state === "new" && m.kind !== "research" && !read ? pasteBox(m) : []),
    fitParts(m), facts(m), read && m.state !== "gone" && fullText(m),
    asked.length > 0 && h("ul.requests", asked.map((r) => request(r, { bare: true }))),
    read && h("p.soft", `${m.fit.pasted ? "Checked from the text you gave" : "The app read this posting"} on ${date(m.fit.checked)}. It can be wrong, so read it yourself before you apply.`, " ", !asked.length && h("button.link", { type: "button", onclick: () => leave("check", { match: m }) }, `Ask ${who()} for a second opinion`)),
  ];
}

const after = (id) => {
  const i = shown.findIndex((m) => m.id === id), next = shown[i + 1] || shown[i - 1];
  current = next ? next.id : "";
};

async function save(m) {
  after(m.id);
  const a = await act("match_save", { id: m.id });
  const by = S.d.requests.some((r) => a && r.app === a.id && r.kind === "prepare" && r.by === "model" && r.status !== "cancelled") && connected();
  if (a) toast(by ? `${by} prepares ${m.company}.` : `${m.company} is in your applications.`, { action: () => (location.hash = `#/app/${a.id}`), label: "Open it" });
}

async function dismiss(m) {
  after(m.id);
  if (await act("match", { ids: [m.id], state: "dismissed" })) toast(`${m.company} is set aside.`, { action: () => ((current = m.id), act("match", { ids: [m.id], state: "new" })) });
}

export function key(e) {
  const i = shown.findIndex((m) => m.id === current), m = shown[i];
  const move = { ArrowDown: 1, j: 1, ArrowUp: -1, k: -1 }[e.key];
  if (move && shown[i + move]) return e.preventDefault(), choose(shown[i + move].id);
  if (!m) return;
  if (e.key === "s" && m.state === "new") save(m);
  if (e.key === "x" && m.state === "new") dismiss(m);
  if (e.key === "o" && m.url) window.open(m.url, "_blank", "noreferrer");
}

// ---------------------------------------------------------------- other job sites
const pickSite = { what: "", where: "" };
/** Sites that the app does not read: it writes your words into their search and opens it. */
function otherSites() {
  const s = S.d.profile.search || {}, top = (o) => Object.entries(o || {}).filter(([k, v]) => v > 0 && k !== "Other").sort((a, b) => b[1] - a[1]).map((x) => x[0]);
  const what = [...top(s.words).map((k) => [k, k]), ...top(s.roles).map((k) => [named("short", k), named("fields", k)])], where = top(s.regions).map((k) => [k, named("places", k)]), box = h("div");
  if (!what.length) what.push(["", "Any field"]);
  if (!where.length) where.push(["", "Anywhere"]);
  const paint = () => {
    const w = what.some((x) => x[0] === pickSite.what) ? pickSite.what : what[0][0], p = where.some((x) => x[0] === pickSite.where) ? pickSite.where : where[0][0], enc = encodeURIComponent;
    const land = (S.d.towns || {})[p] || p; // a city on your list counts as its country
    const fits = (site) => !site.countries || site.countries.includes(land) || (site.countries.includes("EU") && (land === "Europe" || EUROPE.has(land)));
    const url = (site) => site.url.replace("{what}", enc(w.toLowerCase())).replace("{where}", enc(p === "Remote" ? "" : p === "EU" ? "European Union" : named("places", p))).replace("{host}", (site.hosts || {})[land] || site.host || "");
    again(box, () => [h("div.grid.two", h("label.field", h("span", "Field of work"), select("Field of work", what, w, (v) => ((pickSite.what = v), paint()))), h("label.field", h("span", "Place"), select("Place", where, p, (v) => ((pickSite.where = v), paint())))),
      h("ul.sites", S.d.sites.filter(fits).map((site) => h("li", link(url(site), site.name), h("span", site.about))))]);
  };
  paint();
  dialog("Other job sites", [h("p.soft", "The app cannot read these sites, so it opens their search with your words filled in."), box, h("div.aside", h("h3", "Found something there? Bring it here with one press"), explain())], (close) => [button("Close", close)], "broad");
}
const EUROPE = new Set("Germany France Netherlands Ireland Spain Italy Poland Belgium Austria Denmark Sweden Finland Portugal Czechia Slovakia Slovenia Croatia Estonia Latvia Lithuania Luxembourg Greece Hungary Bulgaria Cyprus Malta Romania Norway Iceland DACH Benelux Nordics Baltics".split(" "));
