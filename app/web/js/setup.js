// The first start: from a CV to the first search in five steps. What you enter stays in this window until the end of step four.
import { S, again, button, dialog, field, fill, h, load, merge, post, tabs, toast, upload } from "./core.js";
import { chooseFile, dropZone, progress } from "./parts.js";
import { connect } from "./assistant.js";
import { abilities, contact, studies } from "./profile.js";
import { criteria } from "./wishes.js";

const STEPS = [["cv", "CV"], ["you", "You"], ["studies", "Studies and skills"], ["wishes", "What you look for"], ["assistant", "Assistant"]];
const D = { step: "cv", p: null, file: null, text: "", read: "", problem: "", busy: "" }; // the draft
const box = h("div");

export const running = () => D.step === "assistant";
const keep = () => { try { sessionStorage.setItem("setup", JSON.stringify({ step: D.step, p: D.p, read: D.read, text: D.text })); } catch { /* private window */ } };
const paint = () => again(box, view);
const change = (changes) => { merge(D.p, changes); keep(); };
const changeAndDraw = (changes) => { change(changes); paint(); };

function go(step) {
  if (step !== "cv" && step !== "you" && (!D.p.person.first_name || !D.p.person.last_name)) {
    toast("Write your first and last name. They go onto letters and file names.", { bad: true });
    step = "you";
  }
  else document.querySelectorAll(".toast.bad").forEach((x) => x.remove());
  D.step = step;
  keep();
  fill(box, view());
  window.scrollTo(0, 0);
  const title = box.querySelector("h2");
  if (title) title.setAttribute("tabindex", "-1"), title.focus({ preventScroll: true });
}

export function render() {
  if (!D.p) {
    D.p = JSON.parse(JSON.stringify(S.d.profile));
    try {
      const last = JSON.parse(sessionStorage.getItem("setup") || "null");
      if (last && last.p && last.step !== "assistant") Object.assign(D, last);
    } catch { /* start afresh */ }
  }
  paint();
  return box;
}

function view() {
  const at = STEPS.findIndex((s) => s[0] === D.step), saved = D.step === "assistant";
  return h("div.setup",
    h("header.head", h("div", h("h1", saved ? "Your first search is running" : "Set up your internship search"), h("p", saved ? "You can already use the app. New postings show up as soon as the app has read them." : "It takes about three minutes. Everything stays in one folder on this computer, and you can change all of it later."), saved && progress())),
    tabs("Steps", STEPS.map(([k, t], i) => [k, t, "", i < at ? "ok" : ""]), D.step, (k) => (saved || k === "assistant" ? 0 : go(k))),
    h("div.leaf", { class: saved || D.step === "wishes" ? "forms" : "" }, { cv, you, studies: skills, wishes, assistant }[D.step]()));
}

const next = (step) => button("Continue", () => go(step), "primary");
const back = (step) => button("Back", () => go(step));

// ---------------------------------------------------------------- 1 the CV
const LABELS = { person: "your name and contact details", studies: "your studies", languages: "languages", skills: "skills", roles: "fields of work" };
/** Puts what was found in the CV into the draft, and says what it was. What you wrote yourself stays. */
function take(got) {
  const found = [], p = D.p;
  for (const k of ["person", "studies"]) {
    const more = Object.fromEntries(Object.entries(got[k] || {}).filter(([, v]) => v && (!Array.isArray(v) || v.length)));
    if (Object.keys(more).length) merge(p, { [k]: more }), found.push(LABELS[k]);
  }
  for (const k of ["languages", "skills"]) if ((got[k] || []).length) (p[k] = got[k]), found.push(`${got[k].length} ${LABELS[k]}`);
  const roles = (got.search || {}).roles || {}, home = (got.search || {}).home;
  if (Object.keys(roles).length) merge(p, { search: { roles } });
  if (home && !Object.keys(p.search.regions || {}).length) merge(p, { search: { regions: { [home]: 3 } } });
  D.read = found.length ? `Found ${found.slice(0, -1).join(", ")}${found.length > 1 ? " and " : ""}${found[found.length - 1]}. Check the next pages.` : "The app found no details in it. Fill in the next pages by hand.";
}

async function readFile([file]) {
  Object.assign(D, { busy: `Reading ${file.name}`, problem: "", read: "" }), paint();
  try {
    take(await upload({ to: "resume" }, file));
  } catch (e) {
    D.problem = e.message;
  }
  D.file = file, D.text = "", D.busy = "", keep(), paint();
}

function pasteText() {
  const f = field("Text of your CV", "", null, { rows: 14 });
  dialog("Paste your CV", [h("p.soft", "Open your CV, select everything, copy it and paste it here."), f], (close) => [button("Cancel", close), button("Read it", async () => {
    try {
      const text = f.querySelector("textarea").value;
      take(await post("resume_text", { text }));
      D.text = text, D.file = null, D.problem = "", close(), keep(), paint();
    } catch (e) {
      toast(e.message, { bad: true });
    }
  }, "primary")]);
}

const restore = () => chooseFile(".zip", async (file) => {
  try {
    await upload({ to: "backup" }, file);
    sessionStorage.removeItem("setup");
    await load();
    toast("Your data is back.");
  } catch (e) {
    toast(e.message, { bad: true });
  }
});

function cv() {
  const name = D.file ? D.file.name : "";
  return [h("h2", "Start with your CV"), h("p", "The app reads it here on your computer and fills in the next pages for you. Nothing is sent anywhere."),
    dropZone(D.busy || (name ? `${name} is ready.` : "Drop your CV here: PDF, Word, LaTeX or text."), name ? "Choose another file" : "Choose a file", readFile, ".pdf,.docx,.odt,.tex,.txt,.md", D.read ? "" : "primary"),
    D.read && h("p.good", { role: "status" }, D.read), D.problem && h("p.bad", { role: "alert" }, D.problem),
    h("p", h("button.link", { type: "button", onclick: pasteText }, "Paste the text instead"), " or ", h("button.link", { type: "button", onclick: restore }, "restore a backup"), " from another computer."),
    h("div.row.end", D.read ? next("you") : button("Continue without a CV", () => go("you")))];
}

// ---------------------------------------------------------------- 2 to 4
const you = () => [h("h2", "Who are you?"), h("p.soft", "This goes onto your letters and onto the sheet from which you copy into forms. Leave open what you do not want to say."), contact(D.p, change), h("div.row.end", back("cv"), next("studies"))];
const skills = () => [h("h2", "What do you study, and what can you do?"), h("p.soft", "The app compares this with what each posting asks for."), studies(D.p, change), abilities(D.p, change), h("div.row.end", back("you"), next("wishes"))];

function wishes() {
  const p = D.p;
  const finish = async (e) => {
    e.target.disabled = true;
    try {
      await post("setup", { profile: p });
      const file = D.file || (D.text && new File([D.text], "CV.txt", { type: "text/plain" })); // the text helps an assistant, even without a PDF
      if (file) await upload({ to: "cv" }, file).catch((x) => toast(`Your CV was not saved: ${x.message}`, { bad: true }));
      await post("search").catch(() => 0);
      sessionStorage.removeItem("setup");
      D.step = "assistant";
      await load();
      window.scrollTo(0, 0);
    } catch (x) {
      e.target.disabled = false;
      toast(x.message, { bad: true });
    }
  };
  return [h("h2.hide", "What do you look for?"), criteria(p, changeAndDraw), h("div.row.end", back("studies"), button("Save and start the first search", finish, "primary"))];
}

// ---------------------------------------------------------------- 5 the assistant, when the data is already saved
const assistant = () => [connect(), h("div.row.end", h("p.soft", "You can do this at any time in the settings."), button("Open the app", () => { D.step = "done"; location.hash = "#/today"; window.dispatchEvent(new Event("redraw")); }, "primary"))];
