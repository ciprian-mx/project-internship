// Profile: what the copy sheet, the letters and the search know about you. Changes are saved when you leave a field.
import { S, act, button, field, h, head, link, load, named, tabs, tags, toast, upload } from "./core.js";
import { dropZone, size } from "./parts.js";

const TABS = [["me", "About me"], ["cvs", "CVs"], ["answers", "Answers"]];
export const title = () => "Profile";

export function render([tab]) {
  const now = TABS.some((t) => t[0] === tab) ? tab : "me", left = gapsInProfile();
  return h("div", head("Profile", left.length ? `Still open: ${left.join(", ")}.` : "Everything that forms usually ask for is here."),
    tabs("Part of the profile", TABS.map(([k, t]) => [k, t, { cvs: S.d.cvs.length, answers: S.d.answers.length }[k]]), now, "#/profile/"), h("div.leaf.forms", { me, answers, cvs }[now]()));
}

const save = async (changes) => { if (await act("profile", { changes })) toast("Saved."); };
const nest = (path, v) => path.split(".").reduceRight((o, k) => ({ [k]: o }), v);
const at = (p, path) => path.split(".").reduce((o, k) => (o || {})[k], p);

const PERSON = [["First name", "person.first_name", { autocomplete: "given-name" }], ["Last name", "person.last_name", { autocomplete: "family-name" }], ["Email", "person.email", { type: "email", autocomplete: "email" }],
  ["Phone, with country code", "person.phone", { type: "tel", autocomplete: "tel", placeholder: "+49 151 00000000" }], ["City", "person.city"], ["Country you live in", "person.country", { list: "countries" }]];
const LINKS = [["LinkedIn", "person.linkedin", { type: "url", placeholder: "https://" }], ["GitHub", "person.github", { type: "url", placeholder: "https://" }], ["Website or portfolio", "person.website", { type: "url", placeholder: "https://" }]];
const STUDIES = [["University", "studies.university"], ["Degree", "studies.degree", { placeholder: "Bachelor of Computer Science" }], ["Level", "studies.level", { options: [["bachelor", "Bachelor"], ["master", "Master"], ["phd", "PhD"]] }],
  ["Year you are in", "studies.year", { type: "number", min: 1, max: 12 }], ["Years in total", "studies.years", { type: "number", min: 1, max: 12 }], ["Started", "studies.start", { type: "month" }], ["Expected graduation", "studies.graduation", { type: "month" }]];
const MORE = [["Faculty", "studies.faculty"], ["Country of the university", "studies.country", { list: "countries" }], ["Average grade", "studies.grade", { placeholder: "8.90 / 10" }], ["What the grade means", "studies.grade_note", { hint: "For readers abroad" }]];

/** Fields for a profile p; change(changes) keeps what was written. Also used by the first start. */
const fields = (p, change, rows) => rows.map(([label, path, props = {}]) => field(label, at(p, path), (v) => change(nest(path, props.type === "number" ? (v === "" ? null : Number(v)) : v)), props));
const countries = () => h("datalist", { id: "countries" }, S.d.options.countries.map((x) => h("option", { value: x[1] })));
const country = (x) => named("places", x);
export const contact = (p, change) => [h("div.grid", fields(p, change, PERSON).map((el, i) => { const input = el.querySelector("input"); if (i === 5) input.value = country(input.value); return el; })),
  tags("Citizenship", (p.person || {}).citizenship, (v) => change({ person: { citizenship: v } }), { options: S.d.options.countries.map((x) => x[1]), show: country, placeholder: "Country", hint: "It decides where you need a visa." }), h("div.grid", fields(p, change, LINKS)), countries()];
export const studies = (p, change, all) => h("div.grid", fields(p, change, all ? [...STUDIES, ...MORE] : STUDIES));
export const abilities = (p, change) => [tags("Languages you speak", p.languages, (v) => change({ languages: v }), { placeholder: "For example: English" }),
  tags("Skills", p.skills, (v) => change({ skills: v }), { placeholder: "For example: Python", hint: "What is on your CV: tools, methods, subjects. The score compares them with what each posting asks for." })];

/** What forms usually ask for and the profile does not say yet. */
export function gapsInProfile() {
  const p = S.d.profile, need = [["email", "person.email"], ["phone number", "person.phone"], ["country", "person.country"], ["citizenship", "person.citizenship"], ["university", "studies.university"], ["degree", "studies.degree"], ["graduation", "studies.graduation"],
    ["skills", "skills"], ["languages", "languages"], ["free dates", "available.from"]];
  const own = Object.values(p.work || {}).some((w) => w && w.ok !== null && w.ok !== undefined);
  return need.filter(([name, path]) => { const v = at(p, path); return (!v || (Array.isArray(v) && !v.length)) && !(name === "citizenship" && own); }).map((x) => x[0]);
}

function me() {
  const p = S.d.profile;
  return [h("section", h("h2", "Contact"), contact(p, save), h("div.grid", fields(p, save, [["Name in file names", "person.file_name", { placeholder: "First_Last", hint: "Your CV is uploaded as First_Last_CV.pdf" }]]))),
    h("section", h("h2", "Studies"), studies(p, save, true)),
    h("section", h("h2", "Languages and skills"), abilities(p, save), wanted()),
    h("section", h("h2", "Permission to work"), rights()),
    h("section", h("h2", "More for the copy sheet"), extra())];
}

/** What the postings you could apply to ask for most often and your list does not have. */
function wanted() {
  const count = {};
  for (const m of Object.values(S.d.matches)) if (m.state === "new" && m.rated && m.rated.sure) for (const x of m.rated.lacks) if (!x.includes(" or ")) count[x] = (count[x] || 0) + 1;
  const top = Object.entries(count).filter((x) => x[1] > 2).sort((a, b) => b[1] - a[1]).slice(0, 8);
  return top.length > 0 && h("p.soft", "Often asked for in your new postings, and not on your list: ", top.map(([x, n]) => `${x} (${n})`).join(", "), ". Add one only when you can talk about it in an interview. ", h("a", { href: "#/improve/skills" }, "All skill gaps"));
}

/** For every place you look at: what the app knows from your citizenship, and where you can say it better. */
function rights() {
  const work = S.d.profile.work || {}, places = [...new Set([...Object.keys(S.d.rights || {}), ...Object.keys(work)])];
  const put = (k, x) => save({ work: { [k]: { ok: null, right: "", sponsorship: "", ...(work[k] || {}), ...x } } });
  if (!places.length) return h("p.soft", "Add places under ", h("a", { href: "#/settings/search" }, "What I look for"), ". Then the app says here where you need a visa.");
  return [h("p.soft", "The app works this out from your citizenship. Change it when you know better, for example because you have a residence permit. The answers go onto the copy sheet."),
    h("table.rights", h("thead", h("tr", ["Place", "May you work there?", "“Are you allowed to work here?”", "“Do you need sponsorship?”"].map((t) => h("th", { scope: "col" }, t)))), h("tbody", places.map((k) => {
      const r = (S.d.rights || {})[k] || {}, w = work[k] || {}, own = w.ok === null || w.ok === undefined ? "" : w.ok ? "yes" : "no";
      return h("tr", h("th", { scope: "row" }, country(k)), h("td", h("select", { "aria-label": `May you work there: ${country(k)}`, value: own, onchange: (e) => (e.target.value ? put(k, { ok: e.target.value === "yes" }) : save({ work: { [k]: null } })) },
        h("option", { value: "" }, own ? "Let the app work it out" : r.ok === null || r.ok === undefined ? "Not known" : r.ok ? "Yes, no visa needed" : "Only with a visa"), h("option", { value: "yes" }, "Yes, I can work there"), h("option", { value: "no" }, "No, I need a visa"))),
        h("td", h("input", { value: w.right || "", placeholder: r.right || "Your answer", "aria-label": `Allowed to work: ${country(k)}`, onchange: (e) => put(k, { ok: w.ok ?? r.ok ?? null, right: e.target.value }) })),
        h("td", h("input", { value: w.sponsorship || "", placeholder: r.sponsorship || "Your answer", "aria-label": `Sponsorship: ${country(k)}`, onchange: (e) => put(k, { ok: w.ok ?? r.ok ?? null, sponsorship: e.target.value }) })));
    })))];
}

function extra() {
  const items = S.d.profile.extra || [];
  const put = (next) => save({ extra: next });
  return [h("p.soft", "Anything else that forms ask you: notice period, test scores, date of birth."),
    items.map((x, i) => h("div.pair", h("input", { value: x.label, placeholder: "Label", "aria-label": "Label", onchange: (e) => put(items.map((y, j) => (j === i ? { ...y, label: e.target.value } : y))) }),
      h("input", { value: x.value, placeholder: "Value", "aria-label": x.label || "Value", onchange: (e) => put(items.map((y, j) => (j === i ? { ...y, value: e.target.value } : y))) }), button("Remove", () => put(items.filter((_, j) => j !== i)), "small"))),
    button("Add a line", () => put([...items, { label: "New line", value: "" }]))];
}

function answers() {
  const items = S.d.answers;
  const put = async (next) => { if (await act("answers", { answers: next })) toast("Saved."); };
  const edit = (i, k) => (e) => put(items.map((y, j) => (j === i ? { ...y, [k]: e.target.value } : y)));
  return [h("p", "Answers that you can use in every form. The app fills in {company}, {role}, {from} and {to} for each application. Put what you must adapt into [square brackets]."),
    items.map((x, i) => h("div.qa", h("input", { value: x.q, "aria-label": "Question", onchange: edit(i, "q") }), h("textarea", { rows: Math.min(10, 2 + Math.ceil((x.a || "").length / 100)), value: x.a, "aria-label": `Answer: ${x.q}`, onchange: edit(i, "a") }),
      h("div.row", button("Remove", () => put(items.filter((_, j) => j !== i)), "small")))),
    button("Add an answer", () => put([...items, { q: "New question", a: "" }]), "primary")];
}

function cvs() {
  const add = async ([file]) => {
    try {
      const r = await upload({ to: "cv" }, file);
      await load();
      toast(r.source ? "Added as a source. Upload the PDF as well, that is what companies get." : "Added. Give it a short name and say what it is for.");
    } catch (e) {
      toast(e.message, { bad: true });
    }
  };
  const label = (c, k) => async (v) => { if (await act("cv_label", { name: c.name, label: c.label, use: c.use, [k]: v })) toast("Saved."); };
  return [h("p", "Two or three versions are enough, each for one kind of role. Companies get the one you choose under a neutral name, never “CV_final_3.pdf”."),
    S.d.cvs.map((c) => h("section.cv", h("div.grid.two", field("Name", c.label, label(c, "label")), field("For which roles", c.use, label(c, "use"), { placeholder: "For example: software and data" })),
      h("div.row", link(`/file/cv/${encodeURIComponent(c.name)}`, "Look at it", { class: "btn" }), button("Show in the folder", () => act("show", { cv: c.name }, { quiet: true })), button("Remove", () => act("cv_delete", { name: c.name })), h("small", `${c.name}, ${size(c.size)}`)))),
    dropZone("Drop a PDF here. If you made it with Word or LaTeX, add that file too: an assistant can then adapt it.", "Choose a file", add, ".pdf,.docx,.odt,.tex,.md,.txt"),
    S.d.cv_sources.length > 0 && h("p.soft", `Sources: ${S.d.cv_sources.join(", ")}`)];
}
