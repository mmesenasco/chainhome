// The panels of the desk: every subject in a tile that is read at a glance, with its figure and a
// small drawing of it. Each opens the step of the guided paths that tells the whole.
import { L, LOCALE, clock, km, now } from "./themes.js";
import { el } from "./card.js";
import { worstLine } from "./lines.js";
import { trainAt } from "./symbols.js";

const HOUR = 3600, DAY = 24 * HOUR, list = (doc) => doc?.features || [], spot = (f) => f.geometry.coordinates;
const number = (v, d = 0) => v.toLocaleString(LOCALE, { maximumFractionDigits: d }).replace("-", "−");
// The north-west of Italy: Piedmont, Liguria, Aosta valley and the west of Lombardy.
export const NORTH_WEST = [[6.6, 43.75], [10.1, 46.25]];
export const inside = ([lon, lat]) => lon >= 6.6 && lon <= 10.1 && lat >= 43.75 && lat <= 46.5;
const near = (rows, home, reach = 9999) => rows.filter((f) => f.geometry).map((f) => ({ p: f.properties, at: spot(f), d: km(home, spot(f)) })).filter((x) => x.d <= reach).sort((a, b) => a.d - b.d);

// ---- small drawings ----
const SVG = "http://www.w3.org/2000/svg";
const node = (name, props, ...inner) => { const e = document.createElementNS(SVG, name); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...inner); return e; };
// A line over bars: [[x, y]] and [[x, height 0..1]], stretched to the tile; `mark` is where now is.
export function spark(line, { bars = [], W = 200, H = 46, low, high, mark = null } = {}) {
  const xs = [...line, ...bars].map((p) => p[0]), a = Math.min(...xs), b = Math.max(...xs), ys = line.map((p) => p[1]), lo = low ?? Math.min(...ys), hi = high ?? Math.max(...ys), x = (v) => ((v - a) / (b - a || 1)) * W, y = (v) => 4 + (1 - (v - lo) / (hi - lo || 1)) * (H - 8);
  const w = bars.length ? W / bars.length * 0.7 : 0;
  return node("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", class: "spark", "aria-hidden": "true" },
    ...bars.filter(([, v]) => v > 0).map(([t, v]) => node("rect", { x: x(t) - w / 2, y: H - v * H, width: w, height: v * H, class: "rain" })),
    ...(line.length > 1 ? [node("polyline", { points: line.map(([t, v]) => `${x(t).toFixed(1)},${y(v).toFixed(1)}`).join(" "), "vector-effect": "non-scaling-stroke" })] : []),
    ...(mark == null ? [] : [node("line", { x1: x(mark), x2: x(mark), y1: 0, y2: H, class: "now", "vector-effect": "non-scaling-stroke" })]));
}
const rows = (...lines) => el("div", { className: "mini" }, ...lines);
const line = (tone, name, value, art) => { const r = el("div", { className: tone || "" }, el("span", { textContent: name }), art || "", el("em", { textContent: value })); return r; };
// Where a river stands between its bed and its thresholds.
export function level(value, limits) {
  const known = limits.filter((v) => v != null), top = known.at(-1) * 1.1, low = Math.min(0, value), share = (v) => Math.max(0, Math.min(1, (v - low) / (top - low))) * 100;
  const bar = el("i", { className: "level" }, el("b")); bar.firstChild.style.width = `${share(value)}%`;
  for (const v of known) { const t = el("u"); t.style.left = `${share(v)}%`; bar.append(t); }
  return bar;
}
const SKY = (code) => (code == null ? "" : code <= 1 ? L("sereno", "clear") : code === 2 ? L("poco nuvoloso", "partly cloudy") : code === 3 ? L("coperto", "overcast") : code <= 48 ? L("nebbia", "fog") : code <= 57 ? L("pioviggine", "drizzle") : code <= 67 ? L("pioggia", "rain") : code <= 77 ? L("neve", "snow") : code <= 82 ? L("rovesci", "showers") : code <= 86 ? L("neve", "snow") : L("temporale", "storm"));

// Where most of a power cut is: around one town when half of it or more is within ten km of it,
// otherwise in the province that has most of it.
export function gathered(cuts) {
  const sum = cuts.reduce((n, f) => n + f.properties.customers, 0); if (!sum) return null;
  const added = cuts.map((f) => ({ f, n: cuts.filter((g) => km(spot(f), spot(g)) <= 10).reduce((n, g) => n + g.properties.customers, 0) })).sort((a, b) => b.n - a.n || b.f.properties.customers - a.f.properties.customers)[0], by = new Map();
  for (const f of cuts) by.set(f.properties.province, (by.get(f.properties.province) || 0) + f.properties.customers);
  const [province, most] = [...by].sort((a, b) => b[1] - a[1])[0];
  return added.n >= sum / 2 || !province ? { share: added.n / sum * 100, place: L(`entro 10 km da ${added.f.properties.name}`, `within 10 km of ${added.f.properties.name}`) } : { share: most / sum * 100, place: L(`in provincia di ${province}`, `in the province of ${province}`) };
}
// ---- what each tile says ----
// draw() gets the data, home and the answer of its step: { value, line, tone, art }. Without draw the
// answer of the step is shown as it is.
const OWN = {
  "water/rain"(d, home) {
    const week = list(d.week)[0]?.properties, t = now(), hours = (week?.hours || []).filter((h) => h.ts > t - HOUR && h.ts < t + DAY), [h] = hours, own = list(d.station)[0]?.properties, here = own && t - own.ts < HOUR ? own : null, city = near(list(d.cities), home, 40).find((x) => x.p.temp != null && t - x.p.ts < 3 * HOUR);
    const temp = here?.temp ?? h?.temp ?? city?.p.temp; if (temp == null) return null;
    const soon = d.forecasts?.now?.kinds?.rain_hour, wet = hours.find((x) => x.mm >= 0.2), wind = here?.wind ?? city?.p.wind;
    return { value: `${number(temp, here ? 1 : 0)}°`, line: [SKY(h?.code), wind != null ? L(`vento ${number(wind)} km/h`, `wind ${number(wind)} km/h`) : ""].filter(Boolean).join(", "), tone: soon?.wet || soon?.chance >= 0.35 ? "wet" : "",
      art: rows(hours.length > 2 ? spark(hours.map((x) => [x.ts, x.temp]), { bars: hours.map((x) => [x.ts, Math.min(1, x.mm / 5)]) }) : "", hours.length > 2 ? el("p", { className: "ends" }, el("span", { textContent: clock(hours[0].ts) }), el("span", { textContent: L(`da ${number(Math.min(...hours.map((x) => x.temp)))}° a ${number(Math.max(...hours.map((x) => x.temp)))}°`, `from ${number(Math.min(...hours.map((x) => x.temp)))}° to ${number(Math.max(...hours.map((x) => x.temp)))}°`) }), el("span", { textContent: clock(hours.at(-1).ts) })) : "", el("p", { textContent: soon?.wet ? L("Sta piovendo", "It is raining") : wet ? L(`Pioggia dalle ${clock(wet.ts - HOUR)}`, `Rain from ${clock(wet.ts - HOUR)}`) : hours.length > 2 ? L("Niente pioggia per 24 ore", "No rain for 24 hours") : "" })) };
  },
  "travel/roads"(d, home, got) {
    const ways = got.doc?.ways; if (!ways?.length) return null;
    const ill = ways.filter((w) => w.tone), chips = el("div", { className: "chips" }, ...ways.slice(0, 10).map((w) => el("b", { className: w.tone || (w.light ? "light" : ""), textContent: w.name, title: w.text })));
    return { value: ill.length ? String(ill.length) : L("libere", "clear"), line: ill.length ? L(ill.length === 1 ? "autostrada con problemi" : "autostrade con problemi", ill.length === 1 ? "motorway in trouble" : "motorways in trouble") : L("nessun problema serio", "no serious trouble"), tone: ill.some((w) => w.tone === "bad") ? "bad" : ill.length ? "mid" : "", art: rows(chips, ill[0] ? el("p", { textContent: `${ill[0].name}: ${ill[0].text}` }) : "") };
  },
  "travel/trains"(d) {
    if (!d.running) return null;
    // A share says more than a number; then where: the line with most trains late.
    const t = now(), all = d.running.trains.filter((x) => { const at = trainAt(x, d.running.ways, t); return at && inside(at); }), late = all.filter((x) => x.late >= 5).sort((a, b) => b.late - a.late); if (!all.length) return { value: "0", line: L("treni in viaggio adesso", "trains on the way now"), tone: "" };
    const share = (test) => all.filter(test).length / all.length * 100, pc = share((x) => x.late >= 5), bar = el("i", { className: "parts" }, ...[["ok", (x) => !(x.late >= 5)], ["mid", (x) => x.late >= 5 && x.late < 30], ["bad", (x) => x.late >= 30]].map(([name, test]) => { const b = el("b", { className: name }); b.style.width = `${share(test)}%`; return b; })), worst = worstLine(late.length ? all : [], t), [top] = late;
    return { value: `${number(pc)}%`, line: L(`dei treni in ritardo, ${late.length} su ${all.length}`, `of the trains late, ${late.length} of ${all.length}`), tone: pc >= 30 && late.length >= 5 ? "bad" : pc >= 15 && late.length >= 3 || top?.late >= 30 ? "mid" : "",
      art: rows(bar, worst?.late > 1 ? el("p", { textContent: L(`Di più sulla ${worst.name}: ${worst.late} su ${worst.all}`, `Most on ${worst.name}: ${worst.late} of ${worst.all}`) }) : "", el("p", { textContent: top ? L(`Il peggiore: +${top.late} min, per ${top.to}`, `The worst: +${top.late} min, to ${top.to}`) : L("Tutti in orario", "All on time") })) };
  },
  "water/rivers"(d, home) {
    const all = near(list(d.stations).filter((f) => f.properties.kind === "level_m" && f.properties.value < 20 && !/diga|lago/i.test(f.properties.name) && // not the lakes of the dams, measured from the sea
       f.properties.value != null && now() - f.properties.ts < 6 * HOUR && (f.properties.thresholds || []).filter((v) => v != null).length), home, 110); if (!all.length) return null;
    const full = (x) => { const t = x.p.thresholds.filter((v) => v != null); return x.p.over * 10 + x.p.value / t[0]; }, name = (x) => (x.p.river || x.p.name).replace(/^(?:Fiume|Torrente) /i, "").toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase()), best = new Map();
    for (const x of all) { const k = name(x), old = best.get(k); if (!old || x.p.over > old.p.over || (x.p.over === old.p.over && x.d < old.d)) best.set(k, x); }
    const first = ["Scrivia", "Po", "Tanaro", "Bormida", "Ticino"], shown = [...best.entries()].sort(([a, x], [b, y]) => y.p.over - x.p.over || (first.includes(b) - first.includes(a)) || full(y) - full(x)).slice(0, 5), high = all.filter((x) => x.p.over > 0);
    return { value: high.length ? String(high.length) : L("calmi", "calm"), line: high.length ? L("sopra la soglia", "over the threshold") : L("tutti sotto le soglie", "all below thresholds"), tone: high.some((x) => x.p.over > 1) ? "bad" : high.length ? "mid" : "", art: rows(...shown.map(([k, x]) => line(["", "mid", "bad", "bad"][x.p.over], k, `${number(x.p.value, 1)} m${x.p.change_1h >= 0.03 ? " ↑" : x.p.change_1h <= -0.03 ? " ↓" : ""}`, level(x.p.value, x.p.thresholds)))) };
  },
  "travel/fog"(d, home, got) {
    const told = (d.roads || []).filter((m) => /^(?:Nebbia|Fog)/i.test(m.title)), names = [...new Set(told.map((m) => m.title.replace(/^[^,]+, /, "").split(",")[0]))]; if (!told.length) return null;
    return { value: String(names.length), line: names.length === 1 ? L("autostrada con nebbia", "motorway in fog") : L("autostrade con nebbia", "motorways in fog"), tone: "mid", art: rows(el("p", { textContent: names.slice(0, 3).join(", ") })) };
  },
  "land/air"(d, home) {
    const a = d.air?.active ? d.air : null, pm = a?.substances?.pm2_5; if (!pm || pm.home == null) return null;
    const step = (s) => Math.max(0, s.limits.findLastIndex((v) => s.home >= v)), all = Object.entries(a.substances).filter(([, s]) => s.home != null).map(([, s]) => ({ s, n: step(s) })), worst = all.reduce((m, x) => (x.n > m.n ? x : m)), WORD = [L("buona", "good"), L("discreta", "fair"), L("moderata", "moderate"), L("scarsa", "poor"), L("molto scarsa", "very poor"), L("pessima", "extremely poor")];
    const scale = el("i", { className: "scale" }, ...a.colours.slice(0, 6).map((c, i) => { const b = el("b", { className: i === worst.n ? "here" : "" }); b.style.background = c; return b; }));
    return { value: WORD[worst.n], line: `${worst.s.name} ${number(worst.s.home)} ${worst.s.unit}`, tone: worst.n >= 3 ? "bad" : worst.n === 2 ? "mid" : "", art: rows(scale) };
  },
  "energy/cuts"(d) {
    if (!d.cuts) return null;
    const all = list(d.cuts).filter((f) => f.geometry && inside(spot(f)) && f.properties.fault), sum = all.reduce((n, f) => n + f.properties.customers, 0), much = gathered(all), m = (d.normal?.measures || []).find((x) => x.key === "no_power"), known = m?.level != null;
    const against = known ? (m.level > 0 ? (m.usual >= 1 && m.value / m.usual >= 1.5 ? L(`${number(m.value / m.usual, m.value / m.usual < 10 ? 1 : 0)} volte il solito`, `${number(m.value / m.usual, m.value / m.usual < 10 ? 1 : 0)} times the usual`) : L("più del solito", "more than usual")) : m.level < 0 ? L("meno del solito", "less than usual") : L("come al solito", "as usual")) : "";
    return { value: sum ? number(sum) : "0", line: `${L("utenze senza corrente", "customers without power")}${against ? `, ${against}` : ""}`, tone: sum >= 5000 && (!known || m.level > 0) ? "bad" : known ? (m.level > 0 ? "mid" : "") : sum >= 1500 ? "mid" : "",
      art: much ? rows(el("i", { className: "parts" }, ...[["mid", much.share], ["rest", 100 - much.share]].map(([c, v]) => { const b = el("b", { className: c }); b.style.width = `${v}%`; return b; })), el("p", { textContent: L(`Il ${number(much.share)}% ${much.place}`, `${number(much.share)}% ${much.place}`) })) : null };
  },
  "water/wind"(d, home, got) {
    const t = now(), all = [...list(d.windStations), ...list(d.weatherNet), ...list(d.piedmont)].filter((f) => f.geometry && f.properties.kmh != null && t - f.properties.ts < 3 * HOUR && inside(spot(f))), gust = (f) => Math.max(f.properties.gust || 0, f.properties.kmh), top = all.reduce((m, f) => (gust(f) > (m ? gust(m) : -1) ? f : m), null); if (!top) return null;
    const v = gust(top), here = near(all, home, 25)[0];
    return { value: `${number(v)} km/h`, line: L(`la raffica più forte, ${top.properties.name}`, `the strongest gust, ${top.properties.name}`), tone: v >= 90 ? "bad" : v >= 60 ? "mid" : "", art: here ? rows(el("p", { textContent: L(`Vicino a casa ${number(here.p.kmh)} km/h`, `Near home ${number(here.p.kmh)} km/h`) })) : null };
  },
  "internet/line"(d, home, got) {
    const p = list(d.line)[0]?.properties; if (!p) return null;
    const ms = (d.line24?.series?.ms || []).slice(-60);
    return { value: p.up ? `${number(p.ms)} ms` : L("giù", "down"), line: p.up ? L("la nostra linea funziona", "our line works") : L("la nostra linea non risponde", "our line does not answer"), tone: p.up ? got.tone : "bad", art: ms.length > 5 ? rows(spark(ms, { low: 0, H: 30 })) : null };
  },
  "internet/online"(d) {
    const all = list(d.online).map((f) => f.properties); if (!all.length) return null;
    const ill = all.filter((p) => p.level > 0).sort((a, b) => b.level - a.level);
    return { value: ill.length ? `${ill.length} su ${all.length}`.replace(" su ", L(" su ", " of ")) : String(all.length), line: ill.length ? L("servizi con problemi", "services in trouble") : L("servizi, tutti regolari", "services, all working"), tone: ill.some((p) => p.level > 1) ? "mid" : "", art: ill.length ? rows(el("p", { textContent: ill.slice(0, 3).map((p) => p.name).join(", ") })) : null };
  },
  "sky/overhead"(d, home) {
    const t = now(), all = new Map(); for (const f of [...list(d.planes), ...list(d.military), ...list(d.airliners)]) if (f.geometry && t - f.properties.ts < 600 && inside(spot(f))) all.set(f.properties.entity, f);
    const flights = near([...all.values()], home), [x] = flights, who = x && (x.p.from && x.p.to ? `${x.p.from} → ${x.p.to}` : [x.p.flight || x.p.reg, x.p.type].filter(Boolean).join(", "));
    return { value: String(flights.length), line: L("aerei seguiti nel Nord-Ovest", "aircraft followed in the north-west"), art: x ? rows(el("p", { textContent: L(`Il più vicino a ${number(x.d)} km: ${who}`, `The nearest ${number(x.d)} km away: ${who}`) })) : null };
  },
  "land/quakes"(d) {
    const all = list(d.events).filter((f) => f.properties.kind === "earthquake" && f.geometry && now() - f.properties.ts < 2 * DAY && inside(spot(f))).sort((a, b) => b.properties.ts - a.properties.ts), [f] = all; if (!d.events) return null;
    return { value: f ? `M ${number(f.properties.magnitude, 1)}` : L("nessuno", "none"), line: f ? f.properties.title.replace(/^M [\d.]+ /, "") : L("terremoti in due giorni", "earthquakes in two days"), tone: f?.properties.magnitude >= 4 ? "bad" : f?.properties.magnitude >= 3 ? "mid" : "", art: f ? rows(el("p", { textContent: ago(f.properties.ts) })) : null };
  },
  "energy/fuels"(d, home) {
    const all = near(list(d.pumps), home, 15).filter((x) => !x.p.motorway && now() - x.p.told < 4 * DAY), cheap = (k) => all.filter((x) => x.p[k]).sort((a, b) => a.p[k] - b.p[k])[0], a = cheap("petrol"), b = cheap("diesel"); if (!a && !b) return null;
    return { value: a ? `${a.p.petrol.toFixed(3).replace(".", L(",", "."))} €` : "", line: L("benzina più bassa entro 15 km", "lowest petrol within 15 km"), art: rows(el("p", { textContent: [a?.p.town, b ? `${L("gasolio", "diesel")} ${b.p.diesel.toFixed(3).replace(".", L(",", "."))} €` : ""].filter(Boolean).join(", ") })) };
  },
  "energy/power"(d) {
    const p = list(d.italy)[0]?.properties; if (!p || now() - p.ts > 6 * HOUR) return null;
    return { value: `${number(p.load / 1000, 1)} GW`, line: L("consumi in Italia adesso", "used in Italy now"), art: rows(el("i", { className: "parts" }, ...[["ok", p.clean], ["rest", 100 - p.clean]].map(([c, v]) => { const b = el("b", { className: c }); b.style.width = `${v}%`; return b; })), el("p", { textContent: L(`${number(p.clean)}% da fonti pulite, ${number(p.price)} €/MWh`, `${number(p.clean)}% from clean sources, ${number(p.price)} €/MWh`) })) };
  },
  "water/alerts"(d) {
    const day = (n) => new Date((now() + n * DAY) * 1000).toLocaleDateString("sv-SE"), worst = (n) => list(d.events).filter((f) => f.properties.kind === "weather_alert" && f.properties.valid === day(n) && f.geometry && inside(spot(f))).sort((a, b) => b.properties.severity - a.properties.severity)[0]?.properties, COLOUR = [L("verde", "green"), L("gialla", "yellow"), L("arancione", "orange"), L("rossa", "red")]; if (!d.events) return null;
    const a = worst(0), b = worst(1), s = a?.severity || 0;
    return { value: COLOUR[s], line: L("allerta di oggi nel Nord-Ovest", "warning today in the north-west"), tone: ["", "mid", "orange", "bad"][s], art: rows(line(["", "mid", "orange", "bad"][b?.severity || 0], L("Domani", "Tomorrow"), COLOUR[b?.severity || 0])) };
  },
};
const MORE = { "water/rain": ["forecasts"], "internet/line": ["line24"], "energy/cuts": ["normal"] };
const NAMES = { "water/rain": L("Meteo a casa", "Weather at home"), "travel/roads": L("Autostrade", "Motorways"), "travel/trains": L("Treni", "Trains"), "energy/cuts": L("Corrente", "Electricity"), "internet/line": "Internet", "internet/online": L("Servizi online", "Online services"), "sky/overhead": L("In volo", "In the air"), "energy/fuels": L("Carburanti", "Fuel"), "energy/power": L("Rete elettrica", "Power grid"), "land/quakes": L("Ultimo terremoto", "Last earthquake"), "water/alerts": L("Protezione Civile", "Civil Protection"), "land/air": L("Aria a casa", "Air at home"), "sea/watch": L("Navi fuori posto", "Ships out of place") };
export const PANELS = ["water/rain", "travel/roads", "travel/trains", "water/rivers", "water/alerts", "land/air", "travel/fog", "water/wind", "energy/cuts", "sky/overhead", "internet/line", "internet/online", "land/quakes", "land/fires", "water/seen", "energy/fuels", "energy/power", "energy/tariff", "sea/watch"];
const WIDE = new Set(["water/rain", "travel/roads", "water/rivers"]);
export const more = (path) => MORE[path] || [];
export const ago = (ts) => { const m = Math.max(0, Math.round((now() - ts) / 60)); return m < 1 ? L("adesso", "now") : m < 60 ? L(`${m} min fa`, `${m} min ago`) : m < 1440 ? L(`${Math.round(m / 60)} h fa`, `${Math.round(m / 60)} h ago`) : L(`${Math.round(m / 1440)} g fa`, `${Math.round(m / 1440)} d ago`); };

export function tell(path, data, home, got) {
  let said = null;
  try { said = OWN[path]?.(data, home, got) || null; } catch (error) { console.warn(path, error); }
  return said || { mute: !got.doc || got.brief === L("nessun dato", "no data"), value: "", line: got.brief.replace(/^./, (c) => c.toUpperCase()), tone: got.tone, plain: true };
}
export function panel(path, name, said, { here = false, stopped = false, go }) {
  const b = el("button", { className: `panel ${WIDE.has(path) ? "wide" : ""} ${said?.tone || ""} ${said?.plain ? "plain" : ""}` }, el("h3", { textContent: NAMES[path] || name }), ...(!said ? [el("p", { className: "what", textContent: "…" })] : stopped ? [el("p", { className: "what", textContent: L("la fonte non risponde", "the source does not answer") })] : [el("p", { className: "what" }, said.value ? el("strong", { textContent: said.value }) : "", el("span", { textContent: said.line || "" })), said.art || ""]));
  b.dataset.id = path; if (here) b.setAttribute("aria-current", "true");
  b.onclick = go;
  return b;
}

// ---- what has just happened ----
// Everything with an hour on it, newest first: notices of the roads, shakes, power cuts, papers.
export function stream(data, home, reach = 190, most = 30) {
  const t = now(), out = [], add = (ts, sign, title, rest = {}) => { if (ts <= t + 60 && t - ts < DAY) out.push({ ts, sign, title, ...rest }); };
  // Vehicles that have stopped are told only near home: there are dozens every hour.
  for (const m of data.roads || []) if (inside(m.at) && (m.tone === "bad" || m.tone === "mid" || km(home, m.at) < 50 || !/^(?:Veicolo|Lavori|Vehicle|Works|Stopped)/.test(m.title))) add(m.since, "road", m.title, { line: m.detail, mark: m, tone: m.tone });
  for (const f of list(data.events)) {
    const p = f.properties, at = f.geometry?.coordinates, d = at ? km(home, at) : 9999;
    if (p.kind === "earthquake" && d < reach) add(p.ts, "quake", L(`Terremoto M ${number(p.magnitude, 1)}`, `Earthquake M ${number(p.magnitude, 1)}`), { line: p.title.replace(/^M [\d.]+ /, ""), at });
    if (p.kind === "power_cut" && d < reach) add(p.ts, "power", p.title.replace(/^Power cut at (.*): (\d+) customers$/, (m, a, n) => L(`Guasto elettrico a ${a}`, `Power cut at ${a}`)), { line: L(`${number(p.customers ?? 0)} utenze`, `${number(p.customers ?? 0)} customers`), at });
    if (p.kind === "lightning" && d < reach) add(p.ts, "weather", L("Temporale vicino", "Thunderstorm nearby"), { at });
  }
  for (const f of list(data.cuts)) { const p = f.properties; if (p.fault && f.geometry && km(home, spot(f)) < 90 && p.customers >= 20) add(p.since, "power", L(`Guasto elettrico a ${p.name}`, `Power cut at ${p.name}`), { line: L(`${number(p.customers)} utenze`, `${number(p.customers)} customers`), at: spot(f) }); }
  for (const f of list(data.news)) { const p = f.properties; if (!p.town || inside(spot(f))) add(f.properties.ts, "paper", p.title, { line: [p.paper, p.town].filter(Boolean).join(", "), url: p.url }); }
  const seen = new Set();
  return out.sort((a, b) => b.ts - a.ts).filter((x) => { const k = x.title + (x.line || ""); if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, most);
}

// ---- cameras ----
// Around the region, one picture for each place; the first looks at the gravest fact, if a camera can.
const WATCH = [["Tortona", 8.844, 44.909], ["Genova", 8.9, 44.42], [L("Torino", "Turin"), 7.73, 45.132], [L("Milano", "Milan"), 9.14, 45.39], ["Alessandria", 8.62, 44.91], ["Savona", 8.443, 44.289], ["Imperia", 8.02, 43.89], ["Aosta", 7.317, 45.73], ["Bardonecchia", 6.867, 45.059], ["Carrù", 7.834, 44.463], ["Piacenza", 9.69, 45.04], [L("Passo dei Giovi", "Giovi pass"), 8.95, 44.57], ["Novara", 8.63, 45.45], ["Ovada", 8.65, 44.64], ["Rapallo", 9.23, 44.35]];
export function watched(cameras, facts, most = 10) {
  const out = [], free = (at, reach) => cameras.filter((c) => !out.some((x) => x.m.id === c.id)).map((m) => ({ m, d: km(at, m.at) })).filter((x) => x.d <= reach).sort((a, b) => a.d - b.d)[0];
  for (const f of facts.filter((x) => x.kind === "road" && x.tone === "bad").slice(0, 2)) { const c = free(f.at, 6); if (c) out.push({ m: c.m, name: f.title, fact: f }); }
  for (const [name, lon, lat] of WATCH) { if (out.length >= most) break; const c = free([lon, lat], 12); if (c) out.push({ m: c.m, name }); }
  return out;
}

// An aircraft goes on along its way between two readings; after two minutes nobody knows.
export function glide([lon, lat], { ts, gs, track }, at = Date.now() / 1000) {
  const age = at - ts;
  if (!gs || track == null || age <= 0) return [lon, lat];
  const gone = gs * 1.852 * Math.min(age, 120) / 3600, a = track * Math.PI / 180;
  return [lon + gone * Math.sin(a) / (111.2 * Math.cos(lat * Math.PI / 180)), lat + gone * Math.cos(a) / 111.2];
}
