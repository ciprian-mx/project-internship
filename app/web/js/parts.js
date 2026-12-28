// Pieces that several pages use.
import { INTO, PASTE, S, act, button, clock, copy, copyNow, dialog, field, get, h, kept, load, onData, plural, post, small, toast } from "./core.js";

// ---------------------------------------------------------------- tasks
export async function setDone(id, done) {
  if (await act("task", { id, fields: { done } })) toast(done ? "Done." : "Open again.", { action: () => act("task", { id, fields: { done: !done } }) });
}

// ---------------------------------------------------------------- the search
async function startSearch() {
  if (await act("search", {}, { quiet: true })) await load();
}
export const searchButton = (kind = "primary") => (S.d.search.running ? button("Stop the search", () => act("search_stop", {}, { quiet: true })) : button("Search now", startSearch, kind));

/** How far the search is, or what the last one brought. main.js puts a new one in its place every second. */
export function progress(kind = "") {
  const s = S.d.search, last = (S.d.state.searches || [])[0], box = (...kids) => h("div.progress", { data: { kind } }, kids);
  if (s.running) {
    const share = s.total ? Math.round((100 * s.done) / s.total) : 0;
    return box(h("div.bar", { role: "progressbar", "aria-valuenow": share, "aria-valuemin": 0, "aria-valuemax": 100, "aria-label": "Search" }, h("i", { style: `width:${share}%` })), h("p", s.stage || "Starting", s.total ? `, ${s.done} of ${s.total}` : ""));
  }
  if (kind === "rail") return box();
  return box(s.error && h("p.bad", s.error), last ? h("p", `Last search ${clock(last.time)}: ${last.new} new, ${last.closed} not open to you.`, (last.missed || []).length > 0 && [" ", h("a", { href: "#/settings/sources", title: last.missed.join(", ") }, `${plural(last.missed.length, "source")} did not answer`), "."]) : h("p", "No search yet."));
}

// ---------------------------------------------------------------- applications
/** "You already have an application here": says so on postings and applications of the same company. */
export function sameCompany(x, own) {
  const bare = (s) => (s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(), name = bare(x.company);
  const others = S.d.apps.filter((a) => a.id !== own && name && (bare(a.company) === name || bare(a.company).startsWith(name + " ") || name.startsWith(bare(a.company) + " ")));
  return others.length > 0 && h("p.aside", "At this company you also have ", others.map((a, i) => [i > 0 && ", ", h("a", { href: `#/app/${a.id}` }, a.role || "an entry without a role"), ` (${small(stageName(a.status))})`]), ".");
}
export const stageName = (s) => (S.d.statuses.find((x) => x[0] === s) || [0, s])[1];
export const stagePick = (a) => h("select.stage", { class: a.status, "aria-label": `Stage of ${a.company}`, value: a.status, onchange: (e) => { setStage(a, e.target.value); e.target.value = a.status; } }, S.d.statuses.map(([v, t]) => h("option", { value: v }, t)));

export async function setStage(a, status) {
  const before = a.status;
  if (status === before) return;
  if (before === "wish" && status === "applied") return markSent(a);
  if (await act("app", { id: a.id, changes: { status } }))
    toast(`${a.company}: ${stageName(status)}.`, { action: () => act("app", { id: a.id, changes: { status: before, applied: a.applied || "" } }) });
}

/** Notes that an application went out. “Undo” puts everything back as it was. */
export async function noteSent(a, { day = S.d.today, remind = true, undone } = {}) {
  const r = await act("sent", { id: a.id, date: day, remind });
  if (!r) return false;
  toast(`${a.company} is sent. Well done.`, { action: async () => {
    if (r.task) await post("task_delete", { id: r.task.id }).catch(() => 0);
    await act("app", { id: a.id, changes: { status: "wish", applied: "", due: a.due || "", next: a.next || "" } });
    if (undone) undone();
  } });
  return true;
}

export function markSent(a, after) {
  const day = field("Sent on", S.d.today, null, { type: "date" });
  const remind = h("input", { type: "checkbox", checked: true });
  dialog(`${a.company}: sent`, [a.left.length > 0 && h("p.bad", `This was still open: ${a.left.join(", ")}.`), day, h("label.check", remind, "Remind me to follow up after two weeks")], (close) => [button("Cancel", close), button("Mark as sent", async () => {
    if (!(await noteSent(a, { day: day.querySelector("input").value, remind: remind.checked, undone: after }))) return;
    close();
    if (after) after();
  }, "sent")]);
}

// ---------------------------------------------------------------- opening the form
const opened = new Set(JSON.parse(sessionStorage.getItem("opened") || "[]")), packs = {}; // application id -> what the bookmark needs, as text, or the promise of it
onData(() => Object.keys(packs).forEach((k) => delete packs[k]));
/** Whether you opened the form of this application a moment ago. */
export const isOpened = (a) => opened.has(a.id);
const pack = (a) => (packs[a.id] = packs[a.id] || get("/api/package?id=" + encodeURIComponent(a.id)).then((p) => (packs[a.id] = JSON.stringify(p))));
const hasMark = () => !!kept.get("bookmark"); // without the bookmark nobody can use what is copied for it
const point = (a) => () => hasMark() && void Promise.resolve(pack(a)).catch(() => delete packs[a.id]); // so that it is ready when you press
const again = () => setTimeout(() => window.dispatchEvent(new Event("redraw")), 200);

function isUsed(a) {
  opened.add(a.id), sessionStorage.setItem("opened", JSON.stringify([...opened])), again();
}
function isCopied(ok) {
  if (!ok) toast("The browser did not allow copying your answers for the bookmark. Copy them one by one from the sheet.", { bad: true });
  else toast(`Your answers are copied. In the form, press “Internship app” in your bookmarks bar, then ${PASTE}.`);
}
/** Runs with the answers of an application, at once when they are here already. */
const withPack = (a, e, run) => {
  const p = pack(a);
  if (typeof p === "string") return run(p);
  e.preventDefault();
  p.then((text) => run(text, true), (x) => (delete packs[a.id], toast(x.message, { bad: true })));
};
/** Opens the form in another tab, and puts its files into the folder to upload from. With the bookmark your answers are copied first, so that it can fill in the form. */
export const formButton = (a, text, kind = "") => h("a.btn", { class: kind, href: a.form_url, target: "_blank", rel: "noreferrer", onpointerenter: point(a), onfocus: point(a), onclick: (e) => {
  const doc = e.currentTarget.ownerDocument;
  layOut(a), isUsed(a);
  if (hasMark()) withPack(a, e, (p, later) => { const ok = copyNow(p, doc); if (later) doc.defaultView.open(a.form_url, "_blank", "noopener,noreferrer"); isCopied(ok); });
} }, text);
/** Copies the answers for the bookmark once more, for a form that is open already. */
export const packButton = (a, text, kind = "") => hasMark() && button(text, (e) => { const doc = e.currentTarget.ownerDocument; withPack(a, e, (p) => isCopied(copyNow(p, doc))); }, kind, { onpointerenter: point(a), onfocus: point(a) });

// ---------------------------------------------------------------- the folder to upload from
const looked = new Set(); // applications whose folder you opened since the page was opened
export const isLooked = (a) => looked.has(a.id);
/** Puts the files of an application into the folder, and opens it when you want to see it. It is always the same folder, so its window shows the right files also when it was open before. */
export async function layOut(a, open = false) {
  const r = await act("show", { id: a.id, open }, { quiet: true });
  if (r) S.upload = a.id;
  return r;
}
export const folderButton = (a, kind = "") => button("Open the folder", async () => { if (await layOut(a, true)) looked.add(a.id), again(); }, kind, { title: "It has the files for this form, to drag them in" });
export const pathButton = (path, text, kind = "small") => button(text, (e) => copy(path, e.currentTarget, `The path is copied. In the window that asks for a file, ${INTO}.`), kind, { title: "For a form that only lets you choose a file" });

// ---------------------------------------------------------------- adding one
/** What the title of a page says about its posting, such as "Acme hiring ML Intern in Berlin | LinkedIn", "ML Intern at Acme" or "ML Intern | Acme". The bookmark may have found it out already. */
function guess(title) {
  if (title.startsWith("{")) {
    try { return JSON.parse(title); } catch { return {}; }
  }
  const t = title.replace(/^\(\d+\)\s*/, "").replace(/^Job Application for /, "").trim(), list = t.match(/^(.+?) hiring (.+?)(?: in (.+?))? \| LinkedIn$/);
  const parts = t.split(/\s+[|–—·-]\s+/), at = parts[0].match(/^(.+?) (?:at|@|bei|chez) (.+)$/), site = /\b(?:careers?|jobs?|karriere|stellen\w*|linkedin|indeed|glassdoor|stepstone|xing|handshake|workday|apply|hiring)\b/i;
  return list ? { company: list[1], role: list[2], location: list[3] || "" } : at ? { role: at[1], company: at[2] } : { role: parts[0], company: parts[1] && !site.test(parts[1]) ? parts[1] : "" };
}

/** A new application. With the link the app looks up company, role, place and deadline by itself. The bookmark can bring the text of the page along. */
export function newApplication({ url = "", title = "", text = "" } = {}) {
  const g = guess(title), f = { url: field("Link to the posting", url, null, { type: "url", placeholder: "https://" }), company: field("Company", String(g.company || "").slice(0, 120), null, { required: true }), role: field("Role", String(g.role || "").slice(0, 120)), location: field("Place", String(g.location || "").slice(0, 120)),
    deadline: field("Deadline", "", null, { type: "date" }), status: field("Stage", "wish", null, { options: S.d.statuses }) };
  const input = (k) => f[k].querySelector("input, select"), said = h("p.soft", { role: "status" }, text ? "The text of the posting came along. Check the company and the role, then add it." : "The app can read most postings and fill in the rest.");
  const read = button("Read the link", async () => {
    read.disabled = true, said.textContent = "Reading the posting";
    try {
      const got = await post("look_up", { url: input("url").value.trim() });
      text = got.text;
      for (const k of ["url", "company", "role", "location", "deadline"]) if (got[k]) input(k).value = got[k];
      said.textContent = got.company ? "Done. Check that everything is right." : "Done. The company is not named on the page, so write it yourself.";
    } catch (e) {
      said.textContent = e.message;
    }
    read.disabled = false;
  });
  dialog("Add an application", [h("div.with", f.url, read), said, h("div.grid", f.company, f.role, f.location, f.deadline, f.status)], (close) => [button("Cancel", close), button("Add", async () => {
    const fields = Object.fromEntries(Object.keys(f).map((k) => [k, input(k).value.trim()]));
    fields.letter = { title: "Cover letter" };
    const a = await act("app_new", { fields, text });
    if (a) close(), (location.hash = `#/app/${a.id}`);
  }, "primary")]);
  (text ? input(g.company ? "role" : "company") : url ? read : input("url")).focus();
}

export async function removeApplication(a) {
  const r = await act("app_delete", { id: a.id }, { quiet: true });
  if (!r) return;
  location.hash = "#/applications";
  await load();
  toast(`${a.company} is in the trash.`, { action: () => act("app_restore", { trash: r.trash }) });
}

export function chooseFile(accept, onfile) {
  const input = h("input", { type: "file", accept, onchange: () => input.files[0] && onfile(input.files[0]) });
  input.click();
}
/** A place to drop files on, with a button to choose one. */
export const dropZone = (text, label, onfiles, accept = "", kind = "") => h("div.drop", { ondragover: (e) => (e.preventDefault(), e.currentTarget.classList.add("over")), ondragleave: (e) => e.currentTarget.classList.remove("over"),
  ondrop: (e) => (e.preventDefault(), e.currentTarget.classList.remove("over"), e.dataTransfer.files.length && onfiles([...e.dataTransfer.files])) }, h("p", text), button(label, () => chooseFile(accept, (f) => onfiles([f])), kind));
export const size = (n) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);

// ---------------------------------------------------------------- jump to (Ctrl+K)
const PAGES = [["Today", "#/today"], ["Find internships", "#/find"], ["Applications", "#/applications"], ["Sending session", "#/session"], ["Paste an email from a company", "#/mail"], ["Inboxes", "#/mail"], ["About me", "#/profile/me"], ["CVs", "#/profile/cvs"], ["Answers", "#/profile/answers"], ["What I look for", "#/settings/search"],
  ["Companies and sources", "#/settings/sources"], ["Connect an assistant", "#/settings/assistant"], ["Backup, look and data", "#/settings/data"], ["Assistant", "#/assistant"], ["People", "#/people"], ["What works for you", "#/improve/works"], ["Skill gaps", "#/improve/skills"], ["Practice for tests and interviews", "#/improve/practice"], ["Tips", "#/improve/tips"]];
export function jumpTo() {
  if (document.querySelector("dialog.finder")) return;
  const input = h("input", { type: "search", placeholder: "Company, role or page", "aria-label": "Jump to an application, a posting or a page", autocomplete: "off" });
  const results = h("ul");
  const all = [...S.d.apps.map((a) => ({ t: a.company, r: [a.role, a.location].filter(Boolean).join(", "), s: stageName(a.status), href: `#/app/${a.id}` })), ...PAGES.map(([t, href]) => ({ t, r: "", s: "Page", href })),
    ...Object.entries(S.d.matches).filter(([, m]) => m.state === "new").map(([id, m]) => ({ t: m.company, r: [m.title, m.location].filter(Boolean).join(", "), s: "New posting", href: `#/find/${id}` }))];
  const show = () => {
    const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    const rank = (x) => (x.t.toLowerCase().startsWith(words[0]) ? 0 : ` ${x.t} ${x.r}`.toLowerCase().includes(" " + words[0]) ? 1 : 2);
    const hits = words.length ? all.filter((x) => words.every((w) => `${x.t} ${x.r}`.toLowerCase().includes(w))).sort((a, b) => rank(a) - rank(b)).slice(0, 12) : [];
    results.replaceChildren(...hits.map((x) => h("li", h("a", { href: x.href, onclick: () => d.close() }, h("b", x.t), x.r && h("span", x.r), h("small", x.s)))));
  };
  input.addEventListener("input", show);
  input.addEventListener("keydown", (e) => {
    const first = results.querySelector("a");
    if (e.key === "Enter" && first) e.preventDefault(), first.click();
    if (e.key === "ArrowDown" && first) e.preventDefault(), first.focus();
  });
  results.addEventListener("keydown", (e) => {
    const li = e.target.closest("li"), to = e.key === "ArrowDown" ? li.nextSibling : e.key === "ArrowUp" ? li.previousSibling : null;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") e.preventDefault(), (to ? to.firstChild : input).focus();
  });
  const d = h("dialog.finder", { "aria-label": "Jump to" }, input, results);
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", (e) => e.target === d && d.close());
  document.body.append(d);
  d.showModal();
}
