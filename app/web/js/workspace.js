// One application as a folder with four sheets: the posting, the letter, the CV and the form. Then it is sent. The slip on top says how far it is.
import { GAP, S, act, button, choice, clock, copy, date, dialog, due, facts, field, fill, fitParts, get, h, link, list, load, marked, plural, post, reasons, spots, tabs, toast, upload, verdict } from "./core.js";
import { chooseFile, markSent, removeApplication, sameCompany, setDone, stagePick } from "./parts.js";
import { ask, isBusy, isOpen, leave, request, slip, WRITES } from "./assistant.js";
import { who } from "./connect.js";
import { form, openQuestions } from "./form.js";
import { beside } from "./people.js";
import { sheet, state as practised } from "./practice.js";

const STEPS = ["posting", "letter", "cv", "form", "practice"]; // the last one comes when it was sent
let W = null; // {id, step, d: answer of /api/app, el: parts of the page, letter: editor}

export const title = () => (W && W.d ? W.d.app.company : "Application");
export const busy = () => W && W.letter && W.letter.dirty();
export const current = () => W && W.id;

export function render([id, step]) {
  const el = { top: h("div"), steps: h("div.packet"), posting: h("section"), letter: h("section.letter"), cv: h("section"), form: h("section"), practice: h("section.practice"), next: h("div.row.end"), side: h("aside") };
  W = { id, step: STEPS.includes(step) ? step : "", d: null, el, letter: null };
  const root = h("div", el.top, el.steps, h("div.columns.work", h("div.leaf", el.posting, el.letter, el.cv, el.form, el.practice, el.next), el.side));
  update().catch((e) => fill(el.top, h("p.empty", e.message, " ", h("a", { href: "#/applications" }, "All applications"))));
  return root;
}

/** Reads the application again and draws what changed, but never the letter while you type. */
export async function update() {
  const w = W;
  const d = await get("/api/app?id=" + encodeURIComponent(w.id));
  if (w !== W) return;
  const before = w.d;
  w.d = d;
  const a = d.app, changed = (...keys) => !before || keys.some((k) => JSON.stringify(before[k]) !== JSON.stringify(d[k]));
  document.title = `${a.company} | Internships`;
  if (!w.step || (w.step === "practice" && !d.practice)) w.step = firstOpen();
  const now = JSON.stringify([S.d.requests.filter((r) => r.app === w.id && isOpen(r)).map((r) => [r.id, r.status, r.problem]), who()]), asked = w.asked !== now;
  w.asked = now;
  top();
  if (!before) letter();
  else if (before.letter.hash !== d.letter.hash) w.letter ? w.letter.changedOnDisk(d.letter) : letter();
  else if (!!before.app.letter !== !!a.letter || before.app.status !== a.status || (!w.letter && (asked || changed("app")))) letter();
  if (w.letter) w.letter.state(), asked && w.letter.asked();
  if (changed("app", "posting")) posting();
  if ((asked || changed("app", "files", "own_cv", "cv_text")) && !typingIn(w.el.cv)) cv();
  if ((asked || changed("app", "files", "sheet", "no_ai")) && !typingIn(w.el.form)) fill(w.el.form, form(d));
  if ((asked || changed("app", "practice")) && !typingIn(w.el.practice)) drill();
  side(before);
  go(w.step);
}
const typingIn = (el) => el.contains(document.activeElement) && document.activeElement.matches("textarea, input:not([type=search], [type=checkbox], [type=radio])");
/** What the assistant is asked to write for this application at the moment. */
const writing = (...kinds) => S.d.requests.find((r) => r.app === W.id && kinds.includes(r.kind) && isBusy(r));

/** That it is being written, or that this has to wait. */
const underway = (what, then) => (S.d.desk.paused ? h("p.soft", `${who()} ${what} as soon as it can go on.`) : h("p.busy", `${who()} ${what}. ${then}`));

/** Shows one step. */
export function go(step) {
  if (STEPS.includes(step)) W.step = step;
  if (!W.d) return;
  if (W.step === "practice" && !W.d.practice) W.step = firstOpen();
  steps();
  for (const s of STEPS) W.el[s].hidden = s !== W.step;
  const a = W.d.app, after = mine()[STEPS.indexOf(W.step) + 1];
  fill(W.el.next, after ? h("a.btn", { href: `#/app/${W.id}/${after}` }, `Next: ${NAMES[after]}`) : a.status === "wish" && button("Mark as sent", () => markSent({ ...a }), "sent"));
}
const NAMES = { posting: "Posting", letter: "Letter", cv: "CV", form: "Form", practice: "Practice" };
const mine = () => (W.d.practice ? STEPS : STEPS.slice(0, -1));
const drill = () => fill(W.el.practice, W.d.practice && sheet(W.d.app, W.d.practice));
window.addEventListener("redraw", () => W && W.d && W.el.practice.isConnected && !typingIn(W.el.practice) && drill());

function firstOpen() {
  const a = W.d.app;
  if (["oa", "interview"].includes(a.status) && W.d.practice) return "practice";
  if (a.status !== "wish" || !((a.fit && a.fit.verdict === "open") || a.checked)) return "posting";
  return (a.letter || a.words) && (!a.words || a.gaps || a.doubts.letter) ? "letter" : !a.cv || a.doubts.cv ? "cv" : "form";
}

const change = (changes, log) => act("app", { id: W.id, changes, log });
/** You looked at what the app could not find in your sources, and it is right. */
export const confirmed = (part) => change({ check: { ...W.d.app.check, [part]: [] } }, `You confirmed ${list(W.d.app.doubts[part])}`);

function top() {
  const a = W.d.app, open = a.status === "wish";
  fill(W.el.top, h("header.head", h("div", h("h1", a.company), h("p.where", h("b", a.role || "No role yet"), a.location && `, ${a.location}`),
    open && (a.due || a.deadline || a.opens > S.d.today) && h("p", a.opens > S.d.today && ["Opens on ", h("b", date(a.opens)), ". "], a.due && ["Send it ", due(a.due), ". "], a.deadline && ["It closes on ", h("b", date(a.deadline)), "."]),
    !open && a.applied && h("p", `Sent on ${date(a.applied)}.`)),
  h("div.row", stagePick(a), a.url && link(a.url, "Open the posting", { class: "btn" }), button("Details", more, "", { "aria-haspopup": "dialog" }), open && a.left.length > 0 && button("Mark as sent", () => markSent({ ...a })), ["applied", "oa", "interview"].includes(a.status) && h("a.btn", { href: `#/mail/${a.id}` }, "Paste their email"))),
  slip(a, W.d.no_ai), a.next && h("p.next", h("b", "Next: "), a.next), open && sameCompany(a, a.id));
}

function more() {
  const a = W.d.app, f = {};
  const add = (k, label, o) => (f[k] = field(label, a[k], null, o));
  add("company", "Company"), add("role", "Role"), add("location", "Place"), add("url", "Link to the posting", { type: "url" });
  add("due", "I want to send it by", { type: "date" }), add("deadline", "Deadline of the company", { type: "date" }), add("opens", "Applications open on", { type: "date" }), add("applied", "Sent on", { type: "date" });
  add("next", "Next step", { hint: "Shown on the Today page" });
  dialog("Details", h("div.grid.two", Object.values(f)), (close) => [button("Delete", () => (close(), removeApplication(a)), "danger"), button("Cancel", close), button("Save", async () => {
    const changes = Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.querySelector("input").value.trim()]));
    if (await change(changes)) close();
  }, "primary")]);
}

// ---------------------------------------------------------------- the four sheets as tabs, each with what is left to do
function steps() {
  const a = W.d.app, v = (a.fit && a.fit.verdict) || "unread", sent = a.status !== "wish", needsLetter = a.letter || a.words, asks = openQuestions(a).length;
  const odd = (part) => a.doubts[part] && ["", `Check ${plural(a.doubts[part].length, "point")}`];
  const state = {
    posting: [v === "open" || a.checked ? "ok" : v === "closed" ? "bad" : "", { open: "You can apply", check: a.checked ? "You can apply" : "Check one point", closed: "Closed to you", unread: a.checked ? "You can apply" : "Read it" }[v]],
    letter: (!a.gaps && odd("letter")) || [!needsLetter || (a.words && !a.gaps) ? "ok" : "", !needsLetter ? "Not needed" : !a.words ? "To write" : a.gaps ? `${plural(a.gaps, "gap")} to fill` : "Ready"],
    cv: odd("cv") || [a.cv ? "ok" : "", a.cv ? cvLabel(a.cv) : "Choose one"],
    form: (!asks && odd("answers")) || [sent || (!asks && (a.answers || []).length) ? "ok" : "", sent ? "Sent" : asks ? `${plural(asks, "question")} left` : (a.answers || []).length ? "Answers ready" : "Fill it in"],
    practice: practised(a),
  };
  fill(W.el.steps, tabs("Steps", mine().map((s) => [s, NAMES[s], state[s][1], state[s][0]]), W.step, `#/app/${W.id}/`));
}
const cvLabel = (name) => (name === "own" ? "Own version" : (S.d.cvs.find((c) => c.name === name) || { label: name }).label);

export function key(e) {
  const to = W && W.d && mine()[Number(e.key) - 1];
  if (to) location.hash = `#/app/${W.id}/${to}`;
}

// ---------------------------------------------------------------- 1 posting
function posting() {
  const a = W.d.app, text = W.d.posting;
  const read = button(text ? "Read it again" : "Read the posting", async (e) => {
    e.target.disabled = true;
    await act("posting", { id: W.id });
    e.target.disabled = false;
  });
  const paste = button("Paste its text", () => {
    const f = field("Text of the posting", "", null, { rows: 14 });
    dialog("Paste the posting", [h("p.soft", "The app keeps the text, because postings disappear, and checks whether you can apply."), f], (close) => [button("Cancel", close), button("Save", async () => {
      const t = f.querySelector("textarea").value.trim();
      if (t && (await act("posting", { id: W.id, text: t }))) close();
    }, "primary")]);
  });
  const role = !a.role && field("Which role is it?", "", (v) => change({ role: v.trim() }), { hint: "The letter, the CV and the score depend on it." });
  fill(W.el.posting, role, a.kind !== "research" && h("p.verdict-line", { class: (a.fit && a.fit.verdict) || "unread" }, verdict(a)), ...reasons(a), facts(a), fitParts(a),
    h("label.check", h("input", { type: "checkbox", checked: !!a.checked, onchange: (e) => change({ checked: e.target.checked }) }), "I read the posting and I can apply"),
    h("div.row", a.url && read, paste, button(`Ask ${who()} for a second opinion`, () => leave("check", { app: a }))),
    text && h("details", h("summary", "Saved text of the posting"), h("pre", text)));
}

// ---------------------------------------------------------------- 2 letter
function letter() {
  const a = W.d.app, box = W.el.letter;
  W.letter = null;
  if (!W.d.letter.text.trim()) {
    const others = S.d.apps.filter((x) => x.id !== W.id && x.words > 40).sort((x, y) => (y.updated || "").localeCompare(x.updated || "")).slice(0, 30);
    const start = async (from) => { if (await act("letter_start", { id: W.id, from })) await update(); };
    const reuse = others.length > 0 && h("select", { "aria-label": "Start from another letter", onchange: (e) => e.target.value && start(e.target.value) }, h("option", { value: "" }, "Start from another letter"), others.map((x) => h("option", { value: x.id }, `${x.company}, ${x.role}`)));
    if (a.letter && writing("prepare", "letter")) return fill(box, h("h2", "Letter"), underway("writes it", "It shows up here, with its PDF, as soon as it is done."), versions());
    const wish = field("Anything it should mention?", W.wish || "", null, { rows: 2, placeholder: "For example: my robotics project, or why this city", oninput: (e) => (W.wish = e.target.value) }), alone = W.d.no_ai;
    return fill(box, h("h2", "Letter"), !a.letter ? h("p", "This application needs no letter.") : alone ? h("p", `This company asks for applications that are written without AI: “${alone}” So write this one yourself.`)
      : h("p", `${who() === "an assistant" ? "An assistant" : who()} reads the posting and your CV, writes the letter and makes the PDF. It uses only what is in your CV and leaves a gap where something is missing.`),
      a.letter && !alone && a.status === "wish" && wish,
      h("div.row", a.status === "wish" && !alone && button(a.letter ? `Let ${who()} write it` : `Let ${who()} write one anyway`, async () => { const w = W; if (!a.letter && !(await change({ letter: { title: "Cover letter" } }))) return; if (await leave("letter", { app: a, text: (w.wish || "").trim() })) w.wish = ""; }, a.letter ? "primary" : ""),
        button("Start from the template", () => start(""), alone ? "primary" : ""), reuse, a.letter && button("No letter needed", () => change({ letter: null }))), versions());
  }
  const status = h("span.status-line", { role: "status" }), counts = h("span.soft"), gapbar = h("div.gapbar"), warning = h("div");
  const back = h("div.back", { "aria-hidden": "true" }), area = h("textarea", { spellcheck: "true", lang: "en", "aria-label": `${(a.letter && a.letter.title) || "Letter"} for ${a.company}`, value: W.d.letter.text });
  let base = W.d.letter.hash, savedText = area.value, timer = 0;
  const w = W;
  const words = () => w.d.app.doubts.letter || [];
  const paint = () => {
    const all = spots(area.value, words()), gaps = all.filter((x) => x.gap).length, odd = words().filter((x) => all.some((y) => !y.gap && y.text === x));
    fill(back, marked(area.value, words()), "\n");
    fill(counts, plural((area.value.match(/\S+/g) || []).length, "word"));
    fill(gapbar, gaps > 0 && h("div", h("span", `${plural(gaps, "gap")} only you can fill`), button("Next gap", () => next(true), "small")),
      odd.length > 0 && h("div", h("span", `Neither your CV nor the posting says ${list(odd)}`), button("Show it", () => next(), "small"), button("It is right", () => confirmed("letter"), "small")));
  };
  const next = (gap) => {
    if (sheet_.hidden) (w.look = "text"), state();
    const from = document.activeElement === area ? area.selectionEnd : 0, all = spots(area.value, words()), mine = all.filter((x) => !!x.gap === !!gap), m = mine.find((x) => x.at >= from) || mine[0];
    if (!m) return;
    area.focus({ preventScroll: true });
    area.setSelectionRange(m.at, m.at + m.text.length);
    back.querySelectorAll("mark")[all.indexOf(m)].scrollIntoView({ block: "center" });
  };
  const save = async (force) => {
    clearTimeout(timer);
    const text = area.value;
    if (text === savedText && !force) return;
    fill(status, "Saving");
    try {
      const r = await post("letter", { id: w.id, text, base: force ? undefined : base });
      base = r.hash, savedText = text;
      fill(status, "Saved"), fill(warning);
      await load();
    } catch (e) {
      if (e.status === 409) conflict();
      else fill(status, h("b.bad", "Not saved: ", e.message)), (timer = setTimeout(save, 4000));
    }
  };
  const conflict = async () => {
    const disk = (await get("/api/app?id=" + encodeURIComponent(w.id))).letter;
    fill(status, h("b.bad", "Not saved"));
    fill(warning, h("p.aside", "This letter was changed in the folder while you were writing, probably by an assistant. ", h("span.row", button("Use the version from the folder", () => take(disk), "small"), button("Keep mine", () => save(true), "small"))));
  };
  const take = (disk) => { area.value = disk.text; base = disk.hash; savedText = disk.text; fill(warning); fill(status, "Updated"); paint(); fill(old, versions()); };
  area.addEventListener("input", () => { paint(); fill(status, "Writing"); clearTimeout(timer); timer = setTimeout(save, 700); });
  area.addEventListener("blur", () => save());
  area.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "s") e.preventDefault(), save(); });
  const sent = a.status !== "wish", old = h("div", versions()), sheet_ = h("div.paper", back, area), printed = h("div.printed"), look = h("div"), says = h("p.soft.pdf", { role: "status" }), change_ = h("div.change");
  area.readOnly = sent;
  const pdf = async (e) => {
    await save();
    e.target.disabled = true;
    const r = await post("letter_pdf", { id: w.id }).catch((x) => ({ error: x.message }));
    e.target.disabled = false;
    if (r.error) return toast(r.error, { bad: true, action: () => window.open(`/print?id=${w.id}`, "_blank"), label: "Print" });
    await load();
    toast(`${r.name} is ready.`);
  };
  /** The text, or the page as the company gets it. */
  const state = () => {
    const x = w.d.app, file = w.d.files.find((f) => f.name === w.d.letter_name), ready = x.pdf === "ready" && file, asPdf = w.look === "pdf" && ready, url = file && `/file/app/${w.id}/${encodeURIComponent(file.name)}?v=${file.time}`;
    fill(look, ready && choice("Look at", [["text", "Text"], ["pdf", "PDF"]], asPdf ? "pdf" : "text", (v) => ((w.look = v), state())));
    sheet_.hidden = !!asPdf, printed.hidden = !asPdf;
    if (asPdf && printed.dataset.url !== url) (printed.dataset.url = url), fill(printed, h("iframe", { src: `${url}#toolbar=0&navpanes=0&view=FitH`, title: file.name }));
    fill(says, ready ? ["The PDF is ready: ", h("a", { href: url, target: "_blank" }, file.name)] : sent || !x.pdf ? "" : x.pdf === "gaps" ? `The PDF is made as soon as the ${x.gaps === 1 ? "gap is" : "gaps are"} filled.` : ["The PDF is made a few seconds after your last change. ", h("button.link", { type: "button", onclick: pdf }, "Make it now")]);
  };
  /** One line to have the letter changed, or the news that this is being done. */
  const asked = () => {
    if (change_.contains(document.activeElement) && document.activeElement.value) return;
    const go = async (e) => { e.preventDefault(); const f = e.target.elements.wish, text = f.value.trim(); if (text && (await save(), await leave("letter", { app: a, text }))) f.value = ""; };
    fill(change_, sent ? "" : writing("prepare", "letter") ? underway("writes a new version", "This one is kept.")
      : h("form.with", { onsubmit: go }, h("label.field", h("span", who() === "an assistant" ? "What should be different?" : `Tell ${who()} what to change`), h("input", { name: "wish", autocomplete: "off", placeholder: "For example: shorter, and more about the robotics project" })), h("button.btn", "Change it")));
  };
  W.letter = { dirty: () => area.value !== savedText, changedOnDisk: (disk) => (disk.hash === base ? 0 : area.value === savedText ? take(disk) : conflict()), state: () => (paint(), state()), asked };
  fill(box, h("div.bar-title", h("h2", (a.letter && a.letter.title) || "Letter"), h("span.row", counts, status, look)), a.letter && a.letter.note && h("p.soft", a.letter.note), warning, sent && h("p.soft", "Sent, so it is locked. ", button("Unlock", (e) => { area.readOnly = false; e.target.remove(); }, "small")),
    gapbar, sheet_, printed, says, h("div.row", button("Copy the text", (e) => { const n = (area.value.match(GAP) || []).length; copy(area.value.trim(), e.target, n ? `Copied, but ${plural(n, "gap is", "gaps are")} still open.` : "The letter is copied."); }), link(`/print?id=${w.id}`, "Print", { class: "btn" })), change_, old);
  paint(), state(), asked();
}

/** What a letter was before an assistant or you replaced it. */
function versions() {
  const old = W.d.old_letters || [];
  return old.length > 0 && h("details", h("summary", `Earlier versions (${old.length})`), old.map((x) => h("details.version", h("summary", clock(x.time)), h("pre", x.text), button("Use this version", async () => { if (await act("letter_restore", { id: W.id, name: x.name })) toast("Taken back. The other one is kept as well."); }, "small"))));
}

// ---------------------------------------------------------------- 3 CV
function cv() {
  const a = W.d.app, copyFile = W.d.files.find((f) => f.name === W.d.cv_name);
  const pick = (name) => change({ cv: name }, name === "own" ? "Own CV for this application" : `CV: ${cvLabel(name)}`);
  const all = byUse(S.d.cvs).map((c) => ({ ...c, url: `/file/cv/${encodeURIComponent(c.name)}` })), name = who(), sent = a.status !== "wish";
  if (W.d.own_cv) all.unshift({ name: "own", label: "Made for this application", use: "It stays here when you try another version", url: `/file/app/${W.id}/own_cv.pdf` });
  const odd = a.doubts.cv && h("p.aside", `Your old CV does not say ${list(a.doubts.cv)}. Change it in the text below, or keep it if it is right. `, button("It is right", () => confirmed("cv"), "small"));
  const text = W.d.cv_text && !sent && field("Its text", W.d.cv_text, null, { rows: 22, hint: "“## ” starts a section, “### ” an entry as Title | place | dates, “- ” a point. Your name and contact details are added by themselves." });
  const again = async (e) => {
    e.target.disabled = true;
    const r = await act("cv_text", { id: W.id, text: text.querySelector("textarea").value });
    e.target.disabled = false;
    if (r) toast(r.pages > 1 ? `The PDF is ready. It has ${r.pages} pages, so shorten it if you can.` : "The PDF is ready.");
  };
  fill(W.el.cv, h("h2", "Which CV do you send?"),
    all.length ? h("div.cvs", { role: "radiogroup", "aria-label": "CV version" }, all.map((c) => h("label", { class: a.cv === c.name ? "on" : "" }, h("input", { type: "radio", name: "cv", checked: a.cv === c.name, onchange: () => pick(c.name) }),
      h("span", h("b", c.label), c.use && h("span", c.use)), link(c.url, "Look at it")))) : h("p", "Add your CV ", h("a", { href: "#/profile/cvs" }, "in your profile"), " first."),
    a.cv && copyFile && h("p.soft", "The form gets it under a neutral name: ", h("b", copyFile.name), "."),
    odd, text && h("details", { open: W.text === undefined ? !!odd : W.text, ontoggle: (e) => (W.text = e.target.open) }, h("summary", "Change the one made for this application"), h("div.paste", text, button("Make the PDF again", again, "primary"))),
    !sent && all.length > 0 && (writing("cv") ? underway("adapts your CV to this posting", "It shows up here as soon as it is done.") : h("p.with", h("span", h("b", "Made for this posting"), h("br"), `${name === "an assistant" ? "An assistant" : name} picks and reorders what is in your CV, adds nothing, and makes a new PDF.`), button(W.d.own_cv ? "Do it again" : `Let ${name} do it`, () => leave("cv", { app: a })))),
    h("div.row", button("Use another PDF", () => chooseFile(".pdf", async (file) => {
      const named = new File([file], "own_cv.pdf", { type: file.type });
      await upload({ to: "app", id: W.id }, named).then(() => pick("own")).catch((e) => toast(e.message, { bad: true }));
    }))));
}

const byUse = (cvs) => [...cvs].sort((x, y) => uses(y) - uses(x));
const uses = (c) => S.d.apps.filter((a) => a.cv === c.name).length;

// ---------------------------------------------------------------- beside the folder: to-dos, assistant, notes, history
function side(before) {
  const a = W.d.app, el = W.el.side, typing = el.contains(document.activeElement) && document.activeElement.matches("textarea, input:not([type=checkbox])");
  if (before && typing) return;
  const asked = S.d.requests.filter((r) => r.app === W.id && r.status !== "cancelled" && !WRITES.includes(r.kind)).slice(0, 4), tasks = Object.entries(S.d.tasks).filter(([, t]) => t.app === W.id && !t.done);
  const add = async (e) => { e.preventDefault(); const f = new FormData(e.target); await act("task", { fields: { title: f.get("title"), due: f.get("due") || "", app: W.id } }); };
  fill(el,
    h("section", h("h2", "Assistant"), asked.length > 0 && h("ul.requests", asked.map((r) => request(r, { bare: true }))),
      h("div.row", button("Ask for something else", () => ask("other", { app: a })))),
    h("section", h("h2", "To do"), tasks.length > 0 && h("ul.todos", tasks.map(([id, t]) => h("li.todo", h("input", { type: "checkbox", "aria-label": `Done: ${t.title}`, onchange: () => setDone(id, true) }), h("div.what", h("b", t.title)), h("div.when", due(t.due))))),
      h("form.quick", { onsubmit: add }, h("input", { name: "title", placeholder: "Add a task", "aria-label": "New task", required: true, autocomplete: "off" }), h("input", { name: "due", type: "date", "aria-label": "Due" }), h("button.btn", "Add"))),
    beside(a),
    h("section", field("Notes", a.notes, (v) => change({ notes: v }), { rows: 5, placeholder: "For yourself and for the assistant" }), a.mail && h("p", link(a.mail, "Open the email"))),
    h("details", h("summary", "History"), h("ul.log", (a.log || []).map((x) => h("li", h("time", date(x.d)), x.t)))));
}
