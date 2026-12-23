// What you look for: kinds of position, time of the year, fields of work and places.
// The first start, the settings and the Find page all use this one editor. change(changes) keeps what you chose.
import { S, act, again, button, choice, dialog, field, h, list, named, tags, tick, toast } from "./core.js";

const LEVELS = [["1", "Maybe"], ["2", "Good"], ["3", "First choice"]];
const byLevel = (o) => Object.entries(o || {}).filter(([k, v]) => v > 0 && k !== "Other").sort((a, b) => b[1] - a[1]);

/** One line about what the search looks for: "Machine learning, software and 2 more, in the EU, Switzerland or remote, summer 2027". */
export function wishText(p) {
  const s = p.search || {}, few = (items) => (items.length > 3 ? [...items.slice(0, 2), `${items.length - 2} more`] : items), text = Object.fromEntries(S.d.options.in_text);
  const what = [...byLevel(s.words).map(([k]) => k), ...byLevel(s.roles).map(([k]) => named("short", k))];
  const places = byLevel(s.regions).map(([k]) => k), remote = places.includes("Remote"), land = places.filter((k) => k !== "Remote").map((k) => text[k] || named("places", k)), year = s.season === 0 ? "" : s.season || nextSummer();
  const where = land.length ? `in ${remote ? list([...few(land), "remote"], " or ") : list(few(land))}` : remote ? "remote" : "in every country";
  const times = (s.terms || ["summer"]).map((t) => named("terms", t).toLowerCase());
  const line = [what.length ? list(few(what)) : "every field of work", where, `${list(times)}${year ? " " + year : ""}`].join(", ");
  return line[0].toUpperCase() + line.slice(1);
}
const nextSummer = () => { const [y, m] = S.d.today.split("-").map(Number); return y + (m > 8 ? 1 : 0); };

/** The chosen entries, each with how much you want it, and what you can add. */
function wanted(group, now, change, { kind, note, more, empty, rest }) {
  const put = (key, v) => change({ search: { [group]: { [key]: v } } });
  return [now.length > 0 ? h("ul.wishes", now.map(([k, v]) => h("li", h("div", h("b", named(kind, k)), note && note(k)), choice(`How much you want ${named(kind, k)}`, LEVELS, String(v), (n) => put(k, Number(n))),
    h("button.x", { type: "button", "aria-label": `Take away ${named(kind, k)}`, onclick: () => put(k, null) }, "×")))) : h("p.soft", empty),
  more.length > 0 && h("div.add", h("span", rest), more.map((k) => h("button.chip", { type: "button", onclick: () => put(k, 2) }, named(kind, k))))];
}

const toggles = (label, options, on, flip) => h("div.field", { role: "group", "aria-label": label }, h("span", label), h("div.chips", options.map(([k, t]) => h("button.chip", { type: "button", "aria-pressed": String(on(k)), onclick: () => flip(k, !on(k)) }, t))));

/** "No visa needed" next to a place, from your citizenship or from what you wrote yourself. */
function permission(place) {
  const r = (S.d.rights || {})[place];
  if (!r) return false;
  return r.ok === null ? h("a.soft", { href: "#/profile/me" }, "Do you need a visa?") : h("span", { class: r.ok ? "good" : "soft" }, r.ok ? "No visa needed" : "Visa needed");
}

export function criteria(p, change) {
  const s = p.search || {}, year = Number(S.d.today.slice(0, 4)), positions = s.positions || { internship: true }, terms = s.terms || ["summer"];
  const fields = byLevel(s.roles), places = byLevel(s.regions), o = S.d.options;
  const near = [(p.person || {}).country, (p.studies || {}).country, "Remote", "EU", "Switzerland", "UK", "US", "Canada"].filter((x, i, all) => x && all.indexOf(x) === i && !(s.regions || {})[x]);
  const words = Object.keys(s.words || {}), own = (next) => change({ search: { words: { ...Object.fromEntries(words.filter((w) => !next.includes(w)).map((w) => [w, null])), ...Object.fromEntries(next.filter((w) => !words.includes(w)).map((w) => [w, 3])) } } });
  const place = h("input", { list: "all-places", placeholder: "Another country, region or city", "aria-label": "Add a place", autocomplete: "off" });
  const addPlace = async () => {
    const v = place.value.trim(), known = [...o.countries, ...o.groups].find((x) => x[1].toLowerCase() === v.toLowerCase());
    if (!v) return;
    place.value = "";
    await change({ search: { regions: { [known ? known[0] : v]: 2 } } });
    if (place.isConnected) window.dispatchEvent(new Event("redraw")); // the page waits while the cursor is in a field, but here you want to see the new place
  };
  place.addEventListener("keydown", (e) => e.key === "Enter" && (e.preventDefault(), addPlace()));
  return h("div.criteria",
    h("section", h("h2", "Fields of work"), wanted("roles", fields, change, { kind: "fields", more: o.fields.map((x) => x[0]).filter((k) => !((s.roles || {})[k] > 0)), empty: "Nothing chosen yet, so the search shows every field.", rest: fields.length ? "Add" : "Choose" }),
      tags("Your own words", words, own, { placeholder: "For example: robotics", hint: "Titles with these words come first, also when they belong to no field above." })),
    h("section", h("h2", "Places"), wanted("regions", places, change, { kind: "places", note: permission, more: near, empty: "Nothing chosen yet, so the search shows every country.", rest: "Add" }),
      h("div.row", place, h("datalist", { id: "all-places" }, [...o.groups, ...o.countries].map((x) => h("option", { value: x[1] }))), button("Add this place", addPlace)),
      places.length > 0 && tick("Also show postings from anywhere else", (s.regions || {}).Other > 0, (on) => change({ search: { regions: { Other: on ? 1 : 0 } } }))),
    h("section", h("h2", "Kind of position and time"),
      toggles("Positions", o.positions, (k) => !!positions[k], (k, on) => (on || Object.values(positions).filter(Boolean).length > 1 ? change({ search: { positions: { [k]: on } } }) : toast("Keep at least one kind of position.", { bad: true }))),
      toggles("Time of the year", o.terms, (k) => terms.includes(k), (k, on) => (on || terms.length > 1 ? change({ search: { terms: on ? [...terms, k] : terms.filter((t) => t !== k) } }) : toast("Keep at least one time of the year.", { bad: true }))),
      h("div.grid", field("Year", s.season === null || s.season === undefined ? "" : String(s.season), (v) => change({ search: { season: v === "" ? null : Number(v) } }), { options: [["", `The next one (${nextSummer()})`], ...[0, 1, 2, 3].map((n) => [String(year + n), String(year + n)]), ["0", "Any year"]] }),
        field("You are free from", (p.available || {}).from, (v) => change({ available: { from: v } }), { type: "date" }), field("Until", (p.available || {}).to, (v) => change({ available: { to: v } }), { type: "date", hint: "Postings that last longer are marked." }))),
    h("section", h("h2", "Leave out"),
      tick("Unpaid positions", s.paid_only !== false, (on) => change({ search: { paid_only: on } })),
      h("div.grid.two", tags("Words in the title", s.skip_words, (v) => change({ search: { skip_words: v } }), { placeholder: "For example: sales" }), tags("Companies", s.skip_companies, (v) => change({ search: { skip_companies: v } }), { placeholder: "Name of a company" }))));
}

/** The same editor in a window, for the page with the postings. */
export function changeWishes() {
  const box = h("div");
  const change = async (changes) => { await act("profile", { changes }); paint(); };
  const paint = () => again(box, () => criteria(S.d.profile, change));
  paint();
  dialog("What I look for", box, (close) => [h("p.soft", "Changes are saved at once. New postings come with the next search."), button("Close", close), button("Search now", async () => { close(); await act("search"); }, "primary", { disabled: S.d.search.running })], "broad");
}
