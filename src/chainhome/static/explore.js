// The thematic paths: a cover, six themes, four steps each. Everything is chosen here so that
// the reader only has to go forward. The page for experts stays at "/".
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { choice, dayNow, style, look, leaveOut } from "./relief.js";
import { dayAt } from "./past.js";
import { FARTHEST, FIRST, NEAREST, RADAR, bandAt, compose, reachAt, reachWords, rings, within } from "./radar.js";
import { tagsOn } from "./tags.js";
import { TONES, picture, trainFeatures } from "./symbols.js";
import { compass, windBox, windOn } from "./wind.js";
import { L, LOCALE, THEMES, around, clock, compared, houseLevel, km, setCentre, setClock, skyline, when } from "./themes.js";

const now = () => Date.now() / 1000;

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((c) => c != null && c !== ""));
  return node;
};
const fc = (features) => ({ type: "FeatureCollection", features });
const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 860px)");
const SVG = "http://www.w3.org/2000/svg";
const icon = (d, size = 22) => {
  const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" })) svg.setAttribute(k, v);
  path.setAttribute("d", d); svg.append(path);
  return svg;
};
const LOGO = "M2 12h20M4 12L7 3l3 9-3 9zM13.500 12l3-9 3 9-3 9z", ARROW = "M5 12h14M13 6l6 6-6 6", BACK = "M15 5l-7 7 7 7", CLOSE = "M6 6l12 12M18 6L6 18";

// ---- data: each address is asked for once a minute at most ----
const SPAN = 48 * 3600, URLS = {
  events: () => `/api/events?since=${Math.floor(now() - SPAN)}&limit=8000`, running: () => "/api/trains", boards: () => "/api/now/trains", cameras: () => "/api/now/cameras", webcams: () => "/api/now/webcams", mine: () => "/api/now/my_webcams",
  stations: () => "/api/stations", cities: () => "/api/cities", replay: () => "/api/replay?hours=24", radarDay: () => "/api/radar?hours=24", radar: () => "/api/radar?hours=3", clouds: () => "/api/clouds", lightning: () => "/api/lightning", planes: () => `/api/tracks?since=${Math.floor(now() - 1800)}&source=adsb_area`,
  military: () => `/api/tracks?since=${Math.floor(now() - 1800)}&source=adsb_military`, cells: () => `/api/cells?since=${Math.floor(now() - 86400)}`, fires: () => "/api/now/fires", air: () => "/api/air", ships: () => "/api/ships", nearShips: () => "/api/ships?near=450",
  infrastructure: () => "/api/infrastructure", sirens: () => "/api/now/sirens", ukraine: () => "/static/ukraine.json", airspace: () => "/api/now/easa_airspace", grid: () => `/api/samples?source=grid&series=mean&since=${Math.floor(now() - 3600)}`, news: () => "/api/now/local_news", line: () => "/api/now/home_line", atlas: () => "/api/now/atlas", networks: () => "/api/now/networks", exchanges: () => "/api/now/exchanges", online: () => "/api/now/services", blocked: () => "/api/now/blocked", cloudflare: () => "/api/now/cf_radar", sigmet: () => "/api/now/sigmet", navarea: () => "/api/now/navarea", travel: () => "/api/now/travel_advice", week: () => "/api/now/week", station: () => "/api/now/home_station", forecasts: () => "/api/forecasts", thermometers: () => "/api/now/thermometers", piedmont: () => "/api/now/arpa_stations", jams: () => "/api/live/traffic", trips: () => "/api/live/trips", services7: () => "/api/history/services?days=7", line24: () => "/api/history/home_line?days=1", grid24: () => "/api/history/grid?days=1", prices: () => "/api/now/power_prices", normal: () => "/api/normal", situations: () => "/api/situations", airliners: () => "/api/now/overhead", cuts: () => "/api/now/power_cuts", italy: () => "/api/now/entsoe", records: () => "/api/records", airYesterday: () => "/api/now/air_piedmont", pollen: () => "/api/now/pollen", smoke: () => "/api/smoke", plants: () => "/api/now/plants", charging: () => "/api/now/charging", airStations: () => "/api/now/air_measured", windStations: () => "/api/now/wind_measured", slides: () => "/api/slides", power: () => "/api/energy", pumps: () => "/api/now/fuel", forecast: () => "/api/now/rain_forecast", breeze: () => "/api/now/wind", meteoalarm: () => "/api/now/meteoalarm", emergencies: () => "/api/now/emergencies", flood: () => "/api/flood", tremor: () => `/api/samples?source=seismograph&series=strength&since=${Math.floor(now() - 3600)}`, seveso: () => "/static/seveso.json", countries: () => "/static/countries.json", cyber: () => `/api/events?source=cyber&since=${Math.floor(now() - 14 * 86400)}`, status: () => "/api/status",
};
const FIXED = new Set(["infrastructure", "ukraine", "countries", "flood", "slides", "seveso"]), memory = new Map();
let home, base, config, spot = null; // home: the centre of everything shown; spot: another place, if one was searched
async function fetched(key) {
  const response = await fetch(URLS[key](), { signal: AbortSignal.timeout(30_000) });
  if (!response.ok) throw new Error(`${key}: ${response.status}`);
  const doc = await response.json();
  if (key === "radar" && doc.active && doc.frames.length) doc.wet = await wet(doc).catch(() => null);
  return doc;
}
// TomTom counts every request and lets nobody keep the answers: only the step that shows them asks.
const COUNTED = new Set(["jams", "trips"]);
const looking = (key) => config.traffic && past == null && !document.hidden && view.theme?.stages[view.stage].needs.includes(key);
function load(key) {
  const old = memory.get(key), counted = COUNTED.has(key);
  if (counted && !looking(key)) { memory.delete(key); return null; }
  if (old && (FIXED.has(key) || Date.now() - old.at < (counted ? 295_000 : 55_000))) return old.doc;
  const doc = fetched(key).catch((error) => { console.warn(error); if (!counted) memory.delete(key); return null; });
  memory.set(key, { at: Date.now(), doc });
  return doc;
}
const gather = async (keys) => Object.fromEntries(await Promise.all([...new Set(keys)].map(async (k) => [k, await load(k)])));

// Does the last radar picture show anything within 30 km of home?
async function wet({ frames, corners }) {
  const picture = new Image();
  picture.src = frames.at(-1).url;
  await picture.decode();
  const canvas = Object.assign(document.createElement("canvas"), { width: picture.width, height: picture.height }), pen = canvas.getContext("2d");
  pen.drawImage(picture, 0, 0);
  const [[west, north], , [east, south]] = corners, y = (lat) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
  const at = ([lon, lat]) => [(lon - west) / (east - west) * canvas.width, (y(north) - y(lat)) / (y(north) - y(south)) * canvas.height];
  const [[w, s], [e, n]] = around(home, 30), [x0, y0] = at([w, n]), [x1, y1] = at([e, s]), [cx, cy] = at(home);
  if (cx < 0 || cy < 0 || cx > canvas.width || cy > canvas.height) return null; // home is outside the picture
  const { data, width, height } = pen.getImageData(x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0));
  let painted = 0;
  for (let i = 3; i < data.length; i += 4) painted += data[i] > 40;
  return painted / (width * height) > 0.004; // a few lone pixels are noise
}

// ---- stages turned into something to show ----
let sources = new Map();
function health(stage) {
  const known = stage.sources.map((s) => sources.get(s)).filter(Boolean);
  if (!sources.size || known.some((s) => s.state === "ok")) return null;
  if (known.length && known.every((s) => s.state === "starting")) return L("Prima lettura in corso.", "First reading under way.");
  const last = Math.max(0, ...known.map((s) => s.data_ts || 0));
  return known.length ? (last ? L(`Ultimo aggiornamento: ${when(last)}.`, `No fresh data since ${when(last)}.`) : L("La fonte non risponde.", "The source does not answer.")) : L("Questa fonte non è attivata.", "This source is not active here.");
}
function build(stage, data) {
  if (stage.parts) return compose(stage, data, build, home);
  if (spot && ((stage.italian && !spot.italian) || (stage.reach && km(base, home) > stage.reach))) {
    return { marks: [], items: [], brief: L("fuori zona", "not covered"), empty: L("Qui questi dati non arrivano: coprono solo la zona intorno a casa.", "No data here: it covers only the area around home.") };
  }
  const down = health(stage), missing = stage.needs.filter((k) => k !== "normal" || stage.needs.length === 1).every((k) => !data[k]);
  if (missing && stage.needs.every((k) => COUNTED.has(k)) && !stage.needs.some(looking)) return { marks: [], items: [], brief: "", empty: "" }; // asked when it is opened
  if (missing) return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: L("Dati non disponibili in questo momento.", "The data is not arriving right now."), down };
  try {
    const doc = stage.build(data, home), said = stage.usual && !down && compared(data.normal, stage.usual, !spot);
    if (said) doc.more = [said, doc.more].filter(Boolean).join(" ");
    // Something fresh from another source is worth showing without an alarm.
    if (down && !stage.sources.some((s) => sources.has(s)) && doc.items.length) return doc;
    return down ? { ...doc, brief: L("non aggiornati", "not fresh"), news: null, empty: doc.items.length ? doc.empty : "", down } : doc;
  } catch (error) { console.error(stage.id, error); return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: L("Dati non leggibili.", "This data cannot be read."), down }; }
}
const checkup = async () => { sources = new Map(((await load("status"))?.sources || []).map((s) => [s.source, s])); };
const headline = (docs) => docs.map((d) => d.news).filter(Boolean).reduce((best, n) => (!best || n.rank > best.rank ? n : best), null)
  || { rank: -1, text: L("Dati non ancora disponibili", "No data for now") };
const colour = (tone, theme) => (tone?.startsWith?.("#") ? tone : tone === "theme" || !TONES[tone] ? theme.color : TONES[tone]);

// ---- day or night, always dark ----
const isDay = () => dayNow(home, choice.get());

// ---- the map ----
function drawIcon(map, id) {
  const [shape, fill] = id.split("|");
  if (!map.hasImage(id)) map.addImage(id, picture(shape, fill), { pixelRatio: 2 });
}
function makeMap(container, options = {}) {
  const map = new maplibregl.Map({ container, style: style(config.tiles), attributionControl: false, maxPitch: 75, pixelRatio: Math.min(devicePixelRatio, 2), ...options });
  map.on("error", (e) => console.warn(e.error?.message));
  return map;
}
const point = (m, theme) => ({ type: "Feature", geometry: { type: "Point", coordinates: m.at }, properties: { id: m.id, icon: `${m.shape}|${colour(m.tone, theme)}`, size: m.size || 1, turn: m.turn || 0, moving: ["plane", "heli", "ship"].includes(m.shape), label: m.label || "", order: m.tone === "bad" ? 0 : m.tone === "mid" ? 1 : m.label ? 2 : 3 } });
const BLANK = { url: "/static/blank.png", coordinates: [[-0.01, 0.01], [0.01, 0.01], [0.01, -0.01], [-0.01, -0.01]] };
// Drawn again at every zoom: their length on the map changes with it.
const setTrains = (map) => map.getSource("trains").setData(fc((map.running || []).flatMap(({ train, ways }) => trainFeatures(train, ways, now(), map.getZoom()))));
const HOME = () => ({ id: "home", at: home, shape: "house", tone: "ok", size: 1.05, label: spot?.name || L("Casa", "Home"), title: spot?.name || L("Casa", "Home"), detail: "" });
// What a mark says under the pointer: its own label if that has more than a name, or its title and detail.
const clip = (text, n) => (text.length > n ? `${text.slice(0, n).replace(/[\s,.;:]+\S*$/, "")}…` : text);
function whole(m) {
  if (m.tag && !m.tag.small && (m.tag.who || m.tag.move)) return m.tag;
  const text = m.detail || "", at = text.length > 46 ? Math.max(text.lastIndexOf(" ", 46), 20) : text.length;
  return { code: clip(m.title, 44), who: text.slice(0, at), move: clip(text.slice(at).trim(), 46) };
}
function setMarks(map, doc, theme) {
  if (view.theme && !doc.marks.some((m) => m.shape === "house")) doc.marks.push(HOME());
  const features = doc.marks.map((m) => point(m, theme));
  for (const id of new Set(features.map((f) => f.properties.icon))) drawIcon(map, id);
  map.getSource("marks").setData(fc(features));
  // The most telling first: they choose their place before the others.
  const telling = new Set((doc.items || []).map((i) => i.id)), rank = (m) => (telling.has(m.id) ? 0 : m.tone === "quiet" ? 2 : 1);
  map.tags?.set(doc.marks.filter((m) => m.title && m.shape !== "house").sort((a, b) => rank(a) - rank(b)).map((m) => ({ id: m.id, at: m.at, color: colour(m.tone, theme), tag: m.tag || (m.label ? { code: m.label } : null), full: whole(m) })));
  const names = doc.marks.map((m) => m.tag?.small ? "" : m.tag?.code || m.label).filter(Boolean).sort();
  if (map.tags && names.join() !== map.named) { map.named = names.join(); leaveOut(map, names); }
  map.running = doc.marks.filter((m) => m.run).map((m) => m.run);
  setTrains(map);
}
function paint(map, doc, theme, samePicture) {
  const paths = doc.marks.filter((m) => m.path).map((m) => ({ type: "Feature", geometry: { type: "LineString", coordinates: m.path }, properties: { color: colour(m.tone, theme) } }));
  setMarks(map, doc, theme);
  map.getSource("lines").setData(fc([...(doc.lines || []).map((f) => ({ ...f, properties: { color: colour(f.properties.tone, theme) } })), ...paths]));
  map.getSource("shade").setData(fc((doc.shade || []).map((f) => ({ ...f, properties: { color: colour(f.properties.tone, theme) } }))));
  rails(map, Boolean(doc.rails));
  const shown = doc.picture, flow = Boolean(doc.flow && config.traffic && past == null);
  if (flow && !map.getSource("flow")) { map.addSource("flow", { type: "raster", tiles: [`${location.origin}/api/traffic/{z}/{x}/{y}.png`], tileSize: 512, minzoom: 5, maxzoom: 16, attribution: "© TomTom" }); map.addLayer({ id: "flow", type: "raster", source: "flow", paint: { "raster-opacity": 0.85 } }, "lines"); }
  if (map.getLayer("flow")) map.setLayoutProperty("flow", "visibility", flow ? "visible" : "none");
  for (const node of document.querySelectorAll(".credit .tomtom")) node.hidden = !flow;
  map.setPaintProperty("picture", "raster-opacity", shown ? shown.opacity : 0);
  if (!samePicture) map.getSource("picture").updateImage(shown ? { url: shown.frames.at(-1).url, coordinates: shown.corners } : BLANK);
}
// The railways under the trains; the roads step back, or they would look like the lines.
let railways = null;
function rails(map, on) {
  if (on) railways ||= fetch("/api/rails?20261227").then((r) => r.json()).then((f) => map.getSource("rails").setData(f)).catch(() => { railways = null; });
  for (const id of ["rails-edge", "rails", "rails-ties"]) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
  for (const id of ["motor", "main", "minor", "street"]) map.setPaintProperty(id, "line-opacity", on ? ["interpolate", ["linear"], ["zoom"], 10.5, 0.3, 12.5, 0.9] : 1);
}
let gusts = null; // the animated wind, made when it is first wanted
function blow(doc) {
  if (!doc?.wind) { gusts?.close(); return; }
  if (!gusts) {
    gusts = windBox(map, windOn(map, "border"), { slider: L("Ora del vento", "Hour of the wind"), play: L("Fai scorrere le prossime ore", "Play the next hours"), pause: L("Ferma", "Pause"), title: (ts) => L(`Vento delle ${clock(ts)}`, `Wind at ${clock(ts)}`), here: (kmh, from) => L(`${kmh} km/h da ${{ W: "O", NW: "NO", SW: "SO" }[compass(from)] || compass(from)}`, `${kmh} km/h from ${compass(from)}`) });
    document.body.append(gusts.box);
  }
  gusts.open().catch((error) => console.warn(error));
}
const travelTime = (ms) => (calm.matches ? 0 : ms);

// ---- the page ----
let map, view = { theme: null, stage: 0, docs: [], data: {} }, chosen = null, turn = 0, playing = null;
const ready = (m) => new Promise((done) => (m.isStyleLoaded() ? done() : m.once("load", done)));
const tail = () => (spot ? `?${new URLSearchParams({ at: spot.at.map((v) => v.toFixed(3)).join(), name: spot.name, it: Number(spot.italian) })}` : "");
const link = (theme, stage = 0) => `#/${theme ? `${theme.id}/${stage + 1}` : ""}${tail()}`;
const go = (theme, stage = 0) => { location.hash = link(theme, stage); };
function readSpot() {
  const q = new URLSearchParams(location.hash.split("?")[1] || ""), at = (q.get("at") || "").split(",").map(Number);
  return at.length === 2 && at.every(Number.isFinite) && Math.abs(at[0]) <= 180 && Math.abs(at[1]) <= 80 ? { at, name: (q.get("name") || L("questo luogo", "this place")).slice(0, 60), italian: q.get("it") === "1" } : null;
}
function moveTo(next) { // everything is told again around another place, or around home
  if (JSON.stringify(next) === JSON.stringify(spot)) return false;
  spot = next; home = spot?.at || base; setCentre(spot?.name || "");
  memory.delete("radar"); // it says whether it rains here
  return true;
}
const place = () => {
  const [, id, step] = location.hash.replace(/^#/, "").split("?")[0].split("/"), theme = [...THEMES, RADAR].find((t) => t.id === id) || null;
  return { theme, stage: theme ? Math.min(Math.max((parseInt(step, 10) || 1) - 1, 0), theme.stages.length - 1) : 0 };
};

function dress() {
  const day = isDay();
  document.documentElement.dataset.light = day ? "day" : "night";
  if (map && view.theme) look(map, day, view.theme.id);
  else if (!view.theme && home) showScene();
}
const greeting = () => {
  const d = new Date(), h = d.getHours(), name = d.toLocaleDateString(LOCALE, { weekday: "long" });
  const part = h < 5 ? L("notte", "night") : h < 13 ? L("mattina", "morning") : h < 18 ? L("pomeriggio", "afternoon") : L("sera", "evening");
  return `${name.charAt(0).toUpperCase()}${name.slice(1)} ${part}.`;
};

const credit = () => el("p", { className: "credit" }, "© OpenStreetMap, OpenFreeMap. ", L("Rilievo: ", "Relief: "), "Mapzen, AWS Terrain Tiles. ", el("span", { className: "tomtom", textContent: L("Traffico: © TomTom. ", "Traffic: © TomTom. "), hidden: true }), el("a", { href: "/status", textContent: L("Fonti dei dati", "Data sources") }));
function cover() {
  const cards = THEMES.filter((t) => t.id !== "now").map((theme) => {
    const card = el("a", { href: link(theme), className: "theme" },
      el("span", { className: "sign" }, icon(theme.icon, 30)), el("span", { className: "words" }, el("b", { textContent: theme.name }), el("span", { className: "news", textContent: cached[theme.id]?.text || "…" })));
    card.style.setProperty("--tint", theme.color);
    card.dataset.theme = theme.id;
    return card;
  });
  $("page").className = "cover";
  $("page").replaceChildren(
    el("header", {}, el("span", { className: "brand" }, icon(LOGO, 28), el("span", { textContent: "Chainhome" })), el("span", { className: "tools" }, finder(), el("a", { className: "plain scope", href: link(RADAR) }, icon(RADAR.icon, 20), "Radar"), el("a", { className: "plain", id: "sources", href: "/status", textContent: L("Fonti", "Sources") }), el("a", { className: "plain", href: "/expert", textContent: L("Modalità esperto", "Expert view") }), el("a", { className: "plain gear", href: "/settings", ariaLabel: L("Impostazioni", "Settings"), title: L("Impostazioni", "Settings") }, icon("M4 7h9M17 7h3M4 17h3M11 17h9M15 4.500v5M9 14.500v5", 21)))),
    el("div", { className: "intro" }, el("h1", { textContent: spot ? L(`Che cosa succede intorno a ${spot.name}`, `What is happening around ${spot.name}`) : L("Che cosa succede intorno a noi", "What is happening around us") }), el("p", {}, el("span", { id: "summary", textContent: greeting(), role: "status" }), " ", el("span", { id: "weather" })),
      spot ? el("a", { className: "plain homeward", href: "#/", textContent: L("Torna a casa", "Back home") }) : ""),
    spot ? "" : el("a", { className: "house", id: "house", href: link(THEMES[0]), hidden: true }),
    el("nav", { className: "themes", ariaLabel: L("Percorsi", "Paths") }, ...cards), credit());
}
// What concerns the house, before everything else.
function fillHouse(doc) {
  const box = $("house");
  if (!box || !doc) return null;
  const { words, tone, list } = houseLevel(doc, home);
  box.dataset.tone = tone; box.hidden = false;
  box.replaceChildren(el("b", {}, el("i"), words), ...(list.length ? [el("ul", {}, ...list.map((s) => el("li", {}, s.title, el("small", { textContent: s.sure }))))] : []), icon(ARROW, 20));
  return list;
}
// The cover must be light: no live map, no data that only a path needs, and the headlines read
// one path at a time, every few minutes. What was found last is shown at once.
let coverRun = 0, cached = (() => { try { return JSON.parse(localStorage.getItem("chainhome-cover")) || {}; } catch { return {}; } })();
const HEAVY = new Set(["infrastructure", "cameras", "webcams", "mine", "countries", "ukraine", "flood", "slides", "seveso", "ships", "radar", "services7", "line24", "grid24", "prices", "pumps", "charging", "records", "airYesterday", "pollen", "travel", "situations"]);
const COVER_EVERY = 5 * 60_000;
const breathe = () => new Promise((done) => (window.requestIdleCallback ? requestIdleCallback(done, { timeout: 400 }) : setTimeout(done, 30)));
function tell(theme, news) {
  const line = document.querySelector(`[data-theme="${theme.id}"] .news`);
  if (line && news) { line.textContent = news.text; line.dataset.tone = news.rank > 0 ? news.tone || "" : ""; }
}
async function fillCover() {
  const run = ++coverRun, over = () => run !== coverRun || view.theme;
  if (!spot) for (const theme of THEMES) tell(theme, cached[theme.id]);
  await checkup();
  const engine = !spot && await load("situations");
  if (over()) return;
  const bad = [...sources.values()].filter((s) => s.state === "blind" || s.state === "stale" || (s.state === "ok" && (s.error ? s.failures > 1 : s.note?.includes("PARTIAL")))).length, button = $("sources");
  if (button) { button.replaceChildren(L("Fonti", "Sources"), ...(bad ? [el("i", { textContent: bad, title: L("con un problema", "with a problem") })] : [])); }
  const told = engine && fillHouse(engine), [week, own] = spot ? [] : (await Promise.all([load("week"), load("station")])).map((d) => d?.features[0]?.properties);
  if (over()) return;
  if ($("weather")) $("weather").textContent = week ? skyline(week, own && Date.now() / 1000 - own.ts < 3600 ? own : null) : "";
  if (spot || !cached.at || Date.now() - cached.at > COVER_EVERY) {
    const fresh = {};
    for (const theme of THEMES.filter((t) => t.id !== "now")) {
      const needs = [...new Set(theme.stages.flatMap((s) => s.needs))], light = needs.filter((k) => !HEAVY.has(k)), data = await gather(needs.includes("ships") ? [...light, "nearShips"] : light);
      await breathe();
      if (over()) return;
      data.ships = data.nearShips;
      fresh[theme.id] = headline(theme.stages.filter((s) => !s.needs.every((k) => HEAVY.has(k) && k !== "ships")).map((s) => build(s, data)));
      tell(theme, fresh[theme.id]);
    }
    if (spot) cached = { ...cached, spot: fresh }; else { cached = { ...fresh, at: Date.now() }; try { localStorage.setItem("chainhome-cover", JSON.stringify(cached)); } catch { /* private window */ } }
  }
  if (over() || !$("summary")) return;
  const all = spot ? cached.spot : cached, top = THEMES.map((t) => all[t.id]).filter((n) => n?.rank >= 2).sort((a, b) => b.rank - a.rank).slice(0, 2).map((n) => n.text.charAt(0).toLowerCase() + n.text.slice(1));
  $("summary").textContent = told?.length ? greeting() : `${greeting()} ${top.length ? `${L("Da sapere:", "Worth knowing:")} ${top.join("; ")}.` : L("Nulla di particolare da segnalare.", "Nothing in particular in the data so far.")}`;
  scenery(run);
}
// Behind the cover lies a picture of the place, drawn by the map once and then kept.
const pictures = new Map();
const sceneKey = () => `chainhome-scene-1-${isDay() ? "day" : "night"}-${innerWidth < innerHeight ? "tall" : "wide"}-${home.map((v) => v.toFixed(2)).join()}`;
function showScene() {
  let shot = pictures.get(sceneKey());
  if (!shot) { try { shot = localStorage.getItem(sceneKey()); } catch { /* private window */ } }
  $("scene").style.backgroundImage = shot ? `url(${shot})` : "";
  return Boolean(shot);
}
async function scenery(run) {
  if (showScene()) return;
  const key = sceneKey(), stopped = () => run !== coverRun || view.theme;
  try {
    await openMap();
    if (stopped()) return;
    look(map, isDay(), "cover");
    paint(map, { marks: [] }, THEMES[0]);
    map.setPadding({ top: 0, bottom: phone.matches ? innerHeight * 0.35 : 0, left: 0, right: 0 });
    map.setTerrain({ source: "terrain", exaggeration: 2.1 });
    map.jumpTo({ center: home, zoom: 11, pitch: phone.matches ? 60 : 66, bearing: 180 });
    await new Promise((done) => { const stop = setTimeout(done, 25_000); map.once("idle", () => { clearTimeout(stop); done(); }); });
    if (stopped()) return;
    // The drawing can be read only while it is being made.
    const shot = await new Promise((done) => { map.once("render", () => done(map.getCanvas().toDataURL("image/jpeg", 0.8))); map.triggerRepaint(); });
    if (stopped()) return;
    pictures.set(key, shot);
    if (!spot) try { for (const old of Object.keys(localStorage)) if (old.startsWith("chainhome-scene") && old.split("-").slice(-1)[0] !== key.split("-").slice(-1)[0]) localStorage.removeItem(old); localStorage.setItem(key, shot); } catch { /* full or private: drawn again next time */ }
    showScene();
    map.setTerrain(null);
  } catch (error) { console.warn(error); }
}

function path() {
  const { theme } = view, page = $("page");
  page.className = "path";
  page.style.setProperty("--tint", theme.color);
  const tabs = THEMES.map((t) => {
    const tab = el("a", { href: link(t), ariaLabel: t.name, title: t.name }, icon(t.icon, 20), el("span", { textContent: t.short }));
    tab.style.setProperty("--tint", t.color);
    if (t === theme) tab.setAttribute("aria-current", "page");
    return tab;
  });
  page.replaceChildren(el("nav", { className: "tabs", ariaLabel: L("Percorsi", "Paths") }, el("a", { href: link(null), className: "home", ariaLabel: L("Pagina principale", "Home page") }, icon(BACK, 21)), ...tabs), el("aside", {},
    el("div", { className: "top" }, el("a", { className: "back", href: link(null) }, icon(BACK, 18), L("Pagina principale", "Home page")), spot ? el("a", { className: "back", href: `#/${theme.id}/1`, title: L("Torna a casa", "Back home") }, spot.name, icon(CLOSE, 16)) : ""),
    el("div", { className: "head" }, el("h1", { textContent: theme.name }), el("p", { id: "headline", textContent: theme.about })),
    el("div", { className: "stages", id: "stages" }), el("button", { className: "next", id: "next" })),
  credit());
  page.querySelector('[aria-current]')?.scrollIntoView({ block: "nearest", inline: "center" });
}
function stages() {
  const { theme, stage, docs } = view, box = $("stages");
  box.onscroll = () => box.classList.toggle("down", box.scrollTop > 4);
  if (!box) return;
  const news = headline(docs), focus = [...box.querySelectorAll("button")].indexOf(document.activeElement);
  if (docs.length) { $("headline").textContent = news.head || news.text; $("headline").dataset.tone = news.rank > 0 ? news.tone || "" : ""; }
  box.replaceChildren(...theme.stages.map((s, i) => {
    const doc = docs[i], on = i === stage;
    const button = el("button", { className: "step", ariaExpanded: String(on) }, el("i", { textContent: i + 1 }), el("b", { textContent: s.name }), el("span", { textContent: doc?.brief || "" }));
    button.onclick = () => go(theme, i);
    const part = el("section", { className: on ? "on" : "" }, button);
    if (on && doc) {
      const body = el("div", { className: "items" }, past != null ? el("p", { className: "down", textContent: `${L("Com’era ", "As it was ")}${when(past)}` }) : "", doc.down ? el("p", { className: "down", textContent: doc.down }) : "");
      for (const item of doc.items) {
        const row = el(item.at || item.links ? "button" : "div", { className: "item" }, el("i"), el("span", {}, el("b", { textContent: item.title }), el("small", { textContent: item.detail || "" })));
        row.firstChild.style.background = colour(item.tone, theme);
        if (item.at || item.links) row.onclick = () => choose(doc.marks.find((m) => m.id === item.id) || item, true);
        body.append(row);
      }
      if (!doc.items.length && doc.empty) body.append(el("p", { textContent: doc.empty }));
      if (phone.matches) for (const chart of doc.charts || []) if (chart) body.append(chart);
      if (phone.matches && doc.legend) body.append(key(doc, theme));
      if (doc.more) body.append(el("p", { textContent: doc.more }));
      part.append(body);
    }
    return part;
  }));
  sheet(docs[stage], theme.stages[stage]);
  controls(docs[stage], theme);
  if (focus >= 0) box.querySelectorAll("button")[focus]?.focus({ preventScroll: true }); // a refresh must not lose the place
  const last = stage === theme.stages.length - 1, next = $("next");
  next.replaceChildren(last ? L("Pagina principale", "Home page") : `${L("Avanti:", "Next:")} ${theme.stages[stage + 1].name}`, icon(ARROW));
  next.onclick = () => (last ? go(null) : go(theme, stage + 1));
}
// What the colours mean, and the buttons for who has no wheel.
const key = (doc, theme) => el("ul", { className: "key", ariaLabel: L("Legenda", "Legend") }, ...doc.legend.map(([tone, name]) => { const dot = el("i"); dot.style.background = colour(tone, theme); return el("li", {}, dot, name); }));
function controls(doc, theme) {
  const box = $("controls"), press = (d, name, act) => { const b = el("button", { ariaLabel: name, title: name }, icon(d, 20)); b.onclick = act; return b; };
  box.hidden = !theme || phone.matches || Boolean(doc?.wide && !folded && doc.charts?.some(Boolean));
  if (box.hidden) { box.replaceChildren(); return; }
  box.replaceChildren(...(doc?.legend ? [key(doc, theme)] : []), el("div", {}, press("M12 5v14M5 12h14", L("Avvicina", "Zoom in"), () => map.zoomIn()), press("M5 12h14", L("Allontana", "Zoom out"), () => map.zoomOut()), press("M4 11l8-7 8 7M6 10v10h12V10", L("Torna all’inquadratura iniziale", "Back to the first view"), frame)));
}
// Charts and tables lie over the part of the map that is not needed: beside it, or on all of it.
let folded = false;
function sheet(doc, stage) {
  const box = $("sheet"), charts = (!phone.matches && doc?.charts || []).filter(Boolean), kept = box.dataset.stage === stage?.id ? box.scrollTop : 0;
  box.hidden = !charts.length;
  if (box.hidden) { box.replaceChildren(); return; }
  box.dataset.stage = stage.id;
  box.className = `${doc.wide ? "wide" : ""} ${folded ? "folded" : ""}`;
  const fold = el("button", { className: "plain", textContent: folded ? L("Mostra grafici e tabelle", "Show charts and tables") : L("Nascondi", "Hide"), ariaExpanded: String(!folded) });
  fold.onclick = () => { folded = !folded; sheet(doc, stage); };
  box.replaceChildren(el("div", { className: "sheet-top" }, folded ? "" : el("h2", { textContent: stage.name }), fold), ...(folded ? [] : [el("div", { className: "sheet-body" }, ...charts)]));
  box.scrollTop = kept;
}
const beside = () => { const doc = view.docs[view.stage]; return !phone.matches && !folded && !doc?.wide && doc?.charts?.some(Boolean); };
const padding = () => (phone.matches ? { top: 90, bottom: Math.round(innerHeight * 0.5), left: 24, right: 24 } : { top: 100, bottom: view.docs[view.stage]?.legend ? 125 : 85, left: 470, right: beside() ? 480 : 60 });
function frame() {
  map.fitBounds(view.theme.stages[view.stage].view(view.data, home), { padding: padding(), pitch: 0, bearing: 0, duration: travelTime(1600), maxZoom: 12 });
}
async function showStage(move) {
  const { theme, stage } = view, run = ++turn;
  stages();
  leavePast();
  if (move) { player(null); pick(null); }
  const [data] = await Promise.all([gather(theme.stages.flatMap((s) => s.needs)), checkup()]);
  if (run !== turn) return;
  view.data = data;
  view.docs = theme.stages.map((s) => build(s, data));
  stages();
  if (move) { // the open step is brought into sight, as little as needed: on a phone the list hides it
    const box = $("stages"), all = box.getBoundingClientRect(), one = box.children[stage].getBoundingClientRect();
    if (one.top < all.top) box.scrollTop -= all.top - one.top;
    else if (one.bottom > all.bottom) box.scrollTop += Math.min(one.bottom - all.bottom, one.top - all.top);
  }
  paint(map, view.docs[stage], theme);
  blow(view.docs[stage]);
  if (move || $("player").hidden) player(theme.stages[stage]);
  if (move) frame();
}

// ---- the radar: the wheel, or two fingers, is the only control ----
const HANDS = ["dragPan", "dragRotate", "keyboard", "doubleClickZoom", "boxZoom", "touchPitch"];
function hold(still) { // home stays in the middle of the screen
  for (const name of HANDS) map[name][still ? "disable" : "enable"]();
  for (const name of ["scrollZoom", "touchZoomRotate"]) { map[name].disable(); map[name].enable(still ? { around: "center" } : undefined); }
  map.touchZoomRotate[still ? "disableRotation" : "enableRotation"]();
  map.setMinZoom(still ? FARTHEST : null); map.setMaxZoom(still ? NEAREST : null);
  if (!still) { map.getSource("rings").setData(fc([])); ringed = ""; }
}
let ringed = "", telling = 0, scope = null; // the zoom is kept while the page is open
function radarPage() {
  const page = $("page");
  page.className = "radar"; page.style.setProperty("--tint", RADAR.color);
  page.replaceChildren(el("div", { className: "sweep", ariaHidden: "true" }), el("aside", {},
    el("div", { className: "top" }, el("a", { className: "back", href: link(null) }, icon(BACK, 18), L("Pagina principale", "Home page"))),
    el("h1", { id: "band" }), el("p", { id: "reach" }), el("ul", { id: "readout", ariaLive: "polite" }),
    el("p", { className: "hint", textContent: phone.matches ? L("Avvicina o allontana con due dita: cambia quello che vedi.", "Pinch to go near or far: what you see changes.") : L("Scorri con la rotella per avvicinarti o allontanarti: cambia quello che vedi.", "Scroll to go near or far: what you see changes.") })), credit());
}
function readout() {
  const band = RADAR.stages[view.stage], doc = view.docs[view.stage];
  if (!$("band")) return;
  $("band").textContent = band.name;
  $("readout").replaceChildren(...(doc ? within(doc.readout, reachAt(map)).map((r) => { const dot = el("i"); dot.style.background = r.tone ? colour(r.tone, RADAR) : r.color; return el("li", {}, dot, el("a", { href: r.to + tail(), textContent: r.name }), el("span", { textContent: r.text })); }) : [el("li", { textContent: L("Raccolgo i dati…", "Collecting the data…") })]));
}
function scale() { // at every movement of the wheel
  if (view.theme !== RADAR) return;
  scope = map.getZoom();
  const km = reachAt(map), drawn = rings(home, km), at = bandAt(scope, view.stage);
  $("reach").textContent = reachWords(km).replace(L("casa", "home"), spot?.name || L("casa", "home"));
  if (drawn.key !== ringed) { ringed = drawn.key; map.getSource("rings").setData(fc(drawn.features)); }
  if (at === view.stage) { if (view.docs[at]) { clearTimeout(telling); telling = setTimeout(readout, 120); } return; }
  view.stage = at; pick(null);
  drawBand();
}
async function drawBand() {
  const run = ++turn, at = view.stage, band = RADAR.stages[at];
  readout();
  if (view.docs[at]) paint(map, view.docs[at], RADAR);
  const [data] = await Promise.all([gather(band.needs), checkup()]);
  if (run !== turn || view.theme !== RADAR) return;
  Object.assign(view.data, data);
  view.docs[at] = build(band, view.data);
  readout();
  paint(map, view.docs[at], RADAR);
  for (const other of RADAR.stages) gather(other.needs); // the next scale opens at once
}

// ---- the day, played back in steps of ten minutes ----
const STEPS = 144, STEP = 600;
let past = null; // the moment shown, null for now
function leavePast() {
  clearInterval(playing); playing = null;
  if (past == null) return;
  past = null;
  if (view.live) view.docs = view.live;
}
function player(stage) {
  clearInterval(playing); playing = null;
  const box = $("player");
  box.hidden = !stage?.replay;
  if (box.hidden) { box.replaceChildren(); return; }
  const play = L("Rivedi la giornata", "Play back the day"), label = el("output", { textContent: L("adesso", "now") }), bar = el("input", { type: "range", min: 0, max: STEPS, value: STEPS, ariaLabel: L("Ora mostrata", "Time shown") }), button = el("button", { textContent: play });
  let start = 0, day = null, drawn = "";
  const stop = () => { clearInterval(playing); playing = null; button.textContent = play; };
  const ready = async () => {
    if (day && past != null) return true;
    button.textContent = L("Preparo la giornata…", "Getting the day ready…");
    const run = turn, got = await gather(stage.id === "rain" ? ["replay", "radarDay"] : ["replay"]);
    if (run !== turn) return false;
    button.textContent = got.replay ? play : L("Non disponibile adesso", "Not available now");
    if (!got.replay || !view.docs.length) return false;
    day = got; start = Math.floor(now() / STEP) * STEP - STEPS * STEP; view.live = view.docs; drawn = "";
    return true;
  };
  const show = (i, words) => {
    bar.value = i;
    if (i >= STEPS) { // back to the present
      stop(); leavePast(); label.textContent = L("adesso", "now"); stages(); paint(map, view.docs[view.stage], view.theme);
      return;
    }
    past = start + i * STEP;
    label.textContent = clock(past);
    setClock(past);
    let doc;
    try { doc = stage.build(dayAt(view.data, day, past, home), home); } catch (error) { console.error(error); doc = { marks: [], items: [], brief: "", empty: "" }; } finally { setClock(null); }
    // Nothing recorded is not the same as nothing happened: the collection may have been off.
    if (!doc.marks.length && !doc.items.length && !doc.shade?.length && !doc.picture) doc = { ...doc, brief: L("nulla di registrato", "nothing recorded"), empty: L("Per quest’ora non c’è nulla di registrato. Può darsi che non sia successo niente, o che la raccolta fosse ferma.", "Nothing was recorded for this time. Maybe nothing happened, or the collection was off."), more: "" };
    view.docs = view.live.map((d, k) => (k === view.stage ? doc : d));
    const url = doc.picture?.frames.at(-1).url || "";
    paint(map, doc, view.theme, url === drawn);
    drawn = url;
    if (words) stages();
  };
  bar.oninput = async () => { const i = Number(bar.value); stop(); if (await ready()) show(i, true); };
  button.onclick = async () => {
    if (playing) { stop(); stages(); return; }
    pick(null);
    let i = past == null ? 0 : Number(bar.value);
    if (!await ready() || playing) return;
    button.textContent = L("Ferma", "Stop");
    show(i, true);
    playing = setInterval(() => { i++; show(i, i % 6 === 0); }, stage.id === "rain" ? 260 : 170);
  };
  box.replaceChildren(button, bar, label);
}

// ---- looking for a place ----
function finder() {
  if (!config.geocoder) return "";
  const input = el("input", { type: "search", placeholder: L("Cerca un luogo", "Find a place"), ariaLabel: L("Cerca un luogo", "Find a place"), autocomplete: "off", maxLength: 100 }), found = el("ul", { className: "found", role: "status" }), form = el("form", { className: "finder", role: "search" }, input, found);
  const say = (text) => found.replaceChildren(el("li", { textContent: text }));
  form.onsubmit = async (e) => {
    e.preventDefault();
    const words = input.value.trim();
    if (words.length < 2) return;
    say(L("Cerco…", "Looking…"));
    try {
      const response = await fetch(`/api/search?q=${encodeURIComponent(words)}&lang=${LOCALE.slice(0, 2)}`);
      if (!response.ok) throw new Error(response.status);
      const places = await response.json();
      if (!places.length) { say(L("Nessun luogo con questo nome.", "No place with this name.")); return; }
      found.replaceChildren(...places.map((p) => {
        const parts = p.name.split(", "), button = el("button", { type: "button" }, el("b", { textContent: parts[0] }), el("small", { textContent: parts.slice(1).filter((x) => !/^\d+$/.test(x)).join(", ") }));
        button.onclick = () => { location.hash = `/?${new URLSearchParams({ at: `${p.lon.toFixed(3)},${p.lat.toFixed(3)}`, name: parts[0], it: Number(["Italia", "Italy"].includes(parts.at(-1))) })}`; };
        return el("li", {}, button);
      }));
    } catch (error) { console.warn(error); say(L("La ricerca non risponde. Riprova tra poco.", "The search does not answer. Try again shortly.")); }
  };
  input.oninput = () => { if (!input.value) found.replaceChildren(); };
  return form;
}

// ---- the card of one thing ----
function gauge({ value, thresholds }) {
  const top = thresholds.at(-1), low = Math.min(value, thresholds[0] - (top - thresholds[0]) * 1.5), high = Math.max(value, top) + (top - low) * 0.12, at = (v) => (v - low) / (high - low) * 100;
  const bar = el("div", { className: "bar" }), stops = [low, ...thresholds, high];
  stops.slice(0, -1).forEach((from, i) => { const part = el("i"); part.style.width = `${at(stops[i + 1]) - at(from)}%`; part.dataset.level = i; bar.append(part); });
  const dot = el("b"); dot.style.left = `${Math.min(97, Math.max(3, at(value)))}%`; bar.append(dot);
  const f = (v) => v.toLocaleString(LOCALE, { maximumFractionDigits: 2 }).replace("-", "−");
  return el("div", { className: "gauge", role: "img", ariaLabel: L(`Livello ${f(value)} metri, soglie ${thresholds.map(f).join(", ")}`, `Level ${f(value)} metres, thresholds ${thresholds.map(f).join(", ")}`) }, bar,
    el("p", {}, el("span", { textContent: L("adesso", "now") + ` ${f(value)} m` }), el("span", { textContent: L("attenzione", "attention") + ` ${f(thresholds[0])}` }), el("span", { textContent: L("pericolo", "danger") + ` ${f(top)}` })));
}
const outside = (href, text) => el("a", { href, target: "_blank", rel: "noopener noreferrer", textContent: text });
const minute = () => Math.floor(now() / 60);
function media(m) {
  const box = el("div", { className: "media" }), failed = () => box.replaceChildren(el("p", { textContent: L("Immagine non disponibile.", "The picture does not open now.") }));
  if (m.windy) {
    box.append(el("p", { textContent: L("Carico l’immagine…", "Asking for the picture…") }));
    fetch(`/api/webcams/${m.windy}`).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then((doc) => {
      box.replaceChildren(doc.picture ? el("a", { href: doc.page, target: "_blank", rel: "noopener noreferrer" }, el("img", { src: doc.picture, alt: "", referrerPolicy: "no-referrer" })) : "",
        el("p", {}, `${doc.ts ? `${when(doc.ts)}. ` : ""}`, L("Webcam di ", "Webcams provided by "), outside("https://www.windy.com/", "windy.com"), ", ", outside("https://www.windy.com/webcams/add", L("aggiungi una webcam", "add a webcam"))));
    }).catch(failed);
  } else if (m.video) {
    const video = el("video", { src: `${m.video}?${minute()}`, autoplay: true, muted: true, loop: true, controls: true, playsInline: true });
    video.onerror = failed;
    box.append(video, el("p", { textContent: `© ${m.credit}` }));
  } else if (m.pictures?.length) {
    const picture = el("img", { src: `${m.pictures[0]}${m.pictures[0].includes("?") ? "&" : "?"}${minute()}`, alt: "", referrerPolicy: "no-referrer" });
    picture.onerror = failed;
    box.append(picture, el("p", { textContent: `© ${m.credit}` }));
  } else failed();
  return box;
}
// What the other paths know about the same place.
function neighbours(m, list) {
  Promise.all(THEMES.filter((t) => t !== view.theme && !["europe", "now"].includes(t.id)).map(async (theme) => {
    const data = await gather(theme.stages.flatMap((s) => s.needs)), out = [];
    theme.stages.forEach((s, i) => { const n = build(s, data).marks.filter((x) => km(m.at, x.at) < 10).length; if (n) out.push({ theme, i, n, name: s.name }); });
    return out.slice(0, 2);
  })).then((all) => {
    const found = all.flat().slice(0, 4);
    if (chosen !== m || !found.length) return;
    list.append(el("p", { textContent: L("Entro 10 km ci sono anche", "Also within 10 km") }), el("div", {}, ...found.map((x) => {
      const chip = el("button", {}, icon(x.theme.icon, 18), `${x.name} (${x.n})`);
      chip.style.setProperty("--tint", x.theme.color);
      chip.onclick = () => { keep = m.at; go(x.theme, x.i); };
      return chip;
    })));
  });
}
// Why a situation is believed, and what speaks against it.
function grounds({ proofs, story }) {
  const box = el("div", { className: "proofs" });
  for (const [side, name] of [[1, L("Prove a favore", "What speaks for it")], [-1, L("Prove contro", "What speaks against it")], [0, L("Da sapere", "Worth knowing")]]) {
    const some = proofs.filter((p) => p.side === side);
    if (some.length) box.append(el("h3", { textContent: name }), ...some.map((p) => el("p", {}, el("i", { textContent: side > 0 ? "+" : side < 0 ? "−" : "i", ariaHidden: "true" }), el("span", {}, p.url ? outside(p.url, p.text) : p.text, el("small", { textContent: `${p.source}, ${p.at}` })))));
  }
  if (story.length > 1) box.append(el("h3", { textContent: L("Come è andata", "How it went") }), el("dl", {}, ...story.flatMap(([ts, text]) => [el("dt", { textContent: ts }), el("dd", { textContent: text })])));
  return box;
}
let keep = null; // a place to stay on when moving to another path
function pick(m) {
  requestAnimationFrame(() => map?.tags?.again()); // the card may have come over some labels, or left them free
  chosen = m;
  const box = $("card");
  box.hidden = !m;
  document.body.classList.toggle("open", Boolean(m));
  map?.getSource("chosen")?.setData(fc(m?.at ? [{ type: "Feature", geometry: { type: "Point", coordinates: m.at }, properties: {} }] : []));
  if (!m) { box.replaceChildren(); return; }
  box.style.setProperty("--tint", view.theme.color);
  const close = el("button", { className: "close", ariaLabel: L("Chiudi", "Close") }, icon(CLOSE, 20)), more = el("div", { className: "chips" }), facts = el("dl", {}, ...(m.rows || []).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]));
  close.onclick = () => pick(null);
  box.replaceChildren(close, el("h2", { textContent: m.title }), el("p", { textContent: m.detail || "" }), m.media ? media(m.media) : "", m.gauge ? gauge(m.gauge) : "", m.warn ? el("p", { className: "warn", textContent: m.warn }) : "", facts, m.proofs ? grounds(m) : "",
    m.board ? el("ul", {}, ...(m.board.length ? m.board.map((t) => el("li", {}, el("b", { textContent: t.at }), el("span", { textContent: t.to }), el("em", { textContent: t.cancelled ? L("soppresso", "cancelled") : t.late > 0 ? `+${t.late}′` : L("in orario", "on time"), className: t.cancelled || t.late >= 5 ? "late" : "" }))) : [el("li", { textContent: L("Nessuna partenza in programma.", "No departure in sight.") })])) : "",
    m.stories ? el("div", { className: "stories" }, ...m.stories.map((s) => { const row = el("button", {}, el("b", { textContent: s.title }), el("small", { textContent: s.detail })); row.onclick = () => pick(s); return row; })) : "",
    m.links ? el("div", { className: "links" }, ...m.links.map((l) => outside(l.url, l.text))) : "",
    m.note ? el("p", { className: "note", textContent: m.note }) : "", m.link ? el("p", {}, outside(m.link, L("Pagina della fonte", "Page of the source"))) : "", more);
  box.scrollTop = 0;
  if (m.ship) fetch(`/api/ships/${m.ship}`).then((r) => (r.ok ? r.json() : null)).then((d) => {
    if (!d || chosen !== m) return;
    for (const [k, v] of [[L("Tipo", "Type"), d.type_name], [L("Bandiera", "Flag"), d.flag], [L("Destinazione", "Bound for"), d.port?.name || d.destination], [L("Lunghezza", "Length"), d.length ? `${d.length} m` : null]]) if (typeof v === "string" && v) facts.append(el("dt", { textContent: k }), el("dd", { textContent: v }));
  }).catch(() => {});
  if (m.at && past == null) neighbours(m, more);
}
function choose(m, move) {
  pick(m);
  if (!m.at) return;
  const pad = phone.matches ? { top: 80, bottom: innerHeight * 0.55, left: 0, right: 0 } : { top: 60, bottom: 0, left: 440, right: 400 };
  if (move) map.easeTo({ center: m.at, zoom: Math.max(map.getZoom(), Math.min(10.5, map.getZoom() + 2)), padding: pad, duration: travelTime(900) });
}

// ---- moving between cover and paths ----
async function route() {
  const moved = moveTo(readSpot()), { theme, stage } = place(), changed = moved || theme !== view.theme || !$("page").firstChild;
  view = { theme, stage, docs: theme && !changed ? view.docs : [], data: theme && !changed ? view.data : {} };
  $("veil").hidden = $("scene").hidden = Boolean(theme); $("map").style.visibility = theme ? "" : "hidden";
  document.title = theme ? `${theme.name}, Chainhome` : "Chainhome";
  if (!theme || theme === RADAR) { sheet(null); controls(null, null); }
  if (!theme) {
    turn++; pick(null); leavePast(); player(null); blow(null); cover(); dress();
    if (map) hold(false);
    fillCover();
    return;
  }
  coverRun++;
  await openMap();
  if (theme !== place().theme) return; // the reader has moved on while the map was opening
  if (theme === RADAR) {
    turn++; pick(null); leavePast(); player(null); blow(null);
    view = { theme, stage: bandAt(scope ?? FIRST), docs: [], data: {} };
    radarPage(); dress();
    if (map.getTerrain()) map.setTerrain(null);
    paint(map, { marks: [HOME()] }, RADAR);
    map.setPadding({ top: 0, bottom: phone.matches ? Math.round(innerHeight * 0.3) : 0, left: 0, right: 0 });
    map.jumpTo({ center: home, zoom: scope ?? FIRST, pitch: 0, bearing: 0 });
    hold(true); scale();
    await drawBand();
    return;
  }
  hold(false);
  if (changed) { path(); dress(); if (map.getTerrain()) { map.setTerrain(null); map.jumpTo({ center: home, zoom: 9, pitch: 0, bearing: 0 }); } }
  map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
  const stay = keep; keep = null;
  await showStage(true);
  if (stay) map.easeTo({ center: stay, zoom: 10.5, padding: padding(), duration: travelTime(900) });
}
// The map is made when something is first shown on it: the cover does without.
let opening = null;
const openMap = () => (opening ||= (async () => {
  map = makeMap("map", { center: home, zoom: 9 });
  map.getCanvas().setAttribute("aria-label", L("Mappa", "Map"));
  await ready(map);
  // The panels that a label must not go under, and the name of the house.
  map.tags = tagsOn(map, () => { const p = map.project(home); return [Object.assign([p.x - 14, p.y - 14, p.x + 58, p.y + 14], { soft: true }), ...[...document.querySelectorAll("#page > :not(.sweep), #sheet, #card, #player, #controls")].filter((n) => !n.hidden && n.offsetWidth).map((n) => { const r = n.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })]; });
  map.on("click", (e) => {
    if (!view.theme) return;
    const told = map.tags.find(e.point), tagged = told && view.docs[view.stage]?.marks.find((m) => m.id === told);
    if (tagged) { choose(tagged); return; }
    const r = 14, [hit] = map.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: ["marks", "moving"] })
      .sort((a, b) => { const away = (f) => { const p = map.project(f.geometry.coordinates); return Math.hypot(p.x - e.point.x, p.y - e.point.y); }; return away(a) - away(b); });
    const mark = hit && view.docs[view.stage]?.marks.find((m) => m.id === hit.properties.id);
    mark ? choose(mark) : pick(null);
  });
  let waiting = 0;
  map.on("zoom", () => { if (map.running?.length) waiting ||= requestAnimationFrame(() => { waiting = 0; setTrains(map); }); });
  map.on("mousemove", (e) => {
    const told = map.tags.find(e.point), near = told || map.queryRenderedFeatures([[e.point.x - 8, e.point.y - 8], [e.point.x + 8, e.point.y + 8]], { layers: ["marks", "moving"] }).map((f) => f.properties.id).find((id) => id !== "home") || null;
    map.tags.point(near); if (told) map.getCanvas().style.cursor = "pointer"; else if (!near) map.getCanvas().style.cursor = "";
  });
  map.on("mousemove", ["marks", "moving"], () => { map.getCanvas().style.cursor = view.theme ? "pointer" : ""; });
  map.on("mouseleave", ["marks", "moving"], () => { map.getCanvas().style.cursor = ""; });
  map.on("zoom", scale); map.on("resize", scale);
})());
async function start() {
  document.documentElement.lang = LOCALE.slice(0, 2);
  config = await (await fetch("/api/config")).json();
  home = base = config.home;
  dress();
  addEventListener("hashchange", route);
  addEventListener("keydown", (e) => {
    if (e.key === "Escape") pick(null);
    if (map && view.theme === RADAR && ["+", "=", "-"].includes(e.key) && !e.ctrlKey && !e.metaKey) map.zoomTo(map.getZoom() + (e.key === "-" ? -0.7 : 0.7), { duration: travelTime(300) });
  });
  await route();
  document.body.dataset.ready = "yes";
  // A page left open for days would go on with the program it was opened with.
  setInterval(async () => {
    const other = await fetch("/api/config", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
    if (other?.version && other.version !== config.version) location.reload();
  }, 300_000);
  setInterval(() => { // trains glide between two readings
    const stage = view.theme?.stages[view.stage];
    if (document.hidden || past != null || !stage?.live || !view.docs.length) return;
    const doc = build(stage, view.data);
    view.docs[view.stage] = doc;
    setMarks(map, doc, view.theme);
    const same = chosen && doc.marks.find((m) => m.id === chosen.id);
    if (same) map.getSource("chosen").setData(fc([{ type: "Feature", geometry: { type: "Point", coordinates: same.at }, properties: {} }]));
  }, 1000);
  setInterval(() => { if (document.hidden) return; dress(); if (past != null) return; view.theme === RADAR ? drawBand() : view.theme ? showStage(false) : fillCover(); }, 60_000);
}
start().catch((error) => { console.error(error); $("page").replaceChildren(el("p", { className: "broken", role: "alert", textContent: L("Chainhome non risponde. Riprova tra poco.", "Chainhome does not answer. Try again shortly.") })); });
