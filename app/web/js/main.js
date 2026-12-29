// Navigation, keeping the page in step with the files, and keyboard shortcuts.
import { S, again, fill, get, h, kept, load, onData, plural, toast } from "./core.js";
import * as today from "./today.js";
import * as find from "./find.js";
import * as applications from "./applications.js";
import * as workspace from "./workspace.js";
import * as session from "./session.js";
import * as people from "./people.js";
import * as improve from "./improve.js";
import * as mail from "./mail.js";
import * as profile from "./profile.js";
import * as settings from "./settings.js";
import * as assistant from "./assistant.js";
import * as chat from "./chat.js";
import * as setup from "./setup.js";
import { takeQuestions } from "./form.js";
import { jumpTo, newApplication, progress } from "./parts.js";

const VIEWS = { today, find, applications, session, mail, app: workspace, people, improve, profile, settings, assistant };
const OLD = { matches: "find", details: "profile", claude: "assistant", ideas: "improve/tips", tips: "improve/tips" }; // addresses from before version 2, for your bookmarks
const app = document.getElementById("app");
const view = h("main", { id: "view", tabindex: "-1" }), rail = h("nav.rail", { "aria-label": "Pages" }), notice = h("div.notice", { role: "status" });
let shown = "", stale = false;

const route = () => {
  let [name, ...args] = location.hash.replace(/^#\/?/, "").split("/").map((x) => { try { return decodeURIComponent(x); } catch { return x; } });
  if (name === "details" && args[0] === "search") name = "settings";
  if (OLD[name]) [name, ...args] = [...OLD[name].split("/"), ...args];
  return VIEWS[name] ? [name, args] : ["today", []];
};

function nav() {
  const [now] = route(), d = S.d;
  const n = { find: Object.values(d.matches).filter((m) => m.state === "new" && m.fit && ["open", "check"].includes(m.fit.verdict)).length, applications: d.apps.filter((a) => a.status === "wish").length, people: people.toWrite().length };
  const item = (key, text, what) => h("a", { href: `#/${key}`, "aria-current": key === now || (key === "applications" && ["app", "mail"].includes(now)) ? "page" : null }, text, n[key] > 0 && h("b", { title: what }, n[key]));
  fill(rail, h("a.brand", { href: "#/today" }, h("img", { src: "/icon.svg", alt: "", width: 26, height: 26 }), "Internships"), chat.launcher(),
    h("div.pages", item("today", "Today"), item("find", "Find", "new postings"), item("applications", "Applications", "to apply"), item("people", "People", "to write"), item("improve", "Improve"), item("profile", "Profile"), item("settings", "Settings")),
    h("div.foot", session.rail(), progress("rail"), assistant.status(), h("button.btn.jump", { type: "button", onclick: jumpTo }, "Jump to", h("kbd", "Ctrl K"))));
}

function warn() {
  const p = (S.d && S.d.problems) || [];
  fill(notice, !S.online && h("p", "The app is not running. Start it again, this page reconnects by itself."), S.online && p.map((x) => h("p", x)), S.online && S.d && !S.d.setup && assistant.held(), S.d && S.d.demo && h("p.calm", "This is the demo with made-up data. Your changes are not kept."));
}

const typing = () => view.contains(document.activeElement) && document.activeElement.matches("input:not([type=checkbox], [type=radio]), textarea");

/** From the button in your bookmarks bar: #/add/link/title/text. The link is only opened when you press “Read the link”, and nothing is saved before you press “Add”. */
function added() {
  const m = location.hash.match(/^#\/add\/([^/]*)\/?([^/]*)\/?(.*)/);
  if (!m || S.d.setup) return;
  kept.set("bookmark", "1"); // it works in this browser
  const text = (x) => { try { return decodeURIComponent(x); } catch { return ""; } };
  history.replaceState(null, "", "#/applications");
  if (/^https?:\/\//.test(text(m[1]))) setTimeout(() => newApplication({ url: text(m[1]), title: text(m[2]), text: text(m[3]) }));
}

/** Draws the current page. After a change of data it waits until you have left a text field. */
function draw(force) {
  if (S.d.setup || setup.running()) {
    document.title = "Set up | Internships";
    const page = setup.render();
    return page.isConnected ? undefined : fill(app, h("main.wide", { id: "view" }, notice, page));
  }
  added();
  if (!rail.isConnected) fill(app, rail, h("div.page", notice, view), chat.pad), chat.start();
  nav(), warn();
  const [name, args] = route(), key = location.hash;
  if (name !== "session") session.leave();
  if (name === "app" && workspace.current() === args[0] && view.className === "app") {
    if (shown !== key) (shown = key), args[1] && workspace.go(args[1]);
    return void workspace.update().catch(() => 0);
  }
  if (!force && shown === key && typing()) return void (stale = true);
  const same = shown === key, keep = same ? [window.scrollY, ...[...view.querySelectorAll(".results, .detail, .rows")].map((e) => e.scrollTop)] : null;
  stale = false;
  view.className = name;
  same ? again(view, () => VIEWS[name].render(args)) : fill(view, VIEWS[name].render(args));
  document.title = `${VIEWS[name].title()} | Internships`;
  if (keep) {
    window.scrollTo(0, keep[0]);
    [...view.querySelectorAll(".results, .detail, .rows")].forEach((e, i) => (e.scrollTop = keep[i + 1] || 0));
  } else {
    window.scrollTo(0, 0);
    if (shown) view.focus({ preventScroll: true });
    if (name === "find") { const li = view.querySelector(".results .on"); if (li) li.scrollIntoView({ block: "nearest" }); }
  }
  shown = key;
}

onData(() => (draw(), S.d.setup || (assistant.news(), chat.sync())));
window.addEventListener("hashchange", () => S.d && draw(true));
window.addEventListener("redraw", () => draw(true));
view.addEventListener("focusout", () => setTimeout(() => stale && !typing() && draw(), 150));
window.addEventListener("beforeunload", (e) => workspace.busy() && e.preventDefault());

/** What the bookmark copied in a form: you can paste it anywhere in the app. And an email, on the page for emails. */
document.addEventListener("paste", (e) => {
  const text = e.clipboardData ? e.clipboardData.getData("text/plain") : "";
  if (!S.d || S.d.setup) return;
  if (/^\{"internship":/.test(text)) return e.preventDefault(), takeQuestions(text, workspace.current());
  const [name, args] = route();
  if (name === "mail" && !e.target.matches(".email *, aside *, dialog *")) mail.paste(e, args[0]);
});

document.addEventListener("keydown", (e) => {
  if (!S.d || S.d.setup || setup.running()) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") return e.preventDefault(), jumpTo();
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "i" && rail.isConnected && !document.querySelector("dialog[open]")) return e.preventDefault(), chat.toggle();
  if (e.ctrlKey || e.metaKey || e.altKey || e.target.matches("input, textarea, select") || document.querySelector("dialog[open]")) return;
  const v = VIEWS[route()[0]];
  if (v.key) v.key(e);
});

/** The assistant went one step further: only what shows it is drawn again. */
function working() {
  if (S.d.setup || !rail.isConnected) return;
  document.querySelectorAll(".slip").forEach((el) => S.d.byId[el.dataset.app] && el.replaceWith(assistant.slip(S.d.byId[el.dataset.app], el.dataset.alone)));
  rail.querySelector(".status").replaceWith(assistant.status());
  warn();
  if (["assistant", "today", "applications", "people", "improve"].includes(route()[0]) && !typing()) draw();
}

let next;
const look = (ms) => (clearTimeout(next), (next = setTimeout(watch, ms)));
window.addEventListener("look", () => look(250)); // the chat has news in a moment

/** Looks every few seconds whether a file changed, for example because an assistant wrote a letter. */
async function watch() {
  try {
    const r = await get("/api/stamp"), back = !S.online;
    S.online = true;
    if (!S.d) return await load();
    const was = S.d.search, desk = JSON.stringify(S.d.desk);
    S.d.search = r.search;
    if (S.d.desk && r.desk) S.d.desk = r.desk;
    if (r.agent) S.d.agent = r.agent;
    if (was.running && !r.search.running) {
      await load();
      const s = (S.d.state.searches || [])[0];
      if (r.search.error) toast(r.search.error, { bad: true });
      else if (!was.reading) toast(s ? `Search finished: ${plural(s.new, "new posting")}.` : "Search finished.", { action: () => (location.hash = "#/find"), label: "Look" });
    } else if (back || (r.stamp !== S.d.stamp && !(S.d.setup && r.stamp === "setup"))) await load();
    else if (r.search.running && !was.running) draw();
    else if (r.search.running) {
      document.querySelectorAll(".progress").forEach((el) => el.replaceWith(progress(el.dataset.kind)));
      const line = document.querySelector(".find .reading");
      if (line) line.replaceWith(find.reading());
    }
    if (desk !== JSON.stringify(S.d.desk)) working();
    if (!S.d.setup && r.agent) chat.sync();
  } catch (e) {
    if (e.offline && S.online) (S.online = false), S.d && warn();
  } finally {
    look(document.hidden ? 8000 : chat.busy() ? 700 : S.d && (S.d.search.running || (S.d.desk || {}).steps) ? 1000 : 2500);
  }
}

load().catch((e) => fill(app, h("p.loading", e.message))).finally(() => look(1500));
