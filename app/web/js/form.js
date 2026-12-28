// The last step of an application: the questions of the form, the files, and filling it in.
import { GAP, INTO, PASTE, S, act, button, copy, date, dialog, h, kept, list, load, plural, spots, toast, upload } from "./core.js";
import { dropZone, folderButton, formButton, isOpened, packButton, size } from "./parts.js";
import { handButton, leave } from "./assistant.js";
import { connected, hand, who } from "./connect.js";
import { aboutBookmark } from "./bookmark.js";
import { float, sheet } from "./sheet.js";
import { confirmed } from "./workspace.js";

const long = (x) => x.max > 0 && (x.a || "").length > x.max, open = (x) => !(x.a || "").trim() || !!(x.a || "").match(GAP) || long(x);
/** The questions that somebody still has to answer, or whose answer does not fit into its field; "Is there anything else?" is not one of them. */
export const openQuestions = (a) => (a.answers || []).filter((x) => open(x) && (x.must || (x.a || "").trim()));

/** Everything on this page. d is the answer of /api/app. */
export const form = (d) => [start(d), h("div.form-step", questions(d), h("div", files(d), h("section", h("div.bar-title", h("h2", "Copy by hand"), button("Keep it on top", () => float(`${d.app.company}: copy sheet`, () => sheet(d.app.id, d.sheet)), "small", { title: "Opens the sheet in a small window that stays above the form" })),
  h("p.soft", "Press a line to copy it, then paste it into the form."), sheet(d.app.id, d.sheet))))];

// ---------------------------------------------------------------- filling it in
function start(d) {
  const a = d.app, has = kept.get("bookmark"), system = (a.form || {}).system;
  if (a.status !== "wish") return false;
  return h("section.start", h("div.bar-title", h("h2", "Fill in the form"), system && h("small", system)),
    a.form_url ? h("ol.how", h("li", h("b", "Open the form."), has && " Your answers, the letter and the PDF files are copied for the bookmark."),
      has ? h("li", h("b", "Press “Internship app” in your bookmarks bar"), `, then ${PASTE}. It fills in what is ready here, attaches the files and shows what is still open. `, h("button.link", { type: "button", onclick: aboutBookmark }, "How it works"))
        : h("li", h("b", "Drag the files in and copy your answers"), " from the lists below. Or let a bookmark do both at once. ", h("button.link", { type: "button", onclick: aboutBookmark }, "Get the bookmark")),
      h("li", h("b", "Read everything and send it yourself."), " Then mark it as sent here."))
      : h("p", "Add the link to the posting under “Details”. Then you can open the form from here."),
    h("div.row", a.form_url && (isOpened(a) ? [packButton(a, "Copy the answers again", "primary"), formButton(a, "Open the form again")] : formButton(a, "Open the form", "primary")),
      hand() && handButton({ kind: "fill", app: a.id }, "", `Fill it in together with ${hand().name}`)));
}

// ---------------------------------------------------------------- the questions
function questions(d) {
  const a = d.app, items = a.answers || [], f = a.form || {}, sent = a.status !== "wish", save = (next) => act("app", { id: a.id, changes: { answers: next } });
  const put = (i, text) => save(items.map((y, j) => (j === i ? { ...y, a: text, by: "" } : y)));
  const waiting = items.filter((x) => !(x.a || "").trim() && !x.self).length, bank = S.d.answers.filter((x) => x.q && !items.some((y) => y.q === x.q));
  const read = async (e) => {
    e.target.disabled = true, (e.target.textContent = "Reading the form");
    const r = await act("form", { id: a.id });
    if (r) toast(r.answers.length ? `The form asks ${plural(r.answers.length, "question")}.` : "The form asks nothing besides your details and files.");
    else (e.target.disabled = false), (e.target.textContent = "Read its questions");
  };
  return h("section.asked", h("div.bar-title", h("h2", "What the form asks"), f.read && h("small", `Read on ${date(f.read)}`)),
    !f.read && !sent && (d.readable ? h("p.with", h("span", "The app can read the questions of this form before you open it."), button("Read its questions", read, items.length ? "" : "primary"))
      : h("p.soft", `The app cannot read this form from outside. Open it, press the bookmark there and choose “Copy the questions”. Then come back and press ${PASTE} on this page, or add them by hand.`)),
    f.read && !items.length && h("p.soft", "Nothing besides your details and the files."),
    d.no_ai && items.length > 0 && h("p.aside", `This company asks for applications that are written without AI: “${d.no_ai}”`),
    items.map((x, i) => row(x, i, put, () => save(items.filter((_, j) => j !== i)), (q) => save(items.map((y, j) => (j === i ? { ...y, q } : y))), (a.doubts.answers || []).filter((w) => spots(x.a || "", [w]).some((y) => !y.gap)))),
    waiting > 0 && !sent && h("div.row", button(`Leave ${waiting === 1 ? "this one" : `these ${waiting}`} to ${who()}`, () => leave("answers", { app: a }), d.no_ai ? "" : "primary")),
    (f.yours || []).length > 0 && h("div.yours", h("h3", "Only you can do this in the form"), h("ul.why", f.yours.map((x) => h("li", x)))),
    h("div.row", button("Add a question", () => save([...items, { q: "", a: "" }]), "small"), bank.length > 0 && h("select", { "aria-label": "Add a common answer", onchange: (e) => e.target.value && save([...items, (({ q, a: t }) => ({ q, a: t }))(bank[e.target.value])]) },
      h("option", { value: "" }, "Add a common answer"), bank.map((x, i) => h("option", { value: i }, x.q))), f.read && d.readable && !sent && button("Read the form again", read, "small")));
}

const BY = { profile: "From your profile", model: "A draft, read it" };
function row(x, i, put, remove, rename, odd) {
  const text = x.a || "", own = !x.name && !x.must && !(x.options || []).length, missing = open(x) && (x.must || text.trim()), gaps = text.match(GAP);
  return h("div.qa", { class: missing ? "open" : "" },
    own ? h("input", { value: x.q, placeholder: "Question", "aria-label": "Question", onchange: (e) => rename(e.target.value) }) : h("label.q", { for: `q${i}` }, x.q),
    x.more && h("p.soft", x.more), x.self && h("p.soft", "This one is meant for AI programs, so no assistant answers it."),
    input(x, i, (v) => put(i, v)), x.max > 0 && count(x.max, text.length), gaps && text.trim() !== gaps[0] && h("p.gaps", gaps.map((g) => h("mark", g))),
    odd.length > 0 && h("p.gaps", h("mark", `Neither your CV nor the posting says ${list(odd)}`), button("It is right", () => confirmed("answers"), "small")),
    h("div.row", text.trim() && button("Copy", (e) => copy(text, e.target, "The answer is copied."), "small"), own && button("Remove", remove, "small"),
      h("small", [missing && !text.trim() ? "Has to be answered" : "", text.trim() ? BY[x.by] : ""].filter(Boolean).join(". "))));
}

const count = (max, n) => h("p.count", { class: n > max ? "bad" : "soft" }, n > max ? `${n - max} characters too many: the form takes ${max}` : n ? `${n} of ${max} characters` : `The form takes ${max} characters`);
/** The field that fits the question: a choice, ticks, a date, a number, or room to write. */
function input(x, i, put) {
  const text = x.a || "", props = { id: `q${i}`, "aria-label": `Answer: ${x.q}` };
  if (x.many && x.options) {
    const on = new Set(text.split("\n")), all = [...x.options];
    return h("div.ticks", { ...props, role: "group" }, all.map((o) => h("label.check", h("input", { type: "checkbox", checked: on.has(o), onchange: (e) => { e.target.checked ? on.add(o) : on.delete(o); put(all.filter((y) => on.has(y)).join("\n")); } }), h("span", o))));
  }
  if (x.options && x.options.length) return h("select", { ...props, value: text, onchange: (e) => put(e.target.value) }, h("option", { value: "" }, "Choose"), text && !x.options.includes(text) && h("option", { value: text }, `${text} (not an option of the form)`), x.options.map((o) => h("option", { value: o }, o)));
  if (x.date || x.number) return h("input", { ...props, type: x.date && (!text || /^\d{4}-\d\d-\d\d$/.test(text)) ? "date" : "text", inputmode: x.number ? "decimal" : null, value: text, onchange: (e) => put(e.target.value) });
  return h("textarea", { ...props, rows: Math.min(12, 2 + Math.ceil(text.length / 62)), value: text, placeholder: "Your answer", onchange: (e) => put(e.target.value),
    oninput: (e) => x.max > 0 && e.target.parentElement.querySelector(".count").replaceWith(count(x.max, e.target.value.length)) });
}

/** The questions that the bookmark copied in the form, pasted anywhere in the app. With a connected assistant the open ones are answered right away. */
export async function takeQuestions(text, here) {
  let p;
  try {
    p = JSON.parse(text);
  } catch {
    return toast("What you copied is not complete. Copy it once more in the form.", { bad: true });
  }
  kept.set("bookmark", "1"); // it works in this browser
  if (!Array.isArray(p.questions)) return toast(`These are your answers for the form. Press the bookmark there first, then ${PASTE}.`);
  const known = S.d.byId[p.app] || S.d.byId[here];
  const put = async (a) => {
    const r = await act("form", { id: a.id, found: p.questions, system: p.system });
    if (!r) return;
    location.hash = `#/app/${a.id}/form`;
    const waiting = (r.answers || []).filter((x) => !(x.a || "").trim() && !x.self).length, alone = (r.form || {}).no_ai;
    if (waiting && connected() && !alone) await leave("answers", { app: a, quiet: true });
    toast(!waiting ? "The questions are here, and all of them have an answer." : connected() && !alone ? `The questions are here. ${connected()} answers ${plural(waiting, "one", "of them")}.` : `The questions are here. ${waiting} still need an answer.`);
  };
  if (known) return put(known);
  const open_ = S.d.apps.filter((a) => a.status === "wish").sort((a, b) => a.company.localeCompare(b.company)), pick = h("select", { "aria-label": "Application" }, open_.map((a) => h("option", { value: a.id }, [a.company, a.role].filter(Boolean).join(", "))));
  if (!open_.length) return toast("Add the application first, then paste the questions again.", { bad: true });
  dialog("Which application is this form for?", [pick], (close) => [button("Cancel", close), button("Take the questions", () => (close(), put(S.d.byId[pick.value])), "primary")]);
}

// ---------------------------------------------------------------- the files
function files(d) {
  const id = d.app.id, ours = [d.cv_name, d.letter_name], own = (f) => ours.includes(f.name), rows = d.files.filter((f) => f.name !== "posting.txt").sort((x, y) => own(y) - own(x));
  const send = async (list) => {
    const added = [];
    for (const f of list) await upload({ to: "app", id }, f).then(() => added.push(f.name), (e) => toast(e.message, { bad: true }));
    await load();
    if (added.length) toast(`Added ${added.join(", ")}.`);
  };
  return h("section", h("div.bar-title", h("h2", "Files to upload"), folderButton(d.app, "small")),
    rows.length > 0 && h("ul.files", rows.map((f) => h("li", h("a", { href: `/file/app/${id}/${encodeURIComponent(f.name)}`, target: "_blank" }, f.name), h("small", size(f.size)),
      h("span.row", button("Copy its path", (e) => copy(f.path, e.target, `The path is copied. In the window that asks for a file, ${INTO}.`), "small"), !own(f) && button("Delete", () => act("file_delete", { id, name: f.name }), "small"))))),
    !rows.length && h("p.soft", "Your CV and the PDF of the letter show up here as soon as they are ready."), dropZone("Drop other files here, such as a transcript.", "Choose a file", send));
}
