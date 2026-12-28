// Emails from companies: you paste one or drop its file, the app finds the application and what it says, you check it and save. And the inboxes they arrive in.
import { PASTE, S, act, ago, button, date, field, h, head, link, list, load, post, select, toast, upload } from "./core.js";
import { chooseFile, stageName } from "./parts.js";
import { worked } from "./improve.js";

const redraw = () => window.dispatchEvent(new Event("redraw"));
const read = [], noted = []; // the emails you have not saved yet, with your corrections, and what you saved during this visit
const STAGE = { test: "oa", interview: "interview", done: "oa", offer: "offer", rejected: "rejected" };

function add(x) {
  read.unshift({ ...x, first: [...new Set([x.app, ...x.maybe])].filter(Boolean) });
  redraw();
  const el = document.querySelector(".email");
  if (el) el.scrollIntoView({ block: "nearest" }), el.querySelector("select").focus({ preventScroll: true });
}

/** Text from the clipboard. The copied page is only used for the links behind its buttons. */
async function readText(text, html, prefer) {
  if (!text.trim()) return toast("Paste the email first.", { bad: true });
  try { add(await post("mail_read", { text, html, app: prefer })); return true; } catch (e) { toast(e.message, { bad: true }); }
}
async function readFiles(files, prefer) {
  for (const f of files) try { add(await upload({ to: "mail", app: prefer || "" }, f)); } catch (e) { toast(`${f.name}: ${e.message}`, { bad: true }); }
}

/** You can paste anywhere on this page. A few words are left to the text field. */
export function paste(e, prefer) {
  const t = e.clipboardData, text = t.getData("text/plain");
  if (t.files.length && !text) return e.preventDefault(), readFiles([...t.files], prefer);
  if (text.trim().length < 40) return;
  e.preventDefault();
  readText(text, t.getData("text/html"), prefer);
}

export const title = () => "Emails";
export function render([prefer]) {
  const v = worked("mail"), a = S.d.byId[prefer], begun = read.length + noted.length > 0;
  // Pasting reads the email at once. The button is only for what somebody types or changes by hand.
  const area = h("textarea", { rows: begun ? 2 : 5, "aria-label": "The email", placeholder: `Paste ${begun ? "the next email" : "the email"} here (${PASTE})`, oninput: () => (go.hidden = !area.value.trim()) });
  const go = button("Read it", async () => { if (await readText(area.value, "", prefer)) area.value = ""; }, "", { hidden: true });
  const over = (on) => (e) => (e.preventDefault(), e.currentTarget.classList.toggle("over", on));
  const dropped = (e) => { over(false)(e); const t = e.dataTransfer; t.files.length ? readFiles([...t.files], prefer) : t.getData("text/plain") && readText(t.getData("text/plain"), t.getData("text/html"), prefer); };
  return h("div.columns.mail", h("div", head("Emails from companies", "Paste an email from any inbox. The app finds the application, and you check what it understood.", h("a.btn", { href: a ? `#/app/${a.id}` : "#/applications" }, a ? `Back to ${a.company}` : "All applications")),
    h("div.leaf", { ondragover: over(true), ondragleave: over(false), ondrop: dropped }, h("section.arrives", area, go, !begun && h("div.row.between", h("span.soft", "Or drop it here as a file (.eml), also several at once."), button("Choose a file", () => chooseFile(".eml,.html,.htm,.txt", (f) => readFiles([f], prefer))))),
      read.map((x) => card(x, v)),
      noted.length > 0 && h("section", h("h2", "Noted"), h("ul.todos", noted.map(line))),
      !read.length && !noted.length && h("section", h("h2", "How it works"), h("ol.how", h("li", "Open the email, mark it from the subject to the end and copy it. In Gmail and Outlook the menu with the three dots can also save it as a file."),
        h("li", "The app shows what it understood: a confirmation, an invitation, a rejection, and the sentence that says so. Correct what is wrong."), h("li", "When you save, the stage, the dates and the history change. An invitation also gets its practice plan."), h("li", "The email itself is not kept, and nothing leaves your computer."))))),
  h("aside", v && inboxes(v), advice()));
}

// ---------------------------------------------------------------- one email
/** What saving does, in one sentence. */
function effect(x, a) {
  const name = a ? a.company : x.company || "This company", to = STAGE[x.kind], moves = to && !(a && a.status === to) ? `${name} moves to ${stageName(to)}` : "";
  const says = { received: !a ? `${name} comes onto your list, applied on ${date(x.date)}.` : a.status === "wish" ? `${name} moves to Applied, sent on ${date(x.date)}.` : a.applied ? "It goes into the history. Nothing else changes." : `${name} counts as sent on ${date(x.date)}.`,
    done: "Now it is their turn. The app reminds you to ask after two weeks.", pool: "It goes into the history. You wait for them.", todo: "It goes onto your to-do list.", news: "One line goes into the history. Nothing else changes." };
  const plan = x.due ? `you get a plan up to ${date(x.due)}` : "you get a plan with a step for each day";
  if (x.kind === "test" || x.kind === "interview") return moves ? `${moves}, and ${plan}.` : x.due ? `The plan goes up to ${date(x.due)}.` : "The plan has a step for each day.";
  return [moves && x.kind !== "done" && `${moves}.`, says[x.kind]].filter(Boolean).join(" ") || "It goes into the history.";
}

function card(x, v) {
  const a = S.d.byId[x.app], put = (k) => (value) => ((x[k] = value.trim()), redraw()), label = (id) => { const b = S.d.byId[id]; return [b.company, b.role].filter(Boolean).join(", ") + (b.status === "wish" ? "" : ` (${stageName(b.status).toLowerCase()})`); };
  const first = x.first.filter((id) => S.d.byId[id]), rest = S.d.apps.filter((b) => !first.includes(b.id)).sort((b, c) => b.company.localeCompare(c.company)).map((b) => b.id);
  const tests = ((v || {}).tests || []).filter((t) => t[2] === STAGE[x.kind]), ask = (name, k, more) => field(name, x[k], put(k), more);
  const kind = h("label.field", h("span", "What is it?"), select("What is it?", (v || {}).kinds || [[x.kind, "…"]], x.kind, put("kind")));
  const which = h("label.field.whole", h("span", "Which application?"), h("select", { onchange: (e) => put("app")(e.target.value) }, first.map((id) => h("option", { value: id }, label(id))), h("option", { value: "" }, "Not on my list yet"), rest.length > 0 && h("optgroup", { label: "All others" }, rest.map((id) => h("option", { value: id }, label(id))))));
  which.querySelector("select").value = a ? x.app : "";
  const more = [!a && ask("Company", "company"), !a && ask("Position", "role"),
    tests.length > 0 && field(x.kind === "test" ? "What kind of assessment?" : "What kind of interview?", tests.some((t) => t[0] === x.test) ? x.test : "", put("test"), { options: [["", "I do not know yet"], ...tests.map(([id, name]) => [id, name])] }),
    x.kind === "todo" && ask("What do they need?", "todo"),
    ["test", "todo", "offer", "interview"].includes(x.kind) && ask({ interview: "When is it?", offer: "Answer until" }[x.kind] || "Until when?", "due", { type: "date", hint: x.due && x.due === x.counted && `Counted from ${date(x.date)}, because the email does not show when it was sent. Please check it.` }),
    (x.kind === "done" || (x.kind === "received" && !(a && a.applied && a.status !== "wish"))) && ask(x.kind === "done" ? "Done on" : "Sent on", "date", { type: "date", max: S.d.today })];
  const drop = () => (read.splice(read.indexOf(x), 1), redraw());
  const save = async () => {
    const { kind, app, date, due, test, company, role, todo, quote, link, length, inbox } = x;
    let r;
    try { r = await post("mail", { kind, app: a ? app : "", date, due: ["received", "done", "rejected", "pool", "news"].includes(kind) ? "" : due, test, company, role, todo, quote, link, length, inbox }); } catch (e) { return toast(e.message, { bad: true }); }
    read.splice(read.indexOf(x), 1), noted.unshift(r);
    await load();
  };
  return h("section.email", { "aria-label": `Email: ${x.subject}` }, h("header", h("h2", x.subject || "Email without a subject"), h("p.soft", [x.from, date(x.date), x.inbox && `to ${x.inbox}`].filter(Boolean).join(", "))),
    x.quote && h("blockquote", x.quote), h("div.grid.two", which, kind, more),
    x.link && ["test", "interview", "todo", "offer"].includes(x.kind) && h("p.soft", x.kind === "test" || x.kind === "interview" ? ["The link to ", h("b", x.host), " goes into the plan."] : ["The email links to ", link(x.link, x.host), ". Open it only if you know this site."]),
    h("p", effect(x, a)), h("div.row", button("Save", save, "primary"), button("Leave it out", drop)), h("details", h("summary", "Read the email"), h("p.said", x.text)));
}

function line(x) {
  const undo = async () => {
    if (await act("mail_undo", { undo: x.undo })) noted.splice(noted.indexOf(x), 1), redraw();
  };
  return h("li.todo", h("a.what", { href: `#/app/${x.id}${["test", "interview"].includes(x.kind) ? "/practice" : ""}` }, h("b", x.said)), h("div.row", button("Undo", undo, "small")));
}

// ---------------------------------------------------------------- the inboxes
/** You read an inbox yourself and have just done so. Today reminds you again in two days. */
export const looked = async (address) => {
  const before = ((S.d.state || {}).inboxes || {})[address] || "";
  if (await act("inbox", { address })) toast("Noted. The app reminds you again in two days.", { action: () => act("inbox", { address, day: before }) });
};

function inboxes(v) {
  const mine = S.d.profile.inboxes || [], save = (items) => act("profile", { changes: { inboxes: items } });
  const one = (i) => h("div.inbox", h("b", i.address), select(`Who reads ${i.address}?`, v.how, i.how, (how) => save(mine.map((x) => (x.address === i.address ? { ...x, how } : x)))),
    i.how === "hand" && h("p.soft", i.seen ? `You looked ${ago(i.seen)}.` : "You have not looked yet."),
    h("div.row", i.how === "hand" && i.seen !== S.d.today && button("I looked through it", () => looked(i.address), "small"), button("Remove", async () => { if (await save(mine.filter((x) => x.address !== i.address))) toast(`${i.address} is out of the list.`, { action: () => save(mine) }); }, "small")));
  const add = async (e) => {
    e.preventDefault();
    if (await save([...mine, { address: e.target.elements.address.value.trim() }])) toast("Added. Now say who reads it.");
  };
  return h("section.inboxes", h("h2", "Where they write to"), h("p", h("b", v.main || "No address yet"), h("br"), h("span.soft", v.main ? "the address in your profile" : "Add it to your profile.")),
    v.inboxes.map(one), v.found.map((x) => h("div.aside", h("p", h("b", x.address), ` is on ${x.on[0] === "your profile" ? "your profile" : `your CV ${list(x.on.slice(0, 3))}`}. Companies may answer there.`), button("Add this inbox", () => save([...mine, { address: x.address }]), "small"))),
    h("form.quick", { onsubmit: add }, h("input", { name: "address", type: "email", required: true, placeholder: "Another address", "aria-label": "Another address that companies write to", autocomplete: "off" }), h("button.btn.small", "Add")));
}

const advice = () => h("section", h("h2", "So that nothing gets lost"),
  h("details", h("summary", "Forward one inbox to the other"), h("ol.how", h("li", "In Outlook on the web: Settings, Mail, Forwarding. In Gmail: Settings, Forwarding and POP/IMAP. Enter your main address and keep a copy."),
    h("li", "Send a test email to the inbox. If a notice with the number 5.7.520 comes back, or nothing arrives, your university does not allow it."), h("li", "Set the inbox above to “It is forwarded to another inbox”."))),
  h("details", h("summary", "Let an assistant read it"), h("p", "If your assistant can connect to your mailbox, it reads the emails and notes them here. It never answers them. At a university, the administrator often has to allow such a connection first.")),
  h("details", h("summary", "Use one address from now on"), h("p", "Put the address that you read every day into your CV and into every form. A university address can end with your studies. In the job portals that you already use, change it under your account.")));
