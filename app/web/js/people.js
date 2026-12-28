// People: whom you could ask at a company, what you wrote to them, and when to write again. The app only makes drafts.
import { GAP, S, act, ago, button, copy, days, dialog, due, field, fill, get, h, head, link, marked, plural, select, small, toast } from "./core.js";
import { isBusy, isOpen, leave } from "./assistant.js";
import { connected, who } from "./connect.js";

const all = () => Object.entries(S.d.people || {}).map(([id, p]) => ({ ...p, id }));
const order = (x, y) => (x.next || "9").localeCompare(y.next || "9") || x.name.localeCompare(y.name);
const change = (id, fields, quiet) => act("person", { id, fields }, { quiet });
const first = (p) => p.name.replace(/^(prof(essor)?|dr|mr|mrs|ms|mx)\.?\s+/i, "").split(/\s+/)[0];
const about = (p) => [p.role, p.company && `${p.role ? "at " : ""}${p.company}`].filter(Boolean).join(" ") || S.d.how[p.how];

/** Those whom you should write to now: what waited for a week, and what you planned for today or earlier. */
export const toWrite = () => all().filter((p) => p.state !== "done" && p.next && p.next <= S.d.today).sort(order);
/** The people of an application: those noted for it, and others at the same company. */
export const peopleOf = (a) => all().filter((p) => p.app === a.id || (p.company || "").toLowerCase() === a.company.toLowerCase()).sort(order);

// ---------------------------------------------------------------- where to find somebody
const linkedin = (words) => "https://www.linkedin.com/search/results/people/?keywords=" + encodeURIComponent(words.filter(Boolean).join(" "));
/** Searches that open in your browser. The app itself reads nothing there. */
export function searches(company, a = {}) {
  const uni = (S.d.profile.studies || {}).university, city = (a.location || "").split(/[,(;/]/)[0].replace(/remote.*/i, "").trim();
  return [uni && ["Studied where you study", linkedin([company, uni])], ["Does this kind of work there", linkedin([company, a.work || a.role, city])], ["Recruits students", linkedin([company, "university recruiter"])],
    ["Gave a talk or wrote about it", "https://duckduckgo.com/?q=" + encodeURIComponent(`"${company}" ${a.work || "engineer"} talk OR blog ${city}`)]].filter(Boolean);
}
const looking = (company, a) => h("ul.searches", searches(company, a).map(([text, url]) => h("li", link(url, text))));

/** The companies where somebody could help most: your interviews and tests, then what fits best, without anybody noted yet. */
function companies() {
  const rank = { interview: 0, oa: 1, wish: 2, applied: 3 }, taken = new Set(all().map((p) => (p.company || "").toLowerCase()));
  const open = S.d.apps.filter((a) => rank[a.status] !== undefined && a.kind !== "research" && !taken.has(a.company.toLowerCase()) && !(a.fit && a.fit.verdict === "closed" && !a.checked) && !(a.status === "applied" && a.applied && days(a.applied) < -75));
  const seen = new Set();
  return open.sort((x, y) => rank[x.status] - rank[y.status] || ((y.rated || {}).total || 0) - ((x.rated || {}).total || 0)).filter((a) => !seen.has(a.company) && seen.add(a.company)).slice(0, 10);
}

// ---------------------------------------------------------------- adding somebody
export function addPerson(a, company = "") {
  const f = { name: field("Name", ""), role: field("What they do there", "", null, { placeholder: "For example: engineer in the search team" }), how: field("How they can help", "team", null, { options: Object.entries(S.d.how) }),
    company: field("Company", a ? a.company : company), link: field("Link to their profile", "", null, { type: "url", placeholder: "https://" }), email: field("Email", "", null, { type: "email" }), notes: field("What you know about them", "", null, { rows: 3, placeholder: "A talk, a project, a course you both took. It makes the message personal." }) };
  const value = (k) => f[k].querySelector("input, select, textarea").value.trim();
  dialog("Add a person", h("div.ask", f.name, h("div.grid.two", f.role, f.how), h("div.grid.two", f.company, f.link), f.email, f.notes), (close) => [button("Cancel", close), button("Add", async () => {
    if (!value("name")) return toast("Write the name.", { bad: true });
    const p = await act("person", { fields: { ...Object.fromEntries(Object.keys(f).map((k) => [k, value(k)])), app: a ? a.id : "" } });
    if (p) close(), (location.hash = `#/people/${p.id}`);
  }, "primary")]);
}

// ---------------------------------------------------------------- the list
export const title = () => "People";
export const render = ([id]) => ((S.d.people || {})[id] ? person({ ...S.d.people[id], id }) : list());

function list() {
  const people = all().sort(order), of = (test) => people.filter(test), now = of((p) => p.state === "new" || (p.state !== "done" && p.next && p.next <= S.d.today) || (p.state === "answered" && !p.next));
  const rest = of((p) => p.state !== "done" && !now.includes(p)), done = of((p) => p.state === "done"), ask = companies();
  const row = (p) => h("li.todo", h("a.what", { href: `#/people/${p.id}` }, h("b", p.name), h("span", about(p)), p.message && h("span", (p.message.match(GAP) || []).length ? "The draft has a gap." : "The message is ready.")),
    h("div.when", p.next ? due(p.next) : h("b", { new: "To write", answered: "Answered" }[p.state] || ""), p.written && h("small", `written ${ago(p.written)}`)));
  const part = (title_, items) => items.length > 0 && h("section", h("h2", title_), h("ul.todos", items.map(row)));
  return h("div.columns.people", h("div", head("People", "Somebody inside who knows your name helps more than a better letter.", button("Add a person", () => addPerson(), "primary")),
    h("div.leaf", part("Your turn", now), part("Waiting for an answer", rest),
      !people.length && h("section", h("h2", "How it works"), h("ol.how", h("li", companies().length ? "Pick a company that you really want, and open one of the searches beside it." : ["Save a posting that you like from ", h("a", { href: "#/find" }, "Find"), ". Then searches for people at that company appear here."], " Good people to ask are students of your university who work there now, engineers of the team, and the recruiter."),
        h("li", "Add the person. The app drafts a short message that you copy and send yourself."), h("li", "After a week without an answer it reminds you once. Most people do not mind a second short message."))),
      done.length > 0 && h("details", h("summary", `Done (${done.length})`), h("ul.todos", done.map(row))))),
  h("aside", ask.length > 0 && h("section", h("h2", "Whom could you ask?"), h("p.soft", "The searches open in your browser. The app reads nothing there."), ask.map((a, i) => h("details.company", { open: i === 0 && !people.length }, h("summary", a.company, h("small", ` ${small(S.d.statuses.find((s) => s[0] === a.status)[1])}`)), looking(a.company, a), button("Add a person", () => addPerson(a), "small"))))));
}

// ---------------------------------------------------------------- one person
function person(p) {
  const a = S.d.byId[p.app], waits = S.d.requests.find((r) => r.person === p.id && isOpen(r)), last = S.d.requests.find((r) => r.person === p.id && r.status === "done");
  const remove = async () => { const r = await act("person_delete", { id: p.id }); if (r) (location.hash = "#/people"), toast(`${p.name} is out of the list.`, { action: () => act("person_back", { id: p.id, before: r.person }) }); };
  return h("div.columns.people", h("div", head(p.name, [about(p), a && [". ", h("a", { href: `#/app/${a.id}` }, a.role || a.company)]], h("a.btn", { href: "#/people" }, "All people"), p.link && link(p.link, "Open the profile", { class: "btn" })),
    h("div.leaf", p.state === "written" && h("p.with", `You wrote ${ago(p.written)}.`, button("They answered", () => change(p.id, { state: "answered" }))), composer(p, waits, last))),
  h("aside", h("section.known", h("h2", "What you know"), field("What they do there", p.role, (v) => change(p.id, { role: v })), field("How they can help", p.how, (v) => change(p.id, { how: v }), { options: Object.entries(S.d.how) }), field("Company", p.company, (v) => change(p.id, { company: v })),
    field("Application", p.app, (v) => change(p.id, { app: v }), { options: [["", "None"], ...S.d.apps.map((x) => [x.id, [x.company, x.role].filter(Boolean).join(", ")])] }), field("Link to their profile", p.link, (v) => change(p.id, { link: v }), { type: "url" }), field("Email", p.email, (v) => change(p.id, { email: v }), { type: "email" }),
    field("Notes", p.notes, (v) => change(p.id, { notes: v }), { rows: 5, placeholder: "A talk, a project, a course you both took." }), field("Write again on", p.next, (v) => change(p.id, { next: v }), { type: "date" })),
  (p.log || []).length > 0 && h("section", h("h2", "History"), h("ol.log", p.log.map((x) => h("li", h("time", ago(x.d)), x.text ? h("details", h("summary", x.t), h("p.said", x.text)) : h("span", x.t))))),
  h("div.row", p.state !== "done" ? button("Done with this person", () => change(p.id, { state: "done" })) : button("Take it up again", () => change(p.id, { state: "new" })), button("Remove", remove, "danger"))));
}

let seen = {}; // what a draft depends on -> the draft from the template
function composer(p, waits, last) {
  const back = h("div.back", { "aria-hidden": "true" }), area = h("textarea", { spellcheck: "true", "aria-label": `Message to ${p.name}`, value: p.message || "" }), says = h("p.soft", { role: "status" }), hint = h("p.aside"), subject = h("input", { "aria-label": "Subject of the email" });
  const about_ = JSON.stringify([p.id, p.name, p.state, p.how, p.kind, p.written, p.company, p.app, !!p.link, !!p.email]), a = S.d.byId[p.app];
  let d = seen[about_] || null;
  const limit = () => (S.d.messages.find(([id]) => id === ((d && d.kind) || p.kind)) || [])[2] || 0, gaps = () => area.value.match(GAP) || [];
  const count = () => {
    const n = [...area.value].length, g = gaps().length;
    fill(back, marked(area.value), "\n");
    hint.hidden = !(a && a.status !== "wish" && pick.value === "referral");
    says.className = limit() && n > limit() ? "bad" : "soft";
    says.textContent = [limit() ? `${n} of ${limit()} characters. With Premium LinkedIn takes 300.` : plural(area.value.split(/\s+/).filter(Boolean).length, "word") + ".", g && `${plural(g, "gap")} in square brackets for you to fill.`].filter(Boolean).join(" ");
  };
  const show = () => { if (!area.value.trim()) area.value = d.text; subject.value = d.subject; pick.value = d.kind; count(); };
  const load = async (kind) => {
    try { d = await get(`/api/draft?person=${encodeURIComponent(p.id)}&kind=${kind || p.kind || ""}`); } catch (e) { return toast(e.message, { bad: true }); }
    if (!kind) seen = { [about_]: d };
  };
  const pick = select("Kind of message", S.d.messages.map(([id, text]) => [id, text]), p.kind || "", async (kind) => {
    const mine = area.value.trim() && d && area.value.trim() !== d.text.trim(), before = area.value;
    await load(kind);
    area.value = d.text, subject.value = d.subject, count(), change(p.id, { kind, message: "" }, true);
    if (mine) toast("The draft is replaced.", { action: () => ((area.value = before), save()) });
  });
  const save = () => { count(); if (area.value !== (p.message || "") && !(d && area.value === d.text && !p.message)) (p.message = area.value), change(p.id, { message: area.value }, true); };
  area.addEventListener("input", count), area.addEventListener("change", save);
  fill(hint, "You have already applied there. Most companies only count a referral that comes before the application, so ask for another posting that is still open.");
  count(), d ? show() : load().then(() => d && show());
  const whole = () => (gaps().length ? toast(`Fill in the ${plural(gaps().length, "gap")} first.`, { bad: true }) : true);
  const mail = () => { if (whole()) location.href = `mailto:${encodeURIComponent(p.email)}?subject=${encodeURIComponent(subject.value)}&body=${encodeURIComponent(area.value.replace(/\n/g, "\r\n"))}`; };
  const wrote = async () => {
    if (area.value.trim() && area.value !== p.message) await act("person", { id: p.id, fields: { message: area.value } }, { quiet: true });
    const r = await act("person_sent", { id: p.id });
    if (r) toast(`Noted. In a week the app reminds you, if ${first(p)} has not answered.`, { action: () => act("person_back", { id: p.id, before: r.before }) });
  };
  return h("section.compose", h("div.with", h("h2", "Message"), pick), hint, p.email && h("label.subject", h("span", "Subject"), subject), h("div.paper", back, area), says,
    waits ? h("p.aside", isBusy(waits) ? `${connected()} is writing it.` : ["It waits for your assistant. ", waits.problem, " ", h("a", { href: "#/assistant" }, "Look")]) : last && last.answer && p.message && h("p.aside", h("b", `${last.name || "Your assistant"}: `), last.answer),
    h("div.row.deed", button("Copy the message", (e) => whole() && copy(area.value, e.target), p.email ? "" : "primary"), p.email && button("Open it as an email", mail, "primary"), button("I sent it", wrote, "sent"),
      h("span.apart", !waits && button(`Leave it to ${who()}`, async () => { save(); await change(p.id, { kind: pick.value }, true); leave("message", { app: a, person: p.id }); }))),
    h("p.soft", "Write as one person to another: short, about something they did, with one question. Send it yourself, and to one or two people at a company, not to ten."));
}

/** The people of an application, for the column beside it. */
export function beside(a) {
  const known = peopleOf(a);
  return h("section.beside", h("h2", "People"), known.length > 0 && h("ul.best", known.map((p) => h("li", h("a", { href: `#/people/${p.id}` }, h("b", p.name), h("span", [S.d.how[p.how], p.next ? ["write again ", due(p.next)] : small(S.d.person_states[p.state])].flatMap((x, i) => (i ? [", ", x] : [x]))))))),
    h("details", h("summary", known.length ? "Find somebody else" : "Find somebody to ask"), looking(a.company, a)), button("Add a person", () => addPerson(a), "small"));
}
