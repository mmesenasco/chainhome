// The desk: the facts first, then the map. Data comes as on the guided page, from the same addresses.
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { look, style } from "./relief.js";
import { SHAPES, lateTone, trainFeatures } from "./symbols.js";
import { tagsOn } from "./tags.js";
import { dayAt } from "./past.js";
import { apart, cameras, NEEDS_AROUND, others, past as already, weather } from "./around.js";
import { content, el, enrich, icon, media } from "./card.js";
import { FIXED, URLS, wet } from "./feed.js";
import { L, LOCALE, clock, km, setClock, when } from "./themes.js";
import { speak } from "./situations.js";
import { BOARD, MOST, NEEDS, SHOWN, answer, counts, facts, find, rough, situationsAt, step, things, understand, why } from "./facts.js";

const $ = (id) => document.getElementById(id), now = () => Date.now() / 1000, fc = (features) => ({ type: "FeatureCollection", features });
const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 860px)"), say = speak(LOCALE === "it-IT");
const TONE = { bad: "#ff6a5c", mid: "#f5b94a", quiet: "#c9d1d6" }, THING = "#c9d1d6", CLOSE = "M5 5l14 14M19 5L5 19", BACK = "M15 5l-7 7 7 7", BLANK = { url: "/static/blank.png", coordinates: [[-0.01, 0.01], [0.01, 0.01], [0.01, -0.01], [-0.01, -0.01]] };
const SIGN = {
  road: "M12 4L22 20H2zM12 10v4M12 17v.1", train: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", power: "M13 2L5 14h6l-1 8 9-12h-7z", weather: "M3 8h12V4M3 13h17v5M3 18h9",
  water: "M12 3l6 9a7 7 0 1 1-12 0z", sky: "M12 2v20M3 13l9-4 9 4M8 21h8", fire: "M12 3c1 5 6 7 6 12a6 6 0 0 1-12 0c0-3 2-4 2-7 2 1 4-2 4-5z", quake: "M2 12h5l3-8 4 16 3-8h5", air: "M4 9h16M4 14h12M8 19h12M8 4h8", net: "M3 9a13 13 0 0 1 18 0M7 14a7 7 0 0 1 10 0M12 19v.1",
  place: "M12 21l-6-9a7 7 0 1 1 12 0zM12 9v.1", clock: "M12 7v6l4 2M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18", temp: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z",
  cameras: "M3 7h12v10H3zM15 11l6-3v8l-6-3", trains: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", stations: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z", ships: "M3 14h18l-3 6H6zM12 14V4M7 9h10", planes: "M12 2v20M3 13l9-4 9 4M8 21h8",
};

// ---- data: each address once a minute at most, the lists that hardly change much less ----
const SLOW = { cameras: 600, webcams: 600, mine: 600, charging: 3600, pumps: 1800, news: 300, records: 1800, normal: 600, meteoalarm: 600, week: 900, power: 900, prices: 900, services7: 900, events: 55 }, memory = new Map();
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
const shown = new Set(kept("chainhome-shown", []).filter((id) => SHOWN.some((l) => l.id === id)));

// `view` is what the card shows: a mark, a fact, a point of the map or one of the steps of the board.
let map, home, data = {}, extra = {}, all = [], answers = new Map(), view = null, trail = [], whole = false, moment = null, recorded = null, status = null, turn = 0;
let refit = false, asked = null, found = null, places = null;
const listed = () => (asked ? found?.facts || [] : whole ? all : all.slice(0, MOST));
const same = (a, b) => a && b && a.kind === b.kind && a.id === b.id;
const distance = (d) => (d < 1 ? L("qui", "here") : `${Math.round(d).toLocaleString(LOCALE)} km`);

// ---- the bar ----
function bar() {
  const on = (status?.sources || []).filter((s) => s.enabled !== false), well = on.filter((s) => s.state === "ok").length, link = $("bar").querySelector(".sources");
  link.className = `sources ${well < on.length ? "ill" : ""}`; link.textContent = on.length ? L(`${well} fonti su ${on.length}`, `${well} of ${on.length} sources`) : L("Fonti", "Sources");
}
function topBar() {
  const input = el("input", { type: "search", ariaLabel: L("Cerca un fatto, una strada, una telecamera, un luogo", "Search for a fact, a road, a camera, a place"), placeholder: L("Cerca: telecamere A7, treni in ritardo, Genova", "Search: cameras A7, late trains, Genoa"), enterKeyHint: "search", autocomplete: "off", spellcheck: false });
  let wait = null;
  input.oninput = () => { clearTimeout(wait); wait = setTimeout(() => search(input.value), 220); };
  input.onkeydown = (e) => { if (e.key === "Enter") { clearTimeout(wait); search(input.value).then(() => { if (asked?.rest.length && !found.facts.length && !found.things.length) lookUp(); }); } if (e.key === "Escape") { e.stopPropagation(); input.value = ""; search(""); input.blur(); } };
  $("bar").replaceChildren(el("a", { className: "brand", href: "/", textContent: "Chainhome", title: L("Pagina principale", "Home page") }), el("label", { className: "ask" }, icon("M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0", 17), input),
    el("a", { className: "old", href: "/expert", textContent: L("Mappa con tutti i livelli", "Map with every layer") }), el("a", { className: "sources", href: "/status" }), el("time", { textContent: clock(now()) }));
}

// ---- the list ----
function row({ id, tone = "", title, line, end, sign, go, here }) {
  const r = el("button", { className: `row ${tone}` }, sign ? icon(SIGN[sign], 17) : el("i"), el("span", {}, el("b", { textContent: title }), line ? el("small", { textContent: line }) : ""), end ? el("em", { textContent: end }) : "");
  r.dataset.id = id; r.style.setProperty("--tone", TONE[tone] || THING);
  if (here) r.setAttribute("aria-current", "true");
  r.onclick = go;
  return r;
}
const factRow = (f) => row({ id: f.id, tone: f.tone, title: f.title, line: f.line, end: distance(f.km), here: same(view, { kind: "mark", id: f.id }), go: () => open({ kind: "mark", id: f.id, m: f.mark, fact: f }, { move: true }) });
function boardRow(path) {
  const one = step(path), got = answers.get(path), r = el("button", { className: `line ${got?.tone || ""}` }, el("span", { textContent: one.name }), el("em", { textContent: got ? got.brief : "…" }));
  r.dataset.id = path; r.style.setProperty("--tone", TONE[got?.tone] || "transparent");
  if (same(view, { kind: "step", id: path })) r.setAttribute("aria-current", "true");
  r.onclick = () => open({ kind: "step", id: path }, { move: true });
  return r;
}
function list() {
  const box = $("list"), focus = box.contains(document.activeElement) ? document.activeElement.dataset.id : null, old = box.querySelector(".rows"), at = old && old.dataset.for === String(Boolean(asked)) ? old.scrollTop : 0;
  const body = el("div", { className: "rows" }); body.dataset.for = String(Boolean(asked));
  box.replaceChildren(asked ? el("header", {}, el("h1", { textContent: L("Risultati", "Results") }), el("span", { textContent: asked.said.join(", ") })) : el("header", {}, el("h1", { textContent: L("Da guardare", "To look at") }), el("span", { textContent: L("gravità e distanza", "gravity and distance") })), body);
  if (asked) results(body); else front(body);
  body.scrollTop = at;
  if (focus) [...body.querySelectorAll("button")].find((r) => r.dataset.id === focus)?.focus({ preventScroll: true });
}
function front(body) {
  const blind = data.situations?.blind || [], rest = all.length - MOST;
  body.append(...listed().map(factRow));
  if (rest > 0) { const more = el("button", { className: "more", textContent: whole ? L("Mostra solo i primi dieci", "Show only the first ten") : L(rest === 1 ? "Mostra un altro fatto" : `Mostra altri ${rest} fatti`, `Show ${rest} more`) }); more.onclick = () => { whole = !whole; list(); paint(); }; body.append(more); }
  if (!all.length) body.append(el("p", { className: "calm", textContent: !turn ? L("Raccolgo i dati…", "Collecting the data…") : moment ? L("In quest’ora la lista era vuota.", "At this hour the list was empty.") : data.events || data.situations ? L("Niente da segnalare intorno a casa, nei dati raccolti.", "Nothing to report around home, in the data collected.") : L("I dati non arrivano. Riprovo tra un minuto.", "The data does not arrive. Trying again in a minute.") }));
  if (moment) { body.append(el("p", { textContent: L("Del passato si conoscono strade, fiumi, terremoti, incendi e situazioni.", "Of the past only roads, rivers, earthquakes, fires and situations are known.") })); return; }
  if (blind.length) body.append(el("p", { textContent: L(`Ora non rispondono: ${blind.map(say.source).join(", ")}. Di loro qui non si sa nulla.`, `Not answering now: ${blind.map(say.source).join(", ")}. Nothing is known here from them.`) }));
  for (const group of BOARD) body.append(el("h2", { textContent: group.name }), ...group.steps.map(boardRow));
}

// ---- the question ----
async function search(text, again = false) {
  const before = asked; if (!again) places = null;
  asked = text.trim().length > 1 ? understand(text) : null; found = null;
  if (!asked) { if (before) { list(); paint(); if (!view) frame([], true); } return; }
  const mine = asked, wanted = SHOWN.filter((l) => asked.layers.has(l.id));
  const marks = Object.fromEntries(await Promise.all(wanted.map(async (l) => [l.id, moment ? [] : things(l, await gather(l.needs), home)])));
  if (asked !== mine) return;
  found = find(asked, all, marks, home); list(); paint();
  if (!again && !view && found.things.length) frame(found.things.slice(0, 40).map((x) => x.mark.at), true);
}
function results(body) {
  if (!found) { body.append(el("p", { textContent: L("Cerco…", "Searching…") })); return; }
  body.append(...found.facts.map(factRow), ...found.steps.map(boardRow));
  if (found.things.length) body.append(el("h2", { textContent: L(found.things.length === 1 ? "Sulla mappa" : `Sulla mappa, ${found.things.length}`, `On the map, ${found.things.length}`) }), ...found.things.slice(0, 40).map(({ mark: m, layer, km: d }) => row({ id: m.id, sign: layer, title: m.title, line: m.detail, end: distance(d), here: same(view, { kind: "mark", id: m.id }), go: () => open({ kind: "mark", id: m.id, m }, { move: true }) })));
  if (!found.facts.length && !found.things.length) body.append(el("p", { className: "calm", textContent: found.steps.length && !asked.rest.length ? L("Nessun fatto in lista adesso.", "No fact in the list now.") : asked.rest.length ? L(`Niente in corso per “${asked.rest.join(" ")}”, nei dati raccolti.`, `Nothing under way for “${asked.rest.join(" ")}”, in the data collected.`) : L("Niente in questo momento.", "Nothing at the moment.") }));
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
  const side = form === "fact" ? (on ? 32 : 28) : 22, from = (40 - side) / 2, fill = on ? "#edf1f3" : "#0b0d0f", ink = on ? "#0b0d0f" : colour;
  if (form === "way") { const shape = new Path2D(SHAPES[sign]); c.lineWidth = 4; c.strokeStyle = "#0b0d0f"; c.stroke(shape); c.fillStyle = on ? "#fff" : colour; c.fill(shape); return c.getImageData(0, 0, 80, 80); }
  if (form === "dot") { c.beginPath(); c.arc(20, 20, 6, 0, 7); c.fillStyle = on ? "#fff" : colour; c.fill(); c.lineWidth = 2; c.strokeStyle = "#0b0d0f"; c.stroke(); return c.getImageData(0, 0, 80, 80); }
  c.fillStyle = fill; c.fillRect(from, from, side, side); c.lineWidth = form === "fact" ? 1.8 : 1; c.strokeStyle = on ? "#edf1f3" : form === "fact" ? colour : "#5a666d"; c.strokeRect(from, from, side, side);
  const size = side * 0.62; c.translate(20 - size / 2, 20 - size / 2); c.scale(size / 24, size / 24); c.lineWidth = 2.3; c.strokeStyle = ink; c.stroke(new Path2D(SIGN[sign]));
  return c.getImageData(0, 0, 80, 80);
}
const MOVING = ["plane", "heli", "ship"];
function feature(m, image, order, size = 1) {
  if (!map.hasImage(image)) map.addImage(image, drawing(image), { pixelRatio: 2 });
  return { type: "Feature", geometry: { type: "Point", coordinates: m.at }, properties: { id: m.id, icon: image, size, turn: m.turn || 0, moving: MOVING.includes(m.shape) && image.startsWith("way"), label: "", order } };
}
let marks = new Map();
const colour = (tone) => (TONE[tone] || (/^#/.test(tone || "") ? tone : "#8f9ba2"));
function paint() {
  if (!map?.ready) return;
  const here = listed(), ids = new Set(here.map((f) => f.id)), features = [], runs = [], others = [], doc = view?.kind === "step" ? view.doc : null, chosen = view?.kind === "mark" ? view : null;
  marks = new Map();
  const put = (m, sign, toned = false) => {
    if (!m.at || m.shape === "house" || ids.has(m.id) || marks.has(m.id)) return;
    const on = chosen?.id === m.id ? "1" : "", ink = toned && TONE[m.tone] ? TONE[m.tone] : THING;
    marks.set(m.id, { mark: m }); others.push({ ...m, toned });
    if (m.run) { runs.push(m.run); return; }
    features.push(MOVING.includes(m.shape) ? feature(m, `way|${m.shape}|${ink}|${on}`, 5, 0.85) : sign && m.shape !== "dot" ? feature(m, `thing|${sign}|${ink}|${on}`, 5) : feature(m, `dot||${ink}|${on}`, 6, toned && ink === THING ? 0.75 : 0.9));
  };
  for (const m of doc?.marks || []) put(m, m.media ? "cameras" : "", true);
  for (const x of asked && found ? found.things : []) put(x.mark, ["cameras", "ships"].includes(x.layer) ? x.layer : "");
  for (const layer of moment ? [] : SHOWN.filter((l) => shown.has(l.id) && extra[l.id])) for (const m of extra[layer.id]) put(m, ["cameras", "ships"].includes(layer.id) ? layer.id : "");
  for (const f of here) { marks.set(f.id, { mark: f.mark, fact: f }); features.push(feature(f.mark, `fact|${f.kind}|${TONE[f.tone]}|${chosen?.id === f.id ? "1" : ""}`, f.tone === "bad" ? 0 : f.tone === "mid" ? 1 : 2)); }
  if (chosen?.m.at && !marks.has(chosen.id)) { marks.set(chosen.id, { mark: chosen.m }); features.push(feature(chosen.m, `dot||${THING}|1`, 0)); }
  if (view?.kind === "point") features.push(feature({ id: "point", at: view.at }, `dot||${THING}|1`, 0, 1.2));
  // No name on the house: it would cover the facts close by.
  features.push({ type: "Feature", geometry: { type: "Point", coordinates: home }, properties: { id: "home", icon: home_(), size: 0.8, turn: 0, moving: false, label: "", order: 9 } });
  map.getSource("marks").setData(fc(features));
  // The stretch of road the fact is about, and thin threads to what it is tied to. Two points alone
  // would be a line across the fields: no road goes like that.
  const lines = [chosen?.m, ...(doc?.marks || [])].filter((m) => m?.path?.length > 2).map((m) => ({ type: "Feature", geometry: { type: "LineString", coordinates: m.path }, properties: { color: m === chosen?.m ? "#edf1f3" : colour(m.tone) } }));
  map.getSource("lines").setData(fc(lines));
  map.getSource("rings").setData(fc((chosen?.ties || []).map((to) => ({ type: "Feature", geometry: { type: "LineString", coordinates: [chosen.m.at, to] }, properties: {} }))));
  map.getSource("shade").setData(fc((doc?.shade || []).map((f) => ({ ...f, properties: { color: colour(f.properties.tone) } }))));
  const shot = doc?.picture?.frames?.at(-1), url = shot?.url || "";
  if (map.shot !== url) { map.shot = url; map.getSource("picture").updateImage(shot ? { url, coordinates: doc.picture.corners } : BLANK); }
  map.setPaintProperty("picture", "raster-opacity", shot ? doc.picture.opacity : 0);
  map.running = runs; trains();
  rails(runs.length > 0);
  // Names only under the pointer, the list already has them; but numbers are there to be read.
  map.tags.set([...here.map((f) => f.mark), ...others].map((m) => ({ id: m.id, at: m.at, color: m.toned && TONE[m.tone] ? TONE[m.tone] : "#edf1f3", tag: m.id.startsWith("temp-") || (m.toned && m.tag) ? m.tag : null, full: { code: short(m.title, 46), who: short(m.detail || "", 60), move: "" } })));
}
const home_ = () => { const id = `way|house|${THING}|`; if (!map.hasImage(id)) map.addImage(id, drawing(id), { pixelRatio: 2 }); return id; };
const short = (text, n) => (text.length > n ? `${text.slice(0, n).replace(/[\s,.;:]+\S*$/, "")}…` : text);
// Here a colour says only how serious something is: a train on time has none.
const trains = () => map.getSource("trains").setData(fc(map.running.flatMap(({ train, ways }) => trainFeatures(train, ways, now(), map.getZoom()).map((f) => ({ ...f, properties: { ...f.properties, color: TONE[lateTone(train.late)] || "#8f9ba2" } })))));
let railways = null;
function rails(on) {
  if (on) railways ||= fetch("/api/rails?20261227").then((r) => r.json()).then((f) => map.getSource("rails").setData(f)).catch(() => { railways = null; });
  for (const id of ["rails-edge", "rails", "rails-ties"]) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
}
function frame(more = [], slow = false) { // home and what is listed, but never so wide that home is lost
  if (!map?.ready) return;
  const points = [home, ...more, ...listed().filter((f) => f.km <= 70).map((f) => f.at)], side = (k, f) => f(...points.map((p) => p[k])), least = [0.45, 0.3];
  const low = [0, 1].map((k) => Math.min(side(k, Math.min), home[k] - least[k])), high = [0, 1].map((k) => Math.max(side(k, Math.max), home[k] + least[k]));
  map.fitBounds([low, high], { padding: phone.matches ? 30 : { top: 50, left: 60, right: 60, bottom: 90 }, duration: slow && !calm.matches ? 700 : 0 });
}
async function openMap(tiles) {
  map = new maplibregl.Map({ container: "map", style: style(tiles), center: home, zoom: 8.2, attributionControl: false, dragRotate: false, pitchWithRotate: false, pixelRatio: Math.min(devicePixelRatio, 2) });
  map.getCanvas().setAttribute("aria-label", L("Mappa", "Map"));
  map.touchZoomRotate.disableRotation();
  map.on("error", (e) => console.warn(e.error?.message));
  await new Promise((done) => (map.isStyleLoaded() ? done() : map.once("load", done)));
  look(map, "plain", "desk");
  for (const [id, colour] of [["rails-edge", "#0b0d0f"], ["rails", "#6b777e"], ["rails-ties", "#1d2226"]]) map.setPaintProperty(id, "line-color", colour);
  map.setPaintProperty("rails", "line-width", ["interpolate", ["linear"], ["zoom"], 6, 1, 12, 3]); map.setPaintProperty("rails-ties", "line-width", ["interpolate", ["linear"], ["zoom"], 6, 0.5, 12, 1.8]);
  for (const id of ["labels"]) map.setPaintProperty(id, "text-halo-color", "#0b0d0f");
  const wall = (id) => { const n = $(id); if (n.hidden) return null; const r = n.getBoundingClientRect(), o = map.getContainer().getBoundingClientRect(); return [r.left - o.left, r.top - o.top, r.right - o.left, r.bottom - o.top]; };
  map.tags = tagsOn(map, () => [wall("shown")].filter(Boolean), "rgb(11 13 15 / .95)");
  const LAYERS = { layers: ["marks", "moving"] }, under = (p, r) => map.queryRenderedFeatures([[p.x - r, p.y - r], [p.x + r, p.y + r]], LAYERS).filter((f) => !["home", "point"].includes(f.properties.id)).map((f) => ({ id: f.properties.id, d: Math.hypot(map.project(f.geometry.coordinates).x - p.x, map.project(f.geometry.coordinates).y - p.y) - (marks.get(f.properties.id)?.fact ? 6 : 0) })).sort((a, b) => a.d - b.d)[0]?.id;
  map.on("click", (e) => { const hit = marks.get(under(e.point, 12) || map.tags.find(e.point)) || nearTrain(e.point), at = [e.lngLat.lng, e.lngLat.lat]; open(hit ? { kind: "mark", id: hit.mark.id, m: hit.mark, fact: hit.fact } : { kind: "point", id: at.join(), at }); });
  map.on("mousemove", (e) => { const id = under(e.point, 8) || nearTrain(e.point)?.mark.id || null; map.tags.point(id); map.getCanvas().style.cursor = id ? "pointer" : "crosshair"; });
  map.on("zoom", () => { if (map.running?.length) trains(); });
  new ResizeObserver(() => map.resize()).observe($("map"));
  // The layer of the rings draws the threads between a fact and what it is tied to.
  map.setPaintProperty("rings", "line-color", "#ffffff"); map.setPaintProperty("rings", "line-width", 1.2); map.setPaintProperty("rings", "line-opacity", 0.7);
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
  $("card").hidden = !view; document.body.classList.toggle("open", Boolean(view));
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
  const before = trail.at(-1), back = before ? el("button", { className: "before" }, icon(BACK, 15), before.m?.title || (before.kind === "step" ? step(before.id).name : L("Punto sulla mappa", "Point on the map"))) : "";
  if (back) back.onclick = () => open(trail.pop(), { back: true });
  $("card").replaceChildren(back, el("div", { className: "title" }, el("h2", { textContent: title }), close), ...inside);
}
const link = (sign, title, line, go) => { const b = el("button", { className: "tie" }, icon(SIGN[sign], 17), el("span", {}, el("b", { textContent: title }), line ? el("small", { textContent: line }) : "")); b.onclick = go; return b; };

function markCard(one) {
  const { m, fact } = one, near = el("div", { className: "near" });
  sheet(one, m.title, m.detail ? el("p", { textContent: m.detail }) : "", fact && !moment ? el("p", { className: "less", textContent: why(fact) }) : "", near, ...content(m, (s) => open({ kind: "mark", id: s.id || s.title, m: { at: m.at, ...s } })));
  enrich(m, $("card"), still(one));
  if (m.at && !moment) neighbours(one, m.at, near, fact || null).catch((error) => console.warn(error));
}
function pointCard(one) {
  const near = el("div", { className: "near" }), name = el("p", { textContent: one.name || L("Cerco il nome del posto…", "Looking for the name of the place…") });
  sheet(one, L("In questo punto", "At this point"), name, near);
  if (!one.name) fetch(`/api/place?lat=${one.at[1].toFixed(5)}&lon=${one.at[0].toFixed(5)}&lang=${LOCALE.slice(0, 2)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((d) => { one.name = d?.name || `${one.at[1].toFixed(4)}, ${one.at[0].toFixed(4)}`; name.textContent = one.name; });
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
  const views = cameras(seen.filter((c) => c.id !== one.id), at, fact?.kind === "road" ? one.m.title : ""), [first, ...more] = views, close = others(all, at, one.id), measured = weather(air, at, now());
  const go = (m, f) => () => open({ kind: "mark", id: m.id, m, fact: f });
  const late = one.m?.run ? [] : things(SHOWN[1], await gather(["running"]), home).filter((m) => m.run?.train.late >= 5 && !all.some((f) => f.id === m.id)).map((m) => ({ m, d: others([{ id: m.id, at: m.at }], at, "", 12)[0]?.d })).filter((x) => x.d != null).sort((a, b) => a.d - b.d).slice(0, 2);
  if (!still(one)()) return;
  one.ties = [...(!own && first ? [first.m.at] : []), ...close.map((x) => x.f.at)];
  box.replaceChildren(...[
    !own && first ? el("div", { className: "eye" }, el("h3", { textContent: L("La telecamera più vicina", "The nearest camera") }), media(first.m.media), el("p", { className: "less", textContent: `${first.m.title}, ${apart(first.d)}` })) : "",
    measured.length ? el("div", {}, el("h3", { textContent: L("Il tempo lì vicino", "The weather near there") }), el("dl", {}, ...measured.flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]))) : "",
    close.length || more.length || late.length || (own && first) ? el("h3", { textContent: L("Lì vicino", "Close by") }) : "",
    ...close.map(({ f, d }) => link(f.kind, f.title, `${f.line ? `${short(f.line, 70)}. ` : ""}${apart(d).replace(/^./, (c) => c.toUpperCase())}`, go(f.mark, f))),
    ...late.map(({ m, d }) => link("train", m.title, `${short(m.detail, 70)}. ${apart(d).replace(/^./, (c) => c.toUpperCase())}`, go(m))),
    ...(own && first ? views : more).map(({ m, d }) => link("cameras", m.title, apart(d), go(m))),
    before ? el("div", { className: "tie said" }, icon(SIGN.clock, 17), el("span", { textContent: already(before, fact.kind, now(), fact.mark.since || null) })) : "",
  ].filter(Boolean));
  paint();
}
// One of the lines of the board, whole: what it says, its marks on the map, its charts.
function stepCard(one) {
  const s = step(one.id), fill = (got) => {
    const { doc } = one.answer = got; one.doc = doc;
    if (!doc) { sheet(one, s.name, el("p", { textContent: L("Nessun dato in questo momento.", "No data at the moment.") })); return; }
    const items = doc.items.map((m) => {
      const more = m.at || m.rows?.length || m.media || m.board || m.stories, inside = [el("i"), el("span", {}, el("b", { textContent: m.title }), m.detail ? el("small", { textContent: m.detail }) : "")], r = el(more ? "button" : "div", { className: `row ${m.tone || ""}` }, ...inside);
      r.style.setProperty("--tone", TONE[m.tone] || "#56626a");
      if (more) r.onclick = () => open({ kind: "mark", id: m.id || m.title, m: { id: m.id || m.title, ...m }, fact: all.find((f) => f.id === m.id) });
      return r;
    });
    sheet(one, s.name, got.brief && got.brief !== s.name ? el("p", { className: "brief", textContent: got.brief.replace(/^./, (c) => c.toUpperCase()) }) : "", items.length ? el("div", { className: "items" }, ...items) : doc.empty ? el("p", { textContent: doc.empty }) : "", ...(doc.charts || []).filter(Boolean),
      doc.legend?.length ? el("p", { className: "legend" }, ...doc.legend.filter(([t]) => TONE[t] || /^#/.test(t)).map(([t, text]) => { const k = el("span", {}, el("i"), text); k.style.setProperty("--tone", colour(t)); return k; })) : "", doc.more ? el("p", { className: "note", textContent: doc.more }) : "");
    paint();
  };
  const known = one.answer || answers.get(one.id);
  if (known && !moment) fill(known); else if (!known) sheet(one, s.name, el("p", { textContent: L("Carico…", "Loading…") }));
  // The queues of TomTom are counted: they are asked for only here, when one opens the roads.
  gather(s.needs).then((d) => { if (!still(one)() || moment) return; const first = !one.framed, got = answer(s, d, home); one = view; one.framed = true; if (!/jams|trips/.test(s.needs.join())) answers.set(one.id, got); if (document.activeElement?.closest("#card .items") || document.querySelector("#card video")) return; fill(got); if (first) lookAt(s, d); });
}
function lookAt(s, d) {
  if (!map?.ready || !s.view) return;
  try { const box = s.view(d, home); if (box) map.fitBounds(box, { padding: { top: 40, left: 40, right: 40, bottom: phone.matches ? 30 : 90 }, duration: calm.matches ? 0 : 700, maxZoom: 10 }); } catch (error) { console.warn(error); }
}

// ---- things on the map, when they are asked for ----
function buttons() {
  $("shown").setAttribute("aria-label", L("Mostra sulla mappa", "Show on the map"));
  $("shown").replaceChildren(...SHOWN.map((l) => {
    const b = el("button", { ariaPressed: String(shown.has(l.id) && !moment), disabled: Boolean(moment), title: moment ? L("Solo per adesso", "Only for now") : "" }, icon(SIGN[l.id], 17), l.name);
    if (shown.has(l.id) && !extra[l.id] && !moment) b.ariaBusy = "true";
    b.onclick = async () => { if (shown.has(l.id)) shown.delete(l.id); else shown.add(l.id); keep("chainhome-shown", [...shown]); buttons(); await fill(); };
    return b;
  }));
}
async function fill() {
  const on = SHOWN.filter((l) => shown.has(l.id));
  await Promise.all(on.map(async (l) => { const got = await gather(l.needs); extra[l.id] = things(l, got, home); if (l.id === "trains") extra.running = got; }));
  for (const l of SHOWN) if (!shown.has(l.id)) delete extra[l.id];
  buttons(); paint();
}

// The board: read after the facts, and again every five minutes.
const QUOTA = new Set(["jams", "trips"]);
async function board() {
  for (const path of BOARD.flatMap((g) => g.steps)) {
    const s = step(path), got = await gather(s.needs.filter((k) => !QUOTA.has(k))), ill = s.sources.map((n) => status?.sources.find((x) => x.name === n)).filter(Boolean), down = ill.length && ill.every((x) => !["ok", "late"].includes(x.state) || x.enabled === false);
    const said = answer(s, got, home);
    answers.set(path, down ? { ...said, tone: "", brief: L("fonte ferma", "source stopped") } : said);
    const old = $("list").querySelector(`.line[data-id="${path}"]`); if (old) { const focus = document.activeElement === old, fresh = boardRow(path); old.replaceWith(fresh); if (focus) fresh.focus({ preventScroll: true }); }
  }
}

// ---- the last day ----
const told = { rough: new Map(), exact: new Map() };
function day() {
  const then = (at) => (recorded ? { ...dayAt(data, { replay: recorded }, at, home), situations: situationsAt(data.situations, at) } : rough(data, at));
  const bars = data.events ? counts(data, home, now(), (at) => { setClock(at); return then(at); }, moment ? day.present ?? 0 : (day.present = all.length), recorded ? told.exact : told.rough) : []; setClock(null);
  const top = Math.max(5, ...bars.map((h) => h.n)), at = moment ? bars.findIndex((h) => h.ts === moment) : 23, one = bars[at], n = one?.n || 0;
  const back = el("button", { className: "back", textContent: L("Torna ad adesso", "Back to now") }); back.onclick = () => goTo(null);
  $("day").setAttribute("aria-label", L("Ultime 24 ore", "Last 24 hours"));
  $("day").replaceChildren(el("div", {}, el("div", {}, el("b", { textContent: moment ? when(moment + 3600).replace(/^./, (c) => c.toUpperCase()) : L("Adesso", "Now") }), el("small", { textContent: one ? (n === 0 ? L("nessun fatto", "no fact") : L(n === 1 ? "un fatto" : `${n} fatti`, n === 1 ? "one fact" : `${n} facts`)) : "" })), moment ? back : ""),
    el("div", { className: "hours" }, ...bars.map((h, i) => {
      const b = el("button", { className: i > at ? "after" : "", ariaPressed: String(i === at), ariaLabel: L(`Alle ${clock(h.ts + 3600)}, ${h.n} fatti`, `At ${clock(h.ts + 3600)}, ${h.n} facts`), title: `${clock(h.ts + 3600)}: ${h.n}` }, el("i"), el("small", { textContent: i % 4 === 0 ? clock(h.ts + 3600) : "" }));
      b.querySelector("i").style.height = `${3 + Math.round(h.n / top * 34)}px`;
      b.onclick = () => goTo(i === 23 ? null : h.ts);
      return b;
    })));
}
async function goTo(ts) { // an hour is shown as it was at its end
  moment = ts; open(null); refit = true;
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
  const now_ = view?.kind === "mark" && all.find((f) => f.id === view.id);
  if (now_) { view.fact = now_; view.m = { ...view.m, ...now_.mark }; }
  list(); day(); buttons(); paint();
  if (refit) { refit = false; frame([], true); }
}

async function refresh() {
  const [got, health] = await Promise.all([gather(NEEDS), load("status")]);
  data = got; status = health; turn++;
  bar(); tell();
  await fill();
  if (view?.kind === "step" && !moment) stepCard(view);
}
async function start() {
  document.documentElement.lang = LOCALE.slice(0, 2);
  const config = await (await fetch("/api/config")).json();
  home = config.home; document.title = L("Da guardare, Chainhome", "To look at, Chainhome");
  document.body.append(el("p", { className: "credit" }, "© OpenStreetMap, OpenFreeMap. Mapzen, AWS Terrain Tiles"));
  topBar(); bar(); list(); buttons();
  const ready = openMap(config.tiles).catch((error) => console.error(error)); // the list works without the map too
  await refresh();
  await ready;
  if (map?.ready) { frame(); paint(); }
  document.body.dataset.ready = "yes";
  const boards = () => board().catch((error) => console.warn(error)); boards();
  addEventListener("keydown", (e) => { if (e.key === "Escape" && view) open(null); else if (e.key === "/" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); $("bar").querySelector("input").focus(); } });
  setInterval(() => { if (!document.hidden && !moment) refresh().catch((error) => console.warn(error)); }, 60_000);
  setInterval(() => { if (!document.hidden && !moment) boards(); }, 300_000);
  setInterval(() => { $("bar").querySelector("time").textContent = clock(now()); }, 10_000);
  setInterval(() => { // trains glide between two readings
    if (document.hidden || moment || !shown.has("trains") || !extra.running || !map?.ready) return;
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
