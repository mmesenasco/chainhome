// What has changed in the last hours, in words. The server says what is new, over, worse or better.
import { L, LOCALE, clock, now } from "./themes.js";
import { el } from "./card.js";

export const SPANS = [1, 3, 12, 24];
const number = (v, d = 1) => v.toLocaleString(LOCALE, { maximumFractionDigits: d }).replace("-", "−"), upper = (s) => s.replace(/^./, (c) => c.toUpperCase());
const ROAD = { accident: L("Incidente", "Accident"), queue: L("Coda", "Queue"), hazard: L("Pericolo", "Hazard"), closed: L("Chiusura", "Closure"), works: L("Lavori", "Works") };
const SKY = { wind: L("Vento forte", "Strong wind"), snow: L("Neve o ghiaccio", "Snow or ice"), fog: L("Nebbia", "Fog"), rain: L("Pioggia forte", "Heavy rain") };
const AIR = [L("buona", "good"), L("discreta", "fair"), L("moderata", "moderate"), L("scarsa", "poor"), L("molto scarsa", "very poor"), L("pessima", "extremely poor")];
const COLOUR = [L("verde", "green"), L("gialla", "yellow"), L("arancione", "orange"), L("rossa", "red")];
const STEP = [L("sotto le soglie", "below the thresholds"), L("sopra la prima soglia", "over the first threshold"), L("sopra la seconda soglia", "over the second threshold"), L("sopra la terza soglia", "over the third threshold")];
const short = (road) => { const m = /\b(A|T|SS|SP|SR|R|RA)\s?0*(\d+)/.exec(road || ""); return m ? `${m[1]}${m[2]}` : road; };
const from = (a, b, unit = "") => L(`da ${a} a ${b}${unit}`, `from ${a} to ${b}${unit}`), place = (o) => (o.river ? `${o.river}, ${o.name}` : o.name);
const day = (d) => { const days = Math.round((Date.parse(`${d}T12:00`) - new Date().setHours(12, 0, 0, 0)) / 86400000); return days <= 0 ? L("oggi", "today") : days === 1 ? L("domani", "tomorrow") : new Date(`${d}T12:00`).toLocaleDateString(LOCALE, { weekday: "long" }); };

const SAY = {
  road: (o) => [o.data.closed ? L(`${short(o.data.road)} chiusa`, `${short(o.data.road)} closed`) : `${ROAD[o.data.what] || L("Avviso", "Notice")}, ${short(o.data.road)}`, upper((o.data.text || "").replace(/ dalle \d.*? (?=tra |a |in )/, " "))],
  sky: (o) => [`${SKY[o.sky]}: ${o.roads.slice(0, 5).join(", ")}${o.roads.length > 5 ? "…" : ""}`, o.roads.length > 1 ? L(`${o.roads.length} strade`, `${o.roads.length} roads`) : ""],
  power: (o) => [L(`Guasto elettrico a ${o.data.name || o.title.replace(/^Power cut at (.*):.*/, "$1")}`, o.title.replace(/:.*/, "")), L(`${number(o.data.customers)} utenze`, `${number(o.data.customers)} customers`)],
  trains: (o) => [L("Treni in ritardo", "Late trains"), from(o.old, o.new)],
  river: (o) => [place(o), `${from(number(o.old, 2), number(o.new, 2), " m")}${o.level !== o.was ? `, ${STEP[Math.min(3, o.level)]}` : ""}`],
  temp: (o) => [L(`Temperatura a ${o.name}`, `Temperature at ${o.name}`), from(`${number(o.old)}°`, `${number(o.new)}°`)],
  wind: (o) => [L(`Vento a ${o.name}`, `Wind at ${o.name}`), from(o.old, o.new, " km/h")],
  air: (o) => [L("Aria a casa", "Air at home"), from(AIR[o.old], AIR[o.new])],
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
export const told = (doc, find) => (doc?.list || []).map((o) => ({ o, w: words(o, find) })).filter((x) => x.w);

function row({ o, w }, go) {
  const b = el(o.lat == null ? "div" : "button", { className: `change ${w.tone}` }, el("i", { textContent: w.sign, title: w.way }), el("span", {}, el("b", { textContent: w.title }), w.line ? el("small", { textContent: w.line }) : ""), el("em", {}, o.at ? clock(o.at) : "", o.km == null ? "" : el("small", { textContent: `${o.km} km` })));
  if (o.lat != null) b.onclick = () => go([o.lon, o.lat], o);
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
export function changesTile(doc, { hours, set, open, find, most = 4 }) {
  const all = told(doc, find), worse = all.filter((x) => ["bad", "mid"].includes(x.w.tone)), better = all.filter((x) => x.w.tone === "ok"), lines = [...worse.slice(0, most - Math.min(1, better.length)), ...better].slice(0, most);
  const head = el("button", { className: "head" }, el("h3", { textContent: L("Cosa è cambiato", "What has changed") }), el("p", { className: "what" }, el("strong", { className: worse.length ? "up" : "", textContent: `▲ ${worse.length}` }), el("strong", { className: better.length ? "down" : "", textContent: `▼ ${better.length}` }), el("span", { textContent: doc ? L("nuovi o peggiori, finiti o migliori", "new or worse, over or better") : "…" })));
  head.onclick = () => open();
  return el("section", { className: "panel wide changed" }, head, spans(hours, set), el("div", { className: "mini" }, ...(doc && !all.length ? [el("p", { textContent: L("Niente di rilevante.", "Nothing that matters.") })] : lines.map(({ w, o }) => el("div", { className: `was ${w.tone}` }, el("i", { textContent: w.sign }), el("span", { textContent: w.title }), el("em", { textContent: o.at ? clock(o.at) : "" }))))));
}
