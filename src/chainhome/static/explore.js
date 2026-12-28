// The thematic paths: a cover, six themes, four steps each. Everything is chosen here so that
// the reader only has to go forward. The page for experts stays at "/".
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { style, look } from "./relief.js";
import { L, LOCALE, THEMES, around, clock, km, now, when } from "./themes.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((c) => c != null && c !== ""));
  return node;
};
const fc = (features) => ({ type: "FeatureCollection", features });
const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 860px)");
const TONES = { bad: "#FF7A66", mid: "#FFC55C", ok: "#6FDCA4", quiet: "#8FA3BF" };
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
  events: () => `/api/events?since=${Math.floor(now() - SPAN)}&limit=8000`, running: () => "/api/trains", boards: () => "/api/now/trains", cameras: () => "/api/now/cameras", webcams: () => "/api/now/webcams",
  stations: () => "/api/stations", radar: () => "/api/radar?hours=3", clouds: () => "/api/clouds", lightning: () => "/api/lightning", planes: () => `/api/tracks?since=${Math.floor(now() - 1800)}&source=adsb_area`,
  military: () => `/api/tracks?since=${Math.floor(now() - 1800)}&source=adsb_military`, cells: () => `/api/cells?since=${Math.floor(now() - 86400)}`, fires: () => "/api/now/fires", air: () => "/api/air", ships: () => "/api/ships",
  infrastructure: () => "/api/infrastructure", sirens: () => "/api/now/sirens", ukraine: () => "/static/ukraine.json", airspace: () => "/api/now/easa_airspace", grid: () => `/api/samples?source=grid&series=mean&since=${Math.floor(now() - 3600)}`, status: () => "/api/status",
};
const FIXED = new Set(["infrastructure", "ukraine"]), memory = new Map();
let home, config;
async function fetched(key) {
  const response = await fetch(URLS[key](), { signal: AbortSignal.timeout(30_000) });
  if (!response.ok) throw new Error(`${key}: ${response.status}`);
  const doc = await response.json();
  if (key === "radar" && doc.active && doc.frames.length) doc.wet = await wet(doc).catch(() => null);
  return doc;
}
function load(key) {
  const old = memory.get(key);
  if (old && (FIXED.has(key) || Date.now() - old.at < 55_000)) return old.doc;
  const doc = fetched(key).catch((error) => { console.warn(error); memory.delete(key); return null; });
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
  const last = Math.max(0, ...known.map((s) => s.data_ts || 0));
  return known.length ? (last ? L(`I dati sono fermi: ${when(last)}.`, `No fresh data since ${when(last)}.`) : L("La fonte non risponde.", "The source does not answer.")) : L("Questa fonte non è attiva qui.", "This source is not active here.");
}
function build(stage, data) {
  const down = health(stage), missing = stage.needs.every((k) => !data[k]);
  if (missing) return { marks: [], items: [], brief: L("senza dati", "no data"), empty: L("I dati non arrivano in questo momento.", "The data is not arriving right now."), down };
  try {
    const doc = stage.build(data, home);
    return down ? { ...doc, brief: L("dati fermi", "not fresh"), news: null, empty: doc.items.length ? doc.empty : "", down } : doc;
  } catch (error) { console.error(stage.id, error); return { marks: [], items: [], brief: L("senza dati", "no data"), empty: L("Questi dati non si leggono.", "This data cannot be read."), down }; }
}
const checkup = async () => { sources = new Map(((await load("status"))?.sources || []).map((s) => [s.source, s])); };
const headline = (docs) => docs.map((d) => d.news).filter(Boolean).reduce((best, n) => (!best || n.rank > best.rank ? n : best), null)
  || { rank: -1, text: L("Per ora non arrivano dati", "No data for now") };
const colour = (tone, theme) => (tone === "theme" || !TONES[tone] ? theme.color : TONES[tone]);

// ---- day or night, always dark ----
const store = { get: () => { try { return localStorage.getItem("chainhome-light") || "auto"; } catch { return "auto"; } }, set: (v) => { try { localStorage.setItem("chainhome-light", v); } catch { /* private window */ } } };
let light = store.get();
function sunUp([lon, lat], t = Date.now()) {
  const d = t / 86400000 - 10957.5, r = Math.PI / 180, g = (357.529 + 0.98560028 * d) * r, q = 280.459 + 0.98564736 * d;
  const l = (q + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * r, e = 23.439 * r, dec = Math.asin(Math.sin(e) * Math.sin(l));
  const hour = (280.46061837 + 360.98564736629 * d + lon) * r - Math.atan2(Math.cos(e) * Math.sin(l), Math.cos(l));
  return Math.sin(lat * r) * Math.sin(dec) + Math.cos(lat * r) * Math.cos(dec) * Math.cos(hour) > -0.05;
}
const isDay = () => (light === "auto" ? sunUp(home) : light === "day");

// ---- the map ----
const SHAPES = {
  dot: (c) => c.arc(20, 20, 10, 0, 7), square: (c) => c.roundRect(10, 10, 20, 20, 6), ring: (c) => { c.arc(20, 20, 11, 0, 7); },
  drop: (c) => { c.moveTo(20, 6); c.bezierCurveTo(27, 15, 31, 19, 31, 24); c.arc(20, 24, 11, 0, Math.PI); c.bezierCurveTo(9, 19, 13, 15, 20, 6); },
  flame: (c) => { c.moveTo(21, 5); c.bezierCurveTo(22, 13, 31, 15, 31, 24); c.arc(20, 24, 11, 0, Math.PI); c.bezierCurveTo(9, 18, 14, 17, 14, 11); c.bezierCurveTo(18, 13, 20, 11, 21, 5); },
  camera: (c) => { c.roundRect(6, 12, 20, 17, 5); c.moveTo(27, 19); c.lineTo(35, 14); c.lineTo(35, 27); c.lineTo(27, 22); c.closePath(); },
  plane: (c) => { c.moveTo(20, 3); c.lineTo(23, 15); c.lineTo(36, 23); c.lineTo(36, 27); c.lineTo(23, 23); c.lineTo(22, 31); c.lineTo(26, 35); c.lineTo(20, 34); c.lineTo(14, 35); c.lineTo(18, 31); c.lineTo(17, 23); c.lineTo(4, 27); c.lineTo(4, 23); c.lineTo(17, 15); c.closePath(); },
  ship: (c) => { c.moveTo(20, 4); c.bezierCurveTo(27, 12, 28, 18, 28, 34); c.lineTo(12, 34); c.bezierCurveTo(12, 18, 13, 12, 20, 4); c.closePath(); },
  bolt: (c) => { c.moveTo(23, 4); c.lineTo(9, 23); c.lineTo(18, 23); c.lineTo(15, 36); c.lineTo(31, 16); c.lineTo(21, 16); c.closePath(); },
};
function drawIcon(map, id) {
  const [shape, fill] = id.split("|");
  if (!SHAPES[shape] || map.hasImage(id)) return;
  const canvas = Object.assign(document.createElement("canvas"), { width: 80, height: 80 }), c = canvas.getContext("2d");
  c.scale(2, 2); c.lineJoin = "round"; c.beginPath(); SHAPES[shape](c);
  if (shape === "ring") { c.lineWidth = 7; c.strokeStyle = "#0B1220"; c.stroke(); c.lineWidth = 3.5; c.strokeStyle = fill; c.stroke(); c.globalAlpha = 0.25; c.fillStyle = fill; c.fill(); }
  else { c.lineWidth = 5; c.strokeStyle = "#0B1220"; c.stroke(); c.fillStyle = fill; c.fill(); }
  map.addImage(id, c.getImageData(0, 0, 80, 80), { pixelRatio: 2 });
}
function makeMap(container, options = {}) {
  const map = new maplibregl.Map({ container, style: style(config.tiles), attributionControl: false, maxPitch: 75, pixelRatio: Math.min(devicePixelRatio, 2), ...options });
  map.on("error", (e) => console.warn(e.error?.message));
  return map;
}
const point = (m, theme) => ({ type: "Feature", geometry: { type: "Point", coordinates: m.at }, properties: { id: m.id, icon: `${m.shape}|${colour(m.tone, theme)}`, size: m.size || 1, turn: m.turn || 0, label: m.label || "", order: m.tone === "bad" ? 0 : m.tone === "mid" ? 1 : m.label ? 2 : 3 } });
const BLANK = { url: "/static/blank.png", coordinates: [[-0.01, 0.01], [0.01, 0.01], [0.01, -0.01], [-0.01, -0.01]] };
function setMarks(map, doc, theme) {
  const features = doc.marks.map((m) => point(m, theme));
  for (const id of new Set(features.map((f) => f.properties.icon))) drawIcon(map, id);
  map.getSource("marks").setData(fc(features));
}
function paint(map, doc, theme) {
  const paths = doc.marks.filter((m) => m.path).map((m) => ({ type: "Feature", geometry: { type: "LineString", coordinates: m.path }, properties: { color: colour(m.tone, theme) } }));
  setMarks(map, doc, theme);
  map.getSource("lines").setData(fc([...(doc.lines || []).map((f) => ({ ...f, properties: { color: colour(f.properties.tone, theme) } })), ...paths]));
  map.getSource("shade").setData(fc((doc.shade || []).map((f) => ({ ...f, properties: { color: colour(f.properties.tone, theme) } }))));
  const shown = doc.picture;
  map.setPaintProperty("picture", "raster-opacity", shown ? shown.opacity : 0);
  map.getSource("picture").updateImage(shown ? { url: shown.frames.at(-1).url, coordinates: shown.corners } : BLANK);
}
const travelTime = (ms) => (calm.matches ? 0 : ms);

// ---- the page ----
let map, view = { theme: null, stage: 0, docs: [], data: {} }, chosen = null, turn = 0, playing = null;
const ready = (m) => new Promise((done) => (m.isStyleLoaded() ? done() : m.once("load", done)));
const go = (theme, stage = 0) => { location.hash = theme ? `/${theme.id}/${stage + 1}` : "/"; };
const place = () => {
  const [, id, step] = location.hash.replace(/^#/, "").split("/"), theme = THEMES.find((t) => t.id === id) || null;
  return { theme, stage: theme ? Math.min(Math.max((parseInt(step, 10) || 1) - 1, 0), theme.stages.length - 1) : 0 };
};

function lightButton() {
  const names = { auto: L("Luce: auto", "Light: auto"), day: L("Luce: giorno", "Light: day"), night: L("Luce: notte", "Light: night") }, order = ["auto", "day", "night"];
  const button = el("button", { className: "plain", textContent: names[light] });
  button.onclick = () => { light = order[(order.indexOf(light) + 1) % 3]; store.set(light); button.textContent = names[light]; dress(); };
  return button;
}
function dress() {
  const day = isDay();
  document.documentElement.dataset.light = day ? "day" : "night";
  if (map) look(map, day, view.theme?.id || "cover");
}
const greeting = () => {
  const d = new Date(), h = d.getHours(), name = d.toLocaleDateString(LOCALE, { weekday: "long" });
  const part = h < 5 ? L("notte", "night") : h < 13 ? L("mattina", "morning") : h < 18 ? L("pomeriggio", "afternoon") : L("sera", "evening");
  return `${name.charAt(0).toUpperCase()}${name.slice(1)} ${part}.`;
};

const credit = () => el("p", { className: "credit" }, "© OpenStreetMap, OpenFreeMap. ", L("Rilievo: ", "Relief: "), "Mapzen, AWS Terrain Tiles. ", el("a", { href: "/status", textContent: L("Fonti dei dati", "Data sources") }));
function cover() {
  const cards = THEMES.map((theme) => {
    const card = el("a", { href: `#/${theme.id}/1`, className: "theme" },
      el("span", { className: "shot" }), el("span", { className: "words" }, el("b", {}, icon(theme.icon), theme.name), el("span", { className: "news", textContent: "…" })));
    card.style.setProperty("--tint", theme.color);
    card.dataset.theme = theme.id;
    return card;
  });
  $("page").className = "cover";
  $("page").replaceChildren(
    el("header", {}, el("span", { className: "brand" }, icon(LOGO, 28), el("span", { textContent: "Chainhome" })), el("span", { className: "tools" }, lightButton(), el("a", { className: "plain", href: "/", textContent: L("Vista esperto", "Expert view") }))),
    el("div", { className: "intro" }, el("h1", { textContent: L("Che cosa succede intorno a noi", "What is happening around us") }), el("p", { id: "summary", textContent: greeting(), role: "status" })),
    el("nav", { className: "themes", ariaLabel: L("Percorsi", "Paths") }, ...cards), credit());
}
let coverRun = 0;
async function fillCover() {
  const run = ++coverRun, found = [];
  await checkup();
  await Promise.all(THEMES.map(async (theme) => {
    const data = await gather(theme.stages.flatMap((s) => s.needs)), docs = theme.stages.map((s) => build(s, data)), news = headline(docs);
    if (run !== coverRun || view.theme) return;
    const line = document.querySelector(`[data-theme="${theme.id}"] .news`);
    if (line) { line.textContent = news.text; line.dataset.tone = news.rank > 0 ? news.tone || "" : ""; }
    if (news.rank >= 2) found.push(news);
    theme.first = { doc: docs[0], data };
    if (theme.id === "travel") setMarks(map, { marks: [...docs[0].marks.filter((m) => m.tone !== "quiet"), ...docs[1].marks.filter((m) => m.shape === "square")].filter((m) => km(home, m.at) < 45).map((m) => ({ ...m, label: "", size: m.size * 0.8 })) }, theme);
  }));
  if (run !== coverRun || view.theme || !$("summary")) return;
  const top = found.sort((a, b) => b.rank - a.rank).slice(0, 2).map((n) => n.text.charAt(0).toLowerCase() + n.text.slice(1));
  $("summary").textContent = `${greeting()} ${top.length ? `${L("Da sapere:", "Worth knowing:")} ${top.join("; ")}.` : L("Niente di particolare nei dati arrivati finora.", "Nothing in particular in the data so far.")}`;
  thumbnails(run);
}
// Small real maps for the cards, drawn one after the other on a hidden map and kept as pictures.
const shots = new Map();
let small = null;
async function thumbnails(run) {
  const key = (t) => `${t.id}-${isDay()}`, put = (t) => { const box = document.querySelector(`[data-theme="${t.id}"] .shot`); if (box && shots.has(key(t))) { box.style.backgroundImage = `url(${shots.get(key(t))})`; box.classList.add("on"); } };
  THEMES.forEach(put);
  const wanted = THEMES.filter((t) => !shots.has(key(t)) && t.first);
  if (!wanted.length) return;
  try {
    small ||= makeMap("thumb", { interactive: false, fadeDuration: 0, pixelRatio: 1.5, canvasContextAttributes: { preserveDrawingBuffer: true } });
    await ready(small);
    for (const theme of wanted) {
      if (run !== coverRun || view.theme) return;
      look(small, isDay(), theme.id);
      for (const id of ["towns", "cities"]) small.setLayoutProperty(id, "visibility", "none");
      paint(small, { ...theme.first.doc, marks: theme.first.doc.marks.map((m) => ({ ...m, label: "" })) }, theme);
      small.fitBounds(theme.stages[0].view(theme.first.data, home), { duration: 0, padding: 4 });
      await new Promise((done) => { const stop = setTimeout(done, 9000); small.once("idle", () => { clearTimeout(stop); done(); }); });
      shots.set(key(theme), small.getCanvas().toDataURL("image/jpeg", 0.82));
      put(theme);
    }
  } catch (error) { console.warn(error); }
}

function path() {
  const { theme } = view, page = $("page");
  page.className = "path";
  page.style.setProperty("--tint", theme.color);
  const tabs = THEMES.map((t) => {
    const tab = el("a", { href: `#/${t.id}/1`, ariaLabel: t.name }, icon(t.icon, 21), el("span", { textContent: t.name }));
    tab.style.setProperty("--tint", t.color);
    if (t === theme) tab.setAttribute("aria-current", "page");
    return tab;
  });
  page.replaceChildren(el("nav", { className: "tabs", ariaLabel: L("Percorsi", "Paths") }, el("a", { href: "#/", className: "home", ariaLabel: L("Tutti i percorsi", "All paths") }, icon(BACK, 21)), ...tabs), el("aside", {},
    el("a", { className: "back", href: "#/" }, icon(BACK, 18), L("Tutti i percorsi", "All paths")),
    el("div", { className: "head" }, el("h1", { id: "headline", textContent: theme.name }), el("p", { textContent: theme.about })),
    el("div", { className: "stages", id: "stages" }), el("button", { className: "next", id: "next" })),
  credit());
  page.querySelector('[aria-current]')?.scrollIntoView({ block: "nearest", inline: "center" });
}
function stages() {
  const { theme, stage, docs } = view, box = $("stages");
  if (!box) return;
  const news = headline(docs), focus = [...box.querySelectorAll("button")].indexOf(document.activeElement);
  $("headline").textContent = docs.length ? news.text : theme.name;
  box.replaceChildren(...theme.stages.map((s, i) => {
    const doc = docs[i], on = i === stage;
    const button = el("button", { className: "step", ariaExpanded: String(on) }, el("i", { textContent: i + 1 }), el("b", { textContent: s.name }), el("span", { textContent: doc?.brief || "" }));
    button.onclick = () => go(theme, i);
    const part = el("section", { className: on ? "on" : "" }, button);
    if (on && doc) {
      const body = el("div", { className: "items" }, doc.down ? el("p", { className: "down", textContent: doc.down }) : "");
      for (const item of doc.items) {
        const row = el(item.at ? "button" : "div", { className: "item" }, el("i"), el("span", {}, el("b", { textContent: item.title }), el("small", { textContent: item.detail || "" })));
        row.firstChild.style.background = colour(item.tone, theme);
        if (item.at) row.onclick = () => choose(doc.marks.find((m) => m.id === item.id) || item, true);
        body.append(row);
      }
      if (!doc.items.length && doc.empty) body.append(el("p", { textContent: doc.empty }));
      if (doc.more) body.append(el("p", { textContent: doc.more }));
      part.append(body);
    }
    return part;
  }));
  if (focus >= 0) box.querySelectorAll("button")[focus]?.focus({ preventScroll: true }); // a refresh must not lose the place
  const last = stage === theme.stages.length - 1, next = $("next");
  next.replaceChildren(last ? L("Tutti i percorsi", "All paths") : `${L("Avanti:", "Next:")} ${theme.stages[stage + 1].name}`, icon(ARROW));
  next.onclick = () => (last ? go(null) : go(theme, stage + 1));
}
const padding = () => (phone.matches ? { top: 90, bottom: Math.round(innerHeight * 0.5), left: 24, right: 24 } : { top: 100, bottom: 50, left: 470, right: 60 });
function frame() {
  map.fitBounds(view.theme.stages[view.stage].view(view.data, home), { padding: padding(), pitch: 0, bearing: 0, duration: travelTime(1600), maxZoom: 12 });
}
async function showStage(move) {
  const { theme, stage } = view, run = ++turn;
  stages();
  player(null);
  if (move) pick(null);
  const [data] = await Promise.all([gather(theme.stages.flatMap((s) => s.needs)), checkup()]);
  if (run !== turn) return;
  view.data = data;
  view.docs = theme.stages.map((s) => build(s, data));
  stages();
  paint(map, view.docs[stage], theme);
  player(view.docs[stage].picture);
  if (move) frame();
}

// ---- playing the pictures of the last hours ----
function player(picture) {
  clearInterval(playing); playing = null;
  const box = $("player"), frames = picture?.frames || [];
  box.hidden = frames.length < 2;
  if (box.hidden) return;
  const label = el("output", { textContent: clock(frames.at(-1).ts) }), bar = el("input", { type: "range", min: 0, max: frames.length - 1, value: frames.length - 1, ariaLabel: L("Ora dell’immagine", "Time of the picture") });
  const button = el("button", { textContent: L("Rivedi le ultime ore", "Play the last hours") });
  const set = (i) => { bar.value = i; label.textContent = clock(frames[i].ts); map.getSource("picture").updateImage({ url: frames[i].url, coordinates: picture.corners }); };
  const stop = () => { clearInterval(playing); playing = null; button.textContent = L("Rivedi le ultime ore", "Play the last hours"); };
  bar.oninput = () => { stop(); set(Number(bar.value)); };
  button.onclick = () => {
    if (playing) { stop(); return; }
    let i = 0; set(0); button.textContent = L("Ferma", "Stop");
    playing = setInterval(() => { if (++i >= frames.length) { stop(); return; } set(i); }, 450);
  };
  box.replaceChildren(button, bar, label);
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
  const box = el("div", { className: "media" }), failed = () => box.replaceChildren(el("p", { textContent: L("L’immagine non si apre adesso.", "The picture does not open now.") }));
  if (m.windy) {
    box.append(el("p", { textContent: L("Chiedo l’immagine…", "Asking for the picture…") }));
    fetch(`/api/webcams/${m.windy}`).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then((doc) => {
      box.replaceChildren(doc.picture ? el("a", { href: doc.page, target: "_blank", rel: "noopener noreferrer" }, el("img", { src: doc.picture, alt: "", referrerPolicy: "no-referrer" })) : "",
        el("p", {}, `${doc.ts ? `${when(doc.ts)}. ` : ""}`, L("Webcam di ", "Webcams provided by "), outside("https://www.windy.com/", "windy.com"), ", ", outside("https://www.windy.com/webcams/add", L("aggiungi una webcam", "add a webcam"))));
    }).catch(failed);
  } else if (m.video) {
    const video = el("video", { src: `${m.video}?${minute()}`, autoplay: true, muted: true, loop: true, controls: true, playsInline: true });
    video.onerror = failed;
    box.append(video, el("p", { textContent: `© ${m.credit}` }));
  } else if (m.pictures?.length) {
    const picture = el("img", { src: `${m.pictures[0]}?${minute()}`, alt: "", referrerPolicy: "no-referrer" });
    picture.onerror = failed;
    box.append(picture, el("p", { textContent: `© ${m.credit}` }));
  } else failed();
  return box;
}
// What the other paths know about the same place.
function neighbours(m, list) {
  Promise.all(THEMES.filter((t) => t !== view.theme && t.id !== "europe").map(async (theme) => {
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
let keep = null; // a place to stay on when moving to another path
function pick(m) {
  chosen = m;
  const box = $("card");
  box.hidden = !m;
  document.body.classList.toggle("open", Boolean(m));
  map?.getSource("chosen")?.setData(fc(m?.at ? [{ type: "Feature", geometry: { type: "Point", coordinates: m.at }, properties: {} }] : []));
  if (!m) { box.replaceChildren(); return; }
  box.style.setProperty("--tint", view.theme.color);
  const close = el("button", { className: "close", ariaLabel: L("Chiudi", "Close") }, icon(CLOSE, 20)), more = el("div", { className: "chips" }), facts = el("dl", {}, ...(m.rows || []).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]));
  close.onclick = () => pick(null);
  box.replaceChildren(close, el("h2", { textContent: m.title }), el("p", { textContent: m.detail || "" }), m.media ? media(m.media) : "", m.gauge ? gauge(m.gauge) : "", facts,
    m.board ? el("ul", {}, ...(m.board.length ? m.board.map((t) => el("li", {}, el("b", { textContent: t.at }), el("span", { textContent: t.to }), el("em", { textContent: t.cancelled ? L("soppresso", "cancelled") : t.late > 0 ? `+${t.late}′` : L("in orario", "on time"), className: t.cancelled || t.late >= 5 ? "late" : "" }))) : [el("li", { textContent: L("Nessuna partenza in vista.", "No departure in sight.") })])) : "",
    m.note ? el("p", { className: "note", textContent: m.note }) : "", m.link ? el("p", {}, outside(m.link, L("Pagina della fonte", "Page of the source"))) : "", more);
  box.scrollTop = 0;
  if (m.ship) fetch(`/api/ships/${m.ship}`).then((r) => (r.ok ? r.json() : null)).then((d) => {
    if (!d || chosen !== m) return;
    for (const [k, v] of [[L("Tipo", "Type"), d.type_name], [L("Bandiera", "Flag"), d.flag], [L("Diretta a", "Bound for"), d.port?.name || d.destination], [L("Lunghezza", "Length"), d.length ? `${d.length} m` : null]]) if (typeof v === "string" && v) facts.append(el("dt", { textContent: k }), el("dd", { textContent: v }));
  }).catch(() => {});
  if (m.at) neighbours(m, more);
}
function choose(m, move) {
  pick(m);
  if (!m.at) return;
  const pad = phone.matches ? { top: 80, bottom: innerHeight * 0.55, left: 0, right: 0 } : { top: 60, bottom: 0, left: 440, right: 400 };
  if (move) map.easeTo({ center: m.at, zoom: Math.max(map.getZoom(), Math.min(10.5, map.getZoom() + 2)), padding: pad, duration: travelTime(900) });
}

// ---- moving between cover and paths ----
async function route() {
  const { theme, stage } = place(), changed = theme !== view.theme || !$("page").firstChild;
  view = { theme, stage, docs: theme && !changed ? view.docs : [], data: theme && !changed ? view.data : {} };
  $("veil").hidden = Boolean(theme);
  document.title = theme ? `${theme.name}, Chainhome` : "Chainhome";
  if (!theme) {
    turn++; pick(null); player(null); cover(); dress();
    paint(map, { marks: [] }, THEMES[0]);
    map.setPadding({ top: 0, bottom: phone.matches ? innerHeight * 0.35 : 0, left: 0, right: 0 });
    map.setTerrain({ source: "terrain", exaggeration: 2.1 });
    map.jumpTo({ center: home, zoom: 11, pitch: phone.matches ? 60 : 66, bearing: 180 });
    fillCover();
    return;
  }
  coverRun++;
  if (changed) { path(); dress(); if (map.getTerrain()) { map.setTerrain(null); map.jumpTo({ center: home, zoom: 9, pitch: 0, bearing: 0 }); } }
  map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
  const stay = keep; keep = null;
  await showStage(true);
  if (stay) map.easeTo({ center: stay, zoom: 10.5, padding: padding(), duration: travelTime(900) });
}
async function start() {
  document.documentElement.lang = LOCALE.slice(0, 2);
  config = await (await fetch("/api/config")).json();
  home = config.home;
  dress();
  map = makeMap("map", { center: home, zoom: 9 });
  map.getCanvas().setAttribute("aria-label", L("Mappa", "Map"));
  await ready(map);
  addEventListener("hashchange", route);
  await route();
  document.body.dataset.ready = "yes";
  map.on("click", (e) => {
    if (!view.theme) return;
    const r = 14, [hit] = map.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: ["marks"] })
      .sort((a, b) => { const away = (f) => { const p = map.project(f.geometry.coordinates); return Math.hypot(p.x - e.point.x, p.y - e.point.y); }; return away(a) - away(b); });
    const mark = hit && view.docs[view.stage]?.marks.find((m) => m.id === hit.properties.id);
    mark ? choose(mark) : pick(null);
  });
  map.on("mousemove", "marks", () => { map.getCanvas().style.cursor = view.theme ? "pointer" : ""; });
  map.on("mouseleave", "marks", () => { map.getCanvas().style.cursor = ""; });
  addEventListener("keydown", (e) => { if (e.key === "Escape") pick(null); });
  setInterval(() => { // trains glide between two readings
    const stage = view.theme?.stages[view.stage];
    if (document.hidden || !stage?.live || !view.docs.length) return;
    const doc = build(stage, view.data);
    view.docs[view.stage] = doc;
    setMarks(map, doc, view.theme);
    const same = chosen && doc.marks.find((m) => m.id === chosen.id);
    if (same) map.getSource("chosen").setData(fc([{ type: "Feature", geometry: { type: "Point", coordinates: same.at }, properties: {} }]));
  }, 2000);
  setInterval(() => { if (document.hidden) return; dress(); if (playing) return; view.theme ? showStage(false) : fillCover(); }, 60_000);
}
start().catch((error) => { console.error(error); $("page").replaceChildren(el("p", { className: "broken", role: "alert", textContent: L("Chainhome non risponde. Riprova tra poco.", "Chainhome does not answer. Try again shortly.") })); });
