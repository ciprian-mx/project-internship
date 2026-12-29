// Applications: everything you want to apply to or have applied to, as a list or a board.
import { S, button, choice, date, due, grade, h, head, kept, sorter, tabs } from "./core.js";
import { newApplication, setStage, stageName, stagePick } from "./parts.js";
import { isBusy, prepareMany, WRITES } from "./assistant.js";
import { connected, who } from "./connect.js";
import { sessionButton } from "./session.js";

const F = { tab: "wish", text: "", picked: [], about: "", ...JSON.parse(sessionStorage.getItem("applications") || "{}") };
const TABS = [
  ["picked", "From the agent", null],
  ["wish", "To apply", ["wish"]],
  ["applied", "Waiting for an answer", ["applied"]],
  ["talks", "Assessments and interviews", ["oa", "interview", "offer"]],
  ["hold", "On hold", ["hold"]],
  ["closed", "Closed", ["rejected", "withdrawn"]],
  ["all", "All", null],
];

const first = (a) => [a.due, a.deadline].filter(Boolean).sort()[0] || "";
const byName = (a, b) => a.company.localeCompare(b.company);
const ORDER = {
  listed: (a, b) => F.picked.indexOf(a.id) - F.picked.indexOf(b.id),
  due: (a, b) => (first(a) || "9999").localeCompare(first(b) || "9999") || byName(a, b), fit: (a, b) => (b.rated ? b.rated.total : -1) - (a.rated ? a.rated.total : -1) || byName(a, b),
  sent: (a, b) => (b.applied || "").localeCompare(a.applied || "") || byName(a, b), changed: (a, b) => (b.updated || "").localeCompare(a.updated || "") || byName(a, b), company: byName,
};
const SORTS = [["due", "Due first"], ["fit", "Best fit"], ["sent", "Sent last"], ["changed", "Changed last"], ["company", "Company"]];

export const title = () => "Applications";
/** Shows exactly these applications, on a tab of their own. about: what they are. */
export const show = (ids, about) => Object.assign(F, { tab: ids.length ? "picked" : "wish", picked: ids, about, text: "" });

export function render() {
  sessionStorage.setItem("applications", JSON.stringify(F));
  const redraw = () => window.dispatchEvent(new Event("redraw")), look = F.tab === "picked" ? "list" : kept.get("applications-look") || "list";
  const inTab = (t) => S.d.apps.filter((a) => (t[0] === "picked" ? F.picked.includes(a.id) : !t[2] || t[2].includes(a.status)));
  const words = F.text.toLowerCase().split(/\s+/).filter(Boolean);
  const match = (a) => words.every((w) => `${a.company} ${a.role} ${a.location} ${a.notes}`.toLowerCase().includes(w));
  // What is still to send has no date of sending, and what is sent has no due date, so each kind keeps its own order.
  const wish = toApply(), sort = F.tab === "picked" ? sorter("picked", [["listed", "As in the chat"], ...SORTS], "listed", redraw) : sorter(wish ? "to-apply" : "applications", SORTS.filter((s) => s[0] !== (wish ? "sent" : "due")), wish ? "due" : "sent", redraw);
  const sorted = (rows) => rows.filter(match).sort(ORDER[sort.value]);
  const rows = sorted(inTab(TABS.find((t) => t[0] === F.tab)));
  return h("div",
    head("Applications", S.d.unprepared.length > 1 && !S.d.demo && [`${S.d.unprepared.length} of them have no letter yet. `, h("button.link", { type: "button", onclick: prepareMany }, `Leave them to ${who()}`)],
      choice("Look", [["list", "List"], ["board", "Board"]], look, (v) => (F.tab === "picked" && (F.tab = "wish"), kept.set("applications-look", v), redraw())), h("a.btn", { href: "#/mail" }, "Paste an email"), button("Add an application", () => newApplication()), sessionButton("primary")),
    look === "list" && tabs("Stage", TABS.map((t) => [t[0], t[1], inTab(t).length]).filter((t) => t[2] || t[0] === F.tab), F.tab, (v) => ((F.tab = v), redraw())),
    h("div.leaf",
      F.tab === "picked" && h("p.soft", F.about, ". ", h("button.link", { type: "button", onclick: () => (show([], ""), redraw()) }, "Close this list")),
      h("div.filters", h("input", { type: "search", value: F.text, placeholder: "Filter by company, role, place or note", "aria-label": "Filter", oninput: (e) => { F.text = e.target.value; redraw(); } }), sort.el),
      look === "board" ? board(sorted(S.d.apps)) : rows.length ? table(rows) : h("p.empty", F.text ? "Nothing fits this filter." : ["Nothing here yet. Save a posting from ", h("a", { href: "#/find" }, "Find"), ", or add one with its link."])));
}

/** Whether the list has only what is still to send. */
const toApply = () => F.tab === "wish" || (F.tab === "picked" && F.picked.every((id) => !S.d.byId[id] || S.d.byId[id].status === "wish"));

/** What stands between an application and sending it. */
function state(a) {
  const r = S.d.requests.find((x) => x.app === a.id && WRITES.includes(x.kind) && isBusy(x));
  if (r) return r.status === "working" ? h("span.busy", `${connected()} is on it`) : h("span.soft", `${connected()} does it soon`);
  return a.next || (a.left.length ? a.left.join(", ") : h("b.good", "Ready to send"));
}

function table(rows) {
  const wish = toApply();
  return h("table.apps", h("thead", h("tr", ["Company", "Fit", "Stage", wish ? "Left for you" : "Sent", wish ? "Due" : "Next"].map((t) => h("th", { scope: "col" }, t)))),
    h("tbody", rows.map((a) => {
      return h("tr", { onclick: (e) => !e.target.closest("a, select, button") && (location.hash = `#/app/${a.id}`) },
        h("td", h("a", { href: `#/app/${a.id}` }, a.company), h("span", a.role), h("small", a.location)),
        h("td", grade(a)),
        h("td", stagePick(a)),
        h("td", a.status !== "wish" ? date(a.applied) : state(a)),
        h("td", a.status === "wish" ? due(first(a)) : a.next || ""));
    })));
}

function board(rows) {
  const drop = (status) => ({
    ondragover: (e) => (e.preventDefault(), e.currentTarget.classList.add("over")), ondragleave: (e) => e.currentTarget.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove("over"); const a = S.d.byId[e.dataTransfer.getData("text/plain")]; if (a) setStage(a, status); },
  });
  return h("div.board", ["wish", "applied", "oa", "interview", "offer", "rejected"].map((s) => {
    const col = rows.filter((a) => a.status === s);
    return h("section", drop(s), h("h2", stageName(s), h("b", col.length)), h("ul", col.map((a) => h("li", { draggable: "true", ondragstart: (e) => e.dataTransfer.setData("text/plain", a.id) },
      h("a", { href: `#/app/${a.id}`, draggable: "false" }, h("b", a.company), h("span", a.role)), s === "wish" ? due(first(a)) : a.applied && h("small", date(a.applied))))));
  }));
}
