// One application as a folder with four sheets: the posting, the letter, the CV and the form. Then it is sent.
import { GAP, S, act, button, clock, copy, date, dialog, due, facts, field, fill, fitParts, get, h, link, load, marked, plural, post, reasons, tabs, toast, upload, verdict } from "./core.js";
import { chooseFile, dropZone, markSent, removeApplication, sameCompany, setDone, size, stagePick } from "./parts.js";
import { ask, connected, request } from "./assistant.js";
import { float, sheet } from "./sheet.js";

const STEPS = ["posting", "letter", "cv", "form"];
let W = null; // {id, step, d: answer of /api/app, el: parts of the page, letter: editor}

export const title = () => (W && W.d ? W.d.app.company : "Application");
export const busy = () => W && W.letter && W.letter.dirty();
export const current = () => W && W.id;

export function render([id, step]) {
  const el = { top: h("div"), steps: h("div.packet"), posting: h("section"), letter: h("section.letter"), cv: h("section"), form: h("div.form-step"), next: h("div.row.end"), side: h("aside") };
  W = { id, step: STEPS.includes(step) ? step : "", d: null, el, letter: null };
  const root = h("div", el.top, el.steps, h("div.columns.work", h("div.leaf", el.posting, el.letter, el.cv, el.form, el.next), el.side));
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
  w.step = w.step || firstOpen();
  top();
  if (!before) letter();
  else if (before.letter.hash !== d.letter.hash) w.letter ? w.letter.changedOnDisk(d.letter) : letter();
  else if (!!before.app.letter !== !!a.letter || before.app.status !== a.status || (!w.letter && changed("app"))) letter();
  if (changed("app", "posting")) posting();
  if (changed("app", "files", "own_cv")) cv();
  if (changed("app", "files", "sheet")) form();
  side(before);
  go(w.step);
}

/** Shows one step. */
export function go(step) {
  if (STEPS.includes(step)) W.step = step;
  if (!W.d) return;
  steps();
  for (const s of STEPS) W.el[s].hidden = s !== W.step;
  const after = STEPS[STEPS.indexOf(W.step) + 1], a = W.d.app;
  fill(W.el.next, after ? h("a.btn", { href: `#/app/${W.id}/${after}` }, `Next: ${NAMES[after]}`) : a.status === "wish" && button("Mark as sent", () => markSent({ ...a }), "sent"));
}
const NAMES = { posting: "Posting", letter: "Letter", cv: "CV", form: "Form" };

function firstOpen() {
  const a = W.d.app;
  if (a.status !== "wish" || !((a.fit && a.fit.verdict === "open") || a.checked)) return "posting";
  return (a.letter || a.words) && (!a.words || a.gaps) ? "letter" : !a.cv ? "cv" : "form";
}

const change = (changes, log) => act("app", { id: W.id, changes, log });

function top() {
  const a = W.d.app, open = a.status === "wish";
  fill(W.el.top, h("header.head", h("div", h("h1", a.company), h("p.where", h("b", a.role || "No role yet"), a.location && `, ${a.location}`),
    open && (a.due || a.deadline || a.opens > S.d.today) && h("p", a.opens > S.d.today && ["Opens on ", h("b", date(a.opens)), ". "], a.due && ["Send it ", due(a.due), ". "], a.deadline && ["It closes on ", h("b", date(a.deadline)), "."]),
    !open && a.applied && h("p", `Sent on ${date(a.applied)}.`)),
  h("div.row", stagePick(a), a.url && link(a.url, "Open the posting", { class: "btn" }), button("Details", more, "", { "aria-haspopup": "dialog" }), open && button("Mark as sent", () => markSent({ ...a }), "sent"))),
  a.next && h("p.next", h("b", "Next: "), a.next), open && sameCompany(a, a.id));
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
  const a = W.d.app, v = (a.fit && a.fit.verdict) || "unread", sent = a.status !== "wish", needsLetter = a.letter || a.words;
  const state = {
    posting: [v === "open" || a.checked ? "ok" : v === "closed" ? "bad" : "", { open: "You can apply", check: a.checked ? "You can apply" : "Check one point", closed: "Closed to you", unread: a.checked ? "You can apply" : "Read it" }[v]],
    letter: [!needsLetter || (a.words && !a.gaps) ? "ok" : "", !needsLetter ? "Not needed" : !a.words ? "To write" : a.gaps ? `${plural(a.gaps, "gap")} to fill` : "Ready"],
    cv: [a.cv ? "ok" : "", a.cv ? cvLabel(a.cv) : "Choose one"],
    form: [sent ? "ok" : "", sent ? "Sent" : "Copy your answers"],
  };
  fill(W.el.steps, tabs("Steps", STEPS.map((s) => [s, NAMES[s], state[s][1], state[s][0]]), W.step, `#/app/${W.id}/`));
}
const cvLabel = (name) => (name === "own" ? "Own version" : (S.d.cvs.find((c) => c.name === name) || { label: name }).label);

export function key(e) {
  const to = STEPS[Number(e.key) - 1];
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
  fill(W.el.posting, a.kind !== "research" && h("p.verdict-line", { class: (a.fit && a.fit.verdict) || "unread" }, verdict(a)), ...reasons(a), facts(a), fitParts(a),
    h("label.check", h("input", { type: "checkbox", checked: !!a.checked, onchange: (e) => change({ checked: e.target.checked }) }), "I read the posting and I can apply"),
    h("div.row", a.url && read, paste, button(connected() ? `Ask ${connected()} for a second opinion` : "Get a second opinion", () => ask("check", { app: a }))),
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
    return fill(box, h("h2", "Letter"), h("p", a.letter ? "Get a first draft and make it yours. It uses only what is in your CV and leaves a gap where something is missing." : "This application needs no letter."),
      h("div.row", button(connected() ? `Let ${connected()} write a draft` : "Get a draft from an assistant", () => ask("letter", { app: a }), "primary"), button("Start from the template", () => start("")), reuse,
        a.letter && button("No letter needed", () => change({ letter: null }))), versions());
  }
  const status = h("span.status-line", { role: "status" }), counts = h("span.soft"), gapbar = h("div.gapbar"), warning = h("div");
  const back = h("div.back", { "aria-hidden": "true" }), area = h("textarea", { spellcheck: "true", lang: "en", "aria-label": `${(a.letter && a.letter.title) || "Letter"} for ${a.company}`, value: W.d.letter.text });
  let base = W.d.letter.hash, savedText = area.value, timer = 0;
  const w = W;
  const paint = () => {
    fill(back, marked(area.value), "\n");
    const gaps = area.value.match(GAP) || [], n = (area.value.match(/\S+/g) || []).length;
    fill(counts, plural(n, "word"));
    fill(gapbar, gaps.length ? [h("span", `${plural(gaps.length, "gap")} only you can fill`), button("Next gap", nextGap, "small")] : "");
  };
  const nextGap = () => {
    const from = document.activeElement === area ? area.selectionEnd : 0;
    const all = [...area.value.matchAll(GAP)], m = all.find((x) => x.index >= from) || all[0];
    if (!m) return;
    area.focus({ preventScroll: true });
    area.setSelectionRange(m.index, m.index + m[0].length);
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
  const sent = a.status !== "wish", old = h("div", versions());
  area.readOnly = sent;
  W.letter = { dirty: () => area.value !== savedText, changedOnDisk: (disk) => (disk.hash === base ? 0 : area.value === savedText ? take(disk) : conflict()) };
  const pdf = async (e, anyway) => {
    await save();
    e.target.disabled = true;
    const r = await post("letter_pdf", { id: w.id, gaps: anyway }).catch((x) => ({ error: x.message }));
    e.target.disabled = false;
    if (r.error) return toast(r.error, { bad: true, action: () => window.open(`/print?id=${w.id}`, "_blank"), label: "Print" });
    await load();
    toast(`${r.name} is in the folder of this application.`);
  };
  fill(box, h("div.bar-title", h("h2", (a.letter && a.letter.title) || "Letter"), h("span.row", counts, status)), a.letter && a.letter.note && h("p.soft", a.letter.note), warning, sent && h("p.soft", "Sent, so it is locked. ", button("Unlock", (e) => { area.readOnly = false; e.target.remove(); }, "small")),
    gapbar, h("div.paper", back, area),
    h("div.row", button("Copy the text", (e) => { const n = (area.value.match(GAP) || []).length; copy(area.value.trim(), e.target, n ? `Copied, but ${plural(n, "gap is", "gaps are")} still open.` : "The letter is copied."); }, "primary"),
      button("Make the PDF", pdf), link(`/print?id=${w.id}`, "Print", { class: "btn" }), button(connected() ? `Let ${connected()} improve it` : "Improve it with an assistant", () => ask("letter", { app: a }))), old);
  paint();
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
  const all = byUse(S.d.cvs).map((c) => ({ ...c, url: `/file/cv/${encodeURIComponent(c.name)}` }));
  if (W.d.own_cv) all.unshift({ name: "own", label: "Made for this application", use: "It stays here when you try another version", url: `/file/app/${W.id}/own_cv.pdf` });
  fill(W.el.cv, h("h2", "Which CV do you send?"),
    all.length ? h("div.cvs", { role: "radiogroup", "aria-label": "CV version" }, all.map((c) => h("label", { class: a.cv === c.name ? "on" : "" }, h("input", { type: "radio", name: "cv", checked: a.cv === c.name, onchange: () => pick(c.name) }),
      h("span", h("b", c.label), c.use && h("span", c.use)), link(c.url, "Look at it")))) : h("p", "Add your CV ", h("a", { href: "#/profile/cvs" }, "in your profile"), " first."),
    a.cv && copyFile && h("p.soft", "The form gets it under a neutral name: ", h("b", copyFile.name), "."),
    h("div.row", button(connected() ? `Ask ${connected()} what to change` : "Adapt it with an assistant", () => ask("cv", { app: a })), button("Use another PDF", () => chooseFile(".pdf", async (file) => {
      const named = new File([file], "own_cv.pdf", { type: file.type });
      await upload({ to: "app", id: W.id }, named).then(() => pick("own")).catch((e) => toast(e.message, { bad: true }));
    }))));
}

const byUse = (cvs) => [...cvs].sort((x, y) => uses(y) - uses(x));
const uses = (c) => S.d.apps.filter((a) => a.cv === c.name).length;

// ---------------------------------------------------------------- 4 the form: files, copy sheet, questions
function form() {
  if (W.el.form.contains(document.activeElement) && document.activeElement.matches("textarea, input:not([type=search])")) return;
  const build = () => sheet(W.id, W.d.sheet);
  fill(W.el.form, h("div", h("div.bar-title", h("h2", "Copy sheet"), button("Keep it on top", () => float(`${W.d.app.company}: copy sheet`, build), "small", { title: "Opens the sheet in a small window that stays above the form" })), h("p.soft", "Press a line to copy it, then paste it into the form."), build()),
    h("div", files(), questions()));
}

function files() {
  const ours = [W.d.cv_name, W.d.letter_name], own = (f) => ours.includes(f.name), rows = W.d.files.filter((f) => f.name !== "posting.txt").sort((x, y) => own(y) - own(x));
  const send = async (list) => {
    const added = [];
    for (const f of list) await upload({ to: "app", id: W.id }, f).then(() => added.push(f.name), (e) => toast(e.message, { bad: true }));
    await load();
    if (added.length) toast(`Added ${added.join(", ")}.`);
  };
  return h("section", h("div.bar-title", h("h2", "Files to upload"), button("Open the folder", () => act("show", { id: W.id }, { quiet: true }), "small")),
    rows.length > 0 && h("ul.files", rows.map((f) => h("li", h("a", { href: `/file/app/${W.id}/${encodeURIComponent(f.name)}`, target: "_blank" }, f.name), h("small", size(f.size)),
      h("span.row", button("Copy its path", (e) => copy(f.path, e.target, "Path copied. In the upload window, paste it into “File name” and press Enter."), own(f) ? "small primary" : "small"), button("Delete", () => act("file_delete", { id: W.id, name: f.name }), "small"))))),
    !rows.length && h("p.soft", "Choose a CV and make the PDF of your letter, then both are here."), dropZone("Drop other files here, such as a transcript.", "Choose a file", send));
}

function questions() {
  const a = W.d.app, items = a.answers || [];
  const save = (next) => change({ answers: next });
  const row = (x, i) => h("div.qa", h("input", { value: x.q, placeholder: "Question", "aria-label": "Question", onchange: (e) => save(items.map((y, j) => (j === i ? { ...y, q: e.target.value } : y))) }),
    h("textarea", { rows: Math.min(9, 2 + Math.ceil((x.a || "").length / 60)), value: x.a, placeholder: "Your answer", "aria-label": `Answer: ${x.q}`, onchange: (e) => save(items.map((y, j) => (j === i ? { ...y, a: e.target.value } : y))) }),
    (x.a || "").match(GAP) && x.a.trim() !== x.a.match(GAP)[0] && h("p.gaps", x.a.match(GAP).map((g) => h("mark", g))),
    h("div.row", button("Copy", (e) => copy(x.a, e.target, "The answer is copied."), "small"), button("Remove", () => save(items.filter((_, j) => j !== i)), "small")));
  const bank = S.d.answers.filter((x) => x.q && !items.some((y) => y.q === x.q)), empty = items.filter((x) => x.q && !(x.a || "").trim()).length;
  return h("section", h("h2", "Questions in the form"), h("p.soft", "Write down what this company asks. The answers also show up on the copy sheet."), items.map(row),
    h("div.row", button("Add a question", () => save([...items, { q: "", a: "" }])), bank.length > 0 && h("select", { "aria-label": "Start from a common answer", onchange: (e) => e.target.value && save([...items, (({ q, a: t }) => ({ q, a: t }))(bank[e.target.value])]) },
      h("option", { value: "" }, "Start from a common answer"), bank.map((x, i) => h("option", { value: i }, x.q))),
    items.length > 0 && button(empty ? `Get ${plural(empty, "answer")} from an assistant` : "Improve them with an assistant", () => ask("answers", { app: a }))));
}

// ---------------------------------------------------------------- beside the folder: to-dos, assistant, notes, history
function side(before) {
  const a = W.d.app, el = W.el.side, typing = el.contains(document.activeElement) && document.activeElement.matches("textarea, input:not([type=checkbox])");
  if (before && typing) return;
  const tasks = Object.entries(S.d.tasks).filter(([, t]) => t.app === W.id && !t.done), asked = S.d.requests.filter((r) => r.app === W.id && r.status !== "cancelled").slice(0, 4), talk = ["oa", "interview"].includes(a.status);
  const add = async (e) => { e.preventDefault(); const f = new FormData(e.target); await act("task", { fields: { title: f.get("title"), due: f.get("due") || "", app: W.id } }); };
  fill(el,
    h("section", h("h2", "Assistant"), asked.length > 0 ? h("ul.requests", asked.map((r) => request(r, { bare: true }))) : h("p.soft", "It can prepare the whole application, or one part of it."),
      h("div.row", button(talk ? "Prepare me for it" : "Ask for something", () => ask(talk ? "interview" : asked.length ? "other" : "prepare", { app: a })))),
    h("section", h("h2", "To do"), tasks.length > 0 && h("ul.todos", tasks.map(([id, t]) => h("li.todo", h("input", { type: "checkbox", "aria-label": `Done: ${t.title}`, onchange: () => setDone(id, true) }), h("div.what", h("b", t.title)), h("div.when", due(t.due))))),
      h("form.quick", { onsubmit: add }, h("input", { name: "title", placeholder: "Add a task", "aria-label": "New task", required: true, autocomplete: "off" }), h("input", { name: "due", type: "date", "aria-label": "Due" }), h("button.btn", "Add"))),
    h("section", field("Notes", a.notes, (v) => change({ notes: v }), { rows: 5, placeholder: "For yourself and for the assistant" }), a.mail && h("p", link(a.mail, "Open the email"))),
    h("details", h("summary", "History"), h("ul.log", (a.log || []).map((x) => h("li", h("time", date(x.d)), x.t)))));
}
