// The bookmark: one button in the bookmarks bar of your browser. On an application form it fills in the form, on a posting it
// brings the posting into the app. It never sends a form and never ticks a box in which you agree to something.
import { BAR, button, dialog, h, kept, toast } from "./core.js";

/** This function runs inside the page of the form, as the text of the bookmark. So it uses nothing from outside itself. home is the address of the app. */
function helper(home) {
  const doc = document, ID = "internship-helper", old = doc.getElementById(ID), paste = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘V" : "Ctrl+V";
  if (old) old.remove();
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)), clean = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const bare = (s) => clean(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  // ------------------------------------------------ finding the fields, also in the parts of a page that are closed to its styles
  const all = (what, root = doc) => [...root.querySelectorAll("*")].flatMap((e) => [...(e.matches(what) ? [e] : []), ...(e.shadowRoot && e.id !== ID ? all(what, e.shadowRoot) : [])]);
  const up = (e) => e.parentElement || (e.getRootNode().host || null);
  const shown = (e) => {
    for (let x = e; x; x = up(x)) { const s = getComputedStyle(x); if (s.display === "none" || s.visibility === "hidden" || x.getAttribute("aria-hidden") === "true") return false; }
    const r = e.getBoundingClientRect();
    return r.right > 0 && r.bottom + scrollY > 0;
  };
  const real = (e) => { const r = e.getBoundingClientRect(); return shown(e) && (e.getAttribute("role") === "combobox" || (r.width > 12 && r.height > 8 && getComputedStyle(e).opacity !== "0")); }; // an invisible field is a trap for programs
  const words = (e) => clean(e ? e.innerText || e.textContent : "");
  const tidy = (s) => clean(clean(s).replace(/\((?:required|optional|erforderlich|pflichtfeld)\)|[*✱]|\brequired$/gi, " ")).slice(0, 500);
  const named = (e) => {
    const root = e.getRootNode(), by = clean(e.getAttribute("aria-labelledby")).split(" ").map((i) => i && root.getElementById && root.getElementById(i)).filter(Boolean), own = e.labels && e.labels[0];
    return clean(by.map(words).join(" ")) || (own ? (own.contains(e) && !/radio|checkbox/.test(e.type) ? before(own, e) : words(own)) : "") || clean(e.getAttribute("aria-label"));
  };
  const before = (root, first) => { // the text in root that stands before a field
    const walk = doc.createTreeWalker(root, 4);
    let out = "";
    for (let n = walk.nextNode(); n && first.compareDocumentPosition(n) & 2; n = walk.nextNode()) if (!n.parentElement.closest("script, style, option, button")) out += " " + n.data;
    return clean(out);
  };
  const title = (els, every) => {
    if (els.length < 2 && named(els[0])) return named(els[0]);
    for (let root = up(els[0]), i = 0; root && i < 9; root = up(root), i++) {
      if (!els.every((e) => root.contains(e))) continue;
      const told = root.matches("fieldset, [role=group], [role=radiogroup]") && (words(root.querySelector("legend")) || named(root));
      if (told) return told;
      if (every.some((e) => !els.includes(e) && root.contains(e))) break; // the text there belongs to another field
      const text = before(root, els[0]);
      if (/\p{L}{2}/u.test(text)) return text;
    }
    return els.length < 2 ? clean(els[0].placeholder || "") : "";
  };
  const YES = /^(?:yes|no|ja|nein|oui|non|si|sì|sí|nee|da|nu)$/i;
  const read = () => {
    const every = all("input, textarea, select, [contenteditable=true]").filter((e) => !/^(?:hidden|submit|button|reset|image|password|search)$/.test(e.type || "") && !e.disabled && !e.closest("[role=search], nav") && e.getAttribute("aria-hidden") !== "true");
    const out = [], seen = new Set(), add = (kind, els, more) => {
      const label = title(els, every);
      out.push({ kind, els, label: tidy(label), must: /[*✱]|\(required\)|\brequired$/i.test(label) || els.some((e) => e.required || e.getAttribute("aria-required") === "true"), options: [], ...more });
    };
    for (const e of every) {
      if (seen.has(e)) continue;
      if (e.type === "file") { if (shown(e) || shown(up(e))) add("file", [e]); continue; }
      if (e.type === "radio" || e.type === "checkbox") {
        const frame = e.closest("fieldset, [role=group], [role=radiogroup]"), same = every.filter((x) => x.type === e.type && !seen.has(x) && (e.name && x.name === e.name || (frame && x.closest("fieldset, [role=group], [role=radiogroup]") === frame))).filter((x) => shown(x) || shown(up(x)));
        same.concat(e).forEach((x) => seen.add(x));
        if (!same.length) continue;
        const options = same.map((x) => tidy(named(x) || words(up(x))));
        e.type === "checkbox" && same.length < 2 ? add("tick", same) : add(e.type === "radio" ? "radio" : "checks", same, { options });
        continue;
      }
      if (!real(e)) continue;
      if (e.tagName === "SELECT") add(e.multiple ? "selects" : "select", [e], { options: [...e.options].filter((o) => o.value !== "" && !o.disabled).map((o) => clean(o.text)) });
      else add(e.getAttribute("role") === "combobox" || e.getAttribute("aria-haspopup") === "listbox" ? "combo" : e.isContentEditable ? "rich" : e.type === "number" ? "number" : /^(?:date|month)$/.test(e.type) ? "date" : "text", [e]);
    }
    const pairs = new Map(); // two buttons "Yes" and "No" instead of a field
    for (const b of all("button, [role=radio]:not(input)")) if (YES.test(words(b)) && shown(b)) pairs.set(up(b), [...(pairs.get(up(b)) || []), b]);
    for (const els of pairs.values()) if (els.length === 2) out.push({ kind: "buttons", els, label: tidy(title(els, every.filter((e) => !up(els[0]).contains(e)))), must: false, options: els.map(words) });
    return out.filter((f) => f.label || f.kind === "file" || f.els[0].name);
  };
  // ------------------------------------------------ what a field asks for
  const KNOWN = [["first_name", "given-name", /^(?:(?:legal|preferred|your) )*(?:first|given|fore) ?names?$|^vorname$|^prenom$|^voornaam$|^nombres?$|^nome$|^prenume$/],
    ["last_name", "family-name", /^(?:(?:legal|your) )*(?:last|family|sur) ?names?$|^(?:nach|familien)name$|^nom(?: de famille)?$|^achternaam$|^apellidos?$|^cognome$|^nume(?: de familie)?$/],
    ["full_name", "name", /^(?:(?:your|full|legal|complete|first and last) )*names?$|^vor und nachname$|^vollstandiger name$|^nom complet$|^prenom et nom$|^nombre completo$|^nombre y apellidos?$|^nome completo$|^nome e cognome$|^volledige naam$|^nume complet$/],
    ["email", "email", /^(?:(?:your|personal|contact) )*e ?mail(?: address| adresse| id)?$|^(?:adresse|indirizzo|adresa) (?:de )?e ?mail$|^correo electronico$/],
    ["phone", "tel", /^(?:(?:your|mobile|cell|contact|primary) )*(?:tele)?phone(?: number)?$|^mobile(?: number)?$|^(?:telefon|handy|mobil|telefoon)(?:nummer)?$|^(?:(?:numero|numar) de )?(?:telephone|telefono|telefon)$/],
    ["linkedin", "-", /linked ?in/], ["github", "-", /git ?hub/], ["website", "url", /^(?:(?:your|personal|other|portfolio) )*(?:web ?sites?|web ?page|home ?page|portfolio|web ?seite)(?: (?:url|link))?$/],
    ["university", "-", /^(?:(?:your|current|name of) )*(?:university|school|college|hochschule|universitat|universite|universidad|universita|universiteit|universitate)(?: name)?$/], ["degree", "-", /^(?:(?:your|current) )*(?:degree|field of study|course of study|major|studiengang)$/],
    ["place", "-", /^(?:(?:your|current) )*(?:location|residence|place of residence|wohnort)(?: city)?$|^where are you (?:currently )?(?:based|located)$/], ["city", "address-level2", /^(?:(?:your|current) )*(?:city|town|stadt|ort|ville|ciudad|citta|woonplaats|oras)$/],
    ["country", "country-name", /^(?:(?:your|current) )*country(?: of residence)?$|^land$|^pays$|^pais$|^paese$|^tara$/]];
  const LETTER = /cover(?:ing)? letter|motivation|anschreiben|lettre|carta de|lettera|motivatiebrief|scrisoare/, CV = /resume|\bcv\b|lebenslauf|curriculum|vitae/;
  const PRIVATE = /\b(?:gender|pronouns?|race|racial|ethnic\w*|hispanic|latin[oax]|veteran|military service|disab\w+|sexual orientation|transgender|lgbt\w*|religio\w*|neurodiver\w*|date of birth|marital)\b/;
  const known = (f) => {
    const e = f.els[0], auto = clean(e.autocomplete).split(" ").pop(), label = bare(f.label), name = bare(e.name || e.id).replace(/^(?:systemfield|job application|candidate|applicant|application) /, "");
    const hit = KNOWN.find((k) => auto === k[1]) || KNOWN.find((k) => label.length < 60 && k[2].test(label)) || KNOWN.find((k) => k[2].test(name));
    return hit && (!label || label.length < 60) ? hit[0] : "";
  };
  const letter = (f) => LETTER.test(bare(`${f.label} ${f.els[0].name || ""} ${f.els[0].id || ""}`)) || (f.els[0].name === "comments" && /cover letter/i.test(f.els[0].placeholder || ""));
  const answer = (f, list) => {
    const q = bare(f.label), ids = f.els.flatMap((e) => [e.name, e.id]).filter(Boolean);
    return list.find((x) => x.name && ids.some((i) => i === x.name || i === x.name + "[]")) || list.find((x) => q && bare(x.q) === q) || list.find((x) => { const b = bare(x.q); return q.length > 24 && b.length > 24 && (b.startsWith(q) || q.startsWith(b)); });
  };
  const best = (options, want) => { // the place of the option that is meant, or -1
    const o = options.map(bare), w = bare(want), at = o.indexOf(w), some = (test) => { const hits = o.map((x, i) => (x && test(x) ? i : -1)).filter((i) => i >= 0); return hits.length === 1 ? hits[0] : -1; };
    return !w ? -1 : at >= 0 ? at : some((x) => x.startsWith(w + " ") || w.startsWith(x + " "));
  };
  // ------------------------------------------------ filling in, the way a hand would do it
  const fire = (e, ...types) => types.forEach((t) => e.dispatchEvent(new (/mouse|click/.test(t) ? MouseEvent : Event)(t, { bubbles: true, cancelable: true, composed: true })));
  const put = (e, text) => {
    const kind = e.tagName === "TEXTAREA" ? HTMLTextAreaElement : e.tagName === "SELECT" ? HTMLSelectElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(kind.prototype, "value").set.call(e, text);
    fire(e, "input", "change");
  };
  const DAY = /^[DMY]+([./-])[DMY]+\1[DMY]+$/i; // a field that shows how it wants its date, such as DD/MM/YYYY
  const day = (e, iso) => { // a date the way the field shows it
    const [y, m, d] = String(iso).split("-"), form = clean(e.placeholder).toUpperCase();
    if (e.type === "month") return `${y}-${m}`;
    return e.type !== "date" && d && DAY.test(form) ? form.replace(/Y+/, y).replace(/M+/, m).replace(/D+/, d) : iso;
  };
  const press = (e) => { if (!e.checked) e.click(); if (!e.checked && e.labels && e.labels[0]) e.labels[0].click(); return e.checked; };
  const optionsOf = async (e, text) => {
    e.focus();
    fire(e.closest("[class*=control]") || e, "mousedown", "mouseup", "click");
    if (text) put(e, text);
    let last = [];
    for (let i = 0; i < 14; i++) {
      await wait(130);
      const list = doc.getElementById(e.getAttribute("aria-controls") || e.getAttribute("aria-owns") || "-"), now = all("[role=option]", list || doc).filter(shown);
      if (now.length && now.length === last.length) return now;
      last = now;
    }
    return last;
  };
  const leaveList = (e) => { put(e, ""); e.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); e.blur(); };
  const set = async (f, text, what) => {
    const e = f.els[0];
    if (f.kind === "text" || f.kind === "number" || f.kind === "date") {
      if (e.maxLength > 0 && text.length > e.maxLength) return `only ${e.maxLength} characters fit, yours has ${text.length}`;
      e.focus({ preventScroll: true });
      put(e, f.kind === "number" ? (text.match(/\d+(?:[.,]\d+)?/) || [""])[0].replace(",", ".") : f.kind === "date" || /^\d{4}-\d\d-\d\d$/.test(text) ? day(e, text) : text);
      e.blur();
      return e.value ? "" : "the field did not take it";
    }
    if (f.kind === "rich") return e.focus(), doc.execCommand("insertText", false, text), words(e) ? "" : "the field did not take it";
    if (f.kind === "select") { const i = best(f.options, text), o = [...e.options].filter((x) => x.value !== "" && !x.disabled)[i]; return o ? (put(e, o.value), "") : "none of its options fits"; }
    if (f.kind === "radio" || f.kind === "buttons") { const i = best(f.options, text); return i < 0 ? "none of its options fits" : f.kind === "radio" ? (press(f.els[i]) ? "" : "the field did not take it") : (f.els[i].click(), ""); }
    if (f.kind === "checks") { const hits = text.split("\n").map((t) => best(f.options, t)).filter((i) => i >= 0); return hits.length ? (hits.forEach((i) => press(f.els[i])), "") : "none of its options fits"; }
    if (f.kind === "combo") {
      const list = await optionsOf(e, what === "place" ? text.split(",")[0] : text.slice(0, 60)), names = list.map(words), i = what === "place" ? names.findIndex((n) => text.split(",").every((part) => bare(n).includes(bare(part)))) : best(names, text);
      return i < 0 ? (leaveList(e), "none of its options fits") : (fire(list[i], "mousedown", "mouseup", "click"), "");
    }
    return "choose it yourself";
  };
  const filled = (f) => (f.kind === "file" ? f.els[0].files.length > 0 : f.kind === "radio" || f.kind === "checks" || f.kind === "tick" ? f.els.some((e) => e.checked) : f.kind === "buttons" ? f.els.some((e) => /true/.test(`${e.getAttribute("aria-pressed")}${e.getAttribute("aria-checked")}`) || /active|selected|checked/.test(e.className))
    : f.kind === "rich" ? !!words(f.els[0]) : f.kind === "combo" ? !!(f.els[0].value || words((f.els[0].closest("[class*=control]") || doc.createElement("i")).querySelector("[class*=single-value], [class*=singleValue], [class*=multi-value]"))) : f.kind === "select" ? !!f.els[0].value && f.els[0].selectedIndex > -1 && f.els[0].options[f.els[0].selectedIndex].value !== "" : !!clean(f.els[0].value));
  const mark = (f, colour) => (f.kind === "file" || f.els.length > 1 || f.kind === "combo" ? up(f.els[0]) : f.els[0]).style.setProperty("outline", `2px solid ${colour}`);
  const work = async (p) => {
    const out = { done: 0, files: [], open: [], yours: [], fresh: [] }, stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
    addEventListener("submit", stop, true); // nothing is sent while this runs
    try {
      const uploads = read().filter((f) => f.kind === "file"), sign = (f) => bare(`${f.label} ${f.els[0].name} ${f.els[0].id}`);
      for (const file of p.files) {
        const f = uploads.find((x) => (file.kind === "cv" ? CV : LETTER).test(sign(x))) || (file.kind === "cv" && uploads.length === 1 && !LETTER.test(sign(uploads[0])) ? uploads[0] : null);
        if (!f || filled(f)) continue;
        const box = new DataTransfer(), data = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
        box.items.add(new File([data], file.name, { type: "application/pdf" }));
        f.els[0].files = box.files;
        fire(f.els[0], "input", "change");
        out.files.push(file.name), mark(f, "#2740b8");
        f.els[0].dataset.internship = "1";
      }
      if (out.files.length) await wait(2500); // many forms read the CV now and fill in some fields by themselves
      const mine = [], you = { ...p.you, place: [p.you.city, p.you.country].filter(Boolean).join(", ") };
      for (const f of read()) {
        if (f.kind === "file") { if (!filled(f) && !f.els[0].dataset.internship) out[CV.test(sign(f)) || LETTER.test(sign(f)) ? "open" : "yours"].push({ f, why: "a file" }); continue; }
        if (filled(f)) continue;
        if (f.kind === "tick" || PRIVATE.test(bare(f.label))) { out.yours.push({ f }); continue; }
        const a = answer(f, p.answers), later = !a && answer(f, p.waiting), what = a || later ? "" : known(f), text = a ? a.a : later ? "" : letter(f) && /text|rich/.test(f.kind) ? p.letter : you[what] || "";
        const why = text ? await set(f, String(text), what) : "";
        if (text && !why) out.done += 1, mine.push([f, f.els[0].value]), mark(f, "#2740b8");
        else {
          if (!a && !later && !what && !letter(f)) out.fresh.push(f);
          if (f.must || why || later) out.open.push({ f, why: later ? "not answered in the app yet" : why }), mark(f, "#e0b400");
        }
      }
      await wait(900);
      for (const [f, value] of mine) if (f.kind === "text" && f.els[0].isConnected && f.els[0].value !== value) put(f.els[0], value); // the form took it back
    } finally { removeEventListener("submit", stop, true); }
    return out;
  };
  // ------------------------------------------------ the small window in the corner
  const host = doc.createElement("div"), root = host.attachShadow({ mode: "open" });
  host.id = ID;
  host.style.cssText = "position:fixed;top:14px;right:14px;z-index:2147483647;width:330px;max-width:calc(100vw - 28px)";
  const make = (tag, css, text) => { const e = doc.createElement(tag); e.style.cssText = css; if (text) e.textContent = text; return e; };
  const LINE = "margin:0;font:400 14px/1.45 system-ui,sans-serif;color:#141a22", B = "display:block;width:100%;margin:0;padding:8px 12px;border-radius:4px;font:600 14px/1.35 system-ui,sans-serif;cursor:pointer;text-align:left;border:1px solid ";
  const act = (text, run, first) => { const b = make("button", B + (first ? "#2740b8;background:#2740b8;color:#fff" : "#c3ccd6;background:#fff;color:#141a22"), text); b.type = "button"; b.onclick = run; return b; };
  const show = (...kids) => {
    const box = make("div", "display:grid;gap:10px;padding:14px 16px 16px;background:#fff;border:1px solid #c3ccd6;border-radius:6px;box-shadow:0 12px 40px -8px rgb(20 30 45/.45);max-height:calc(100vh - 60px);overflow:auto"), top = make("div", "display:flex;justify-content:space-between;align-items:center"), x = make("button", "border:0;background:none;font:400 20px/1 system-ui;cursor:pointer;color:#4f5c6b;padding:2px 6px", "×");
    x.setAttribute("aria-label", "Close"), (x.onclick = () => host.remove());
    top.append(make("b", LINE + ";font-weight:650;font-size:15px", "Internship app"), x);
    box.append(top, ...kids.flat().filter(Boolean));
    root.replaceChildren(box);
    if (!host.isConnected) doc.documentElement.append(host);
  };
  const say = (text, css = "") => make("p", LINE + ";" + css, text);
  const about = () => { // what the page itself says about its posting, for search engines
    for (const s of doc.querySelectorAll("script[type='application/ld+json']")) {
      try {
        const x = [JSON.parse(s.textContent)].flat().flatMap((d) => d["@graph"] || d).find((d) => [d["@type"]].flat().includes("JobPosting")), by = x && x.hiringOrganization, at = x && ([x.jobLocation].flat()[0] || {}).address;
        const name = (d) => clean(d && typeof d === "object" ? d.name : d);
        if (x && x.title) return JSON.stringify({ role: clean(x.title), company: name(by), location: at && typeof at === "object" ? [at.addressLocality, name(at.addressCountry)].map(clean).filter(Boolean).join(", ") : clean(at) });
      } catch { /* that part of the page is broken */ }
    }
    return "";
  };
  const bring = () => {
    const chosen = String(getSelection()), long = (what) => [...doc.querySelectorAll(what)].map((e) => e.innerText || "").filter((t) => t.length > 400).sort((x, y) => y.length - x.length)[0];
    const text = chosen.trim().length > 300 ? chosen : long("#jobDescriptionText, #job-details, [data-automation-id=jobPostingDescription], [itemprop=description], [class*=job-description i], [class*=jobdescription i], [id*=job-description i], [class*=posting-description i]") || long("main, [role=main], article") || doc.body.innerText;
    open(`${home}/#/add/${[location.href, about() || doc.title, text.trim().slice(0, 16000)].map(encodeURIComponent).join("/")}`, "_blank", "noopener");
    host.remove();
  };
  const copyQuestions = async (fields, id, after) => {
    const out = [];
    for (const f of fields) {
      const options = f.kind === "combo" ? (await optionsOf(f.els[0])).map(words).slice(0, 80) : f.options;
      if (f.kind === "combo") leaveList(f.els[0]);
      const e = f.els[0], form = clean(e.placeholder), max = /text|rich/.test(f.kind) && e.maxLength > 0 ? e.maxLength : 0;
      out.push({ q: f.label, name: e.name || e.id || "", must: f.must, options: f.kind === "tick" ? [] : options, many: f.kind === "checks" || f.kind === "selects", file: f.kind === "file", agree: f.kind === "tick", date: f.kind === "date", number: f.kind === "number", max, more: DAY.test(form) ? form : "" });
    }
    const text = JSON.stringify({ internship: 1, questions: out, app: id || "", url: location.href, system: location.hostname.replace(/^(?:www|jobs|apply|careers|job-boards|boards)\./, "") });
    const finish = () => navigator.clipboard.writeText(text).then(after, () => show(say("The questions are ready."), act("Copy them now", finish, true))); // copying needs a press that is not too long ago
    finish();
  };
  const report = (p, r) => {
    const item = ({ f, why }) => { const b = make("button", LINE + ";border:0;background:none;padding:2px 0;text-align:left;color:#2740b8;cursor:pointer;text-decoration:underline", (f.label || "A field without a name").slice(0, 90) + (why ? `: ${why}` : "")); b.type = "button"; b.onclick = () => { f.els[0].scrollIntoView({ block: "center", behavior: "smooth" }); f.els[0].focus({ preventScroll: true }); }; return b; };
    const fresh = r.fresh.filter((f) => f.label), list = (name, items) => items.length > 0 && [say(name, "font-weight:650"), ...items.slice(0, 12).map(item)];
    show(say(`Filled in ${r.done} ${r.done === 1 ? "field" : "fields"}${r.files.length ? ` and attached ${r.files.join(" and ")}` : ""}.`), list("Still open", r.open), list("Only you decide this", r.yours),
      fresh.length > 0 && act(`Copy ${fresh.length === 1 ? "one question" : `${fresh.length} questions`} for the app`, () => copyQuestions(fresh.concat(r.yours.map((x) => x.f)), p.app, () => show(say(`Copied. Go to the app and press ${paste} there. When the answers are ready, press “Copy the answers again” there, come back and press ${paste} here.`), area()))),
      again(p), say("Read everything, then send it yourself.", "color:#4f5c6b"));
  };
  const run = async (p) => { show(say("Filling in the form. Do not press anything for a moment.")); try { report(p, await work(p)); } catch (e) { show(say(`This form is built in a way that the bookmark does not know (${e.message}). Copy the rest from the app.`)); } };
  const again = (p) => act("Fill in the next page, or again", () => run(p));
  const area = () => {
    const t = make("textarea", "box-sizing:border-box;width:100%;height:44px;resize:none;padding:11px;border:2px solid #2740b8;border-radius:4px;font:600 15px/1.2 system-ui,sans-serif;color:#141a22;background:#ebeffc");
    t.placeholder = `Press ${paste} here`, t.setAttribute("aria-label", "Paste your answers here");
    t.addEventListener("paste", (e) => {
      e.preventDefault(), e.stopPropagation();
      let p = null;
      try { p = JSON.parse(e.clipboardData.getData("text/plain")); } catch { /* something else was copied */ }
      if (p && p.internship && p.you) run(p);
      else start("Those are not your answers from the app. Press “Open the form” in the app, then come back.");
    });
    setTimeout(() => t.focus(), 50);
    return t;
  };
  const start = (problem) => {
    const fields = read(), form = fields.some((f) => f.kind === "file" || known(f) === "email") && fields.length > 2;
    const frame = !form && all("iframe").find((e) => /greenhouse|lever\.co|ashbyhq|workable|smartrecruiters|personio|teamtailor|recruitee|jobvite|icims|job_app|\/apply/i.test(e.src));
    if (!form && !frame) return bring();
    const posting = act("Bring this posting into the app", bring);
    if (!form) { const a = make("a", B + "#2740b8;background:#2740b8;color:#fff;box-sizing:border-box;text-decoration:none", "Open the form by itself"); a.href = frame.src; return show(say("The form is in a frame of this page, where the bookmark cannot reach it. Open it by itself and press the bookmark there."), a, posting); }
    const ask = fields.filter((f) => f.label && !known(f) && !letter(f) && !PRIVATE.test(bare(f.label)) && !(f.kind === "file" && CV.test(bare(f.label))));
    show(say(problem || `Press ${paste} and the form is filled in with your answers from the app.`, problem ? "color:#b3261a" : ""), area(), ask.length > 0 && act("Copy the questions of this form for the app", () => copyQuestions(ask, "", () => show(say(`Copied. Go to the application in the app and press ${paste} there.`)))), posting);
  };
  start();
}

/** The address of the bookmark. */
export const address = () => `javascript:${encodeURIComponent(`(${String(helper).replace(/^\s+/gm, "").replace(/^\/\/.*\n/gm, "")})(${JSON.stringify(location.origin)})`)}`;

/** The button to drag into the bookmarks bar, with how to use it. */
export function explain() {
  const press = (e) => (e.preventDefault(), toast("Do not press it here. Drag it into the bookmarks bar of your browser."));
  return h("div.bookmark", h("p", "Drag this button into the bookmarks bar of your browser. If you do not see the bar, press ", h("kbd", BAR), "."),
    h("a.btn.primary", { href: address(), onclick: press, ondragend: () => { kept.set("bookmark", "1"); window.dispatchEvent(new Event("redraw")); } }, "Internship app"),
    h("ul.why", h("li", h("b", "On an application form"), " it fills in what the app knows, attaches your PDF files and shows what is still open. Press “Open the form” in the app first: that copies your answers for it."),
      h("li", h("b", "On a posting"), " it brings the posting into the app, also from sites that refuse programs, such as LinkedIn."),
      h("li", "It never sends a form, and it never ticks a box in which you agree to something.")));
}
export function aboutBookmark() {
  const have = (yes, close) => () => (kept.set("bookmark", yes), close(), window.dispatchEvent(new Event("redraw")));
  dialog("One button for forms and postings", explain(), (close) => (kept.get("bookmark") ? [button("I do not have it any more", have("", close)), button("Close", close, "primary")] : [button("Not now", close), button("I have it now", have("1", close), "primary")]));
}
