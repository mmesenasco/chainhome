// The desk: the facts first, then the map. Data comes as on the guided page, from the same addresses.
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { look, style } from "./relief.js";
import { SHAPES, lateTone, trainFeatures } from "./symbols.js";
import { tagsOn } from "./tags.js";
import { dayAt } from "./past.js";
import { apart, cameras, NEEDS_AROUND, others, past as already, weather } from "./around.js";
import { emblem, content, el, enrich, icon, media } from "./card.js";
import { FIXED, URLS, wet } from "./feed.js";
import { L, LOCALE, clock, km, setClock, when } from "./themes.js";
import { speak } from "./situations.js";
import { background } from "./under.js";
import { changesList, changesTile, idOf, words } from "./changes.js";
import { eyes } from "./eyes.js";
import { ROOM, nav } from "./nav.js";
import { GOES, ICONS, iconOf, paintIcon, paintTile, plated, shield, shields } from "./signs.js";
import { homeWeather } from "./homeweather.js";
import { gradient, windOn } from "./wind.js";
import { ROWS, choice, clean, layersOf, rowOf } from "./choice.js";
import { NORTH_WEST, PANELS, ago, glide, inside, more, panel, stream, tell as said, watched } from "./panels.js";
import { MOST, collect, known, SHOWN, answer, counts, facts, find, rough, situationsAt, sparse, step, things, understand, upper, why } from "./facts.js";

const $ = (id) => document.getElementById(id), now = () => Date.now() / 1000, fc = (features) => ({ type: "FeatureCollection", features });
const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 860px)"), say = speak(LOCALE === "it-IT");
const TONE = { bad: "#ff6a5c", mid: "#f5b94a", quiet: "#c9d1d6" }, THING = "#c9d1d6", CLOSE = "M5 5l14 14M19 5L5 19", BACK = "M15 5l-7 7 7 7", BLANK = { url: "/static/blank.png", coordinates: [[-0.01, 0.01], [0.01, 0.01], [0.01, -0.01], [-0.01, -0.01]] };
const SIGN = {
  road: "M12 4L22 20H2zM12 10v4M12 17v.1", train: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", power: "M13 2L5 14h6l-1 8 9-12h-7z", weather: "M3 8h12V4M3 13h17v5M3 18h9",
  water: "M12 3l6 9a7 7 0 1 1-12 0z", sky: "M12 2v20M3 13l9-4 9 4M8 21h8", fire: "M12 3c1 5 6 7 6 12a6 6 0 0 1-12 0c0-3 2-4 2-7 2 1 4-2 4-5z", quake: "M2 12h5l3-8 4 16 3-8h5", air: "M4 9h16M4 14h12M8 19h12M8 4h8", net: "M3 9a13 13 0 0 1 18 0M7 14a7 7 0 0 1 10 0M12 19v.1",
  place: "M12 21l-6-9a7 7 0 1 1 12 0zM12 9v.1", clock: "M12 7v6l4 2M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18", temp: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z",
  cameras: "M3 7h12v10H3zM15 11l6-3v8l-6-3", trains: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", stations: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z", ships: "M3 14h18l-3 6H6zM12 14V4M7 9h10", planes: "M12 2v20M3 13l9-4 9 4M8 21h8",
  rain: "M6 13a4 4 0 0 1 1-8 5 5 0 0 1 10 1 3.5 3.5 0 0 1 1 7zM8 17v3M12 17v4M16 17v3", wind: "M3 9h11a3 3 0 1 0-3-3M3 14h15a3 3 0 1 1-3 3", fogs: "M4 7h16M7 12h13M4 17h12",
  pumps: "M5 21V4h9v17M3 21h13M7 8h5M14 11h3v6a2 2 0 0 0 4 0V8l-3-3",
  events: "M9 6h11M9 12h11M9 18h11M4 6v.1M4 12v.1M4 18v.1", show: "M12 3l9 5-9 5-9-5zM3 13l9 5 9-5", ground: "M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14",
};
Object.assign(SIGN, ICONS);
const SIGNS = { rain: SIGN.rain, temps: SIGN.temp, stations: "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0", wind: SIGN.wind, gusts: "M12 3l6 9h-4v9h-4v-9H6z", storms: SIGN.storm, fogs: SIGN.fog, rivers: SIGN.water, quakes: SIGN.quake, fires: SIGN.fire, trains: SIGN.train, halts: SIGN.place, planes: SIGN.planes, ships: SIGN.ships, cameras: SIGN.cameras, cuts: SIGN.power, works: SIGN.clock, pumps: SIGN.pumps, probes: SIGN.net };

// ---- data: each address once a minute at most, the lists that hardly change much less ----
const SLOW = { space: 120, cameras: 600, webcams: 600, mine: 600, charging: 3600, pumps: 1800, news: 300, records: 1800, normal: 600, meteoalarm: 600, week: 900, power: 900, prices: 900, services7: 900, events: 55 }, memory = new Map();
function load(key) {
  const old = memory.get(key);
  if (old && (FIXED.has(key) || Date.now() - old.at < (SLOW[key] || 55) * 1000)) return old.doc;
  const doc = fetch(URLS[key](), { signal: AbortSignal.timeout(30_000) }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${key}: ${r.status}`))))
    .then(async (d) => { if (key === "radar" && d.active && d.frames.length) d.wet = await wet(d, home).catch(() => null); return d; }).catch((error) => { console.warn(error); memory.delete(key); return null; });
  memory.set(key, { at: Date.now(), doc });
  return doc;
}
const gather = async (keys) => Object.fromEntries(await Promise.all([...new Set(keys)].map(async (k) => [k, await load(k)])));

// ---- what this browser remembers ----
const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window */ } };
const kept = (key, other) => { try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch { return other; } };
// What is drawn on the map is chosen row by row, and the browser remembers it; so for the two columns
// on the left, the events and the drawer, which holds either the choice or the backgrounds.
let chosen_ = clean(kept("chainhome-map", null)), shown = layersOf(chosen_), tally = new Map(), drawChoice = () => {};
const has = (id) => chosen_.has(id), side = { events: true, drawer: "", ...kept("chainhome-side", {}) };

// `view` is what the card shows: a mark, a fact, a point of the map or one of the steps of the board.
let map, home, data = {}, extra = {}, all = [], answers = new Map(), view = null, trail = [], whole = false, moment = null, recorded = null, status = null, turn = 0;
let refit = false, drawn = [], loop = { frames: [], corners: null, at: 0 }, fog = null, read = 0, asked = null, found = null, places = null;
const listed = () => (asked ? found?.facts || [] : whole ? all : all.slice(0, MOST));
const same = (a, b) => a && b && a.kind === b.kind && a.id === b.id;
const distance = (d) => (d < 1 ? L("qui", "here") : `${Math.round(d).toLocaleString(LOCALE)} km`);

// ---- the bar ----
function bar() {
  const on = (status?.sources || []).filter((s) => s.enabled !== false), well = on.filter((s) => s.state === "ok").length, link = $("bar").querySelector('a[href="/status"]');
  link.classList.toggle("ill", well < on.length); link.textContent = on.length ? L(`Fonti ${well}/${on.length}`, `Sources ${well}/${on.length}`) : L("Fonti", "Sources");
}
function topBar() {
  const input = el("input", { type: "search", ariaLabel: L("Cerca un evento, una strada, una telecamera, un luogo", "Search for an event, a road, a camera, a place"), placeholder: L("Cerca: telecamere A7, treni, Genova", "Search: cameras A7, trains, Genoa"), enterKeyHint: "search", autocomplete: "off", spellcheck: false });
  let wait = null;
  input.oninput = () => { clearTimeout(wait); wait = setTimeout(() => search(input.value), 220); };
  input.onkeydown = (e) => { if (e.key === "Enter") { clearTimeout(wait); search(input.value).then(() => { if (asked?.rest.length && !found.facts.length && !found.things.length) lookUp(); }); } if (e.key === "Escape") { e.stopPropagation(); input.value = ""; search(""); input.blur(); } };
  $("bar").replaceChildren(el("a", { className: "brand", href: "/", textContent: "Chainhome", title: L("Pagina principale", "Home page") }), el("label", { className: "ask" }, icon("M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0", 17), input),
    nav("/desk"), el("span", { className: "live" }, el("i"), el("time", { textContent: clock(now()) }), el("small", { textContent: "" })));
}

// ---- the list ----
function row({ id, tone = "", title, line, end, sign, go, here, kind }) {
  const t = plated(title, id), r = el("button", { className: `row ${tone}` }, sign ? icon(SIGN[sign], 17) : emblem({ id, title, kind, detail: line || "" }, tone), el("span", {}, el("b", { textContent: t.text }), line ? el("small", { textContent: line }) : ""), t.roads.length ? el("span", { className: "flank" }, shields(t.roads.slice(0, 2), 32), end ? el("em", { textContent: end }) : "") : end ? el("em", { textContent: end }) : "");
  r.dataset.id = id; r.style.setProperty("--tone", TONE[tone] || THING);
  if (here) r.setAttribute("aria-current", "true");
  r.onclick = go;
  return r;
}
const factRow = (f) => row({ id: f.id, kind: f.kind, tone: f.tone, title: f.title, line: short(f.line || "", 90), end: distance(f.km), here: view?.kind === "mark" && (view.id === f.id || Boolean(f.parts?.some((p) => p.id === view.id))), go: () => { open({ kind: "mark", id: f.id, m: f.mark, fact: f }, { move: !f.mark.points }); if (f.mark.points) to(f.mark.points); } });
function boardRow(path) {
  const one = step(path), got = answers.get(path), r = el("button", { className: `line ${got?.tone || ""}` }, el("span", { textContent: one.name }), el("em", { textContent: got ? got.brief : "…" }));
  r.dataset.id = path; r.style.setProperty("--tone", TONE[got?.tone] || "transparent");
  if (same(view, { kind: "step", id: path })) r.setAttribute("aria-current", "true");
  r.onclick = () => open({ kind: "step", id: path }, { move: true });
  return r;
}
function streamRow(x) {
  const t = x.url ? { text: x.title, roads: [] } : plated(x.title, x.mark?.id), r = el(x.url ? "a" : "button", { className: `event ${x.tone === "bad" ? "bad" : ""}` }, el("time", { textContent: clock(x.ts) }), x.url ? "" : emblem({ id: x.mark?.id, title: x.title, kind: x.sign }, x.tone), el("span", {}, el("b", { textContent: t.text }), x.line ? el("small", { textContent: short(x.line, 80) }) : ""), t.roads.length ? shields(t.roads, 30) : "");
  r.dataset.id = `s-${x.ts}-${x.title}`;
  if (x.url) Object.assign(r, { href: x.url, target: "_blank", rel: "noopener noreferrer" });
  else r.onclick = () => (x.mark ? open({ kind: "mark", id: x.mark.id, m: x.mark, fact: known(all, x.mark.id) }, { move: true }) : x.at && open({ kind: "point", id: x.at.join(), at: x.at }, { move: true }));
  return r;
}
function list() {
  const box = $("list"), focus = box.contains(document.activeElement) ? document.activeElement.dataset.id : null, old = box.querySelector(".rows"), at = old && old.dataset.for === String(Boolean(asked)) ? old.scrollTop : 0;
  const body = el("div", { className: "rows" }); body.dataset.for = String(Boolean(asked));
  box.replaceChildren(asked ? el("header", {}, el("h1", { textContent: L("Risultati", "Results") }), el("span", { textContent: asked.said.join(", ") })) : el("header", { className: "two", role: "tablist" }, ...[[false, L("Da guardare", "To look at")], [true, L("Cosa è cambiato", "What has changed")]].map(([on, text]) => { const b = el("button", { role: "tab", ariaSelected: String(diff.on === on), textContent: text }); b.dataset.id = `tab-${on}`; b.onclick = () => { diff.on = on; list(); }; return b; }), away()), body);
  if (asked) results(body); else if (diff.on) body.append(...changesList(diff.doc, { hours: diff.hours, set: compare, go: goChange, find: sitWords })); else front(body);
  body.scrollTop = at;
  if (focus) [...body.querySelectorAll("button")].find((r) => r.dataset.id === focus)?.focus({ preventScroll: true });
}
const away = () => { const b = el("button", { className: "fold", ariaLabel: L("Nascondi gli eventi", "Hide the events"), title: L("Nascondi gli eventi", "Hide the events") }, icon(BACK, 15)); b.onclick = () => { side.events = false; rail(); $("rail").querySelector('[data-id="events"]').focus(); }; return b; };
function front(body) {
  const blind = data.situations?.blind || [], rest = all.length - MOST;
  body.append(...listed().map(factRow));
  if (rest > 0) { const more = el("button", { className: "more", textContent: whole ? L("Mostra solo i primi dieci", "Show only the first ten") : L(rest === 1 ? "Mostra un altro evento" : `Mostra altri ${rest} eventi`, `Show ${rest} more`) }); more.onclick = () => { whole = !whole; list(); paint(); }; body.append(more); }
  if (!all.length) body.append(el("p", { className: "calm", textContent: !turn ? L("Raccolgo i dati…", "Collecting the data…") : moment ? L("In quest’ora la lista era vuota.", "At this hour the list was empty.") : data.events || data.situations ? L("Niente da segnalare intorno a casa, nei dati raccolti.", "Nothing to report around home, in the data collected.") : L("I dati non arrivano. Riprovo tra un minuto.", "The data does not arrive. Trying again in a minute.") }));
  if (moment) { body.append(el("p", { textContent: L("Del passato si conoscono strade, fiumi, terremoti, incendi e situazioni.", "Of the past only roads, rivers, earthquakes, fires and situations are known.") })); return; }
  if (blind.length) body.append(el("p", { textContent: L(`Ora non rispondono: ${blind.map(say.source).join(", ")}. Di loro qui non si sa nulla.`, `Not answering now: ${blind.map(say.source).join(", ")}. Nothing is known here from them.`) }));
  body.append(el("h2", { textContent: L("Ultime 24 ore, in ordine di arrivo", "Last 24 hours, as they came") }), ...stream(data, home, 190, phone.matches ? 8 : 40).map(streamRow));
}

// ---- the question ----
async function search(text, again = false) {
  const before = asked; if (!again) places = null;
  asked = text.trim().length > 1 ? understand(text) : null; found = null;
  if (!asked) { if (before) { list(); paint(); if (!view) frame([], true); } return; }
  showList(); const mine = asked, wanted = SHOWN.filter((l) => asked.layers.has(l.id));
  const marks = Object.fromEntries(await Promise.all(wanted.map(async (l) => [l.id, moment ? [] : things(l, await gather(l.needs), home)])));
  if (asked !== mine) return;
  found = find(asked, all, marks, home); list(); paint();
  if (!again && !view && found.things.length) frame(found.things.slice(0, 40).map((x) => x.mark.at), true);
}
function results(body) {
  if (!found) { body.append(el("p", { textContent: L("Cerco…", "Searching…") })); return; }
  body.append(...found.facts.map(factRow), ...found.steps.map(boardRow));
  if (found.things.length) body.append(el("h2", { textContent: L(found.things.length === 1 ? "Sulla mappa" : `Sulla mappa, ${found.things.length}`, `On the map, ${found.things.length}`) }), ...found.things.slice(0, 40).map(({ mark: m, layer, km: d }) => row({ id: m.id, sign: layer, title: m.title, line: m.detail, end: distance(d), here: same(view, { kind: "mark", id: m.id }), go: () => open({ kind: "mark", id: m.id, m }, { move: true }) })));
  if (!found.facts.length && !found.things.length) body.append(el("p", { className: "calm", textContent: found.steps.length && !asked.rest.length ? L("Nessun evento in lista adesso.", "No event in the list now.") : asked.rest.length ? L(`Niente in corso per “${asked.rest.join(" ")}”, nei dati raccolti.`, `Nothing under way for “${asked.rest.join(" ")}”, in the data collected.`) : L("Niente in questo momento.", "Nothing at the moment.") }));
  if (asked.rest.length) {
    if (places) body.append(el("h2", { textContent: L("Luoghi", "Places") }), ...(places.length ? places.map((p) => { const [name, ...where] = p.name.split(", "); return row({ id: `place-${p.lat},${p.lon}`, sign: "place", title: name, line: where.slice(0, 3).join(", "), go: () => open({ kind: "point", id: `${p.lon},${p.lat}`, at: [p.lon, p.lat], name: p.name }, { move: true }) }); }) : [el("p", { textContent: L("Nessun luogo con questo nome.", "No place with this name.") })]));
    else { const more = el("button", { className: "more", textContent: L(`Cerca il luogo “${asked.rest.join(" ")}”`, `Look for the place “${asked.rest.join(" ")}”`) }); more.onclick = lookUp; body.append(more); }
  }
}
// Names of places are asked to OpenStreetMap only when one wants it, never at each letter.
async function lookUp() {
  const mine = asked; if (!mine) return;
  const got = await fetch(`/api/search?q=${encodeURIComponent(mine.rest.join(" "))}&lang=${LOCALE.slice(0, 2)}`).then((r) => (r.ok ? r.json() : [])).catch(() => []);
  if (asked === mine) { places = got; list(); }
}

// ---- the map ----
// A fact is a framed sign, a thing is a small plain one: what matters is seen first.
function drawing(id) {
  const [form, sign, colour, on] = id.split("|"), canvas = Object.assign(document.createElement("canvas"), { width: 80, height: 80 }), c = canvas.getContext("2d");
  c.scale(2, 2); c.lineJoin = "miter"; c.lineCap = "square";
  const side = 22, from = (40 - side) / 2, fill = on ? "#edf1f3" : "#0b0d0f", ink = on ? "#0b0d0f" : colour;
  if (form === "way") { const shape = new Path2D(SHAPES[sign]); c.lineWidth = 4; c.strokeStyle = "#0b0d0f"; c.stroke(shape); c.fillStyle = on ? "#fff" : colour; c.fill(shape); return c.getImageData(0, 0, 80, 80); }
  if (form === "aim") { // a sight: here one has clicked
    const s = new Path2D("M29 20a9 9 0 1 1-18 0 9 9 0 0 1 18 0M20 5v9M20 26v9M5 20h9M26 20h9"); c.lineCap = "butt"; c.lineWidth = 5; c.strokeStyle = "#0b0d0f"; c.stroke(s); c.lineWidth = 2; c.strokeStyle = colour; c.stroke(s); return c.getImageData(0, 0, 80, 80); }
  if (form === "dot") { c.beginPath(); c.arc(20, 20, 6, 0, 7); c.fillStyle = on ? "#fff" : colour; c.fill(); c.lineWidth = 2; c.strokeStyle = "#0b0d0f"; c.stroke(); return c.getImageData(0, 0, 80, 80); }
  if (form === "fact") { paintTile(c, SIGN[sign], colour === TONE.bad ? "bad" : colour === TONE.mid ? "mid" : "", Boolean(on)); return c.getImageData(0, 0, 80, 80); }
  c.beginPath(); c.roundRect(from, from, side, side, 3); c.fillStyle = fill; c.fill(); c.lineWidth = 1; c.strokeStyle = on ? "#edf1f3" : "#5a666d"; c.stroke();
  const size = side * 0.68; c.translate(20 - size / 2, 20 - size / 2); c.scale(size / 24, size / 24); paintIcon(c, SIGN[sign], ink);
  return c.getImageData(0, 0, 80, 80);
}
const MOVING = ["plane", "heli", "ship"];
function feature(m, image, order, size = 1) {
  if (!map.hasImage(image)) map.addImage(image, drawing(image), { pixelRatio: 2 });
  return { type: "Feature", geometry: { type: "Point", coordinates: m.at }, properties: { id: m.id, icon: image, size, turn: m.turn || 0, moving: MOVING.includes(m.shape) && image.startsWith("way"), label: "", order } };
}
let marks = new Map(), upClose = false, few = {}; // by layer, those that are shown from afar
const closeUp = () => map.getZoom() >= 8.8;
const colour = (tone) => (TONE[tone] || (/^#/.test(tone || "") ? tone : "#8f9ba2"));
function paint() {
  if (!map?.ready) return;
  const here = listed().flatMap((f) => f.parts || [f]), ids = new Set(here.map((f) => f.id)), features = [], runs = [], others = [], doc = view?.kind === "step" ? view.doc : null, chosen = view?.kind === "mark" ? view : null;
  marks = new Map(); tally = new Map();
  const put = (m, sign, toned = false) => {
    if (!m.at || m.shape === "house" || ids.has(m.id) || marks.has(m.id)) return;
    const on = chosen?.id === m.id ? "1" : "", ink = toned && (TONE[m.tone] || /^#/.test(m.tone || "")) ? colour(m.tone) : THING;
    marks.set(m.id, { mark: m }); others.push({ ...m, toned });
    if (m.run) { runs.push(m.run); return; }
    features.push(MOVING.includes(m.shape) ? feature(m, `way|${m.shape}|${ink}|${on}`, 5, 0.85) : m.shape === "arrow" ? feature(m, `way|arrow|${ink}|${on}`, 6 - m.size, m.size * 0.8) : sign && m.shape !== "dot" ? feature(m, `thing|${sign}|${ink}|${on}`, 5) : feature(m, `dot||${ink}|${on}`, 6, toned && ink === THING ? 0.75 : 0.9));
  };
  for (const m of doc?.marks || []) put(m.flag ? { ...m, tone: m.flag } : m, m.media ? "cameras" : /^(?:road|jam)-/.test(m.id) ? iconOf(m) : "", true);
  if (view?.eye) put(view.eye, "cameras");
  for (const x of asked && found ? found.things : []) put(x.mark, ["cameras", "ships"].includes(x.layer) ? x.layer : "");
  for (const layer of moment ? [] : SHOWN.filter((l) => shown.has(l.id) && extra[l.id])) for (const m of extra[layer.id]) {
    const row_ = rowOf(layer.id, m);
    if (!has(row_) || (["storms", "cuts", "quakes", "fires", "probes"].includes(layer.id) && !inside(m.at))) continue;
    tally.set(row_, (tally.get(row_) || 0) + 1);
    if (few[layer.id] && !closeUp() && !few[layer.id].has(m.id)) continue;
    // Fuel: green for the cheap ones; the two prices only from close by, or they would hide the map.
    if (layer.id === "pumps") { put({ ...m, tone: m.tone === "ok" ? "#6fcf97" : m.tone, tag: closeUp() ? m.tag : null, shape: closeUp() ? "square" : "dot" }, "pumps", true); continue; }
    if (layer.id === "probes") { put({ ...m, shape: "square" }, "net", true); continue; }
    put(layer.id === "cuts" && m.tone !== "bad" ? { ...m, tag: null } : m, layer.sign ?? (["cameras", "ships"].includes(layer.id) ? layer.id : ""), layer.sign != null);
  }
  upClose = closeUp(); drawChoice();
  for (const f of here) { marks.set(f.id, { mark: f.mark, fact: f }); features.push(feature(f.mark, `fact|${iconOf({ id: f.id, title: f.title, kind: f.kind, detail: f.line }) || f.kind}|${TONE[f.tone]}|${chosen?.id === f.id ? "1" : ""}`, f.tone === "bad" ? 0 : f.tone === "mid" ? 1 : 2)); }
  let alone = null; // what was opened from a list and is not drawn by itself: it gets its sign and its name
  if (chosen?.m.at && !chosen.m.points && !marks.has(chosen.id)) { marks.set(chosen.id, { mark: chosen.m }); features.push(feature(chosen.m, chosen.m.media ? `thing|cameras|${THING}|1` : `dot||${THING}|1`, 0)); alone = { id: chosen.id, at: chosen.m.at, color: "#edf1f3", tag: { code: short(chosen.m.title, 34), who: "", move: "" } }; }
  if (view?.kind === "point" && !view.home) features.push(feature({ id: "point", at: view.at }, "aim||#ffffff|", 0));
  // No name on the house: it would cover the facts close by.
  features.push({ type: "Feature", geometry: { type: "Point", coordinates: home }, properties: { id: "home", icon: home_(), size: 0.8, turn: 0, moving: false, label: "", order: 9 } });
  drawn = features; map.getSource("marks").setData(fc(features));
  map.getSource("temps").setData(fc(!doc && !moment ? towns() : []));
  // The stretch of road the fact is about. Nothing is drawn to what is only
  // close by: a line would say that one is the cause of the other. Two points alone
  // would be a line across the fields: no road goes like that.
  const lines = [chosen?.m, ...(doc?.marks || [])].filter((m) => m?.path?.length > 2).map((m) => ({ type: "Feature", geometry: { type: "LineString", coordinates: m.path }, properties: { color: m === chosen?.m ? "#edf1f3" : colour(m.tone) } }));
  map.getSource("lines").setData(fc(lines));
  map.getSource("shade").setData(fc((doc?.shade || []).map((f) => ({ ...f, properties: { color: colour(f.properties.tone) } }))));
  underlay(doc); breathe(doc);
  map.running = runs; trains();
  rails(runs.length > 0);
  // Names only under the pointer, the list already has them; but numbers are there to be read.
  // The point one clicked says what it is; the house does when the pointer is on it.
  const own = [{ id: "home", at: home, color: "#edf1f3", tag: null, full: { code: L("Casa", "Home"), who: "", move: "" } }, ...(view?.kind === "point" && !view.home ? [{ id: "point", at: view.at, color: "#edf1f3", tag: { code: L("Punto scelto", "Chosen point"), who: "", move: "" } }] : [])];
  // With a theme open only its marks have a label, those that are also an event of the list among them;
  // with one event open, that one alone. The other marks stay, without words: they are about something else.
  const theme = doc && new Map((doc.marks || []).map((m) => [m.id, m])), inked = (m) => TONE[m.tone] || /^#/.test(m.tone || "");
  const label = (m) => (m.id === view?.eye?.id ? m.tag : theme ? theme.get(m.id)?.tag : chosen ? (m.id === chosen.id && m.toned ? m.tag : null) : m.id.startsWith("temp-") || m.id.startsWith("wind-") || m.toned ? m.tag : null) || null;
  map.tags.set([...own, ...(alone ? [alone] : []), ...[...here.map((f) => f.mark), ...others].map((m) => ({ id: m.id, at: m.at, color: (m.toned || theme?.has(m.id)) && inked(m) ? colour(m.tone) : m.id.startsWith("temp-") && /^#/.test(m.tone) ? m.tone : "#edf1f3", tag: label(m), full: { code: short(m.title, 46), who: short(m.detail || "", 60), move: "" } }))]);
}
// Under the marks: the picture of the step that is open, or the fog and the rain of the last hour, moving.
function underlay(doc) {
  const p = doc?.picture || null, free = !p && !moment && !doc && !ground?.on, rain = free && has("rain") && loop.frames.length, mist = (free && fog?.picture?.frames?.at(-1)) || null;
  if (map.mist !== (mist?.url || "")) { map.mist = mist?.url || ""; map.getSource("mist").updateImage(mist ? { url: mist.url, coordinates: fog.picture.corners } : BLANK); map.setPaintProperty("mist", "raster-opacity", mist ? fog.picture.opacity : 0); }
  const shot = p?.frames?.at(-1) || (rain ? loop.frames[loop.at % loop.frames.length] : null), url = shot?.url || "";
  if (map.shot !== url) { map.shot = url; map.getSource("picture").updateImage(shot ? { url, coordinates: p?.corners || loop.corners } : BLANK); }
  map.setPaintProperty("picture", "raster-opacity", p ? p.opacity : rain ? 0.72 : 0);
  const note = $("rain"); note.hidden = !rain; if (rain) note.textContent = L(`Radar della pioggia, ${clock(shot.ts)}`, `Rain radar, ${clock(shot.ts)}`);
}
// The wind of this hour, as the model of ItaliaMeteo has it: grains that move, and colours for its
// strength. Over the rain or a picture the colours would only confuse: there, the grains alone.
let air = null;
async function breathe(doc) {
  const note = $("breeze"), want = has("wind") && !moment && !doc, plain = !ground?.on && !(has("rain") && loop.frames.length);
  if (!want) { if (air?.ts) { air.ts = 0; air.sheet.hide(); } note.hidden = true; return; }
  air ||= { sheet: windOn(map, map.getStyle().layers[map.getStyle().layers.findIndex((l) => l.id === "picture") + 1].id), ts: 0, read: 0 };
  const colours = () => { if (map.getLayer("breeze")) map.setPaintProperty("breeze", "raster-opacity", plain ? 0.75 : 0); };
  if (!air.ts || Date.now() - air.read > 300_000) {
    air.read = Date.now(); air.ts ||= -1;
    const ts = await air.sheet.show().catch((error) => { console.warn(error); return null; });
    if (ts === undefined) return;
    if (ts) air.ts = ts; else { air.ts = 0; note.hidden = false; note.replaceChildren(L("Vento: la previsione non risponde", "Wind: the forecast does not answer")); return; }
    if (!has("wind") || moment) { air.ts = 0; air.sheet.hide(); return; }
  }
  if (air.ts < 0) return;
  colours(); note.hidden = false;
  const bar = el("i"); bar.style.background = gradient;
  note.replaceChildren(el("b", { textContent: L(`Vento previsto per le ${clock(air.ts)}`, `Wind expected at ${clock(air.ts)}`) }), plain ? el("span", {}, "0", bar, "120 km/h") : el("span", { textContent: ground?.on ? L("senza colori sopra una foto", "no colours over a picture") : L("i colori compaiono spegnendo la pioggia", "turn the rain off to see its colours") }), el("small", { textContent: L("Modello ICON-2I, ItaliaMeteo", "Model ICON-2I, ItaliaMeteo") }));
}
// The towns: temperature, wind, or both. Where a station is close, its own measure is drawn instead.
const towns = () => (extra.cities?.features || []).flatMap((f) => {
  const at = f.geometry?.coordinates, p = f.properties, near = (id) => (extra[id] || []).some((m) => km(m.at, at) < 25); if (!at || !inside(at) || Date.now() / 1000 - p.ts > 3 * 3600) return [];
  const t = has("temps") && p.temp != null && !(has("stations") && near("stations")) ? `${Math.round(p.temp)}°`.replace("-", "−") : "", w = has("gusts") && p.wind != null && !near("wind") ? `${Math.round(p.wind)} km/h` : "";
  return t || w ? [{ type: "Feature", geometry: f.geometry, properties: { text: [t, w].filter(Boolean).join("\n"), color: w && p.wind >= 50 ? (p.wind >= 75 ? TONE.bad : TONE.mid) : t ? warmth(p.temp) : "#edf1f3" } }] : [];
});
const warmth = (t) => (t <= 0 ? "#8fb4ff" : t <= 10 ? "#7fd6ea" : t <= 20 ? "#7bdc9e" : t <= 30 ? "#ffc55c" : "#ff7a66");
const home_ = () => { const id = `way|house|${THING}|`; if (!map.hasImage(id)) map.addImage(id, drawing(id), { pixelRatio: 2 }); return id; };
const short = (text, n) => (text.length > n ? `${text.slice(0, n).replace(/[\s,.;:]+\S*$/, "")}…` : text);
// Here a colour says only how serious something is: a train on time has none.
const trains = () => map.getSource("trains").setData(fc(map.running.flatMap(({ train, ways }) => trainFeatures(train, ways, now(), map.getZoom()).map((f) => ({ ...f, properties: { ...f.properties, color: TONE[lateTone(train.late)] || "#8f9ba2" } })))));
let railways = null;
function rails(on) {
  if (on) railways ||= fetch("/api/rails?20261227").then((r) => r.json()).then((f) => map.getSource("rails").setData(f)).catch(() => { railways = null; });
  for (const id of ["rails-edge", "rails", "rails-ties"]) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
}
function frame(more = [], slow = false) { // the whole north-west; what was searched, when something was
  if (!map?.ready) return;
  if (!more.length) { // never so far that the trains are no longer drawn
    const view_ = map.cameraForBounds(NORTH_WEST, { padding: phone.matches ? 6 : { top: 46, left: 10, right: 10, bottom: 10 } });
    map.easeTo({ ...view_, zoom: Math.max(6.55, view_.zoom), duration: slow && !calm.matches ? 700 : 0 }); return; }
  if (!map?.ready) return;
  const points = [home, ...more, ...listed().filter((f) => f.km <= 70).map((f) => f.at)], side = (k, f) => f(...points.map((p) => p[k])), least = [0.45, 0.3];
  const low = [0, 1].map((k) => Math.min(side(k, Math.min), home[k] - least[k])), high = [0, 1].map((k) => Math.max(side(k, Math.max), home[k] + least[k]));
  map.fitBounds([low, high], { padding: phone.matches ? 30 : { top: 50, left: 60, right: 60, bottom: 90 }, duration: slow && !calm.matches ? 700 : 0 });
}
async function openMap(tiles) {
  map = new maplibregl.Map({ container: "map", style: style(tiles), center: home, zoom: 8.2, attributionControl: false, dragRotate: false, pitchWithRotate: false, pixelRatio: Math.min(devicePixelRatio, 2) });
  map.source = tiles; map.getCanvas().setAttribute("aria-label", L("Mappa", "Map"));
  map.touchZoomRotate.disableRotation();
  map.on("error", (e) => console.warn(e.error?.message));
  await new Promise((done) => (map.isStyleLoaded() ? done() : map.once("load", done)));
  look(map, "plain", "desk");
  for (const [id, colour] of [["rails-edge", "#0b0d0f"], ["rails", "#6b777e"], ["rails-ties", "#1d2226"]]) map.setPaintProperty(id, "line-color", colour);
  map.setPaintProperty("rails", "line-width", ["interpolate", ["linear"], ["zoom"], 6, 1, 12, 3]); map.setPaintProperty("rails-ties", "line-width", ["interpolate", ["linear"], ["zoom"], 6, 0.5, 12, 1.8]);
  for (const id of ["labels"]) map.setPaintProperty(id, "text-halo-color", "#0b0d0f");
  map.tags = tagsOn(map, () => ["rain", "breeze", "stamp"].flatMap((id) => { const n = $(id); if (!n || n.hidden) return []; const r = n.getBoundingClientRect(), m = $("map").getBoundingClientRect(); return [[r.left - m.left, r.top - m.top, r.right - m.left, r.bottom - m.top]]; }), "rgb(11 13 15 / .95)");
  const LAYERS = { layers: ["marks", "moving"] }, under = (p, r) => map.queryRenderedFeatures([[p.x - r, p.y - r], [p.x + r, p.y + r]], LAYERS).map((f) => ({ id: f.properties.id, d: Math.hypot(map.project(f.geometry.coordinates).x - p.x, map.project(f.geometry.coordinates).y - p.y) - (marks.get(f.properties.id)?.fact ? 6 : ["home", "point"].includes(f.properties.id) ? -6 : 0) })).sort((a, b) => a.d - b.d)[0]?.id;
  map.on("click", (e) => { const id = under(e.point, 12) || map.tags.find(e.point); if (id === "point") { open(null); return; } if (id === "home") { open({ kind: "point", id: "home", at: home, home: true }); return; } const hit = marks.get(id) || nearTrain(e.point), at = [e.lngLat.lng, e.lngLat.lat]; open(hit ? { kind: "mark", id: hit.mark.id, m: hit.mark, fact: hit.fact } : { kind: "point", id: at.join(), at }); });
  map.on("mousemove", (e) => { const id = under(e.point, 8) || nearTrain(e.point)?.mark.id || null; map.tags.point(id); map.getCanvas().style.cursor = id ? "pointer" : "crosshair"; });
  map.on("mouseout", () => { map.tags.point(null); });
  map.on("zoomend", () => { if (map.running?.length) trains(); });
  new ResizeObserver(() => map.resize()).observe($("map"));
  map.addSource("mist", { type: "image", ...BLANK }); map.addLayer({ id: "mist", type: "raster", source: "mist", paint: { "raster-opacity": 0, "raster-fade-duration": 0 } }, "picture");
  map.addSource("temps", { type: "geojson", data: fc([]) });
  map.addLayer({ id: "temps", type: "symbol", source: "temps", layout: { "text-field": ["get", "text"], "text-font": ["Noto Sans Bold"], "text-size": 15, "text-offset": [0, 1.25], "text-allow-overlap": true, "text-ignore-placement": true }, paint: { "text-color": ["get", "color"], "text-halo-color": "#0b0d0f", "text-halo-width": 1.8 } }, "marks");
  map.on("zoomend", () => { if (Object.keys(few).length && closeUp() !== upClose) paint(); });
  map.ready = true;
}
// A train is a line, not a mark: the one whose head is under the pointer.
const nearTrain = (p) => [...marks.values()].filter((x) => x.mark.run).map((x) => ({ x, q: map.project(x.mark.at) })).map(({ x, q }) => ({ x, d: Math.hypot(q.x - p.x, q.y - p.y) })).filter((o) => o.d < 16).sort((a, b) => a.d - b.d)[0]?.x;

// ---- the card ----
function open(next, { move = false, back = false } = {}) {
  if (next && view && !back && !same(next, view) && !move) trail.push(view); // from the list one starts again
  if (!next || (move && !back)) trail = [];
  const was = $("card").hidden, again = same(next, view), wide = !next && view?.kind === "step";
  view = next && again ? { ...view, ...next } : next;
  $("card").hidden = !view; document.body.classList.toggle("open", Boolean(view)); for (const b of $("panels").children) { if (view?.kind === "step" && b.dataset.id === view.id) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); }
  if (!view) $("card").replaceChildren(); else if (!again) { $("card").scrollTop = 0; ({ mark: markCard, point: pointCard, step: stepCard })[view.kind](view); } else if (view.kind === "step") stepCard(view);
  if (was !== $("card").hidden) map?.resize();
  list(); paint();
  const at = view?.m?.at || view?.at;
  if (wide) frame([], true); // a step may have shown the whole of Europe
  const far = view?.kind === "point" && map?.ready && map.getZoom() < 7; // from so far away a click says little
  if (at && (move || far) && map?.ready) map.easeTo({ center: at, zoom: Math.max(map.getZoom(), far && !move ? 8.5 : view.kind === "point" ? 11 : 9.2), duration: calm.matches ? 0 : 700 });
}
const still = (one) => () => view === one || same(view, one);
function sheet(one, title, ...inside) {
  const close = el("button", { className: "close", ariaLabel: L("Chiudi", "Close") }, icon(CLOSE, 18)), id = one.id;
  close.onclick = () => { open(null); $("list").querySelector(`[data-id="${CSS.escape(id)}"]`)?.focus(); };
  const t = plated(title, one.kind === "mark" ? one.id : ""), before = trail.at(-1), back = before ? el("button", { className: "before" }, icon(BACK, 15), before.m?.title || (before.kind === "step" ? step(before.id).name : before.home ? L("A casa", "At home") : L("Punto scelto", "Chosen point"))) : "";
  if (back) back.onclick = () => open(trail.pop(), { back: true });
  $("card").replaceChildren(back, el("div", { className: "title" }, t.roads.length ? shields(t.roads, 46) : "", el("h2", {}, t.text, GOES[t.roads[0]] && t.text !== GOES[t.roads[0]] ? el("small", { textContent: GOES[t.roads[0]] }) : ""), close), ...inside);
}
const link = (sign, title, line, go, id) => { const t = plated(title, id), which = iconOf({ id, title: sign === "cameras" ? "" : title, kind: sign }), b = el("button", { className: "tie" }, icon(SIGN[sign === "cameras" ? sign : which] || SIGN[sign], 19), el("span", {}, el("b", { textContent: t.text }), line ? el("small", { textContent: line }) : ""), t.roads.length ? shields(t.roads, 30) : ""); b.onclick = go; if (id) { b.onmouseenter = b.onfocus = () => map?.tags?.point(id); b.onmouseleave = b.onblur = () => map?.tags?.point(null); } return b; }; // the row under the pointer shows its name on the map

function markCard(one) {
  // First what is known of the thing itself, in one box; then what is around it; then the proofs. Of a
  // camera one wants to see the picture before anything else.
  const { m, fact } = one, near = el("div", { className: "near" }), { picture, box, rest } = content(m, (s) => open({ kind: "mark", id: s.id || s.title, m: { at: m.at, ...s } }), true);
  one.past = el("p", { className: "less past" });
  const first = m.told ?? m.detail, told = first ? el("p", { textContent: first }) : "", reason = fact && !moment ? el("p", { className: "less", textContent: why(fact) }) : "";
  sheet(one, m.title, picture, el("section", { className: "digest" }, told, ...box, reason, one.past), near, ...rest);
  enrich(m, $("card"), still(one));
  if (m.at && !moment) neighbours(one, m.at, near, fact || null).catch((error) => console.warn(error));
}
function pointCard(one) {
  const near = el("div", { className: "near" }), name = el("p", { textContent: one.name || L("Cerco il nome del posto…", "Looking for the name of the place…") });
  sheet(one, one.home ? L("A casa", "At home") : L("Punto scelto", "Chosen point"), one.home ? "" : name, near);
  if (!one.name && !one.home) fetch(`/api/place?lat=${one.at[1].toFixed(5)}&lon=${one.at[0].toFixed(5)}&lang=${LOCALE.slice(0, 2)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((d) => { one.name = d?.name || `${one.at[1].toFixed(4)}, ${one.at[0].toFixed(4)}`; name.textContent = one.name; });
  if (!moment) neighbours(one, one.at, near, null).catch((error) => console.warn(error));
}
// The list of the cameras reaches 80 km from home: for a place further away it is made around it.
function camerasBy(d, at) {
  const far = km(home, at);
  return far < 60 ? things(SHOWN[0], d, home) : things(SHOWN[0], d, at).map((m) => ({ ...m, detail: L(`a ${Math.round(km(home, m.at))} km da casa`, `${Math.round(km(home, m.at))} km from home`) }));
}
// What is close to a point: the picture of the camera that looks at it, the weather, the other facts
// and what had already happened there.
async function neighbours(one, at, box, fact) {
  const eyes = SHOWN[0], own = Boolean(one.m?.media), ask = fact && fetch(`/api/past?lat=${at[1].toFixed(4)}&lon=${at[0].toFixed(4)}&kind=${fact.kind}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const [seen, air, before] = await Promise.all([gather(eyes.needs).then((d) => camerasBy(d, at)), gather(NEEDS_AROUND), ask]);
  if (!still(one)()) return;
  const views = cameras(seen.filter((c) => c.id !== one.id), at, fact?.kind === "road" ? one.m.title : ""), [first, ...more] = views, close = others(all.filter((f) => !f.parts?.some((p) => p.id === one.id)), at, one.id), measured = weather(air, at, now());
  const go = (m, f) => () => open({ kind: "mark", id: m.id, m, fact: f });
  const late = one.m?.run ? [] : things(SHOWN[1], await gather(["running"]), home).filter((m) => m.run?.train.late >= 5 && !all.some((f) => f.id === m.id)).map((m) => ({ m, d: others([{ id: m.id, at: m.at }], at, "", 12)[0]?.d })).filter((x) => x.d != null).sort((a, b) => a.d - b.d).slice(0, 2);
  if (!still(one)()) return;
  one.eye = !own && first ? { ...first.m, tag: { code: L("Telecamera", "Camera"), who: "", move: "" } } : null; // the one in the card, to find it on the map
  // The weather comes before the camera when it may be the cause.
  const sky = measured.length ? el("div", {}, el("h3", { textContent: L("Il tempo lì vicino", "The weather near there") }), el("dl", {}, ...measured.flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]))) : "", first_ = one.m?.sky;
  // Of the others the distance from here is told, not that from home, which their own line has.
  const line = (f) => short((f.line || "").split(". ").filter((x) => !/^(?:Confermata|Probabile|Da confermare|Confirmed|Likely|To be confirmed)\.?$/.test(x)).join(". ").replace(/(?:^|, )(?:a (?:meno di )?\d+ km|(?:under )?\d+ km away)(?=,|\.|$)/gi, "").replace(/^[,. ]+|[. ]+$/g, ""), 70);
  if (before && one.past) one.past.textContent = already(before, fact.kind, now(), fact.mark.since || null);
  box.replaceChildren(...[
    first_ ? sky : "",
    !own && first ? el("div", { className: "eye" }, el("h3", { textContent: L("La telecamera più vicina", "The nearest camera") }), media(first.m.media), el("p", { className: "less", textContent: `${first.m.title}, ${apart(first.d)}` })) : "",
first_ ? "" : sky,
    close.length || more.length || late.length || (own && first) ? el("h3", { textContent: L("Lì vicino", "Close by") }) : "",
    ...close.map(({ f, d }) => link(f.kind, f.title, `${line(f) ? `${upper(line(f))}. ` : ""}${apart(d).replace(/^./, (c) => c.toUpperCase())}`, go(f.mark, f), f.id)),
    ...late.map(({ m, d }) => link("train", m.title, `${short(m.detail, 70)}. ${apart(d).replace(/^./, (c) => c.toUpperCase())}`, go(m))),
    ...(own && first ? views : more).map(({ m, d }) => link("cameras", m.title, apart(d), go(m))),
  ].filter(Boolean));
  paint();
}
// One of the lines of the board, whole: what it says, its marks on the map, its charts.
const list_ = (doc) => doc?.features || [];
function stepCard(one) {
  const s = step(one.id), fill = (got) => {
    const { doc } = one.answer = got; one.doc = doc;
    if (!doc) { sheet(one, s.name, el("p", { textContent: L("Nessun dato in questo momento.", "No data at the moment.") })); return; }
    if (one.id === "water/rain" && !moment) {
      // The weather of home has a card of its own; the rain of the radar and the lightning stay in it.
      const risks = (answers.get("water/week")?.doc?.items || []).filter((m) => ["bad", "mid"].includes(m.tone)), live = [...risks, ...doc.items].filter((m) => !/^−?\d+(?:[.,]\d)?°/.test(m.title));
      Promise.all([gather(["week", "station"]), gather(NEEDS_AROUND)]).then(([d, air]) => {
        if (!still(one)()) return;
        const own = homeWeather(d, { live, nearby: list_(d.station).length ? [] : weather(air, home, now()) }), open_ = $("card").querySelector("details")?.open; if (!own) { plainly(); return; }
        sheet(one, L("Meteo a casa", "Weather at home"), ...own); if (open_) $("card").querySelector("details").open = true; paint();
      }).catch((error) => { console.warn(error); plainly(); });
      if (!$("card").querySelector(".sky-now")) sheet(one, L("Meteo a casa", "Weather at home"), el("p", { textContent: L("Carico…", "Loading…") }));
      return;
    }
    if (doc.ways?.length && !moment) { roadsCard(one, s, doc); return; }
    plainly();
    function plainly() {
    let group = "";
    const items = doc.items.flatMap((m) => {
      const more = m.at || m.rows?.length || m.media || m.board || m.stories, t = plated(m.title, m.id), inside = [emblem({ ...m, id: m.id || "" }), el("span", {}, el("b", { textContent: t.text }), m.detail ? el("small", { textContent: m.detail }) : ""), t.roads.length ? shields(t.roads, 32) : "", m.end ? el("em", { textContent: m.end }) : ""], r = el(more ? "button" : "div", { className: `row ${m.tone || ""}` }, ...inside);
      r.style.setProperty("--tone", m.flag || TONE[m.tone] || "#56626a"); if (m.flag) r.classList.add("flag");
      if (more) r.onclick = () => open({ kind: "mark", id: m.id || m.title, m: { id: m.id || m.title, ...m }, fact: known(all, m.id) });
      if (!m.group || m.group === group) return [r];
      group = m.group; const h = el("h3", { className: "band" }, m.flag ? el("i") : "", group); h.style.setProperty("--tone", m.flag); return [h, r];
    });
    sheet(one, s.name, got.brief && got.brief !== s.name ? el("p", { className: "brief", textContent: got.brief.replace(/^./, (c) => c.toUpperCase()) }) : "", items.length ? el("div", { className: "items" }, ...items) : doc.empty ? el("p", { textContent: doc.empty }) : "", ...(doc.charts || []).filter(Boolean),
      doc.legend?.length ? el("p", { className: "legend" }, ...doc.legend.filter(([t]) => TONE[t] || /^#/.test(t)).map(([t, text]) => { const k = el("span", {}, el("i"), text); k.style.setProperty("--tone", colour(t)); return k; })) : "", doc.more ? el("p", { className: "note", textContent: doc.more }) : "");
    paint();
    }
  };
  const known = one.answer || answers.get(one.id);
  if (known && !moment) fill(known); else if (!known) sheet(one, s.name, el("p", { textContent: L("Carico…", "Loading…") }));
  // The queues of TomTom are counted: they are asked for only here, when one opens the roads.
  gather(s.needs).then((d) => { if (!still(one)() || moment) return; const first = !one.framed, got = answer(s, { ...d, wide: 170, roads: data.roads }, home); one = view; one.framed = true; if (!/jams|trips/.test(s.needs.join())) answers.set(one.id, got); if (document.activeElement?.closest("#card .items, #card .way-box") || document.querySelector("#card video")) return; fill(got); const w = one.way && got.doc?.ways?.find((x) => x.name === one.way); if (first && w) to(w.told.map((m) => m.at)); else if (first && got.doc?.frame?.length > 1) to(got.doc.frame); else if (first) lookAt(s, d); });
}
// The roads: first each motorway with its sign and how it is; its notices open under it, and the map
// goes there. One at a time, or the list would be as long as before.
function roadsCard(one, s, doc) {
  const ill = doc.ways.filter((w) => w.told.length), well = doc.ways.filter((w) => !w.told.length), entry = (m, title) => row({ id: m.id, tone: m.tone, title, line: m.detail, end: m.since ? clock(m.since) : "", here: false, go: () => open({ kind: "mark", id: m.id, m, fact: known(all, m.id) }) });
  const ways = ill.map((w) => {
    const box = el("details", { className: `way-box ${w.tone}` }, el("summary", {}, shield(w.name, 44), el("span", {}, el("b", { textContent: GOES[w.name] || w.name }), el("small", { textContent: w.sum })), w.late ? el("em", { textContent: `+${w.late} min` }) : ""));
    const show = (move) => { if (box.children.length < 2) box.append(...w.told.map((m) => entry(m, m.brief))); if (move) to(w.told.map((m) => m.at)); };
    if (one.way === w.name) { box.open = true; show(false); }
    box.ontoggle = () => { if (!box.open) { if (one.way === w.name) one.way = null; return; } if (one.way === w.name && box.children.length > 1 && box.dataset.seen) return; box.dataset.seen = "1"; one.way = w.name; for (const o of $("card").querySelectorAll(".way-box[open]")) if (o !== box) o.open = false; show(true); };
    return box;
  });
  const bad = ill.filter((w) => w.tone).length;
  sheet(one, s.name, el("p", { className: "brief", textContent: bad ? L(`${bad} ${bad === 1 ? "autostrada con problemi" : "autostrade con problemi"}`, `${bad} ${bad === 1 ? "motorway" : "motorways"} in trouble`) : L("Nessun problema serio in autostrada", "No serious trouble on the motorways") }), el("div", { className: "items" }, ...ways),
    well.length ? el("div", { className: "well" }, el("h3", { textContent: L("Senza problemi", "No trouble") }), ...well.map((w) => shield(w.name, 34))) : "",
    doc.others?.length ? el("h3", { textContent: L("Altre strade", "Other roads") }) : "", doc.others?.length ? el("div", { className: "items" }, ...doc.others.map((m) => entry(m, m.title))) : "", doc.more ? el("p", { className: "note", textContent: doc.more }) : "");
  paint();
}
function to(points) {
  if (!map?.ready || !points.length) return;
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
  map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: phone.matches ? 30 : { top: 70, left: 70, right: 70, bottom: 90 }, duration: calm.matches ? 0 : 700, maxZoom: 10.5 });
}
function lookAt(s, d) {
  if (!map?.ready || !s.view) return;
  try { const box = s.view(d, home); if (box) map.fitBounds(box, { padding: { top: 40, left: 40, right: 40, bottom: phone.matches ? 30 : 90 }, duration: calm.matches ? 0 : 700, maxZoom: 10 }); } catch (error) { console.warn(error); }
}

// ---- the columns on the left ----
function rail() {
  const root = document.documentElement; root.classList.toggle("no-list", !side.events); root.classList.toggle("drawn", Boolean(side.drawer));
  const one = (id, name, on, go, note = "") => { let b = $("rail").querySelector(`[data-id="${id}"]`); if (!b) { b = el("button", {}, icon(SIGN[id], 21), el("span", { textContent: name }), el("small")); b.dataset.id = id; $("rail").append(b); } b.setAttribute("aria-pressed", String(on)); b.title = on ? L(`Nascondi: ${name}`, `Hide: ${name}`) : L(`Apri: ${name}`, `Open: ${name}`); b.querySelector("small").textContent = note; b.onclick = go; };
  one("events", L("Eventi", "Events"), side.events && !(side.drawer && narrow.matches), () => { if (side.events && side.drawer && narrow.matches) side.drawer = ""; else side.events = !side.events; rail(); }, all.length ? String(all.length) : "");
  one("show", L("Mostra", "Show"), side.drawer === "show", () => pull("show"), moment ? "" : L(`${chosen_.size} di ${ROWS.length}`, `${chosen_.size} of ${ROWS.length}`));
  one("ground", L("Sfondo", "Background"), side.drawer === "ground", () => pull("ground"));
  $("drawer").hidden = !side.drawer; $("choice").hidden = side.drawer !== "show"; $("ways").hidden = side.drawer !== "ground";
  $("drawer").querySelector("h2").textContent = side.drawer === "ground" ? L("Sfondo della mappa", "Background of the map") : L("Mostra sulla mappa", "Show on the map");
  keep("chainhome-side", side); if (!phone.matches) ground?.fold(side.drawer !== "ground"); // the window of the picture goes with its column
}
const narrow = matchMedia("(max-width: 1480px)"); // there the drawer lies over the events
const pull = (id) => { side.drawer = side.drawer === id ? "" : id; rail(); };
// What is asked or opened in the list has to be seen.
const showList = () => { if (side.events && !(side.drawer && narrow.matches)) return; side.events = true; if (narrow.matches) side.drawer = ""; rail(); };
function columns() {
  const shut = el("button", { className: "close", ariaLabel: L("Chiudi", "Close") }, icon(CLOSE, 17)); shut.onclick = () => { const id = side.drawer; pull(id); $("rail").querySelector(`[data-id="${id}"]`).focus(); };
  $("drawer").querySelector("header").replaceChildren(el("h2"), shut); $("rail").setAttribute("aria-label", L("Colonne della pagina", "Columns of the page"));
  drawChoice = choice($("choice"), { signs: SIGNS, on: () => chosen_, past: () => Boolean(moment), count: (id) => (["rain", "temps", "wind"].includes(id) ? "" : extra[ROWS.find((r) => r.id === id).of] ? String(tally.get(id) || 0) : "…"),
    set: (ids) => { chosen_ = clean(ids); shown = layersOf(chosen_); keep("chainhome-map", [...chosen_]); if (view?.kind === "step") open(null); rail(); paint(); drawChoice(); fill().catch((error) => console.warn(error)); } });
  if (phone.matches) side.drawer = "";
  rail(); narrow.addEventListener("change", rail);
}
const flying = (docs, at) => Object.fromEntries(Object.entries(docs).map(([k, doc]) => [k, ["planes", "military", "airliners"].includes(k) && doc?.features ? { ...doc, features: doc.features.map((f) => (f.geometry ? { ...f, geometry: { ...f.geometry, coordinates: glide(f.geometry.coordinates, f.properties, at) } } : f)) } : doc]));
// How far apart, in km, the things of a layer are when the whole region is in sight, and within how
// many km of home all of them are drawn anyway.
const FAR = { stations: [17, 25], wind: [17, 25], cameras: [14, 12], probes: [12, 25], rivers: [14, 30], pumps: [5, 0] };
let filling = 0;
async function fill() {
  let mist = null;
  const go = ++filling, on = SHOWN.filter((l) => shown.has(l.id)), made = {};
  await Promise.all([...on.map(async (l) => { const got = await gather(l.needs); made[l.id] = things(l, l.id === "planes" ? flying(got, Date.now() / 1000) : { ...got, wide: 170 }, home); if (l.id === "trains") extra.running = got; if (l.id === "planes") extra.flights = got; }),
    has("temps") || has("gusts") ? load("cities").then((doc) => { extra.cities = doc; }) : null,
    has("rain") ? load("radar").then((doc) => { loop = doc?.active && doc.frames.length && Date.now() / 1000 - doc.frames.at(-1).ts < 1800 ? { frames: doc.frames.slice(-12), corners: doc.corners, at: Math.min(doc.frames.length, 12) - 1, rest: 0 } : { frames: [], at: 0 }; for (const f of loop.frames) new Image().src = f.url; }) : null,
    has("fogs") ? gather(step("travel/fog").needs).then((d) => { mist = answer(step("travel/fog"), d, home).doc; }) : null].filter(Boolean));
  if (go !== filling) return;
  fog = mist;
  for (const l of SHOWN) if (made[l.id]) extra[l.id] = made[l.id]; else delete extra[l.id];
  few = Object.fromEntries(Object.entries(FAR).filter(([id]) => extra[id]).map(([id, [apart, all]]) => [id, sparse(extra[id], home, apart, all)]));
  paint();
}
// ---- what lies under the marks ----
const ROADS = ["street", "minor", "main", "motor", "rail"], MARKS = new Set(["marks", "moving", "temps", "trains", "rails", "lines", "rings", "chosen", "shade", "breeze"]);
let ground = null;
const makeGround = () => background({ library: maplibregl, map: () => (map?.ready ? map : null), style: () => style(map.source), dress: (m) => look(m, "plain", "desk"), load: () => load("space"), key: "chainhome-ground", above: "picture", roads: ROADS, marks: (l) => MARKS.has(l.source),
  nodes: { ways: $("ways"), stamp: $("stamp"), before: $("before") }, small: phone, calm, wide: () => frame([], true), opened: () => { if (!phone.matches && side.drawer !== "ground") pull("ground"); }, closed: () => { if (!phone.matches && side.drawer === "ground") pull("ground"); }, picked: () => { if (phone.matches && side.drawer === "ground") pull("ground"); }, changed: () => { const doc = view?.kind === "step" ? view.doc : null; underlay(doc); breathe(doc); } });

// The rain of the last hour goes round, and rests on the newest picture.
function rainfall() {
  if (loop.frames.length < 2 || !map?.ready || map.isMoving() || moment || calm.matches) return;
  if (loop.at === loop.frames.length - 1 && loop.rest++ < 5) return;
  loop.rest = 0; loop.at = (loop.at + 1) % loop.frames.length;
  underlay(view?.kind === "step" ? view.doc : null);
}
// Aircraft go on along their way between two readings.
function fly() {
  if (!shown.has("planes") || !extra.flights || !map?.ready || map.isMoving() || moment) return;
  const fresh = new Map(things(SHOWN.find((l) => l.id === "planes"), flying(extra.flights, Date.now() / 1000), home).map((m) => [m.id, m])); let moved = false;
  for (const f of drawn) { const m = fresh.get(f.properties.id); if (m) { f.geometry = { type: "Point", coordinates: m.at }; moved = true; const k = marks.get(m.id); if (k) k.mark = { ...k.mark, at: m.at }; } }
  if (moved) map.getSource("marks").setData(fc(drawn));
}

// The board: read after the facts, and again every five minutes.
const QUOTA = new Set(["jams", "trips"]);
async function board() {
  for (const path of PANELS) {
    const s = step(path), got = { ...await gather([...s.needs.filter((k) => !QUOTA.has(k)), ...more(path)]), wide: 170, roads: data.roads }, ill = s.sources.map((n) => status?.sources.find((x) => x.name === n)).filter(Boolean), down = ill.length && ill.every((x) => !["ok", "late"].includes(x.state) || x.enabled === false);
    const full = answer(s, got, home);
    answers.set(path, down ? { ...full, tone: "", brief: L("fonte ferma", "source stopped") } : full);
    faces.set(path, { said: said(path, got, home, full), down });
    const old = $("panels").querySelector(`[data-id="${path}"]`); if (old) { const focus = document.activeElement === old, fresh = face(path); old.replaceWith(fresh); if (focus) fresh.focus({ preventScroll: true }); }
  }
  if (!document.activeElement?.closest("#panels")) wallOfPanels();
}
const faces = new Map();
const face = (path) => panel(path, step(path).name, faces.get(path)?.said, { stopped: faces.get(path)?.down, here: same(view, { kind: "step", id: path }), go: (e) => { const way = e.target.closest?.("[data-way]")?.dataset.way; open({ kind: "step", id: path, way }, { move: true }); } });
// A tile with nothing to say is left out: its source may be off, or want a key.
const wallOfPanels = () => $("panels").replaceChildren(diffTile(), el("p", { className: "then", textContent: L("I riquadri e le telecamere restano su adesso", "The tiles and the cameras stay on now") }), ...PANELS.filter((path) => !faces.get(path)?.said?.mute).map(face));

// ---- the cameras ----
let gallery = null;
const makeGallery = () => eyes({ grid: $("eyes"), strip: $("wall"), home, cameras: async () => things(SHOWN[0], { ...await gather(SHOWN[0].needs), wide: 170 }, home), facts: () => (moment ? [] : all), bounds: () => (map?.ready ? map.getBounds().toArray() : null), open: (m) => open({ kind: "mark", id: m.id, m }, { move: true }), toggled: (on) => document.body.classList.toggle("eyes", on) });
const wall = () => (moment ? null : gallery.refresh());

// ---- what has changed ----
const diff = { hours: kept("chainhome-hours", 3), doc: null, on: false };
const sitWords = (o) => { const s = [...(data.situations?.open || []), ...(data.situations?.recent || data.situations?.closed || [])].find((x) => x.id === o.id); return s ? [say.title(s), ""] : null; };
async function compare(hours = diff.hours) {
  if (hours !== diff.hours) { diff.hours = hours; diff.doc = null; keep("chainhome-hours", hours); drawDiff(); }
  const doc = await fetch(`/api/changes?hours=${hours}`, { signal: AbortSignal.timeout(20_000) }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (hours === diff.hours && doc) { diff.doc = doc; drawDiff(); }
}
const diffTile = () => changesTile(diff.doc, { hours: diff.hours, set: compare, go: goChange, find: sitWords, open: () => { diff.on = !diff.on; showList(); list(); if (phone.matches) $("list").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth" }); } });
function drawDiff() { const old = $("panels").querySelector(".changed"); if (old) old.replaceWith(diffTile()); if (diff.on && !asked) list(); }
const OPENS = { trains: "travel/trains", air: "land/air", alert: "water/alerts", line: "internet/line", service: "internet/online" };
const goChange = async (at, o) => {
  if (OPENS[o.what]) { open({ kind: "step", id: OPENS[o.what] }, { move: true }); return; }
  if (!at) return;
  const show = (m, fact) => open({ kind: "mark", id: m.id, m, fact }, { move: true });
  if (o.what === "river") { const one = answer(step("water/rivers"), { ...await gather(["stations"]), wide: 170 }, home).doc?.marks.find((m) => m.id === `river-${o.series}`); if (one) { show(one); return; } }
  const kind = { road: "road", sky: "road", power: "power", quake: "quake" }[o.what], f = all.find((x) => km(x.at, at) < 3 && (!kind || x.kind === kind)); if (f) { show(f.mark, f); return; }
  // Not in the list any more, or never there: what is known of the change itself, then what is around it.
  const near_ = o.what === "road" && (data.roads || []).find((m) => km(m.at, at) < 1.5); if (near_) { show(near_); return; }
  const w = words(o, sitWords); if (!w) { open({ kind: "point", id: at.join(), at }, { move: true }); return; }
  show({ id: `${idOf(o)}change-${at.join()}`, at, title: w.title, detail: w.line, tone: w.tone, rows: [[L("Stato", "State"), upper(w.way)], [L("Distanza", "Distance"), o.km == null ? null : L(`a ${o.km} km da casa`, `${o.km} km from home`)], [o.way === "over" ? L("Finito", "Over") : L("Da", "Since"), o.at ? clock(o.at) : null]].filter((r) => r[1]) });
};
goChange.all = true;

// ---- the last day ----
const told = { rough: new Map(), exact: new Map() };
function day() {
  const then = (at) => (recorded ? { ...dayAt(data, { replay: recorded }, at, home), situations: situationsAt(data.situations, at) } : rough(data, at));
  const bars = data.events ? counts(data, home, now(), (at) => { setClock(at); return then(at); }, moment ? day.present ?? 0 : (day.present = all.length), recorded ? told.exact : told.rough) : []; setClock(null);
  const top = Math.max(5, ...bars.map((h) => h.n)), at = moment ? bars.findIndex((h) => h.ts === moment) : 23, one = bars[at], n = one?.n || 0;
  const back = el("button", { className: "back", textContent: L("Torna ad adesso", "Back to now") }); back.onclick = () => goTo(null);
  $("day").setAttribute("aria-label", L("Ultime 24 ore", "Last 24 hours"));
  $("day").replaceChildren(el("div", {}, el("div", {}, el("b", { textContent: moment ? when(moment + 3600).replace(/^./, (c) => c.toUpperCase()) : L("Adesso", "Now") }), el("small", { textContent: one ? (n === 0 ? L("nessun evento", "no event") : L(n === 1 ? "un evento" : `${n} eventi`, n === 1 ? "one event" : `${n} events`)) : "" })), moment ? back : ""),
    el("div", { className: "hours" }, ...bars.map((h, i) => {
      const b = el("button", { className: i > at ? "after" : "", ariaPressed: String(i === at), ariaLabel: L(`Alle ${clock(h.ts + 3600)}, ${h.n} eventi`, `At ${clock(h.ts + 3600)}, ${h.n} events`), title: `${clock(h.ts + 3600)}: ${h.n}` }, el("i"), el("small", { textContent: i % 4 === 0 ? clock(h.ts + 3600) : "" }));
      b.querySelector("i").style.height = `${3 + Math.round(h.n / top * 34)}px`;
      b.onclick = () => goTo(i === 23 ? null : h.ts);
      return b;
    })));
}
async function goTo(ts) { // an hour is shown as it was at its end
  moment = ts; open(null); refit = true; document.body.classList.toggle("past", Boolean(ts));
  if (ts) recorded = await load("replay");
  if (moment !== ts) return;
  tell();
}
function tell() {
  if (moment) {
    const at = moment + 3600;
    setClock(at);
    try { all = facts(recorded ? { ...dayAt(data, { replay: recorded }, at, home), situations: situationsAt(data.situations, at) } : rough(data, at), home, true); } finally { setClock(null); }
  } else all = facts(data, home);
  if (asked) { const text = $("bar").querySelector("input").value; search(text, true); }
  const now_ = view?.kind === "mark" && known(all, view.id);
  if (now_) { view.fact = now_; view.m = { ...view.m, ...now_.mark }; }
  list(); day(); rail(); paint();
  if (refit) { refit = false; frame([], true); }
}

async function refresh() {
  const [got, health] = await Promise.all([collect(gather, home), load("status")]);
  data = got; status = health; turn++; read = Date.now();
  bar(); tell();
  await fill();
  if (view?.kind === "step" && !moment) stepCard(view);
}
async function start() {
  document.documentElement.lang = LOCALE.slice(0, 2);
  const config = await (await fetch("/api/config")).json();
  home = config.home; document.title = `${ROOM}, Chainhome`;
  document.body.append(el("p", { className: "credit" }, "© OpenStreetMap, OpenFreeMap. Mapzen, AWS Terrain Tiles"));
  columns(); topBar(); bar(); list(); wallOfPanels();
  const ready = openMap(config.tiles).catch((error) => console.error(error)); // the list works without the map too
  await refresh();
  await ready;
  if (map?.ready) { frame(); paint(); }
  document.body.dataset.ready = "yes";
  // The home page sends here with the event one has clicked.
  const wanted = new URLSearchParams(location.hash.slice(1)).get("event"), first = wanted && known(all, wanted);
  if (first) { history.replaceState(null, "", location.pathname); open({ kind: "mark", id: first.id, m: first.mark, fact: first }, { move: true }); }
  gallery = makeGallery(); map && map.on("moveend", () => gallery.moved());
  const boards = () => { compare(); return board().then(wall).catch((error) => console.warn(error)); }; boards();
  ground = makeGround(); ground.refresh().then(rail).catch((error) => console.warn(error)); setInterval(() => { if (!document.hidden) ground.refresh().catch((error) => console.warn(error)); }, 60_000);
  setInterval(rainfall, 550); setInterval(fly, 2000);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && view) open(null); else if (e.key === "Escape" && side.drawer) pull(side.drawer); else if (e.key === "/" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); $("bar").querySelector("input").focus(); } });
  setInterval(() => { if (!document.hidden && !moment) refresh().catch((error) => console.warn(error)); }, 60_000);
  setInterval(() => { if (!document.hidden && !moment) boards(); }, 120_000);
  setInterval(() => { // the clock of the page, and how old what it shows is
    const old = Math.round((Date.now() - read) / 1000), box = $("bar").querySelector(".live"); if (!box) return; box.classList.toggle("old", old > 150);
    box.querySelector("time").textContent = new Date().toLocaleTimeString(LOCALE); box.querySelector("small").textContent = moment ? "" : old > 150 ? L(`fermo da ${Math.round(old / 60)} min`, `stopped for ${Math.round(old / 60)} min`) : L(`letto ${old} s fa`, `read ${old} s ago`);
  }, 1000);
  setInterval(() => { // trains glide between two readings
    if (document.hidden || moment || !shown.has("trains") || !extra.running || !map?.ready || map.isMoving()) return;
    extra.trains = things(SHOWN.find((l) => l.id === "trains"), extra.running, home);
    for (const m of extra.trains) if (marks.has(m.id) && !marks.get(m.id).fact) marks.get(m.id).mark = m;
    map.running = extra.trains.filter((m) => m.run && !marks.get(m.id)?.fact).map((m) => m.run); trains();
  }, 1000);
  setInterval(async () => { // a page left open follows the program
    const other = await fetch("/api/config", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
    if (other?.version && other.version !== config.version) location.reload();
  }, 300_000);
}
start().catch((error) => { console.error(error); document.body.append(el("p", { className: "broken", role: "alert", textContent: L("Chainhome non risponde. Riprova tra poco.", "Chainhome does not answer. Try again shortly.") })); });
