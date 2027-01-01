// The desk: the facts first, then the map. Data comes as on the guided page, from the same addresses.
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { look, style } from "./relief.js";
import { SHAPES, lateTone, trainFeatures } from "./symbols.js";
import { tagsOn } from "./tags.js";
import { dayAt } from "./past.js";
import { content, el, enrich, icon } from "./card.js";
import { FIXED, URLS } from "./feed.js";
import { L, LOCALE, clock, setClock, when } from "./themes.js";
import { speak } from "./situations.js";
import { MOST, NEEDS, SHOWN, facts, hours, inOrder, seenNow, situationsAt, things, why } from "./facts.js";

const $ = (id) => document.getElementById(id), now = () => Date.now() / 1000, fc = (features) => ({ type: "FeatureCollection", features });
const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 860px)"), say = speak(LOCALE === "it-IT");
const TONE = { bad: "#ff6a5c", mid: "#f5b94a", quiet: "#c9d1d6" }, THING = "#c9d1d6", CLOSE = "M5 5l14 14M19 5L5 19";
const SIGN = {
  road: "M12 4L22 20H2zM12 10v4M12 17v.1", train: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", power: "M13 2L5 14h6l-1 8 9-12h-7z", weather: "M3 8h12V4M3 13h17v5M3 18h9",
  water: "M12 3l6 9a7 7 0 1 1-12 0z", sky: "M12 2v20M3 13l9-4 9 4M8 21h8", fire: "M12 3c1 5 6 7 6 12a6 6 0 0 1-12 0c0-3 2-4 2-7 2 1 4-2 4-5z", quake: "M2 12h5l3-8 4 16 3-8h5", air: "M4 9h16M4 14h12M8 19h12M8 4h8", net: "M3 9a13 13 0 0 1 18 0M7 14a7 7 0 0 1 10 0M12 19v.1",
  cameras: "M3 7h12v10H3zM15 11l6-3v8l-6-3", trains: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", stations: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z", ships: "M3 14h18l-3 6H6zM12 14V4M7 9h10", planes: "M12 2v20M3 13l9-4 9 4M8 21h8",
};

// ---- data: each address once a minute at most, and only what is on the screen ----
const memory = new Map();
function load(key) {
  const old = memory.get(key);
  if (old && (FIXED.has(key) || Date.now() - old.at < 55_000)) return old.doc;
  const doc = fetch(URLS[key](), { signal: AbortSignal.timeout(30_000) }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${key}: ${r.status}`)))).catch((error) => { console.warn(error); memory.delete(key); return null; });
  memory.set(key, { at: Date.now(), doc });
  return doc;
}
const gather = async (keys) => Object.fromEntries(await Promise.all([...new Set(keys)].map(async (k) => [k, await load(k)])));

// ---- what this browser remembers ----
const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window */ } };
const kept = (key, other) => { try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch { return other; } };
const seen = Object.fromEntries(Object.entries(kept("chainhome-seen", {})).filter(([, s]) => now() - s.ts < 7 * 86400));
const shown = new Set(kept("chainhome-shown", []).filter((id) => SHOWN.some((l) => l.id === id)));

let map, home, data = {}, extra = {}, all = [], chosen = null, whole = false, moment = null, past = null, status = null, turn = 0;
const listed = () => { const order = inOrder(all, seen); return whole ? order : order.slice(0, MOST); };

// ---- the bar ----
function bar() {
  const on = (status?.sources || []).filter((s) => s.enabled !== false), well = on.filter((s) => s.state === "ok").length;
  $("bar").replaceChildren(el("a", { className: "brand", href: "/", textContent: "Chainhome", title: L("Pagina principale", "Home page") }), el("a", { className: "old", href: "/expert", textContent: L("Mappa con tutti i livelli", "Map with every layer") }),
    el("a", { className: well < on.length ? "ill" : "", href: "/status", textContent: on.length ? L(`${well} fonti su ${on.length}`, `${well} of ${on.length} sources`) : L("Fonti", "Sources") }), el("time", { textContent: clock(now()) }));
}

// ---- the list ----
function list() {
  const box = $("list"), rows = listed(), focus = box.contains(document.activeElement) ? document.activeElement.dataset.id : null, at = box.querySelector(".rows")?.scrollTop || 0, blind = data.situations?.blind || [];
  const body = el("div", { className: "rows" }, ...rows.map((f) => {
    const old = seenNow(f, seen), row = el("button", { className: `row ${f.tone} ${old ? "seen" : ""}` }, el("i"), el("span", {}, el("b", { textContent: f.title }), el("small", { textContent: [old ? L("Visto", "Seen") : "", f.line].filter(Boolean).join(". ") })), el("em", { textContent: f.km < 1 ? L("qui", "here") : `${Math.round(f.km).toLocaleString(LOCALE)} km` }));
    row.dataset.id = f.id; row.style.setProperty("--tone", TONE[f.tone]);
    if (chosen?.id === f.id) row.setAttribute("aria-current", "true");
    row.onclick = () => open(f.mark, f, true);
    return row;
  }));
  const rest = all.length - MOST;
  if (rest > 0) { const more = el("button", { className: "more", textContent: whole ? L("Mostra solo i primi dieci", "Show only the first ten") : L(rest === 1 ? "Mostra un altro fatto" : `Mostra altri ${rest} fatti`, `Show ${rest} more`) }); more.onclick = () => { whole = !whole; list(); paint(); }; body.append(more); }
  if (!all.length) body.append(el("p", { className: "calm", textContent: !turn ? L("Raccolgo i dati…", "Collecting the data…") : moment ? L("Per quest’ora non c’è nulla di registrato.", "Nothing was recorded for this hour.") : data.events || data.situations ? L("Niente da segnalare intorno a casa, nei dati raccolti.", "Nothing to report around home, in the data collected.") : L("I dati non arrivano. Riprovo tra un minuto.", "The data does not arrive. Trying again in a minute.") }));
  if (moment) body.append(el("p", { textContent: L("Del passato si conoscono strade, fiumi, terremoti, incendi e situazioni.", "Of the past only roads, rivers, earthquakes, fires and situations are known.") }));
  else if (blind.length) body.append(el("p", { textContent: L(`Ora non rispondono: ${blind.map(say.source).join(", ")}. Di loro qui non si sa nulla.`, `Not answering now: ${blind.map(say.source).join(", ")}. Nothing is known here from them.`) }));
  box.replaceChildren(el("header", {}, el("h1", { textContent: L("Da guardare", "To look at") }), el("span", { textContent: L("gravità e distanza", "gravity and distance") })), body);
  body.scrollTop = at;
  if (focus) [...body.querySelectorAll(".row")].find((r) => r.dataset.id === focus)?.focus({ preventScroll: true });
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
function paint() {
  if (!map?.ready) return;
  const here = listed(), ids = new Set(here.map((f) => f.id)), features = [], runs = [], others = [];
  marks = new Map();
  for (const layer of moment ? [] : SHOWN.filter((l) => shown.has(l.id) && extra[l.id])) for (const m of extra[layer.id]) {
    if (ids.has(m.id) || marks.has(m.id)) continue;
    const on = chosen?.id === m.id ? "1" : "";
    marks.set(m.id, { mark: m }); others.push(m);
    if (m.run) { runs.push(m.run); continue; }
    features.push(MOVING.includes(m.shape) ? feature(m, `way|${m.shape}|${THING}|${on}`, 5, 0.85) : (["cameras", "ships"].includes(layer.id) && m.shape !== "dot") ? feature(m, `thing|${layer.id}|${THING}|${on}`, 5) : feature(m, `dot||${THING}|${on}`, 6, 0.9));
  }
  for (const f of here) { marks.set(f.id, { mark: f.mark, fact: f }); features.push(feature(f.mark, `fact|${f.kind}|${TONE[f.tone]}|${chosen?.id === f.id ? "1" : ""}`, f.tone === "bad" ? 0 : f.tone === "mid" ? 1 : 2)); }
  if (chosen?.at && !marks.has(chosen.id)) { marks.set(chosen.id, { mark: chosen }); features.push(feature(chosen, `dot||${THING}|1`, 0)); }
  features.push({ type: "Feature", geometry: { type: "Point", coordinates: home }, properties: { id: "home", icon: home_(), size: 0.8, turn: 0, moving: false, label: "", order: 9 /* no name: it would cover the facts close by */ } });
  map.getSource("marks").setData(fc(features));
  const path = chosen?.path?.length > 2 ? chosen.path : null; // two points alone would be a line across the fields
  // the stretch of road or of line that the chosen fact is about
  map.getSource("lines").setData(fc(path ? [{ type: "Feature", geometry: { type: "LineString", coordinates: path }, properties: { color: "#edf1f3" } }] : []));
  map.running = runs; trains();
  rails(runs.length > 0);
  // Names only under the pointer, the list already has them; but a thermometer is there for its number.
  map.tags.set([...here.map((f) => f.mark), ...others].map((m) => ({ id: m.id, at: m.at, color: "#edf1f3", tag: m.id.startsWith("temp-") ? m.tag : null, full: { code: short(m.title, 46), who: short(m.detail || "", 60), move: "" } })));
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
function frame() { // home and what is listed, but never so wide that home is lost
  const points = [home, ...listed().filter((f) => f.km <= 70).map((f) => f.at)], side = (k, f) => f(...points.map((p) => p[k])), least = [0.45, 0.3];
  const low = [0, 1].map((k) => Math.min(side(k, Math.min), home[k] - least[k])), high = [0, 1].map((k) => Math.max(side(k, Math.max), home[k] + least[k]));
  map.fitBounds([low, high], { padding: phone.matches ? 30 : { top: 50, left: 60, right: 60, bottom: 90 }, duration: 0 });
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
  const LAYERS = { layers: ["marks", "moving"] }, under = (p, r) => map.queryRenderedFeatures([[p.x - r, p.y - r], [p.x + r, p.y + r]], LAYERS).filter((f) => f.properties.id !== "home").map((f) => ({ id: f.properties.id, d: Math.hypot(map.project(f.geometry.coordinates).x - p.x, map.project(f.geometry.coordinates).y - p.y) - (marks.get(f.properties.id)?.fact ? 6 : 0) })).sort((a, b) => a.d - b.d)[0]?.id;
  map.on("click", (e) => { const hit = marks.get(under(e.point, 12)) || nearTrain(e.point); hit ? open(hit.mark, hit.fact) : open(null); });
  map.on("mousemove", (e) => { const id = under(e.point, 8) || nearTrain(e.point)?.mark.id || null; map.tags.point(id); map.getCanvas().style.cursor = id ? "pointer" : ""; });
  map.on("zoom", () => { if (map.running?.length) trains(); });
  new ResizeObserver(() => map.resize()).observe($("map"));
  map.ready = true;
}
// A train is a line, not a mark: the one whose head is under the pointer.
const nearTrain = (p) => [...marks.values()].filter((x) => x.mark.run).map((x) => ({ x, q: map.project(x.mark.at) })).map(({ x, q }) => ({ x, d: Math.hypot(q.x - p.x, q.y - p.y) })).filter((o) => o.d < 16).sort((a, b) => a.d - b.d)[0]?.x;

// ---- the card ----
function open(m, fact = null, move = false) {
  const before = chosen?.id; chosen = m;
  const box = $("card"), was = box.hidden;
  box.hidden = !m; document.body.classList.toggle("open", Boolean(m));
  if (m) {
    const close = el("button", { className: "close", ariaLabel: L("Chiudi", "Close") }, icon(CLOSE, 18));
    close.onclick = () => { open(null); $("list").querySelector(`[data-id="${CSS.escape(before || m.id)}"]`)?.focus(); };
    const mark = fact && !moment ? el("button", { className: "mark", ariaPressed: String(seenNow(fact, seen)), textContent: seenNow(fact, seen) ? L("Visto: riportalo in cima", "Seen: bring it back") : L("Segna come visto", "Mark as seen") }) : "";
    if (mark) mark.onclick = () => { if (seenNow(fact, seen)) delete seen[fact.id]; else seen[fact.id] = { ts: now(), tone: fact.tone }; keep("chainhome-seen", seen); open(m, fact); list(); $("card").querySelector(".mark")?.focus(); };
    box.replaceChildren(el("div", { className: "title" }, el("h2", { textContent: m.title }), close), m.detail ? el("p", { textContent: m.detail }) : "", fact ? el("p", { className: "less", textContent: why(fact) }) : "", mark, ...content(m, (s) => open({ at: m.at, ...s })));
    if (m.id !== before) { box.scrollTop = 0; enrich(m, box, () => chosen === m); }
  } else box.replaceChildren();
  for (const row of $("list").querySelectorAll(".row")) { if (row.dataset.id === m?.id) row.setAttribute("aria-current", "true"); else row.removeAttribute("aria-current"); }
  if (was !== box.hidden) map?.resize();
  paint();
  if (m?.at && move && map?.ready) map.easeTo({ center: m.at, zoom: Math.max(map.getZoom(), 9.2), duration: calm.matches ? 0 : 700 });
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

// ---- the last day ----
function day() {
  const bars = hours(data, home, now()), top = Math.max(4, ...bars.map((h) => h.n)), at = moment ? bars.findIndex((h) => h.ts === moment) : 23, one = bars[at] || bars[23];
  const back = el("button", { className: "back", textContent: L("Torna ad adesso", "Back to now") }); back.onclick = () => goTo(null);
  $("day").setAttribute("aria-label", L("Ultime 24 ore", "Last 24 hours"));
  $("day").replaceChildren(el("div", {}, el("div", {}, el("b", { textContent: moment ? when(moment + 3600).replace(/^./, (c) => c.toUpperCase()) : L("Adesso", "Now") }), el("small", { textContent: L(`${one.n} ${one.n === 1 ? "segnale nuovo" : "segnali nuovi"} in quell’ora`, `${one.n} new ${one.n === 1 ? "signal" : "signals"} in that hour`).replace(moment ? "" : "in quell’ora", moment ? "" : "in quest’ora") })), moment ? back : ""),
    el("div", { className: "hours" }, ...bars.map((h, i) => {
      const b = el("button", { className: i > at ? "after" : "", ariaPressed: String(i === at), ariaLabel: L(`Ore ${clock(h.ts)}, ${h.n} segnali nuovi`, `${clock(h.ts)}, ${h.n} new signals`), title: `${clock(h.ts)}: ${h.n}` }, el("i"), el("small", { textContent: i % 4 === 0 ? clock(h.ts) : "" }));
      b.querySelector("i").style.height = `${3 + Math.round(h.n / top * 34)}px`;
      b.onclick = () => goTo(i === 23 ? null : h.ts);
      return b;
    })));
}
async function goTo(ts) { // an hour is shown as it was at its end
  moment = ts; open(null);
  if (ts) { day(); past = await load("replay"); }
  if (moment !== ts) return;
  tell();
}
function tell() {
  if (moment) {
    const at = moment + 3600;
    setClock(at);
    try { all = past ? facts({ ...dayAt(data, { replay: past }, at, home), situations: situationsAt(data.situations, at) }, home, true) : []; } finally { setClock(null); }
  } else all = facts(data, home);
  const same = chosen && all.find((f) => f.id === chosen.id);
  if (same && !document.querySelector("#card video, #card img")) open(same.mark, same); // an open picture is left alone
  list(); day(); buttons(); paint();
}

async function refresh() {
  const [got, health] = await Promise.all([gather(NEEDS), load("status")]);
  data = got; status = health; turn++;
  bar(); tell();
  await fill();
}
async function start() {
  document.documentElement.lang = LOCALE.slice(0, 2);
  const config = await (await fetch("/api/config")).json();
  home = config.home; document.title = L("Da guardare, Chainhome", "To look at, Chainhome");
  document.body.append(el("p", { className: "credit" }, "© OpenStreetMap, OpenFreeMap. Mapzen, AWS Terrain Tiles"));
  bar(); list(); buttons();
  const ready = openMap(config.tiles).catch((error) => console.error(error)); // the list works without the map too
  await refresh();
  await ready;
  if (map?.ready) { frame(); paint(); }
  document.body.dataset.ready = "yes";
  addEventListener("keydown", (e) => { if (e.key === "Escape" && chosen) open(null); });
  setInterval(() => { if (!document.hidden && !moment) refresh().catch((error) => console.warn(error)); }, 60_000);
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
