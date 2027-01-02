// What has changed in the last hours, in words. The server says what is new, over, worse or better.
import { L, LOCALE, WARNED, clock, inNw, now } from "./themes.js";
import { plated, shields } from "./signs.js";
import { el, emblem } from "./card.js";

export const SPANS = [1, 3, 12, 24];
const number = (v, d = 1) => v.toLocaleString(LOCALE, { maximumFractionDigits: d }).replace("-", "−"), upper = (s) => s.replace(/^./, (c) => c.toUpperCase());
const ROAD = { accident: L("Incidente", "Accident"), queue: L("Coda", "Queue"), hazard: L("Pericolo", "Hazard"), closed: L("Chiusura", "Closure"), works: L("Lavori", "Works") };
const SKY = { wind: L("Vento forte", "Strong wind"), snow: L("Neve o ghiaccio", "Snow or ice"), fog: L("Nebbia", "Fog"), rain: L("Pioggia forte", "Heavy rain") };
const AIR = [L("buona", "good"), L("discreta", "fair"), L("moderata", "moderate"), L("scarsa", "poor"), L("molto scarsa", "very poor"), L("pessima", "extremely poor")];
const COLOUR = [L("verde", "green"), L("gialla", "yellow"), L("arancione", "orange"), L("rossa", "red")];
const STEP = [L("sotto le soglie", "below the thresholds"), L("sopra la soglia di attenzione", "above the attention level"), L("sopra la soglia di guardia", "above the warning level"), L("sopra la soglia di pericolo", "above the danger level")];
const short = (road) => { const m = /\b(A|T|SS|SP|SR|R|RA)\s?0*(\d+)/.exec(road || ""); return m ? `${m[1]}${m[2]}` : road; };
const from = (a, b, unit = "") => L(`da ${a} a ${b}${unit}`, `from ${a} to ${b}${unit}`), bare = (o) => (o.river ? o.name.replace(new RegExp(`\\s*${o.river}\\s*`, "i"), " ").trim() : o.name), up = (o) => o.new > o.old;
const day = (d) => { const days = Math.round((Date.parse(`${d}T12:00`) - new Date().setHours(12, 0, 0, 0)) / 86400000); return days <= 0 ? L("oggi", "today") : days === 1 ? L("domani", "tomorrow") : new Date(`${d}T12:00`).toLocaleDateString(LOCALE, { weekday: "long" }); };

const SAY = {
  road: (o) => [o.data.closed ? L(`Strada chiusa, ${short(o.data.road)}`, `Road closed, ${short(o.data.road)}`) : `${ROAD[o.data.what] || L("Avviso", "Notice")}, ${short(o.data.road)}`, upper((o.data.text || "").replace(/ dalle \d.*? (?=tra |a |in )/, " "))],
  sky: (o) => [`${SKY[o.sky]}: ${o.roads.slice(0, 5).join(", ")}${o.roads.length > 5 ? "…" : ""}`, o.roads.length > 1 ? L(`${o.roads.length} strade`, `${o.roads.length} roads`) : ""],
  power: (o) => [L(`Guasto elettrico a ${o.data.name || o.title.replace(/^Power cut at (.*):.*/, "$1")}`, o.title.replace(/:.*/, "")), L(`${number(o.data.customers)} utenze`, `${number(o.data.customers)} customers`)],
  trains: (o) => [up(o) ? L("Più treni in ritardo", "More late trains") : L("Meno treni in ritardo", "Fewer late trains"), from(o.old, o.new)],
  river: (o) => [`${o.river || L("Fiume", "River")} ${up(o) ? L("in salita", "rising") : L("in calo", "falling")}${bare(o) ? L(` a ${bare(o)}`, ` at ${bare(o)}`) : ""}`, `${from(number(o.old, 2), number(o.new, 2), " m")}${o.level || o.was ? `, ${STEP[Math.min(3, o.level)]}` : ""}`],
  temp: (o) => [up(o) ? L(`Più caldo a ${o.name}`, `Warmer at ${o.name}`) : L(`Più freddo a ${o.name}`, `Colder at ${o.name}`), from(`${number(o.old)}°`, `${number(o.new)}°`)],
  wind: (o) => [up(o) ? L(`Più vento a ${o.name}`, `More wind at ${o.name}`) : L(`Meno vento a ${o.name}`, `Less wind at ${o.name}`), from(o.old, o.new, " km/h")],
  air: (o) => [o.way === "better" ? L("Aria a casa più pulita", "Cleaner air at home") : L("Aria a casa peggiorata", "Worse air at home"), from(AIR[o.old], AIR[o.new])],
  alert: (o) => [L(`Allerta ${COLOUR[o.new]} per ${day(o.day)}`, `${upper(COLOUR[o.new])} warning for ${day(o.day)}`), o.old ? L(`Prima era ${COLOUR[o.old]}`, `It was ${COLOUR[o.old]}`) : L("Protezione Civile", "Civil Protection")],
  quake: (o) => [L(`Terremoto M ${number(o.new)}`, `Earthquake M ${number(o.new)}`), o.title.replace(/^M [\d.]+ /, "")],
  line: (o) => [o.way === "better" ? L("La linea di casa è tornata", "The line of the house is back") : L("La linea di casa non risponde", "The line of the house does not answer"), ""],
  service: (o) => [o.name, o.new === 0 ? L("è tornato regolare", "is working again") : o.way === "worse" ? L("ha problemi", "is in trouble") : L("va meglio", "is getting better")],
};
const SIGN = { new: "+", worse: "▲", better: "▼", over: "✓", change: "•" }, WAY = { new: L("nuovo", "new"), worse: L("peggiora", "worse"), better: L("migliora", "better"), over: L("finito", "over"), change: "" };
// `find` gives the words of a situation, which the page already has.
export function words(o, find = () => null) {
  const said = o.what === "situation" ? find(o) : SAY[o.what]?.(o); if (!said) return null;
  const bad = ["new", "worse"].includes(o.way);
  return { title: said[0], line: said[1], sign: SIGN[o.way], way: WAY[o.way], tone: bad ? (o.grave >= 2 ? "bad" : "mid") : ["better", "over"].includes(o.way) ? "ok" : "" };
}
export const told = (doc, find) => (doc?.list || []).map((o) => ({ o, w: words(o, find) })).filter((x) => x.w && (x.o.lat == null || inNw([x.o.lon, x.o.lat])));

// What has changed tells its kind by its own word: a river has no "river" in its name.
const OF = { river: "river-", power: "cut-", trains: "train-", wind: "wind-", air: "air-", temp: "temp-", alert: "alert-", quake: "quake-", line: "probe-" };
export const idOf = (o) => OF[o.what] || (["road", "sky"].includes(o.what) ? "road-" : "");
const GREEN = "#6fcf97";
function row({ o, w }, go) {
  const id = OF[o.what] || "", t = plated(w.title, id), can = o.lat != null || go.all, b = el(can ? "button" : "div", { className: `change ${w.tone}`, title: w.way }, emblem({ id, title: w.title, kind: o.what === "road" ? "road" : "", flag: w.tone === "ok" ? GREEN : o.what === "alert" ? WARNED[o.new]?.[0] : "" }, w.tone),
    el("span", {}, el("b", { textContent: t.text }), w.line ? el("small", { textContent: w.line }) : ""), el("span", { className: "flank" }, t.roads.length ? shields(t.roads, 32) : "", el("em", { textContent: o.at ? clock(o.at) : "" }), o.km == null || t.roads.length ? "" : el("em", { className: "far", textContent: `${o.km} km` })));
  if (can) b.onclick = () => go(o.lat == null ? null : [o.lon, o.lat], o);
  return b;
}
export function spans(hours, set) {
  return el("div", { className: "spans", role: "group", ariaLabel: L("Rispetto a quando", "Compared with when") }, ...SPANS.map((h) => { const b = el("button", { ariaPressed: String(h === hours), textContent: h === 1 ? L("1 ora", "1 hour") : L(`${h} ore`, `${h} hours`) }); b.onclick = () => set(h); return b; }));
}
// The whole list: what is worse, what is better, and the rest.
export function changesList(doc, { hours, set, go, find }) {
  const all = told(doc, find), part = (name, rows) => (rows.length ? [el("h2", { textContent: `${name}, ${rows.length}` }), ...rows.map((x) => row(x, go))] : []);
  return [spans(hours, set), ...(!doc ? [el("p", { textContent: L("Confronto i dati…", "Comparing the data…") })] : !all.length ? [el("p", { className: "calm", textContent: L(`Niente di rilevante è cambiato rispetto alle ${clock(now() - hours * 3600)}.`, `Nothing that matters has changed since ${clock(now() - hours * 3600)}.`) })] : [
    ...part(L("Nuovo o peggiorato", "New or worse"), all.filter((x) => ["bad", "mid"].includes(x.w.tone))), ...part(L("Finito o migliorato", "Over or better"), all.filter((x) => x.w.tone === "ok")), ...part(L("Altro", "Other"), all.filter((x) => !x.w.tone))])];
}
// The tile: two figures and the first lines.
export function changesTile(doc, { hours, set, open, go, find, most = 4 }) {
  const all = told(doc, find), worse = all.filter((x) => ["bad", "mid"].includes(x.w.tone)), better = all.filter((x) => x.w.tone === "ok"), lines = [...worse.slice(0, most - Math.min(1, better.length)), ...better].slice(0, most);
  const head = el("button", { className: "head" }, el("h3", { textContent: L("Cosa è cambiato", "What has changed") }), el("p", { className: "what" }, el("strong", { className: worse.length ? "up" : "", textContent: String(worse.length) }), el("span", { textContent: L("nuovi o peggiorati", "new or worse") }), el("strong", { className: better.length ? "down" : "", textContent: String(better.length) }), el("span", { textContent: L("finiti o migliorati", "over or better") })));
  head.onclick = () => open();
  return el("section", { className: "panel wide changed" }, head, spans(hours, set), el("div", { className: "mini" }, ...(doc && !all.length ? [el("p", { textContent: L("Niente di rilevante.", "Nothing that matters.") })] : lines.map((x) => row(x, go)))));
}
