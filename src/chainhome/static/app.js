import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { basemap } from "./basemap.js";

const $ = (id) => document.getElementById(id);
const EMPTY = { type: "FeatureCollection", features: [] };
const REFRESH = 60_000;
const LIVE = 30 * 60; // a position older than this is a trail, not a present aircraft
const WINDOWS = { "1 h": 1, "6 h": 6, "24 h": 24, "7 d": 168 };
const RINGS = [50, 150, 300]; // km
const SEVERITY = ["#98a1ab", "#f5d547", "#f2863a", "#ff5c5c", "#ff5c5c"];
const ROLES = { recon: "#4cc9ba", awacs: "#4cc9ba", tanker: "#b79cff", transport: "#d5dade", other: "#8f99a4" };
const ROLE_NAMES = { recon: "reconnaissance or patrol", awacs: "early warning", tanker: "tanker or transport",
  transport: "transport", other: "other" };
const MESH = "#7fd1ff", RIVER = "#5aa9e6", SHIP = "#5b9dff", LOITER = "#f0b232";

// ---- layers the reader can switch ----
const shape = (inner) => `<svg viewBox="0 0 16 16" aria-hidden="true">${inner}</svg>`;
const plane = (c) => shape(`<path fill="${c}" d="M8 1l1.2 5.2L15 10v1.4L9.3 9.8l-.5 3 1.7 1.2v1L8 14.4 5.5 15v-1l1.7-1.2-.5-3L1 11.4V10l5.8-3.8z"/>`);
const dot = (c, r = 5) => shape(`<circle cx="8" cy="8" r="${r}" fill="${c}"/>`);
const ring = (c) => shape(`<circle cx="8" cy="8" r="5" fill="none" stroke="${c}" stroke-width="2"/>`);
const ship = (c) => shape(`<path fill="${c}" d="M8 1.5c2 2 2.7 4 2.7 6.5v5.5H5.3V8c0-2.5.7-4.5 2.7-6.5z"/>`);
const square = (c) => shape(`<rect x="3" y="3" width="10" height="10" fill="${c}"/>`);
const LAYERS = [
  { id: "radar", label: "Weather radar", on: true, icon: square("#348ecf"), map: ["radar", "radar-reach"] },
  { id: "aircraft", label: "Military aircraft", on: true, icon: plane("#d5dade"), map: ["trails", "aircraft"],
    legend: [["surveillance", "#4cc9ba"], ["tanker", "#b79cff"], ["transport", "#d5dade"], ["other", "#8f99a4"]] },
  { id: "ships", label: "Military and loitering ships", on: true, icon: ship("#d5dade"), map: ["ships"],
    legend: [["military", SHIP], ["loitering", LOITER]] },
  { id: "gnss", label: "Poor GNSS quality", on: true, icon: square("#b0444a"), map: ["gnss"] },
  { id: "quake", label: "Earthquakes", on: true, icon: dot("#98a1ab"), kind: (k) => !OTHER_KINDS.has(k) },
  { id: "alert", label: "Civil Protection alerts", on: true, icon: dot(SEVERITY[1]), kind: (k) => k === "weather_alert" },
  { id: "outage", label: "Internet outages", on: true, icon: square("#98a1ab"), kind: (k) => k === "internet_outage" },
  { id: "emergency", label: "Aircraft emergencies", on: true, icon: ring(SEVERITY[2]), kind: (k) => k === "aircraft_emergency" },
  { id: "space", label: "Space weather", on: true, icon: ring(SEVERITY[1]), kind: (k) => k === "space_weather" },
  { id: "news", label: "Violence in the news, unverified", on: false, icon: dot("#7c6a6a", 3), kind: (k) => k === "news_violence" },
  { id: "rivers", label: "River levels", on: true, icon: dot(RIVER, 4), map: ["rivers", "river-labels"] },
  { id: "mesh", label: "Mesh nodes", on: true, icon: dot(MESH, 3), map: ["mesh"] },
];
const OTHER_KINDS = new Set(["weather_alert", "internet_outage", "aircraft_emergency", "space_weather", "news_violence"]);
const layerOf = (kind) => LAYERS.find((l) => l.kind?.(kind)).id;

// ---- remembered choices ----
const saved = (() => { try { return JSON.parse(localStorage.getItem("chainhome")) || {}; } catch { return {}; } })();
const state = {
  hours: Object.values(WINDOWS).includes(saved.hours) ? saved.hours : 24,
  off: new Set(Array.isArray(saved.off) ? saved.off : LAYERS.filter((l) => !l.on).map((l) => l.id)),
  serious: saved.serious === true,
  closed: saved.closed ?? innerWidth <= 700,
  events: [],
};
const save = () => {
  try {
    localStorage.setItem("chainhome", JSON.stringify({
      hours: state.hours, off: [...state.off], serious: state.serious, closed: state.closed }));
  } catch { /* private window: choices last until the page closes */ }
};

// ---- small helpers ----
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const fc = (features) => ({ type: "FeatureCollection", features });
const now = () => Date.now() / 1000;
const pad = (n) => String(n).padStart(2, "0");
const time = (ts) => new Date(ts * 1000).toLocaleString(undefined,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const ago = (ts) => {
  const m = Math.round((now() - ts) / 60);
  if (m < 1) return "now";
  return m < 60 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};
const km = ([lon1, lat1], [lon2, lat2]) => {
  const r = Math.PI / 180, a = Math.sin((lat2 - lat1) * r / 2) ** 2
    + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lon2 - lon1) * r / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(a));
};
const circle = ([lon, lat], radius) => Array.from({ length: 97 }, (_, i) => {
  const r = Math.PI / 180, d = radius / 6371, b = i / 96 * 2 * Math.PI, p = lat * r;
  const q = Math.asin(Math.sin(p) * Math.cos(d) + Math.cos(p) * Math.sin(d) * Math.cos(b));
  const l = lon * r + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p), Math.cos(d) - Math.sin(p) * Math.sin(q));
  return [l / r, q / r];
});
const get = async (path) => {
  const response = await fetch(path, { signal: AbortSignal.timeout(20_000) });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
};

// ---- icons drawn on a canvas, pointing north ----
function icon(color, path) {
  const size = 44, canvas = el("canvas", { width: size, height: size }), c = canvas.getContext("2d");
  c.scale(size / 16, size / 16);
  const p = new Path2D(path);
  c.strokeStyle = "#101316"; c.lineWidth = 1.6; c.lineJoin = "round"; c.stroke(p);
  c.fillStyle = color; c.fill(p);
  return c.getImageData(0, 0, size, size);
}
const PLANE = "M8 1.5l1.2 4.7L14.5 9.8v1.3L9.3 9.6l-.4 2.7 1.6 1.1v1L8 13.8l-2.5.6v-1l1.6-1.1-.4-2.7L1.5 11.1V9.8l5.3-3.6z";
const HULL = "M8 1.5c2 2 2.7 4 2.7 6.5v5.5H5.3V8c0-2.5.7-4.5 2.7-6.5z";

// ---- popups: every text comes from outside, so only text nodes are used ----
let popup;
function show(at, title, rows, note, link) {
  const box = el("div", {}, el("strong", { textContent: title }));
  const list = el("dl");
  for (const [k, v] of rows) {
    if (v === null || v === undefined || v === "") continue;
    list.append(el("dt", { textContent: k }), el("dd", { textContent: v }));
  }
  box.append(list);
  if (note) box.append(el("p", { textContent: note }));
  if (link && /^https?:\/\//.test(link[1])) {
    box.append(el("p", {}, el("a", { href: link[1], textContent: link[0], target: "_blank", rel: "noopener noreferrer" })));
  }
  popup?.remove();
  popup = new maplibregl.Popup({ maxWidth: "320px" }).setLngLat(at).setDOMContent(box).addTo(map);
}
const nested = (v) => (typeof v === "string" ? JSON.parse(v) : v); // MapLibre flattens objects to text
const describe = {
  aircraft: (p) => [p.flight || p.reg || p.entity,
    [["Role", ROLE_NAMES[p.role]], ["Type", p.type], ["Registration", p.reg],
      ["Altitude", typeof p.alt === "number" ? `${Math.round(p.alt * 0.3048 / 10) * 10} m` : p.alt],
      ["Speed", p.gs ? `${Math.round(p.gs * 1.852)} km/h` : null], ["Seen", ago(p.ts)]],
    "The role is a guess from the aircraft type.", ["Open in adsb.lol", `https://adsb.lol/?icao=${encodeURIComponent(p.entity)}`]],
  ships: (p) => [p.name || `MMSI ${p.entity}`,
    [["Why", p.why === "military" ? "military vessel" : "large ship, under way but barely moving"], ["Flag", p.flag],
      ["Length", p.length ? `${p.length} m` : null], ["Speed", p.sog != null ? `${p.sog} kn` : null], ["Seen", ago(p.ts)]]],
  gnss: (p) => ["Poor GNSS quality",
    [["Aircraft affected", `${p.degraded} of ${p.rated} readings`]], "Can be jamming, but also a faulty transponder."],
  rivers: (p) => [p.name, [["Level", `${p.value.toFixed(2)} m`],
    ["Last hour", p.change_1h == null ? null : `${p.change_1h > 0 ? "+" : ""}${p.change_1h.toFixed(2)} m`], ["Read", ago(p.ts)]]],
  mesh: (p) => [p.name || p.entity, [["Heard", ago(p.ts)], ["Battery", p.battery != null ? `${p.battery}%` : null],
    ["SNR", p.snr], ["Hops", p.hops]]],
  events: (p) => {
    const rows = [["When", time(p.ts)], ["Severity", p.severity]];
    let note, link;
    if (p.kind === "weather_alert") {
      const words = ["none", "yellow", "orange", "red"], risks = nested(p.risks) || {};
      rows.push(["Valid", p.valid], ...Object.entries(risks).map(([k, v]) => [k[0].toUpperCase() + k.slice(1), words[v]]));
    } else if (p.kind === "internet_outage") {
      rows.push(["Seen by", p.datasource], ["Duration", `${Math.round(p.duration / 60)} min`], ["Still on", p.ongoing ? "yes" : "no"]);
      note = "For the whole country: the marker is not the place of the outage.";
    } else if (p.kind === "news_violence") {
      rows.push(["Country", p.country], ["Mentions", p.mentions]);
      note = "Classified by a machine from news articles, often wrong.";
      link = ["Read the article", p.url];
    } else if (p.magnitude != null) {
      rows.push(["Depth", `${p.depth_km} km`], ["From home", `${p.km} km`]);
    }
    return [p.title, rows, note, link];
  },
};

// ---- start ----
const config = await get("/api/config");
const home = config.home;
const sharedView = location.hash.includes("map="); // MapLibre writes the hash itself as soon as it starts
const map = new maplibregl.Map({
  container: "map", style: basemap(config.tiles), hash: "map", center: home, zoom: 5,
  minZoom: 2.5, maxPitch: 0, dragRotate: false, attributionControl: false,
});
map.touchZoomRotate.disableRotation();
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
map.addControl(new maplibregl.ScaleControl(), "bottom-right");
map.addControl(new maplibregl.AttributionControl({ compact: true,
  customAttribution: '<a href="/status">Data sources</a>' }), "bottom-right");
map.on("error", (e) => console.warn(e.error?.message || e));

const bySeverity = ["match", ["get", "severity"], 1, SEVERITY[1], 2, SEVERITY[2], 3, SEVERITY[3], 4, SEVERITY[4], SEVERITY[0]];

function addLayers() {
  for (const [role, color] of Object.entries(ROLES)) map.addImage(`plane-${role}`, icon(color, PLANE), { pixelRatio: 2 });
  map.addImage("ship-military", icon(SHIP, HULL), { pixelRatio: 2 });
  map.addImage("ship-loitering", icon(LOITER, HULL), { pixelRatio: 2 });
  for (const id of ["gnss", "trails", "events", "rivers", "mesh", "ships", "aircraft"]) {
    map.addSource(id, { type: "geojson", data: EMPTY });
  }
  map.addSource("rings", { type: "geojson", data: fc([
    ...RINGS.map((r) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(home, r) } })),
    ...RINGS.map((r) => ({ type: "Feature", properties: { label: `${r} km` }, geometry: { type: "Point", coordinates: circle(home, r)[0] } })),
    { type: "Feature", properties: { home: true }, geometry: { type: "Point", coordinates: home } },
  ]) });
  // One transparent pixel until the first picture arrives.
  map.addSource("radar", { type: "image", url: "/static/blank.png",
    coordinates: [[5, 46], [6, 46], [6, 45], [5, 45]] });
  map.addSource("radar-reach", { type: "geojson", data: EMPTY });
  const text = (size) => ({ "text-font": ["Noto Sans Regular"], "text-size": size });
  const halo = { "text-halo-color": "#101316", "text-halo-width": 1.4 };
  const add = (layer, before) => map.addLayer(layer, before);
  add({ id: "radar", type: "raster", source: "radar", layout: { visibility: "none" },
    paint: { "raster-opacity": 0.7, "raster-resampling": "nearest", "raster-fade-duration": 0 } }, "borders");
  add({ id: "radar-reach", type: "line", source: "radar-reach",
    paint: { "line-color": "#348ecf", "line-width": 1, "line-opacity": 0.35 } }, "borders");
  add({ id: "gnss", type: "fill", source: "gnss", paint: { "fill-color": "#e5484d",
    "fill-opacity": ["interpolate", ["linear"], ["/", ["get", "degraded"], ["get", "rated"]], 0.05, 0.1, 0.5, 0.55] } }, "admin");
  add({ id: "rings", type: "line", source: "rings", filter: ["==", ["geometry-type"], "LineString"],
    paint: { "line-color": "#7d8894", "line-width": 1, "line-dasharray": [3, 4], "line-opacity": 0.7 } });
  add({ id: "ring-labels", type: "symbol", source: "rings", filter: ["has", "label"], minzoom: 4.5,
    layout: { ...text(11), "text-field": ["get", "label"] }, paint: { "text-color": "#98a1ab", ...halo } });
  add({ id: "home", type: "circle", source: "rings", filter: ["has", "home"],
    paint: { "circle-radius": 4, "circle-color": "#101316", "circle-stroke-color": "#e6e8eb", "circle-stroke-width": 2 } });
  add({ id: "trails", type: "line", source: "trails", paint: { "line-color": "#a9b2bc", "line-width": 1, "line-opacity": 0.4 } });
  add({ id: "rivers", type: "circle", source: "rivers", minzoom: 6.5,
    paint: { "circle-radius": 4.5, "circle-color": RIVER, "circle-stroke-color": "#101316", "circle-stroke-width": 1 } });
  add({ id: "river-labels", type: "symbol", source: "rivers", minzoom: 9.5,
    layout: { ...text(11), "text-field": ["concat", ["number-format", ["get", "value"], { "max-fraction-digits": 2 }], " m"],
      "text-offset": [0, 1.2] }, paint: { "text-color": RIVER, ...halo } });
  add({ id: "mesh", type: "circle", source: "mesh", minzoom: 6,
    paint: { "circle-radius": 3.5, "circle-color": MESH, "circle-stroke-color": "#101316", "circle-stroke-width": 1 } });
  const size = ["interpolate", ["linear"], ["zoom"], 4, ["+", 3, ["*", 1.5, ["get", "severity"]]], 10, ["+", 6, ["*", 2, ["get", "severity"]]]];
  add({ id: "events", type: "circle", source: "events", filter: ["!=", ["get", "kind"], "internet_outage"],
    layout: { "circle-sort-key": ["get", "severity"] },
    paint: { "circle-radius": size, "circle-color": bySeverity,
      "circle-opacity": ["match", ["get", "kind"], "news_violence", 0.35, "aircraft_emergency", 0.15, 0.6],
      "circle-stroke-color": bySeverity, "circle-stroke-width": 1.2 } });
  add({ id: "outages", type: "symbol", source: "events", filter: ["==", ["get", "kind"], "internet_outage"],
    layout: { ...text(13), "text-field": "■", "text-size": 16, "text-allow-overlap": true, "symbol-sort-key": ["get", "severity"] },
    paint: { "text-color": bySeverity, ...halo } });
  add({ id: "ships", type: "symbol", source: "ships", layout: { "icon-image": ["concat", "ship-", ["get", "why"]],
    "icon-rotate": ["coalesce", ["get", "cog"], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true,
    "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 9, 1] } });
  add({ id: "aircraft", type: "symbol", source: "aircraft", layout: { "icon-image": ["concat", "plane-", ["get", "role"]],
    "icon-rotate": ["coalesce", ["get", "track"], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true,
    "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.8, 9, 1.2] } });
  add({ id: "aircraft-labels", type: "symbol", source: "aircraft", minzoom: 6, layout: { ...text(11),
    "text-field": ["coalesce", ["get", "flight"], ""], "text-offset": [0, 1.4] }, paint: { "text-color": "#d5dade", ...halo } });

  const clickable = ["aircraft", "ships", "events", "outages", "mesh", "rivers", "gnss"];
  map.on("click", (e) => {
    const [f] = map.queryRenderedFeatures(e.point, { layers: clickable });
    if (!f) return;
    const at = f.geometry.type === "Point" ? f.geometry.coordinates : e.lngLat;
    show(at, ...describe[f.source](f.properties));
  });
  map.on("mousemove", (e) => {
    map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: clickable }).length ? "pointer" : "";
  });
}

// ---- drawing the data ----
const counts = {};
function applyLayers() {
  for (const layer of LAYERS) {
    for (const id of [...(layer.map || []), ...(layer.id === "aircraft" ? ["aircraft-labels"] : [])]) {
      map.setLayoutProperty(id, "visibility", state.off.has(layer.id) ? "none" : "visible");
    }
  }
  const visible = state.events.filter((f) => !state.off.has(layerOf(f.properties.kind)));
  map.getSource("events").setData(fc(visible.filter((f) => f.geometry)));
  drawFeed(visible);
}

function drawFeed(events) {
  // The same outage comes back many times a day: one row, with how often.
  const groups = new Map();
  for (const f of events) {
    const p = f.properties, key = p.kind === "internet_outage" ? p.title : `${p.source} ${p.uid}`;
    if (state.serious && p.severity < 2) continue;
    if (groups.has(key)) groups.get(key).times++; else groups.set(key, { f, times: 1 });
  }
  const list = [...groups.values()].slice(0, 200);
  const items = list.map(({ f, times }) => {
    const p = f.properties, at = f.geometry?.coordinates;
    const where = at && p.kind !== "internet_outage" ? ` · ${Math.round(km(home, at))} km from home` : "";
    const button = el("button", { className: `s${p.severity}` },
      el("span", { className: "title" }, el("span", { textContent: p.title })),
      el("small", { textContent: ago(p.ts) + (times > 1 ? ` · ${times} times` : "") + where, title: time(p.ts) }));
    button.onclick = () => {
      if (!at) return;
      if (innerWidth <= 700) setPanel(true);
      map.flyTo({ center: at, zoom: Math.max(map.getZoom(), p.kind === "internet_outage" ? 4.5 : 7), duration: 900 });
      show(at, ...describe.events(p));
    };
    return el("li", {}, button);
  });
  $("feed").replaceChildren(...(items.length ? items
    : [el("li", { className: "empty", textContent: "No events in this time window." })]));
}

function drawCounts() {
  for (const layer of LAYERS) $(`count-${layer.id}`).textContent = counts[layer.id] ?? "";
}

function drawHealth(sources) {
  const down = (s) => sources.filter((x) => x.state === s).length;
  const blind = down("blind"), stale = down("stale"), ok = down("ok");
  const link = $("health");
  link.textContent = `${ok} of ${sources.length} sources ok`;
  link.className = blind ? "blind" : stale ? "stale" : ok ? "ok" : "";
  link.title = sources.filter((s) => s.state !== "ok").map((s) => `${s.source}: ${s.state}`).join("\n") || "All sources answer";
}

let lastGood = null, loading = 0;
async function refresh() {
  const run = ++loading, t = Math.floor(now()), since = t - state.hours * 3600;
  try {
    const [status, events, tracks, trails, cells, stations] = await Promise.all([
      get("/api/status"), get(`/api/events?since=${since}&limit=5000`), get(`/api/tracks?since=${t - 6 * 3600}`),
      get(`/api/trails?since=${since}&source=adsb_military`), get(`/api/cells?since=${since}`), get("/api/stations")]);
    if (run !== loading) return; // a newer request has started
    const from = (source, max) => tracks.features.filter((f) => f.properties.source === source && t - f.properties.ts <= max);
    const aircraft = from("adsb_military", LIVE), ships = from("openwaters_ais", 2 * LIVE), mesh = from("meshmonitor", 6 * 3600);
    const rivers = stations.features.filter((f) => f.properties.kind === "level_m");
    // One bad reading is noise: ask for at least two, and one aircraft in twenty.
    const gnss = cells.features.filter(({ properties: p }) => p.degraded >= 2 && p.degraded / p.rated >= 0.05);
    for (const [id, data] of Object.entries({ aircraft, ships, mesh, rivers, gnss, trails: trails.features })) {
      map.getSource(id).setData(fc(data));
    }
    state.events = events.features;
    Object.assign(counts, { aircraft: aircraft.length, ships: ships.length, mesh: mesh.length, rivers: rivers.length, gnss: gnss.length });
    for (const layer of LAYERS) if (layer.kind) counts[layer.id] = 0;
    for (const f of state.events) counts[layerOf(f.properties.kind)]++;
    applyLayers(); drawCounts(); drawHealth(status.sources);
    await refreshRadar();
    lastGood = Date.now();
    $("offline").hidden = true;
  } catch (error) {
    if (run !== loading) return;
    console.warn(error);
    $("offline").textContent = `Chainhome does not answer. ${lastGood
      ? `What you see is from ${new Date(lastGood).toLocaleTimeString()}.` : "Nothing could be loaded."}`;
    $("offline").hidden = false;
  }
}

// ---- weather radar: a short film of pictures ----
const RADAR_OLD = 45 * 60; // Chainhome fetches every 10 minutes, so 20 minutes is normal
const radar = { frames: [], at: 0, timer: null, sites: {} };
async function refreshRadar() {
  const doc = await get("/api/radar?hours=3");
  if (!doc.active) { $("layer-radar").hidden = true; $("radar-bar").hidden = true; return; }
  const following = radar.at >= radar.frames.length - 1, shown = radar.frames[radar.at]?.ts;
  Object.assign(radar, { frames: doc.frames, corners: doc.corners, sites: doc.sites });
  if (!$("scale").children.length) {
    $("scale").append(...doc.scale.map(([limit, color]) => {
      const bar = el("i"); bar.style.background = color;
      return el("span", {}, bar, String(limit));
    }));
    map.getSource("radar-reach").setData(fc(Object.values(doc.sites).map((s) => (
      { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(s.point, s.range_km) } }))));
  }
  for (const f of doc.frames) new Image().src = f.url; // so that playing does not flicker
  const same = doc.frames.findIndex((f) => f.ts === shown);
  radar.at = following || same < 0 ? doc.frames.length - 1 : same;
  drawRadar();
}
function drawRadar() {
  const on = !state.off.has("radar"), last = radar.frames.length - 1, frame = radar.frames[radar.at];
  $("radar-bar").hidden = !on;
  $("radar-time").max = Math.max(last, 0); $("radar-time").value = radar.at;
  // An old picture shown as the present would be worse than none.
  const old = !frame || (radar.at === last && !radar.timer && now() - frame.ts > RADAR_OLD);
  $("radar-bar").classList.toggle("old", old);
  map.setLayoutProperty("radar", "visibility", on && !old ? "visible" : "none");
  if (!frame) { $("radar-label").textContent = "No radar picture"; return; }
  const clock = new Date(frame.ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const missing = Object.keys(radar.sites).filter((k) => !frame.radars.includes(k)).map((k) => radar.sites[k].name);
  $("radar-label").textContent = old ? `Nothing since ${clock}`
    : `${clock} · ${ago(frame.ts)}${missing.length ? " · partial" : ""}`;
  $("radar-label").title = missing.length ? `Without the radar of ${missing.join(", ")}` : "";
  if (!old && on) map.getSource("radar").updateImage({ url: frame.url, coordinates: radar.corners });
}
function stopRadar() {
  clearInterval(radar.timer); radar.timer = null;
  $("radar-play").textContent = "▶"; $("radar-play").setAttribute("aria-label", "Play");
}
$("radar-play").onclick = () => {
  if (radar.timer) { stopRadar(); drawRadar(); return; }
  if (radar.frames.length < 2) return;
  let hold = 0;
  radar.at = 0;
  radar.timer = setInterval(() => {
    if (radar.at < radar.frames.length - 1) radar.at++;
    else if (++hold > 4) { hold = 0; radar.at = 0; } // rest on the newest picture
    drawRadar();
  }, 300);
  $("radar-play").textContent = "❚❚"; $("radar-play").setAttribute("aria-label", "Pause");
  drawRadar();
};
$("radar-time").oninput = (e) => { stopRadar(); radar.at = Number(e.target.value); drawRadar(); };

// ---- controls ----
function setPanel(closed) {
  state.closed = closed;
  document.body.classList.toggle("closed", closed);
  $("toggle").setAttribute("aria-expanded", String(!closed));
  map.setPadding(innerWidth > 700 ? { left: closed ? 0 : 330 } : { bottom: closed ? 0 : innerHeight * 0.5 });
  save();
}
for (const layer of LAYERS) {
  const box = el("input", { type: "checkbox", checked: !state.off.has(layer.id) });
  box.onchange = () => { state.off[box.checked ? "delete" : "add"](layer.id); save(); applyLayers(); if (layer.id === "radar") { stopRadar(); drawRadar(); } };
  const swatch = el("span"); swatch.innerHTML = layer.icon; // our own constant, never outside data
  $("layers").append(el("li", { id: `layer-${layer.id}` }, el("label", {}, box, swatch.firstChild, layer.label,
    el("span", { className: "count", id: `count-${layer.id}` })),
  ...(layer.legend ? [el("p", { className: "legend" }, ...layer.legend.map(([name, color]) => {
    const mark = el("i"); mark.style.background = color;
    return el("span", {}, mark, name);
  }))] : []),
  ...(layer.id === "radar" ? [el("div", { className: "scale", id: "scale", title: "Reflectivity in dBZ: above 40 heavy rain, above 55 probably hail" })] : [])));
}
for (const [label, hours] of Object.entries(WINDOWS)) {
  const button = el("button", { textContent: label });
  button.setAttribute("aria-pressed", String(hours === state.hours));
  button.onclick = () => {
    state.hours = hours; save();
    for (const b of $("windows").children) b.setAttribute("aria-pressed", String(b === button));
    refresh();
  };
  $("windows").append(button);
}
const [south, west, north, east] = config.theatre;
const goHome = (options) => { const c = circle(home, 160); map.fitBounds([[c[72][0], c[48][1]], [c[24][0], c[0][1]]], { padding: 20, ...options }); };
$("go-home").onclick = () => goHome();
$("go-europe").onclick = () => map.fitBounds([[Math.max(west, -12), Math.max(south, 35)], [Math.min(east, 40), Math.min(north, 62)]], { padding: 10 });
$("serious").checked = state.serious;
$("serious").onchange = (e) => { state.serious = e.target.checked; save(); applyLayers(); };
$("toggle").onclick = () => setPanel(!state.closed);

const tick = () => {
  const d = new Date();
  $("clock").textContent = `${pad(d.getHours())}:${pad(d.getMinutes())} · ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`;
};
tick(); setInterval(tick, 5000);

const begin = async () => {
  addLayers(); setPanel(state.closed);
  if (!sharedView) goHome({ duration: 0 });
  await refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, REFRESH);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  document.body.dataset.ready = "1";
  // OpenStreetMap allows folding its credit after five seconds; the "i" button opens it again.
  setTimeout(() => {
    const credit = document.querySelector(".maplibregl-ctrl-attrib");
    credit?.removeAttribute("open"); credit?.classList.remove("maplibregl-compact-show");
  }, 6000);
};
// "load" waits for the tiles; the style alone is enough, and it works without them.
if (map.isStyleLoaded()) begin(); else map.once("style.load", begin);
