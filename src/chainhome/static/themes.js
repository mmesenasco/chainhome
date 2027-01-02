import { lateTone, trainAt } from "./symbols.js";
import { troubled } from "./lines.js";
import { AMBER, BLUE, CLEAN, GREEN, GREY, RAMP, bars, cheapest, crossings, figures, hourBars, hourly, lineChart, sourceBars, statusStrip, table } from "./chart.js";
import { SHAPE, speak } from "./situations.js";
import { calm, plainCamera, plainRoad, railLine, railPlace, railWay, roadWay, shortPlace, strikeDays, strikeHours, strikeWho } from "./plain.js";

// What the thematic paths show, and in which words. No map and no page here:
// every stage turns data into a list, marks for the map and one line of news.
export const ITALIAN = (navigator.language || "en").toLowerCase().startsWith("it");
export const L = (it, en) => (ITALIAN ? it : en);
export const LOCALE = ITALIAN ? "it-IT" : "en-GB";
let moment = null, centre = ""; // a past moment, or another place, that the words are about
export const setClock = (at) => { moment = at; };
export const setCentre = (name) => { centre = name; };
export const now = () => moment ?? Date.now() / 1000;
const HOUR = 3600, DAY = 86400;

export const km = ([lon1, lat1], [lon2, lat2]) => {
  const r = Math.PI / 180, a = Math.sin((lat2 - lat1) * r / 2) ** 2 + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lon2 - lon1) * r / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(a));
};
const number = (v, digits = 0) => v.toLocaleString(LOCALE, { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: "always" }).replace("-", "−");
export const clock = (ts) => new Date(ts * 1000).toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
const day = (ts) => new Date(ts * 1000).toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "long" });
const sameDay = (ts, shift) => { const d = new Date(now() * 1000); d.setDate(d.getDate() + shift); return new Date(ts * 1000).toDateString() === d.toDateString(); };
const daysAway = (ts) => (sameDay(ts, 0) ? "" : sameDay(ts, 1) ? L("domani ", "tomorrow ") : sameDay(ts, -1) ? L("ieri ", "yesterday ") : null);
const dayWord = (ts) => (sameDay(ts, 0) ? L("oggi", "today") : daysAway(ts)?.trim() ?? day(ts));
export const when = (ts) => (daysAway(ts) == null ? `${day(ts)}, ${clock(ts)}` : `${daysAway(ts)}${L("alle ", "at ")}${clock(ts)}`);
const from = (ts) => (sameDay(ts, 0) ? L("Dalle ", "Since ") : L("Da ", "Since ")) + when(ts).replace(/^(alle|at) /, "");
const upper = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const count = (n, one, many) => `${number(n)} ${n === 1 ? one : many}`;
const country = (code) => { try { return new Intl.DisplayNames([LOCALE], { type: "region" }).of(code); } catch { return code; } };
const CODES = new Map(); // the sources write countries in English
const translated = (name) => {
  if (!ITALIAN) return name;
  if (!CODES.size) {
    const english = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" }), letters = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
    for (const a of letters) for (const b of letters) { const n = english.of(a + b); if (n) CODES.set(n, a + b); }
  }
  return CODES.has(name) ? country(CODES.get(name)) : region(name);
};
// "Yemen – Sana'a Flight Information Region": the country is enough, the notice has the rest.
const airspaceOf = (f) => { const [land, part] = f.properties.name.replace(/^Airspace of (the )?/, "").split(" – "); return translated(land) + (part ? L(" (in parte)", " (in part)") : ""); };
const REGION = { London: "Londra", Moscow: "Mosca", Warsaw: "Varsavia", Paris: "Parigi", Vienna: "Vienna", Athens: "Atene", Lisbon: "Lisbona", Bucharest: "Bucarest", Belgrade: "Belgrado", Stockholm: "Stoccolma", Copenhagen: "Copenaghen", Milan: "Milano", Rome: "Roma", Prague: "Praga", Geneva: "Ginevra", "Rostov-Na-Donu": "Rostov sul Don", Kyiv: "Kiev", "Kyiv region": "Regione di Kiev", "Kyiv city": "Kiev, città", Lviv: "Leopoli", Odesa: "Odessa", Zaporizhzhia: "Zaporizhzhia", Sevastopol: "Sebastopoli", Volyn: "Volinia", "Russian Federation": "Russia", "Persian Gulf and Gulf of Oman": "Golfo Persico e Golfo di Oman", Genoa: "Genova" };
const region = (name) => (ITALIAN && REGION[name]) || name;
const away = (d) => (d < 1 ? L(`a meno di 1 km da ${centre || "casa"}`, `under 1 km from ${centre || "home"}`) : L(`a ${number(d)} km da ${centre || "casa"}`, `${number(d)} km from ${centre || "home"}`));
const list = (doc) => doc?.features || [];
const spot = (f) => f.geometry.coordinates;
const near = (features, home, radius) => features.filter((f) => f.geometry?.type === "Point")
  .map((f) => ({ f, p: f.properties, at: spot(f), d: km(home, spot(f)) })).filter((x) => x.d <= radius).sort((a, b) => a.d - b.d);
const events = (doc, kind) => list(doc).filter((f) => f.properties.kind === kind);

// ---- where to look ----
export const around = ([lon, lat], radius) => {
  const dy = radius / 111, dx = dy / Math.cos(lat * Math.PI / 180);
  return [[lon - dx, lat - dy], [lon + dx, lat + dy]];
};
const EUROPE = [[-9, 36], [38, 60]];
const frameOf = (points) => [0, 1].map((side) => [0, 1].map((k) => (side ? Math.max : Math.min)(...points.map((p) => p[k])) + (side ? 0.08 : -0.08)));
// The nearest sea is where the nearest ships are.
export function sea(d, home) {
  if (d.box) return d.box; // in the past only a few ships are known
  const close = near(list(d.ships), home, 500).slice(0, 120);
  if (close.length < 5) return around(home, 200);
  const cut = (k) => { const v = close.map((x) => x.at[k]).sort((a, b) => a - b); return [v[Math.floor(v.length * 0.06)], v[Math.floor(v.length * 0.94)]]; };
  const [w, e] = cut(0), [s, n] = cut(1);
  return [[w - 0.1, s - 0.35], [e + 0.1, n + 0.1]];
}
// The north-west as the tiles count it: a card opened from a tile speaks of the same area.
export const inNw = ([lon, lat]) => lon >= 6.6 && lon <= 10.1 && lat >= 43.75 && lat <= 46.5;
const GROUP_NW = L("Nel resto del Nord-Ovest", "In the rest of the north-west"), GROUP_NEAR = L("Entro 60 km da casa", "Within 60 km from home");
const inside = ([[w, s], [e, n]], [x, y]) => x >= w && x <= e && y >= s && y <= n;

// ---- trains ----
// ---- cameras ----
const camera = (x, extra = {}) => ({ id: `cam-${x.p.entity}`, at: x.at, shape: "camera", tone: "theme", size: 1,
  title: ITALIAN ? plainCamera(x.p.name) : x.p.name, detail: away(x.d),
  media: x.p.operator ? { video: x.p.video, live: x.p.live, pictures: x.p.pictures, credit: x.p.operator } : { windy: x.p.entity }, link: x.p.page, ...(x.p.rough ? { note: L("La posizione è ricavata dallo svincolo più vicino.", "The position is that of the nearest junction.") } : {}), ...extra });
// Written by hand in the settings. A picture that has stopped looks like any other: its age is told.
const mine = (d, home, radius) => near(list(d.mine), home, radius).map((x) => { const old = x.p.taken && now() - x.p.taken > 3 * HOUR; return camera(x, old ? { tone: "quiet", detail: `${L("Immagine ferma da", "Picture unchanged since")} ${sameDay(x.p.taken, 0) ? L(`oggi alle ${clock(x.p.taken)}`, `${clock(x.p.taken)} today`) : dayWord(x.p.taken)}, ${away(x.d)}`, old: true } : {}); });
const working = (marks) => [...marks.filter((m) => !m.old), ...marks.filter((m) => m.old)];
const about = (x, ...words) => words.some((w) => (x.p.about || []).includes(w));

// ---- stages ----
const WHAT = { accident: [L("Incidente", "Accident"), "bad", 4], closed: [L("Strada chiusa", "Road closed"), "bad", 3], hazard: [L("Pericolo", "Hazard"), "bad", 4],
  queue: [L("Coda", "Queue"), "mid", 2], other: [L("Avviso", "Notice"), "mid", 1], works: [L("Lavori", "Works"), "quiet", 0] };
const hazard = (word) => (ITALIAN ? { nebbia: "Nebbia", ghiaccio: "Ghiaccio", neve: "Neve", vento: "Vento forte", allagament: "Allagamento", animali: "Animali sulla strada" }[word.toLowerCase()] || "Oggetti sulla strada" : { nebbia: "Fog", ghiaccio: "Ice", neve: "Snow", vento: "Strong wind", allagament: "Flooding", animali: "Animals on the road" }[word.toLowerCase()] || "Objects on the road");
// Only while this step is open: TomTom's answers are never kept.
const trips = {
  id: "trips", name: L("Tempi di viaggio", "Travel times"), needs: ["trips"], sources: ["tomtom"], reach: 5, view: (d, home) => frameOf([home, ...(d.trips?.trips || []).map((x) => [x.lon, x.lat])]),
  build(d, home) {
    const all = (d.trips?.trips || []).map((x) => ({ ...x, late: x.usual ? x.minutes - x.usual : 0 })), worst = all.reduce((w, x) => (x.late > (w?.late ?? 0) ? x : w), null);
    const tone = (x) => (x.late >= 20 || x.late >= x.usual * 0.5 ? "bad" : x.late >= 8 || x.late >= x.usual * 0.2 ? "mid" : "ok"), long = (m) => (m < 60 ? L(`${m} minuti`, `${m} minutes`) : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`);
    const marks = all.map((x) => ({ id: `trip-${x.name}`, at: [x.lon, x.lat], shape: "dot", tone: tone(x), size: 1.2, tag: { code: x.name, kind: long(x.minutes), who: Math.abs(x.late) < 3 ? L("come al solito", "as usual") : `${x.late > 0 ? "+" : "−"}${Math.abs(x.late)} ${L("minuti", "minutes")}`, short: `${x.name} ${long(x.minutes)}` }, title: `${x.name}: ${long(x.minutes)}`,
      detail: `${Math.abs(x.late) < 3 ? L("Come al solito a quest’ora", "As usual at this time") : x.late > 0 ? L(`${x.late} minuti più del solito`, `${x.late} minutes more than usual`) : L(`${-x.late} minuti meno del solito`, `${-x.late} minutes less than usual`)}, ${number(x.km)} km`, note: L("In auto, partendo adesso. © TomTom", "By car, leaving now. © TomTom") }));
    return { marks, items: marks, flow: true, brief: !all.length ? "" : worst && tone(worst) !== "ok" ? `${worst.name} +${worst.late}′` : L("regolari", "as usual"),
      more: L("In auto, partendo adesso da casa. Il confronto è con la stessa ora degli altri giorni.", "By car, leaving home now. Compared with the same hour of other days."), empty: L("TomTom non risponde, oppure le letture gratuite di oggi sono finite.", "TomTom does not answer, or today’s free readings are over.") };
  },
};
// "A26" out of "A26 Diramazione Predosa-Bettole": on the map there is no room for all of it.
const brief = (road) => /^[A-Z]{1,3} ?\d+[a-z]*/.exec(road || "")?.[0] || "";
// What a notice costs to who drives, 0 to 4, and how far from home a road of its kind matters.
const JAM = { jam: L("Coda", "Queue"), accident: L("Incidente", "Accident"), closed: L("Strada chiusa", "Road closed"), lane: L("Corsia chiusa", "Lane closed"), works: L("Lavori", "Works"), hazard: L("Pericolo", "Hazard"), flood: L("Allagamento", "Flood"), breakdown: L("Veicolo in avaria", "Broken down vehicle"), ice: L("Ghiaccio", "Ice"), weather: L("Maltempo", "Bad weather"), other: L("Avviso", "Notice") };
const EFFECT = { closed: 4, accident: 4, hazard: 4, flood: 4, ice: 4, breakdown: 2, weather: 2, queue: 2, other: 1, works: 0, lane: 0 };
const MATTERS = [["motorway", /^[AT]\d/, 60, 3], ["state", /^S[SR] ?\d/, 35, 2], ["province", /^SP/, 18, 1], ["street", /^/, 8, 0]];
const weigh = (x, far = 60) => {
  const [, , reach, rank] = MATTERS.find(([, name]) => name.test(x.road)), t = now(), old = x.what === "closed" && ((x.since && t - x.since > 2 * DAY) || (x.until && x.until - t > 2 * DAY));
  const motorway = rank === 3, limit = motorway ? Math.max(reach, far) : reach, effect = motorway && ["jam", "lane"].includes(x.what) && !(x.minutes >= 5) ? 2 : old && !motorway ? 1 : x.what === "jam" ? (x.minutes >= 10 ? 4 : x.minutes >= 5 ? 3 : x.minutes >= 3 ? 2 : 1) : EFFECT[x.what] ?? 1;
  return { ...x, effect, old, motorway, counts: effect >= 2 && x.d <= (effect > 2 ? limit : limit * 0.7), score: effect * 10 + rank * 5 - x.d / 4 };
};
// One accident is told by the bulletin, by TomTom and by the queue behind it: it is shown once.
export function onceEach(all) {
  const out = [];
  for (const x of all.filter((y) => y.counts).sort((a, b) => b.score - a.score)) {
    const same = out.find((y) => km(x.at, y.at) <= (x.road && x.road === y.road ? 6 : 1.5) && (!x.road || !y.road || x.road === y.road)
      && !(x.from === y.from && x.way && y.way && x.way !== y.way)); // the two directions are two facts
    if (same) { same.also.push(x); same.minutes = Math.max(same.minutes || 0, x.minutes || 0); } else out.push({ ...x, also: [] });
  }
  return out;
}
// TomTom often names the motorway only inside the places: "Dorno (Milano-Genova/A7)".
const highway = (p) => /[(/](A\d{1,2})\)/.exec(`${p.from} ${p.to}`)?.[1] || "";
const HOW = { bad: 2, mid: 1, "": 0 };
const roads = {
  id: "roads", name: L("Strade", "Roads"), replay: true, italian: true, reach: 190, needs: ["events", "jams"], sources: ["roads", "tomtom"], view: (d, home) => around(home, 48),
  build(d, home) {
    // `wide` is asked by the desk: the motorways of the whole north-west, not only those close to home.
    const far = d.wide || 60, t = now(), lost = (m) => count(m, L("minuto perso", "minute lost"), L("minuti persi", "minutes lost"));
    const told = near(events(d.events, "road"), home, far)
      // A notice without an end is dropped after three hours: nobody says when it is over.
      .filter((x) => x.p.what !== "cleared" && x.p.ts <= t && (x.p.end ? x.p.end > t : t - x.p.ts <= 3 * HOUR))
      .map((x) => {
        const seen = x.p.what === "hazard" && !x.p.closed && /\b(nebbia|ghiaccio|neve|vento|allagament|animali|oggett|materiale)/i.exec(x.p.text || ""), stuck = x.p.what === "obstacle" && /veicolo fermo/i.test(x.p.text || ""), [name, tone] = stuck ? [L("Veicolo fermo", "Stopped vehicle"), (WHAT.obstacle || WHAT.other)[1]] : seen ? [hazard(seen[1]), "bad"] : WHAT[x.p.closed ? "closed" : x.p.what] || WHAT.other;
        return { id: `road-${x.p.uid}`, at: x.at, d: x.d, what: x.p.closed ? "closed" : x.p.what === "works" ? "works" : seen ? "hazard" : x.p.what, name, tone, road: brief(x.p.road), full: x.p.road, way: roadWay(x.p.text), from: "bulletin", since: x.p.start || x.p.ts, until: x.p.end, path: x.p.path, detail: upper(ITALIAN ? plainRoad(x.p.text) : x.p.text), note: L(`Avviso originale: ${x.p.text}`, ""), rows: [[L("Distanza", "Distance"), away(x.d)], [L("Segnalato", "Reported"), when(x.p.ts)], ...(x.p.end ? [[L("Fino a", "Until"), when(x.p.end)]] : [])] };
      });
    // What TomTom measures: how much time a queue costs. In the past only the bulletins are known.
    const queues = moment != null ? [] : list(d.jams).map((f) => { const p = f.properties, full = p.roads[0] || p.from, where = [p.from, p.to].filter(Boolean).join(" → ");
      return { id: `jam-${p.entity}`, at: spot(f), d: p.closest, what: p.what, name: JAM[p.what], tone: p.what === "jam" ? (p.minutes >= 10 ? "bad" : "mid") : ["works", "lane"].includes(p.what) ? "quiet" : p.what === "other" ? "mid" : "bad", road: brief(p.roads[0]) || highway(p), full, way: p.from && p.to && shortPlace(p.to) !== shortPlace(p.from) ? shortPlace(p.to) : "", from: "tomtom", minutes: p.minutes, since: p.since, until: p.until, path: p.path, detail: [where, p.minutes ? lost(p.minutes) : "", p.length >= 0.5 ? `${number(p.length, 1)} km` : ""].filter(Boolean).join(", "), rows: [[L("Dice", "It says"), p.text], [L("Distanza", "Distance"), away(p.closest)], [L("Fino a", "Until"), p.until ? when(p.until) : null]].filter((r) => r[1]), note: "© TomTom" }; });
    const all = [...told, ...queues].map((x) => weigh(x, far)), main = onceEach(all), used = new Set(main.flatMap((x) => [x.id, ...x.also.map((y) => y.id)])), rest = all.filter((x) => !used.has(x.id));
    const title = (x) => `${x.name}${x.full ? `, ${x.full}` : ""}${x.way ? L(`, verso ${x.way}`, `, towards ${x.way}`) : ""}`;
    const marks = main.map((x, i) => ({ id: x.id, at: x.at, shape: "sign", tone: x.tone, size: i < 6 ? 1.15 : 0.95, path: x.path || x.also.find((y) => y.path)?.path, title: title(x), detail: x.detail, note: x.note,
      tag: i < 10 ? { code: x.name, kind: x.road, who: x.way ? L(`verso ${x.way}`, `towards ${x.way}`) : "", move: x.minutes ? lost(x.minutes) : x.until && x.what === "closed" ? `${L("fino a ", "until ")}${when(x.until).replace(/^(alle|at) /, "")}` : "", short: x.road ? `${x.road} ${x.name.toLowerCase()}` : x.name } : null,
      rows: [...x.rows, ...x.also.slice(0, 4).map((y) => [L("Nello stesso punto", "At the same place"), [y.name, y.detail].filter(Boolean).join(": ")])] }));
    // Whatever happens on a motorway stays in sight, roadworks included. Of the other roads only what is
    // near: a street closed in a town 50 km away is of no use to anybody here.
    const ways = rest.filter((x) => x.motorway && x.d <= far).sort((a, b) => b.effect - a.effect || a.d - b.d), small = rest.filter((x) => !x.motorway && x.d <= MATTERS.find(([, name]) => name.test(x.road))[2]), hidden = rest.length - ways.length - small.length;
    const minor = ways.map((x) => ({ id: x.id, at: x.at, shape: "sign", tone: "theme", size: x.effect ? 0.8 : 0.65, title: title(x), detail: x.detail, note: x.note, rows: x.rows, ...(x.effect ? { tag: { code: x.name, kind: x.road, small: true, short: `${x.road} ${x.name.toLowerCase()}` } } : null) }));
    marks.push(...minor, ...small.map((x) => ({ id: x.id, at: x.at, shape: "dot", tone: "quiet", size: 0.45, title: title(x), detail: x.detail, note: x.note, rows: x.rows })));
    // How each motorway is now, in one look.
    const names = [...new Set([...(centre ? [] : d.wide ? ["A4", "A5", "A6", "A7", "A10", "A12", "A21", "A26"] : ["A7", "A21", "A26"]), ...all.map((x) => x.road).filter((r) => /^A\d/.test(r))])].sort((a, b) => a.slice(1) - b.slice(1)), dots = { bad: "#ff7a66", mid: "#ffc55c" };
    const motorways = names.map((name) => { const here = main.filter((x) => x.road === name), other = ways.filter((x) => x.road === name), late = Math.max(0, ...here.map((x) => x.minutes || 0)), [first] = here;
      const told = [...here, ...other].map((x) => ({ ...marks.find((m) => m.id === x.id), brief: `${x.name}${x.way ? L(`, verso ${x.way}`, `, towards ${x.way}`) : ""}`, kind: x.name, since: x.since })), kinds = new Map();
      for (const x of told) kinds.set(x.kind, (kinds.get(x.kind) || 0) + 1);
      return { told, late, sum: [...kinds].map(([k, n]) => (n > 1 ? `${k} ×${n}` : k)).join(", "), name, tone: first?.tone === "bad" ? "bad" : first ? "mid" : "", light: other.some((x) => x.effect), text: first ? `${first.name}${first.way ? L(` verso ${first.way}`, ` towards ${first.way}`) : ""}` : other.length ? other[0].name : L("Nessun problema", "No problem"), first, row: [{ text: name, road: name, strong: true, colour: first ? dots[first.tone] || dots.mid : other.some((x) => x.effect) ? dots.mid : GREEN }, first ? `${first.name}${first.way ? L(` verso ${first.way}`, ` towards ${first.way}`) : ""}${here.length > 1 ? L(here.length === 2 ? " e un altro problema" : ` e altri ${here.length - 1} problemi`, ` and ${here.length - 1} more`) : ""}` : other.length ? (other[0].effect ? `${other[0].name}${other.length > 1 ? L(other.length === 2 ? ", e un altro avviso" : `, e altri ${other.length - 1} avvisi`, `, and ${other.length - 1} more`) : ""}` : L(`Solo lavori, in ${count(other.length, "punto", "punti")}`, `Only roadworks, in ${count(other.length, "place", "places")}`)) : L("Nessun problema", "No problem"), late ? `+${late}′` : ""] }; }).sort((a, b) => HOW[b.tone] - HOW[a.tone] || (b.first?.score || 0) - (a.first?.score || 0));
    const total = main.filter((x) => x.what === "jam" || x.minutes).reduce((s, x) => s + (x.minutes || 0), 0), reached = d.events || queues.length;
    const others = main.filter((x) => !x.motorway).map((x) => marks.find((m) => m.id === x.id));
    return { others, marks: marks.map((m) => ({ ...m, since: all.find((x) => x.id === m.id)?.since })), ways: motorways, flow: true, legend: [["bad", L("grave", "serious")], ["mid", L("rallenta, o avviso in autostrada", "slows down, or a notice on a motorway")], ["quiet", L("strade minori", "minor roads")]], brief: main.length ? count(main.length, L("da sapere", "to know"), L("da sapere", "to know")) : L("scorrono", "nothing serious"),
      items: [...marks.slice(0, Math.min(main.length, 7)), ...minor.filter((m) => m.tag).slice(0, Math.max(0, 7 - main.length))], charts: reached && names.length ? [table({ title: L("Autostrade, adesso", "Motorways now"), heads: [L("Strada", "Road"), L("Come va", "How it is"), L("Ritardo", "Delay")], rows: motorways.slice(0, 8).map((x) => x.row) })] : [],
      more: [L("Conta quanto pesa per chi guida: le autostrade fino a 60 km, le statali fino a 35, le provinciali fino a 18, le vie solo vicino a casa.", "What counts is how much it matters to drivers: motorways up to 60 km, state roads up to 35, provincial ones up to 18, streets only near home."),
hidden ? L(`${count(hidden, "avviso", "avvisi")} su strade locali lontane non ${hidden === 1 ? "è" : "sono"} sulla mappa.`, `${count(hidden, "notice", "notices")} on local roads far away ${hidden === 1 ? "is" : "are"} not on the map.`) : "", total ? L(`Le code costano in tutto ${count(total, "minuto", "minuti")}.`, `Queues cost ${count(total, "minute", "minutes")} in all.`) : "",
        queues.length ? L("I colori delle strade sono la velocità misurata da TomTom.", "The colours of the roads are the speed measured by TomTom.") : ""].filter(Boolean).join(" "),
      empty: L("Nessun problema che conti entro 60 km.", "No problem that matters within 60 km."),
      news: main.length ? { rank: main[0].effect, tone: main[0].tone, text: title(main[0]), mark: marks[0] } : { rank: 0, text: L("Strade senza problemi che contino", "No road problem that matters") } };
  },
};
// Fog: the satellite draws the bank, airports and road notices say whether it touches the ground.
const fog = {
  id: "fog", name: L("Nebbia", "Fog"), italian: true, reach: 60, needs: ["fog", "fogPoints", "week"], sources: ["fog"], view: (d, home) => around(home, 90),
  build(d, home) {
    const f = d.fog?.active && now() - d.fog.ts < 5400 ? d.fog : null, metres = (v) => (v >= 9000 ? L("oltre 10 km", "over 10 km") : v >= 1000 ? `${number(v / 1000, 1)} km` : `${number(v)} m`);
    if (!f) return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: L("Nessun dato recente sulla nebbia.", "No recent data on fog.") };
    const points = near(list(d.fogPoints).filter((x) => now() - x.properties.ts < 5400), home, 220), foggy = points.filter((x) => x.p.level === 2), town = (p) => AIRPORTS[p.entity] || p.name || p.entity;
    const marks = points.map((x) => ({ id: `fog-${x.p.entity}`, at: x.at, shape: "dot", tone: x.p.level === 2 ? "mid" : "quiet", size: x.p.level === 2 ? 1 : 0.7, tag: x.p.level === 2 ? { code: town(x.p), who: "", move: metres(x.p.metres), short: town(x.p) } : null, title: L(`Aeroporto di ${town(x.p)}`, `Airport of ${town(x.p)}`), detail: L(`Visibilità ${metres(x.p.metres)}`, `Visibility ${metres(x.p.metres)}`), rows: [[L("Distanza", "Distance"), away(x.d)], ...(x.p.base == null ? [] : [[L("Nubi da", "Clouds from"), `${number(x.p.base)} m`]]), [L("Misurata", "Measured"), when(x.p.ts)]] }));
    const roadsIn = (centre ? [] : f.roads).filter((r) => r.away <= (d.wide || 60)), stretch = (r) => ({ id: `fog-${r.road}-${r.from}`, at: [r.lon, r.lat], shape: "sign", tone: r.away <= 30 ? "bad" : "mid", size: 1.1, path: r.path, tag: { code: r.road, kind: L("nebbia", "fog"), short: r.road }, title: L(`Nebbia sulla ${r.road}`, `Fog on the ${r.road}`), detail: r.from === r.to ? L(`A ${r.from}, ${away(r.away)}`, `At ${r.from}, ${away(r.away)}`) : L(`Tra ${r.from} e ${r.to}, circa ${number(r.km)} km. Comincia ${away(r.away)}`, `Between ${r.from} and ${r.to}, about ${number(r.km)} km. It starts ${away(r.away)}`), note: L("Ricavato unendo satellite, aeroporti e avvisi: lungo la strada può variare molto.", "Worked out from satellite, airports and notices: along the road it can change a lot.") });
    // The notices of the motorways count as well: the tile tells them, so they stand here too.
    const told = centre ? [] : (d.roads || []).filter((m) => /^(?:Nebbia|Fog)/i.test(m.title) && !roadsIn.some((r) => m.title.includes(r.road))), ways = [...roadsIn.map(stretch), ...told], items = [];
    if (!centre) items.push(f.home === 2 ? { id: "fog-home", at: home, tone: "bad", title: L("Nebbia qui", "Fog here"), detail: L("Secondo satellite e stazioni vicine", "By satellite and stations nearby") } : f.near && f.near.km <= 120 ? { tone: f.near.km <= 20 ? "mid" : "theme", title: L(`Il banco più vicino è ${away(f.near.km)}`, `The nearest bank is ${away(f.near.km)}`), detail: f.home === 1 ? L("Qui nubi basse, senza nebbia segnalata", "Low clouds here, no fog reported") : L("Qui niente nebbia", "No fog here") } : { tone: "ok", title: L("Niente nebbia qui intorno", "No fog around here"), detail: L("Entro 120 km", "Within 120 km") });
    items.push(...ways.slice(0, 5), ...foggy.slice(0, 3).map((x) => ({ ...marks.find((m) => m.id === `fog-${x.p.entity}`), tone: "theme", title: L(`${town(x.p)}: visibilità ${metres(x.p.metres)}`, `${town(x.p)}: visibility ${metres(x.p.metres)}`), detail: `${upper(away(x.d))}, ${when(x.p.ts)}` })));
    const late = (weekOf(d)?.hours || []).filter((h) => h.ts > now() && h.ts < now() + 18 * HOUR && h.visibility != null && h.visibility < 1000);
    if (late.length && !centre) items.push({ tone: "mid", title: L(`Nebbia prevista a casa dalle ${hourOf(late[0].ts)}`, `Fog expected at home from ${hourOf(late[0].ts)}`), detail: L("Previsione di Open-Meteo", "Forecast of Open-Meteo") });
    return { marks: [...marks, ...ways], items, brief: ways.length ? L(ways.length === 1 ? `sulla ${roadsIn[0]?.road || onRoad(ways[0].title)}` : `su ${ways.length} tratti`, ways.length === 1 ? `on the ${roadsIn[0]?.road || onRoad(ways[0].title)}` : `on ${ways.length} stretches`) : f.home === 2 ? L("qui", "here") : L("nessuna vicina", "none nearby"),
      picture: { frames: [{ ts: f.seen || f.ts, url: f.url }], corners: f.corners, opacity: 0.55 }, legend: [["#FFD678", L("nebbia", "fog")], ["#96A0B0", L("nubi basse, nebbia non confermata", "low clouds, fog not confirmed")]],
      more: (f.seen ? L(`Immagine ${when(f.seen)}. `, `Picture ${when(f.seen)}. `) : L("Adesso il satellite non distingue la nebbia (succede all’alba e al tramonto): contano solo aeroporti e avvisi. ", "Now the satellite cannot tell fog (it happens at dawn and dusk): only airports and notices count. ")) + L("Dall’alto nebbia e nubi basse sembrano uguali, quindi è nebbia solo dove lo conferma un aeroporto o un avviso stradale. Sotto le nubi alte il satellite non vede.", "From above fog and low clouds look the same, so it is fog only where an airport or a road notice confirms it. Under high clouds the satellite cannot see."),
      news: f.home === 2 ? { rank: 3, tone: "mid", text: L("Nebbia qui", "Fog here") } : ways.some((m) => m.tone === "bad") ? { rank: 3, tone: "mid", text: ways[0].title } : null };
  },
};
const onRoad = (title) => /A\d{1,2}/.exec(title)?.[0] || L("strada", "road");
const AIRPORTS = { LIVP: "Paganella", LIMJ: "Genova", LIMF: "Torino", LIMC: "Malpensa", LIML: "Linate", LIME: "Bergamo", LIMP: "Parma", LIPO: "Brescia", LIPE: "Bologna", LIPX: "Verona", LIMZ: "Cuneo", LIMG: "Albenga", LIMS: "Piacenza", LIMW: "Aosta", LIMN: "Cameri", LIPH: "Treviso", LIPZ: "Venezia", LIPB: "Bolzano", LIRP: "Pisa", LIQW: "Sarzana", LSZA: "Lugano", LIPL: "Ghedi", LIMR: "Novi Ligure" };
const TRAIN = { REG: L("Regionale", "Regional"), RV: L("Regionale veloce", "Fast regional"), RE: L("RegioExpress", "RegioExpress"), S: L("Suburbano", "Suburban"), IC: "Intercity", ICN: L("Intercity notte", "Night Intercity"), EC: "EuroCity", EN: "EuroNight", AV: L("Alta velocità", "High speed"), "ALTA VELOCITA'": L("Alta velocità", "High speed") };
const stop = (name) => name.replace(/ Centrale$/, " C.le").replace(/ Porta Nuova$/, " P.N.").replace(/ Piazza Principe$/, " P.P.").replace(/^Zurich Hb$/i, L("Zurigo", "Zurich")).replace(/ Hb$/, "");
const trip = (t) => (t.origin ? `${stop(t.from)} → ${stop(t.to)}` : L(`per ${stop(t.to)}`, `to ${stop(t.to)}`));
const placeOf = (train, t) => { const i = train.stops.findIndex(([, ts]) => ts > t); return i > 0 && train.stops[i - 1][0] !== train.stops[i][0] ? L(`tra ${stop(train.stops[i - 1][0])} e ${stop(train.stops[i][0])}`, `between ${stop(train.stops[i - 1][0])} and ${stop(train.stops[i][0])}`) : ""; };
// A notice of RFI: which line, whether trains stand still, where and why.
const trouble = (notice) => {
  const p = { ...notice, title: calm(notice.title) }, line = railLine(p.title, p.stations), slow = /rallenta/i.test(p.title), where = railPlace(p.title), way = railWay(p.title), why = say.cause(p.cause);
  const state = p.stopped ? L("treni fermi", "trains stopped") : slow ? L("treni rallentati", "trains slowed down") : L("problemi", "trouble");
  return { tag: { code: line || p.stations?.[0] || L("Linea", "Line"), who: upper(state) }, title: line ? `${upper(/^nodo/.test(line) ? line : L(`linea ${line}`, `line ${line}`))}: ${state}` : upper(state),
    detail: upper([where, way ? L(`verso ${way}`, `towards ${way}`) : "", why].filter(Boolean).join(", ")) || p.title, note: L(`Avviso di RFI: ${p.title}`, `Notice of RFI: ${p.title}`) };
};
const trains = {
  id: "trains", name: L("Treni", "Trains"), italian: true, reach: 40, needs: ["running", "boards", "events", "normal"], sources: ["trains", "rail"], live: true, usual: "late_trains", view: (d, home) => around(home, 48),
  build(d, home) {
    const t = now(), all = d.running?.trains || [], marks = [];
    for (const f of list(d.boards)) {
      const next = (f.properties.trains || []).slice(0, 6);
      marks.push({ id: `st-${f.properties.entity}`, at: spot(f), shape: "ring", tone: ["quiet", "mid", "bad"][f.properties.state] || "quiet", size: 0.8, title: L("Stazione di ", "Station: ") + f.properties.name,
        detail: L("Prossime partenze", "Next departures"), board: next });
    }
    let moving = 0, late = []; const running = [];
    for (const train of all) {
      const at = trainAt(train, d.running.ways, t);
      const distance = at ? km(home, at) : Infinity;
      if (distance > 100) continue;
      moving++;
      const slow = train.late >= 5, next = train.stops.find(([, ts]) => ts > t);
      const mark = { id: `train-${train.n}`, at, shape: "clear", run: { train, ways: d.running.ways }, tone: lateTone(train.late), size: 1, tag: slow ? { code: `→ ${train.to}`, kind: String(train.n), who: "", move: `+${count(train.late, L("minuto", "minute"), L("minuti", "minutes"))}`, short: `+${train.late}′` } : null,
        title: trip(train), detail: [`${TRAIN[train.kind] || upper((train.kind || L("treno", "train")).toLowerCase())} ${train.n}`, train.late > 0 ? L(`${count(train.late, "minuto", "minuti")} di ritardo`, `${count(train.late, "minute", "minutes")} late`) : L("in orario", "on time"), placeOf(train, t)].filter(Boolean).join(", "),
        rows: [[L("Da", "From"), `${train.from}${train.origin ? "" : L(" o prima", " or before")}`], [L("A", "To"), train.to], ...(next ? [[L("Prossima fermata", "Next stop"), `${next[0]}, ${clock(next[1])}`]] : [])], note: L("Posizione stimata dagli orari e dai ritardi.", "Position estimated from times and delays.") };
      marks.push(mark);
      if (slow) late.push({ mark, late: train.late, distance });
      if (distance <= 100) running.push(train);
    }
    const stops = near(events(d.events, "rail"), home, 120).filter((x) => !x.p.over && (x.p.end || x.p.ts + DAY) > t)
      .map((x) => ({ id: `rail-${x.p.uid}`, at: x.at, shape: "train", tone: x.p.severity >= 2 ? "bad" : "mid", size: 1, ...trouble(x.p), link: x.p.url, path: x.p.path }))
      .sort((a, b) => (b.tone === "bad") - (a.tone === "bad"));
    marks.push(...stops);
    late.sort((a, b) => (a.distance > 60) - (b.distance > 60) || b.late - a.late); // first those that pass here
    const markOf = new Map(late.map((x) => [x.mark.run.train, x])), lines = troubled(running, t).map((l) => {
      const there = l.late.map((x) => markOf.get(x)).filter(Boolean).sort((a, b) => a.distance - b.distance);
      return { id: `line-${l.name}`, at: there[0].mark.at, shape: "train", tone: l.late.length >= 6 || l.middle >= 30 ? "bad" : "mid", size: 1.2, title: L(`Ritardi sulla ${l.name}`, `Delays on the ${l.name}`), detail: L(`${l.late.length} treni su ${l.all} con almeno 10 minuti, il peggiore ${l.worst}`, `${l.late.length} trains in ${l.all} by 10 minutes or more, the worst by ${l.worst}`),
        points: there.map((x) => x.mark.at), stories: there.map((x) => ({ ...x.mark, title: x.mark.title, detail: x.mark.detail })) };
    });
    return { marks, rails: true, legend: [["ok", L("in orario", "on time")], ["mid", L("oltre 5 minuti", "over 5 minutes")], ["bad", L("oltre 30", "over 30")]], brief: stops.length ? count(stops.length, L("avviso", "notice"), L("avvisi", "notices")) : lines.length ? L(`ritardi sulla ${lines[0].title.replace(/^.* /, "")}`, `delays on the ${lines[0].title.replace(/^.* /, "")}`) : late.length ? L(`${late.length} in ritardo`, `${late.length} late`) : moving ? L("puntuali", "on time") : L("nessuno in viaggio", "none running"),
      items: [...stops, ...lines, ...late.slice(0, 5).map((x) => x.mark)], more: moving ? L(`${count(moving, "treno", "treni")} in viaggio entro 100 km, posizione stimata.`, `${count(moving, "train", "trains")} running within 100 km, position estimated.`) : "",
      empty: moving ? L("Nessun ritardo oltre i 5 minuti.", "No delay over 5 minutes.") : L("In questo momento non risultano treni in viaggio.", "No trains running at the moment."),
      news: stops.length ? { rank: stops[0].tone === "bad" ? 4 : 2, tone: stops[0].tone, text: stops.length > 1 ? L(`${stops[0].title}, e ${stops.length === 2 ? "un altro avviso" : `altri ${stops.length - 1} avvisi`}`, `${stops[0].title}, and ${stops.length - 1} more`) : stops[0].title, mark: stops[0] } : lines.length ? { rank: 2, tone: lines[0].tone, text: lines[0].title, mark: lines[0] } : { rank: 0, text: moving ? late.length ? L(`Nessuna linea in difficoltà, ${late.length} ${late.length === 1 ? "treno" : "treni"} in ritardo`, `No line in trouble, ${late.length} late`) : L("Treni puntuali", "Trains on time") : L("Nessun treno in viaggio", "No trains running") } };
  },
};
const roadCameras = {
  id: "cameras", name: L("Telecamere", "Cameras"), needs: ["cameras", "webcams", "mine"], sources: ["cameras", "webcams", "my_webcams"], view: (d, home) => around(home, 48),
  build(d, home) {
    const far = d.wide ? 220 : 80, own = mine(d, home, far), all = working([...own, ...near([...list(d.cameras), ...list(d.webcams)], home, far).map((x) => camera(x))]);
    return { marks: all, items: all.slice(0, 6), brief: all.length ? count(all.length, L("vicina", "nearby"), L("vicine", "nearby")) : L("nessuna", "none"),
      more: all.length > 6 ? L("Tocca le altre sulla mappa.", "Tap the others on the map.") : "", empty: L("Nessuna telecamera entro 80 km.", "No camera within 80 km.") };
  },
};
const SECTOR = { Railways: L("Treni", "Railways"), Air: L("Aerei", "Air"), "Local transport": L("Bus, tram e metro", "Local transport"), Maritime: L("Traghetti", "Ferries"), Sea: L("Traghetti", "Ferries"), Roads: L("Strade", "Roads"), "Several sectors": L("Più settori", "Several sectors"), "General strike": L("Sciopero generale", "General strike"), "Railway contractors": L("Servizi sui treni", "Railway contractors"), Taxi: "Taxi", Helicopters: L("Elicotteri", "Helicopters"), "Hire cars": L("Noleggio con conducente", "Hire cars") };
const since = (ts) => { // Italian elides before 8 and 11
  const d = new Date(ts * 1000), text = d.toLocaleDateString(LOCALE, { day: "numeric", month: "long" });
  return L([8, 11].includes(d.getDate()) ? "dall’" : "dal ", "from ") + text;
};
const strikes = {
  id: "strikes", name: L("Scioperi", "Strikes"), italian: true, needs: ["events"], sources: ["strikes"], view: (d, home) => around(home, 48),
  build(d) {
    const t = now(), all = events(d.events, "strike").map((f) => f.properties).filter((p) => p.end > t && p.sector !== "Freight").sort((a, b) => a.start - b.start);
    const items = strikeDays(all).slice(0, 7).map((group) => { const [p] = group, place = p.where || L("tutta Italia", "all of Italy"), others = group.length - 1;
      return { tone: p.wide && ["Railways", "General strike", "Several sectors"].includes(p.sector) ? "mid" : "quiet", title: `${upper(day(p.start))}: ${(SECTOR[p.sector] || p.sector).toLowerCase()}`, links: [], detail: ITALIAN ? `${upper(strikeHours(p))}, ${place}${others ? (others === 1 ? ", e un altro sciopero" : `, e altri ${others} scioperi`) : ""}` : `${p.how}, ${place}${others ? `, and ${others} more` : ""}`,
        rows: group.slice(0, 6).map((x) => [upper(ITALIAN ? strikeWho(x.who) : x.who), ITALIAN ? strikeHours(x) : x.how]), note: L("Come lo scrive il ministero: ", "As the ministry writes it: ") + group.slice(0, 3).map((x) => `${x.who}, ${x.how}`).join("; ") + "." }; });
    const soon = all[0] && all[0].start - t < 2 * DAY;
    return { marks: [], items, brief: all.length ? since(all[0].start) : L("nessuno", "none"),
      empty: L("Nessuno sciopero dei trasporti in calendario.", "No transport strike announced."), more: all.some((p) => ["Railways", "Several sectors", "General strike"].includes(p.sector)) ? L("Quando scioperano i treni, nei giorni feriali alcuni regionali sono garantiti dalle 6 alle 9 e dalle 18 alle 21: l’elenco è sul sito di Trenitalia o Trenord.", "In a railway strike on a working day some regional trains are guaranteed from 6 to 9 and from 18 to 21.") : "",
      news: soon ? { rank: 3, tone: "mid", text: all[0].start < t ? L("Sciopero dei trasporti in corso", "Transport strike under way") : L("Sciopero dei trasporti in arrivo", "Transport strike coming") } : null };
  },
};

const LEVEL = [L("sotto le soglie", "below the thresholds"), L("sopra la soglia di attenzione", "above the attention level"), L("sopra la soglia di guardia", "above the warning level"), L("sopra la soglia di pericolo", "above the danger level")];
// Without official thresholds a level is set against the months that are known.
export function usualLevel({ value, usual: u }) {
  if (!u || u.high - u.mean < 0.1) return null;
  const share = (value - u.mean) / (u.high - u.mean);
  return { high: share >= 0.9, text: share >= 0.9 ? L("vicino al massimo degli ultimi mesi", "close to the highest of the last months") : share >= 0.45 ? L("più alto del solito", "higher than usual") : value <= u.low + 0.05 ? L("fra i più bassi degli ultimi mesi", "among the lowest of the last months") : L("nella norma", "as usual") };
}
// The rivers of the north-west, for the tile and for its card: one choice, or the two would tell
// different things. One gauge for each river, those over a threshold first, then the rivers of home.
export const RIVERS_KM = 110;
const OWN = ["Scrivia", "Po", "Tanaro", "Bormida", "Ticino"];
export function riversOf(d, home, reach = RIVERS_KM) {
  const all = near(list(d.stations).filter(({ properties: p }) => p.kind === "level_m" && p.value != null && p.value < 20 && !/diga|lago/i.test(p.name) // not the lakes of the dams, measured from the sea
    && now() - p.ts < 6 * HOUR && (p.thresholds || []).some((v) => v != null)), home, reach);
  const name = (x) => (x.p.river || x.p.name).replace(/^(?:Fiume|Torrente) /i, "").toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase()), full = (x) => x.p.value / x.p.thresholds.find((v) => v != null), best = new Map();
  for (const x of all) { const k = name(x), old = best.get(k); if (!old || x.p.over > old.p.over || (x.p.over === old.p.over && x.d < old.d)) best.set(k, x); }
  const first = [...best].map(([river, x]) => ({ river, x })).sort((a, b) => b.x.p.over - a.x.p.over || OWN.includes(b.river) - OWN.includes(a.river) || full(b.x) - full(a.x)).slice(0, 5);
  return { all, first, high: all.filter((x) => x.p.over > 0) };
}
const rivers = {
  id: "rivers", name: L("Fiumi", "Rivers"), replay: true, needs: ["stations", "flood", "records"], sources: ["arpa_rivers", "emilia_rivers", "lombardy_rivers", "omirl"], view: (d, home) => around(home, 48),
  build(d, home) {
    const all = near(list(d.stations).filter((f) => f.properties.kind === "level_m" && f.properties.value != null && now() - f.properties.ts < 6 * HOUR), home, d.wide || 75);
    // First the river, then where: "Bormida, Alessandria".
    const called = (x) => { const r = rivername.get(x.p.series), where = r ? x.p.name.replace(new RegExp(`\\s*${r}\\s*`, "i"), " ").trim() : ""; return r && where ? `${r}, ${where}` : ""; };
    const mark = (x) => {
      const p = x.p, levels = (p.thresholds || []).filter((v) => v != null), bare = !levels.length, held = bare ? usualLevel(p) : null, trend = p.change_1h == null ? null : Math.abs(p.change_1h) < 0.03 ? L("fermo", "steady") : p.change_1h > 0 ? L(`in salita, ${number(p.change_1h * 100)} cm in un’ora`, `rising, ${number(p.change_1h * 100)} cm in an hour`) : L(`in calo, ${number(-p.change_1h * 100)} cm in un’ora`, `falling, ${number(-p.change_1h * 100)} cm in an hour`);
      return { id: `river-${p.series}`, at: x.at, shape: "drop", tone: held?.high ? "mid" : bare ? "quiet" : ["theme", "mid", "bad", "bad"][p.over] || "theme", size: p.over > 0 ? 1.3 : bare ? 0.8 : 1, tag: { code: rivername.get(p.series) || p.name, who: "", move: `${number(p.value, 2)} m${p.over > 0 ? `, ${LEVEL[p.over]}` : ""}`, short: p.name },
        title: called(x) || (p.river && !p.name.toLowerCase().includes(p.river.toLowerCase()) ? `${p.river}, ${p.name}` : p.river || /\b(?:fiume|torrente|lago|diga|rio|a|at)\b/i.test(p.name) ? p.name : L(`Fiume a ${p.name}`, `River at ${p.name}`)), detail: `${number(p.value, 2)} m, ${bare ? held?.text || L("senza soglie ufficiali", "no official thresholds") : LEVEL[p.over || 0]}`,
        rows: [[L("Andamento", "Trend"), trend], [L("Distanza", "Distance"), upper(away(x.d))], [L("Di solito", "Usually"), held ? L(`${number(p.usual.mean, 2)} m; massimo ${number(p.usual.high, 2)} m dal ${longDay(p.usual.since)}`, `${number(p.usual.mean, 2)} m; highest ${number(p.usual.high, 2)} m since ${longDay(p.usual.since)}`) : null], [L("Misurato", "Measured"), when(p.ts)]].filter((r) => r[1]), gauge: levels.length === 3 ? { value: p.value, thresholds: levels } : null,
        note: p.value < 0 ? L("Lo zero è un segno di riferimento, non il fondo: sotto zero il fiume è solo basso.", "Zero is a reference mark, not the river bed: below zero the river is just low.") : "" };
    };
    const high = all.filter((x) => x.p.over > 0).sort((a, b) => b.p.over - a.p.over || a.d - b.d), known = all.filter((x) => x.p.thresholds?.some((v) => v != null));
    let nearby = null, rivername = new Map(), further = [], over = high.length;
    // Labels only where the list speaks of the gauge: with a number on each the map cannot be read.
    const told = (x) => (shown.some((y) => y.p.series === x.p.series) ? mark(x) : { ...mark(x), tag: null });
    const seen = new Set(), shown = [...high, ...known.filter((x) => { const k = x.p.river || x.p.name; if (x.p.over > 0 || seen.has(k)) return false; seen.add(k); return true; })].slice(0, 6);
    if (d.wide) {
      // The desk: what the tile tells, then the other gauges over a threshold, then those further away.
      const r = riversOf(d, home), have = new Set(r.first.map((f) => f.x.p.series)), far = riversOf(d, home, d.wide).high.filter((x) => x.d > RIVERS_KM).sort((a, b) => b.p.over - a.p.over || a.d - b.d);
      rivername = new Map(r.first.map((f) => [f.x.p.series, f.river])); nearby = [...r.first.map((f) => f.x), ...r.high.filter((x) => !have.has(x.p.series))]; further = far; over = r.high.length; shown.splice(0, shown.length, ...nearby, ...far);
    }
    const zones = d.flood?.active ? d.flood : null, dry = zones && !centre ? { tone: zones.home > 1 ? "mid" : zones.home ? "theme" : "ok", title: [L("Casa è fuori dalle zone allagabili", "Home is outside the flood zones"), L("Casa è in una zona allagabile di rado", "Home can be flooded, rarely"), L("Casa è in una zona allagabile", "Home is in a flood zone"), L("Casa è in una zona allagabile spesso", "Home is in a zone flooded often")][zones.home],
      detail: L("Mappa nazionale ISPRA, nel punto impostato come casa", "National map of ISPRA, at the point set as home") } : null;
    const old = centre || moment != null ? null : (d.records?.rivers || []).filter((r) => /scrivia/i.test(r.name)).sort((a, b) => a.since - b.since)[0], flood = old && { tone: "quiet", title: L(`Il giorno con più acqua dal ${old.since}: ${longDay(old.highest[0].day)}`, `The day with most water since ${old.since}: ${longDay(old.highest[0].day)}`), detail: L(`${old.name}, ${number(old.highest[0].flow)} m³ al secondo di media. Archivio fino al ${old.until}`, `${old.name}, ${number(old.highest[0].flow)} m³ a second on average. Archive until ${old.until}`) };
    return { marks: all.map(told), frame: nearby ? [...nearby.map((x) => x.at), home] : null, items: [...(nearby || shown).map(mark), ...further.map((x) => ({ ...mark(x), group: L(`Oltre ${RIVERS_KM} km da casa, ${further.length} sopra soglia`, `Beyond ${RIVERS_KM} km from home, ${further.length} above threshold`) })), ...[dry, flood].filter(Boolean).map((m) => (d.wide ? { ...m, group: L("Piene", "Floods") } : m))], picture: zones ? { frames: [{ ts: zones.ts, url: zones.url }], corners: zones.corners, opacity: 0.35 } : null,
      more: zones ? L("In colore le zone che una piena può raggiungere: azzurro di rado, blu ogni 100 o 200 anni, viola più spesso.", "In colour the zones a flood can reach: light blue rarely, blue every 100 or 200 years, violet more often.") : "", legend: [["theme", L("sotto le soglie", "below thresholds")], ["mid", L("attenzione", "attention")], ["bad", L("guardia o pericolo", "warning or danger")], ["quiet", L("senza soglie", "no thresholds")]], brief: over ? L(`${over} sopra soglia`, `${over} above threshold`) : all.length ? L("sotto le soglie", "below thresholds") : L("nessun dato", "no readings"),
      empty: L("Nessun idrometro con dati recenti entro 75 km.", "No gauge with recent data within 75 km."),
      news: high.length ? { rank: high[0].p.over + 2, tone: high[0].p.over > 1 ? "bad" : "mid", text: L(`${high[0].p.name} ${LEVEL[high[0].p.over]}`, `${high[0].p.name} ${LEVEL[high[0].p.over]}`), mark: mark(high[0]) } : all.length ? { rank: 0, text: L("Fiumi sotto le soglie", "Rivers below the thresholds") } : null };
  },
};
// Weather codes of the World Meteorological Organization, in a few words.
const SKY = (code) => (code == null ? "" : code <= 1 ? L("sereno", "clear") : code === 2 ? L("poco nuvoloso", "partly cloudy") : code === 3 ? L("coperto", "overcast") : code <= 48 ? L("nebbia", "fog") : code <= 57 ? L("pioviggine", "drizzle")
  : code <= 67 ? L("pioggia", "rain") : code <= 77 ? L("neve", "snow") : code <= 82 ? L("rovesci", "showers") : code <= 86 ? L("rovesci di neve", "snow showers") : L("temporale", "thunderstorm"));
const reaches = (radar, home) => Boolean(radar?.active && inside([radar.corners[3], radar.corners[1]], home));
// Storms followed by Meteosat: their outline, where they go, and whether they come this way.
const PHASES = { born: L("appena nato", "just born"), growing: L("in crescita", "growing"), mature: L("nel pieno", "at its height"), fading: L("in esaurimento", "fading") };
function cellsOf(d, home, reach) {
  if (moment != null) return { shade: [], marks: [], coming: null };
  const all = near(list(d.stormCells).filter((f) => now() - f.properties.ts < HOUR), home, reach), due = (p) => p.ts + p.home * 60;
  const mark = (x) => ({ id: `cell-${x.p.entity}`, at: x.at, shape: "bolt", tone: x.p.home != null && !centre && x.p.flashes ? "bad" : x.p.flashes ? "mid" : "quiet", size: x.p.flashes ? 1.1 : 0.8, title: x.p.flashes ? L("Temporale", "Thunderstorm") : L("Nube temporalesca, senza fulmini", "Storm cloud, no lightning"), detail: upper(`${PHASES[x.p.phase]}, ${away(x.d)}`),
    rows: [x.p.kmh >= 8 ? [L("Va verso", "Goes"), L(`${FROM[Math.round(x.p.to / 45) % 8]}, a ${number(x.p.kmh)} km/h`, `${FROM[Math.round(x.p.to / 45) % 8]}, at ${number(x.p.kmh)} km/h`)] : [L("Movimento", "Motion"), L("quasi fermo", "almost still")], x.p.flashes ? [L("Fulmini", "Lightning"), L(`${number(x.p.flashes)} negli ultimi minuti`, `${number(x.p.flashes)} in the last minutes`)] : null, [L("Cima della nube", "Cloud top"), `${number(x.p.top)}°`], [L("Visto", "Seen"), when(x.p.ts)]].filter(Boolean), note: L("Contorno, direzione e velocità vengono dal satellite Meteosat, ogni 15 minuti.", "Outline, direction and speed come from the Meteosat satellite, every 15 minutes.") });
  const [first] = centre ? [] : all.filter((x) => x.p.home != null && x.p.flashes).sort((a, b) => a.p.home - b.p.home), here = first && due(first.p) - now() < 300;
  return { shade: all.map((x) => ({ type: "Feature", geometry: { type: "Polygon", coordinates: [x.p.ring] }, properties: { tone: mark(x).tone } })), marks: all.map(mark),
    coming: first ? { ...mark(first), rank: 4, title: here ? L("Temporale su di noi", "Thunderstorm over us") : L(`Temporale verso casa, qui intorno alle ${clock(due(first.p))}`, `Thunderstorm towards home, here around ${clock(due(first.p))}`), detail: here ? L("Visto dal satellite", "Seen from space") : L(`Ora è ${away(first.d)} e viene a ${number(first.p.kmh)} km/h. Può cambiare strada o spegnersi`, `Now ${away(first.d)}, coming at ${number(first.p.kmh)} km/h. It may turn or die out`) } : null };
}
const rain = {
  id: "rain", name: L("Che tempo fa", "Right now"), replay: true, needs: ["radar", "clouds", "lightning", "cities", "week", "station", "stormCells"], sources: ["arpa_radar", "clouds", "weather"],
  view: (d, home) => around(home, reaches(d.radar, home) ? 110 : 600),
  build(d, home) {
    const radar = reaches(d.radar, home) && d.radar.frames.length ? d.radar : null, pictures = radar || (d.clouds?.frames?.length ? d.clouds : null);
    const last = pictures?.frames.at(-1), old = last && now() - last.ts > (radar ? 1800 : 2 * HOUR);
    const bolts = (d.lightning?.flashes || []).filter(([ts, lat, lon]) => now() - ts < HOUR && km(home, [lon, lat]) < 250);
    const marks = bolts.map(([ts, lat, lon], i) => ({ id: `bolt-${i}`, at: [lon, lat], shape: "bolt", tone: "mid", size: 0.9, title: L("Fulmini", "Lightning"), detail: `${upper(when(ts))}, ${away(km(home, [lon, lat]))}` }));
    const wet = radar && !old ? d.radar.wet : null, closest = bolts.length ? Math.min(...bolts.map(([, lat, lon]) => km(home, [lon, lat]))) : null;
    const cells = cellsOf(d, home, 250), items = cells.coming ? [cells.coming] : [];
    marks.push(...cells.marks);
    const [here] = near(list(d.cities), home, 30).filter((x) => x.p.temp != null && now() - x.p.ts < 3 * HOUR);
    const [hour] = moment == null && weekOf(d)?.hours.filter((h) => h.ts > now() - HOUR) || [], later = hour && weekOf(d).hours.find((h) => h.ts >= hour.ts + 3 * HOUR), trend = later ? later.pressure - hour.pressure : 0;
    const own = ownStation(d);
    if (own?.temp != null) items.push({ tone: "theme", title: L(`${number(own.temp, 1)}° misurati a casa`, `${number(own.temp, 1)}° measured at home`), detail: [L(`Umidità ${number(own.humidity ?? 0)}%`, `Humidity ${number(own.humidity ?? 0)}%`), own.wind == null ? "" : own.wind < 2 ? L("niente vento", "no wind") : L(`vento ${number(own.wind)} km/h`, `wind ${number(own.wind)} km/h`), own.today ? L(`oggi ${number(own.today, 1)} mm di pioggia`, `${number(own.today, 1)} mm of rain today`) : "", clock(own.ts)].filter(Boolean).join(", ") });
    if (hour) items.push({ tone: "theme", title: own?.temp != null ? upper(SKY(hour.code)) : `${number(hour.temp)}°, ${SKY(hour.code)}`, detail: [Math.abs(hour.feels - hour.temp) >= 2 ? L(`Percepiti ${number(hour.feels)}°`, `Feels like ${number(hour.feels)}°`) : "", own ? "" : L(`umidità ${number(hour.humidity)}%`, `humidity ${number(hour.humidity)}%`), hour.visibility < 5000 ? L(`visibilità ${hour.visibility < 1000 ? `${number(Math.round(hour.visibility / 50) * 50)} m` : `${number(hour.visibility / 1000, 1)} km`}`, `visibility ${number(hour.visibility / 1000, 1)} km`) : "", L(`pressione ${Math.round(hour.pressure)} hPa${trend >= 1 ? ", in salita" : trend <= -1 ? ", in calo" : ""}`, `pressure ${Math.round(hour.pressure)} hPa${trend >= 1 ? ", rising" : trend <= -1 ? ", falling" : ""}`)].filter(Boolean).map((v, i) => (i ? v : upper(v))).join(", ") });
    else if (here) items.push({ tone: "theme", title: `${number(here.p.temp)}°${SKY(here.p.code) ? `, ${SKY(here.p.code)}` : ""}`, detail: [here.p.name, here.p.wind == null ? "" : L(`vento ${number(here.p.wind)} km/h`, `wind ${number(here.p.wind)} km/h`), here.p.gusts > 40 ? L(`raffiche ${number(here.p.gusts)}`, `gusts ${number(here.p.gusts)}`) : "",
      here.p.station ? L("misurato all’aeroporto", "measured at the airport") : L("valore stimato", "calculated"), clock(here.p.ts)].filter(Boolean).map((v, i) => (i ? v : upper(v))).join(", ") });
    if (wet != null) items.push({ tone: wet ? "theme" : "ok", title: wet ? L("Pioggia o neve entro 30 km", "Rain or snow within 30 km") : L("Niente pioggia entro 30 km", "No rain within 30 km"), detail: L(`Radar meteo delle ${clock(last.ts)}`, `Weather radar at ${clock(last.ts)}`) });
    else if (radar && !old) items.push({ tone: "theme", title: L("Radar meteo", "Weather radar"), detail: L(`${upper(when(last.ts))}. Dove piove la mappa si colora`, `${upper(when(last.ts))}. The map is coloured where it rains`) });
    else if (last && !radar) items.push({ tone: "theme", title: L("Le nubi sull’Europa", "Clouds over Europe"), detail: L(`Satellite delle ${clock(last.ts)}`, `Satellite at ${clock(last.ts)}`) });
    if (d.lightning) items.push({ tone: bolts.length ? "mid" : "ok", title: bolts.length ? L("Fulmini nell’ultima ora", "Lightning in the last hour") : L("Nessun fulmine nell’ultima ora", "No lightning in the last hour"), detail: bolts.length ? L("Il più vicino ", "The nearest ") + away(closest) : L("Entro 250 km", "Within 250 km") });
    return { marks, shade: cells.shade, items, legend: radar && !old ? [["#348ECF", L("debole", "light")], ["#48B260", L("moderata", "moderate")], ["#F5D547", L("forte", "heavy")], ["#E5484D", L("temporale", "storm")]] : null, brief: old || !last ? L("radar non aggiornato", "radar down") : wet == null ? "" : wet ? L("piove in zona", "raining nearby") : L("niente pioggia", "no rain"),
      picture: last && !old ? { frames: pictures.frames.slice(-24), corners: pictures.corners, opacity: radar ? 0.8 : 0.6 } : null,
      empty: L("Nessuna immagine radar recente.", "The radar has no recent picture."),
      news: cells.coming ? { rank: 4, tone: "bad", text: cells.coming.title } : closest != null && closest < 40 ? { rank: 3, tone: "mid", text: L("Temporali vicini", "Thunderstorms nearby") } : wet ? { rank: 1, tone: "theme", text: L("Piove o nevica in zona", "Rain or snow nearby") } : wet === false ? { rank: 0, text: L("Niente pioggia in zona", "No rain nearby") } : null };
  },
};
const hourOf = (ts) => clock(ts) + (new Date(ts * 1000).toDateString() === new Date(now() * 1000).toDateString() ? "" : L(" di domani", " tomorrow"));
// ---- the weather of home: the week ahead, and what thermometers read nearby ----
const weekOf = (d) => (centre ? null : list(d.week)[0]?.properties);
const warmth = (t) => (t <= 0 ? "#8FB4FF" : t <= 10 ? "#7FD6EA" : t <= 20 ? "#7BDC9E" : t <= 30 ? "#FFC55C" : "#FF7A66");
const ownStation = (d) => { const [f] = centre || moment != null ? [] : list(d.station); return f && now() - f.properties.ts < HOUR ? f.properties : null; };
const shortDay = (ts) => (sameDay(ts, 0) ? L("oggi", "today") : sameDay(ts, 1) ? L("domani", "tomorrow") : new Date(ts * 1000).toLocaleDateString(LOCALE, { weekday: "long" }));
// What a forecast hides in its numbers: ice, fog, snow, heat.
function dangers(week) {
  const t = now(), soon = week.hours.filter((h) => h.ts >= t - HOUR && h.ts < t + DAY), out = [], first = (test) => soon.find(test);
  const snow = soon.reduce((s, h) => s + (h.snow || 0), 0), ice = first((h) => h.temp <= 1 && ((h.mm || 0) > 0 || h.humidity >= 95)), fog = soon.filter((h) => h.code === 45 || h.code === 48 || h.visibility < 500), hot = soon.reduce((m, h) => (h.feels > (m?.feels ?? -99) ? h : m), null), cold = soon.reduce((m, h) => (h.temp < (m?.temp ?? 99) ? h : m), null);
  if (snow >= 0.5) out.push({ rank: 4, tone: "bad", title: L(`Neve prevista: circa ${number(snow)} cm`, `Snow expected: about ${number(snow)} cm`), detail: L(`Dalle ${hourOf(first((h) => h.snow > 0).ts)}`, `From ${hourOf(first((h) => h.snow > 0).ts)}`) });
  if (ice) out.push({ rank: 3, tone: "mid", title: L("Possibile ghiaccio", "Ice possible"), detail: L(`Vicino a zero e umido dalle ${hourOf(ice.ts)}. Minima ${number(cold.temp)}°`, `Near zero and damp from ${hourOf(ice.ts)}. Lowest ${number(cold.temp)}°`) });
  if (fog.length >= 2) out.push({ rank: 2, tone: "mid", title: L("Nebbia", "Fog"), detail: L(`Prevista per ${fog.length} ore nelle prossime 24, dalle ${hourOf(fog[0].ts)}`, `Expected for ${fog.length} hours in the next 24, from ${hourOf(fog[0].ts)}`) });
  if (hot?.feels >= 35) out.push({ rank: 3, tone: hot.feels >= 40 ? "bad" : "mid", title: L(`Caldo: percepiti ${number(hot.feels)}°`, `Heat: feels like ${number(hot.feels)}°`), detail: L(`Verso le ${hourOf(hot.ts)}`, `Around ${hourOf(hot.ts)}`) });
  return out;
}
// One line for the first page.
export function skyline(week, own) {
  const hour = week.hours.find((h) => h.ts > now() - HOUR), next = week.days.find((x) => sameDay(x.ts, 1));
  return [hour && `${number(own?.temp ?? hour.temp)}°, ${SKY(hour.code)}.`, next && L(`Domani ${SKY(next.code)}, da ${number(next.min)}° a ${number(next.max)}°.`, `Tomorrow ${SKY(next.code)}, ${number(next.min)}° to ${number(next.max)}°.`)].filter(Boolean).join(" ");
}
// The dangers and the charts, for this page and for the box of the expert map.
export function weekSheet(week, narrow = false) {
  const wet = (x) => (x.snow >= 0.5 ? L(`${number(x.snow)} cm di neve`, `${number(x.snow)} cm of snow`) : x.mm >= 0.2 ? `${number(x.mm, x.mm < 10 ? 1 : 0)} mm` : "–"), hours = week.hours.filter((h) => h.ts > now() - HOUR), stamp = (ts) => `${upper(shortDay(ts))} ${clock(ts)}`;
  return { risks: dangers(week), charts: [
    lineChart({ title: L("Temperatura nelle prossime 48 ore", "Temperature in the next 48 hours"), lines: [{ name: L("Aria", "Air"), colour: AMBER, values: hours.map((h) => [h.ts, h.temp]) }, { name: L("Percepita", "Feels like"), colour: GREY, dash: true, values: hours.filter((h) => h.feels != null).map((h) => [h.ts, h.feels]) }], say: (v) => `${number(v)}°`, stamp, locale: LOCALE }),
    hourBars({ title: L("Pioggia prevista, millimetri l’ora", "Rain expected, millimetres an hour"), values: hours.map((h) => [h.ts, h.mm || 0]), now: 0, good: new Set(), names: [L("Pioggia", "Rain")], say: (v) => number(v, v < 10 && v % 1 ? 1 : 0), stamp, locale: LOCALE }),
    narrow ? table({ title: L("La settimana", "The week"), heads: [L("Giorno", "Day"), L("Cielo", "Sky"), L("Gradi", "Degrees"), L("Pioggia", "Rain")], rows: week.days.filter((x) => x.ts > now() - DAY).map((x) => [upper(shortDay(x.ts)), upper(SKY(x.code)), `${number(x.min)}/${number(x.max)}°`, wet(x)]) })
    : table({ title: L("La settimana", "The week"), heads: [L("Giorno", "Day"), L("Cielo", "Sky"), L("Minima", "Lowest"), L("Massima", "Highest"), L("Pioggia", "Rain"), L("Raffiche", "Gusts")], rows: week.days.filter((x) => x.ts > now() - DAY).map((x) => [{ text: upper(shortDay(x.ts)), strong: true }, upper(SKY(x.code)), { text: `${number(x.min)}°`, colour: warmth(x.min) }, { text: `${number(x.max)}°`, colour: warmth(x.max) }, wet(x), x.gust == null ? "" : `${number(x.gust)} km/h`]) })] };
}
const ahead = {
  id: "week", name: L("Prossimi giorni", "Next days"), needs: ["week", "station"], sources: ["week"], reach: 5, view: (d, home) => around(home, 60),
  build(d) {
    const week = weekOf(d);
    if (!week) return { marks: [], items: [], brief: "", empty: L("Nessuna previsione recente.", "No recent forecast.") };
    const [today, next] = week.days.filter((x) => x.ts > now() - DAY), risks = dangers(week), hours = week.hours.filter((h) => h.ts > now() - HOUR), line = (x) => `${upper(SKY(x.code))}${x.mm >= 0.5 ? `, ${number(x.mm)} mm` : ""}${x.gust >= 45 ? L(`, raffiche ${number(x.gust)} km/h`, `, gusts ${number(x.gust)} km/h`) : ""}`;
    const items = [...risks, ...week.days.filter((x) => x.ts > now() - DAY).slice(0, 3).map((x) => ({ tone: "theme", title: `${upper(shortDay(x.ts))}: ${L("da", "from")} ${number(x.min)}° ${L("a", "to")} ${number(x.max)}°`, detail: line(x) }))];
    if (today?.sunrise) items.push({ tone: "quiet", title: L(`Sole dalle ${clock(today.sunrise)} alle ${clock(today.sunset)}`, `Sun from ${clock(today.sunrise)} to ${clock(today.sunset)}`), detail: today.uv >= 3 ? L(`Indice UV fino a ${number(today.uv)}: ${today.uv >= 6 ? "alto, serve protezione" : "moderato"}`, `UV index up to ${number(today.uv)}: ${today.uv >= 6 ? "high, protect yourself" : "moderate"}`) : L("Raggi UV bassi", "Low UV") });
    return { marks: [], items, brief: next ? L(`domani ${number(next.min)}°/${number(next.max)}°`, `tomorrow ${number(next.min)}°/${number(next.max)}°`) : "", empty: "", wide: true,
      charts: weekSheet(week).charts,
      more: L("Previsione di Open-Meteo per il punto di casa, rifatta ogni ora. Oltre i tre giorni è indicativa.", "Forecast of Open-Meteo for the point of home, made again every hour. Beyond three days it is only a hint."),
      news: risks[0] ? { rank: risks[0].rank, tone: risks[0].tone, text: `${number(ownStation(d)?.temp ?? hours[0].temp)}°, ${risks[0].title.charAt(0).toLowerCase()}${risks[0].title.slice(1)}` } : { rank: 0.5, text: skyline(week, ownStation(d)) } };
  },
};
const warmthNearby = {
  id: "temperatures", name: L("Temperature e neve", "Temperatures and snow"), needs: ["weatherNet", "thermometers", "piedmont", "cities", "week", "station"], sources: ["national_stations", "thermometers", "arpa_stations", "weather", "home_station"], view: (d, home) => around(home, 62),
  build(d, home) {
    const real = near([...list(d.weatherNet), ...list(d.thermometers), ...list(d.piedmont)].filter((f) => (f.properties.temp != null || f.properties.snow != null) && now() - f.properties.ts < 3 * HOUR), home, d.wide ? 220 : 80), towns = near(list(d.cities).filter((f) => f.properties.temp != null && now() - f.properties.ts < 3 * HOUR), home, 130), warm = real.filter((x) => x.p.temp != null), snowy = real.filter((x) => x.p.snow >= 1).sort((a, b) => b.p.snow - a.p.snow);
    const rows = (p) => [[L("Umidità", "Humidity"), p.humidity == null ? null : `${number(p.humidity)}%`], [L("Pressione", "Pressure"), p.pressure == null ? null : `${Math.round(p.pressure)} hPa`], [L("Neve al suolo", "Snow on the ground"), p.snow >= 1 ? `${number(p.snow)} cm` : null], [L("Quota", "Height"), p.alt == null ? null : `${number(p.alt)} m`], [L("Misurato", "Measured"), when(p.ts)]].filter((r) => r[1]);
    const mark = (x) => ({ id: `temp-${x.p.entity || x.p.name || x.at}`, at: x.at, shape: "dot", tone: x.p.temp == null ? "quiet" : warmth(x.p.temp), size: 0.9, tag: { code: x.p.temp == null ? `${number(x.p.snow)} cm` : `${number(Math.round(x.p.temp) || 0)}°`, small: true }, title: x.p.name || x.p.entity, detail: `${x.p.temp == null ? "" : `${number(x.p.temp, 1)}°, `}${away(x.d)}`, rows: rows(x.p), note: x.p.layer || x.p.station ? "" : L("Valore calcolato da un modello, non misurato.", "Worked out by a model, not measured.") });
    const items = [], told = (x, title, detail) => items.push({ ...mark(x), title, detail }), low = warm.reduce((m, x) => (x.p.temp < (m?.p.temp ?? 99) ? x : m), null), [close] = warm, [hour] = weekOf(d)?.hours.filter((h) => h.ts > now() - HOUR) || [];
    const own = ownStation(d);
    if (own?.temp != null) items.push({ tone: warmth(own.temp), title: L(`A casa ${number(own.temp, 1)}°`, `${number(own.temp, 1)}° at home`), detail: L(`Misurati dalla tua stazione, ${when(own.ts)}`, `Measured by your station, ${when(own.ts)}`) });
    else if (hour) items.push({ tone: warmth(hour.temp), title: L(`A casa circa ${number(hour.temp)}°`, `About ${number(hour.temp)}° at home`), detail: [L(`Umidità ${number(hour.humidity)}%`, `Humidity ${number(hour.humidity)}%`), hour.freezing ? L(`zero termico a ${number(hour.freezing)} m`, `freezing level at ${number(hour.freezing)} m`) : "", L("stima di un modello", "worked out by a model")].filter(Boolean).join(", ") });
    if (close) told(close, L(`Misurati ${number(close.p.temp, 1)}° a ${close.p.name}`, `${number(close.p.temp, 1)}° measured at ${close.p.name}`), `${upper(away(close.d))}, ${when(close.p.ts)}`);
    if (low && low !== close) told(low, L(`Il più freddo: ${number(low.p.temp, 1)}°`, `The coldest: ${number(low.p.temp, 1)}°`), [low.p.name, low.p.alt == null ? "" : `${number(low.p.alt)} m`].filter(Boolean).join(", "));
    if (snowy.length) told(snowy[0], L(`Neve al suolo: fino a ${number(snowy[0].p.snow)} cm`, `Snow on the ground: up to ${number(snowy[0].p.snow)} cm`), snowy.slice(0, 4).map((x) => `${x.p.name} ${number(x.p.snow)} cm`).join(", "));
    else if (real.some((x) => x.p.snow != null)) items.push({ tone: "ok", title: L("Niente neve al suolo", "No snow on the ground"), detail: L("Nelle stazioni qui intorno", "At the stations around here") });
    return { marks: [...real.map(mark), ...towns.map(mark)], items, brief: own?.temp != null ? `${number(own.temp, 1)}°` : hour ? `${number(hour.temp)}°` : close ? `${number(close.p.temp)}°` : "", empty: L("Nessun termometro con dati recenti.", "No thermometer with recent data."), legend: [["#8FB4FF", L("sotto zero", "below zero")], ["#7FD6EA", "0–10°"], ["#7BDC9E", "10–20°"], ["#FFC55C", "20–30°"], ["#FF7A66", L("oltre 30°", "above 30°")]],
      more: L("Misure delle reti regionali e degli appassionati di MeteoNetwork, raccolte da ItaliaMeteo, vecchie di 10-40 minuti e non controllate. Per le altre città valgono gli aeroporti o una stima.", "Measured by the networks of the regions and the amateurs of MeteoNetwork, gathered by ItaliaMeteo, 10 to 40 minutes old and not checked. For other cities they come from airports or a model.") };
  },
};
const TOWARDS = ({ path: [a, ...more] }) => { const b = more.at(-1), t = Math.atan2((b[0] - a[0]) * Math.cos(a[1] * Math.PI / 180), b[1] - a[1]) * 180 / Math.PI; return FROM[Math.round((t + 360) / 45) % 8]; };
const FROM = [L("nord", "north"), L("nord-est", "north-east"), L("est", "east"), L("sud-est", "south-east"), L("sud", "south"), L("sud-ovest", "south-west"), L("ovest", "west"), L("nord-ovest", "north-west")];
// ---- what is expected, and how often it was right ----
const sayRain = (one, storm) => { const m = Math.max(5, Math.round((one.due - now()) / 300) * 5); return one.due - now() < 180 ? (storm ? L("Temporale in arrivo adesso", "Storm arriving now") : L("Pioggia in arrivo adesso", "Rain arriving now")) : storm ? L(`Temporale tra circa ${m} minuti`, `Storm in about ${m} minutes`) : L(`Pioggia tra circa ${m} minuti`, `Rain in about ${m} minutes`); };
function nextHour(d, home) { // rain and storms from the radar, in words
  const f = moment != null || centre ? null : d.forecasts, items = [];
  const cell = moment == null && d.stormCells ? cellsOf(d, home, 250).coming : null; if (cell) items.push(cell);
  if (!f?.now) return items;
  const { kinds, kmh, from: deg } = f.now, way = kmh ? L(`Si muove a ${kmh} km/h da ${FROM[Math.round(deg / 45) % 8]}`, `It moves at ${kmh} km/h from the ${FROM[Math.round(deg / 45) % 8]}`) : "", rain = kinds.rain_hour, sure = (v) => L(`probabilità ${number(v * 100)}%`, `${number(v * 100)}% likely`);
  const open = (kind) => f.open.find((o) => o.kind === kind && o.until > now()), storm = open("storm_hour"), wet = open("rain_hour");
  if (storm) items.push({ tone: "bad", rank: 5, title: sayRain(storm, true), detail: [upper(sure(storm.chance)), way.toLowerCase()].filter(Boolean).join(", ") });
  if (rain.wet) { const end = rain.ahead.find(([, v]) => v < 0.35); items.push({ tone: "theme", rank: 2, title: L("Sta piovendo qui", "It is raining here"), detail: end ? L(`Dovrebbe smettere verso le ${clock(f.now.ts + end[0] * 60)}`, `It should stop around ${clock(f.now.ts + end[0] * 60)}`) : L("Continua almeno per un’ora", "It goes on for an hour at least") }); }
  else if (wet) items.push({ tone: "mid", rank: 3, title: sayRain(wet), detail: [upper(sure(wet.chance)), way.toLowerCase()].filter(Boolean).join(", ") });
  else items.push({ tone: "ok", rank: 0, title: L("Nessuna pioggia in arrivo nella prossima ora", "No rain on its way in the next hour"), detail: rain.chance == null || rain.chance <= 0.06 ? L(`Radar delle ${clock(f.now.ts)}`, `Radar at ${clock(f.now.ts)}`) : L(`Ma non è escluso: ${sure(rain.chance)}`, `But not ruled out: ${sure(rain.chance)}`) });
  return items;
}
const FORETOLD = { rain_hour: L("Pioggia in un’ora", "Rain within the hour"), storm_hour: L("Temporale in un’ora", "Storm within the hour"), rain_day: L("Pioggia nel giorno", "Rain in the day"), wave: L("Piena sullo Scrivia", "Wave down the Scrivia") };
const ENDED = { hit: [L("giusta", "right"), "#6FDCA4"], false: [L("falso allarme", "false alarm"), "#FFC55C"], miss: [L("sfuggita", "missed"), "#FF7A66"] };
// What is already known of the next days: weather, warnings, strikes.
function agenda(d, home) {
  const t = now(), out = [], add = (ts, tone, text, weight = 1, more = {}) => out.push({ ts, tone, text, weight, when: shortDay(ts), ...more }), week = weekOf(d);
  for (const x of (week?.days || []).filter((y) => y.ts > t - DAY).slice(0, 6)) {
    const wet = x.mm >= 1, bad = [];
    if (x.mm >= 10) bad.push([x.mm >= 30 ? "bad" : "mid", L(`${number(x.mm)} mm di pioggia`, `${number(x.mm)} mm of rain`)]);
    if (x.gust >= 60) bad.push([x.gust >= 80 ? "bad" : "mid", L(`raffiche a ${number(x.gust)} km/h`, `gusts of ${number(x.gust)} km/h`)]);
    if (x.min <= -3) bad.push(["mid", L(`gelo, minima ${number(x.min)}°`, `frost, lowest ${number(x.min)}°`)]);
    if (x.max >= 35) bad.push(["mid", L(`caldo, massima ${number(x.max)}°`, `heat, highest ${number(x.max)}°`)]);
    add(x.ts, bad.some(([tone]) => tone === "bad") ? "bad" : bad.length ? "mid" : "ok", bad.length ? upper(bad.map(([, text]) => text).join(", ")) : `${upper(SKY(x.code))}, ${number(x.min)}°/${number(x.max)}°${wet ? `, ${number(x.mm)} mm` : ""}`, bad.length ? 2 : 0);
  }
  const tomorrow = new Date((t + DAY) * 1000).toLocaleDateString("sv-SE"), [alert] = near(events(d.events, "weather_alert"), home, 60).filter((x) => x.p.valid === tomorrow).sort((a, b) => b.p.severity - a.p.severity || a.d - b.d);
  if (alert) add(t + DAY, alert.p.severity > 1 ? "bad" : "mid", `${COLOUR[alert.p.severity] || COLOUR[1]}: ${alert.p.zone}`, 3, { detail: Object.entries(alert.p.risks || {}).filter(([, v]) => v).map(([k]) => RISK[k] || k).join(", ") });
  const strike = events(d.events, "strike").map((f) => f.properties).filter((p) => p.end > t && p.start < t + 14 * DAY && !["Freight", "Helicopters", "Taxi", "Hire cars"].includes(p.sector)).sort((a, b) => a.start - b.start);
  for (const group of strikeDays(strike)) { const [p] = group, wide = group.find((x) => x.wide) || p; add(Math.max(p.start, t), wide.wide && ["Railways", "General strike", "Several sectors"].includes(wide.sector) ? "mid" : "quiet", L(`Sciopero: ${(SECTOR[wide.sector] || wide.sector).toLowerCase()}`, `Strike: ${(SECTOR[wide.sector] || wide.sector).toLowerCase()}`), 1, { when: p.start - t > 6 * DAY ? new Date(p.start * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "long" }) : shortDay(Math.max(p.start, t)), detail: upper(wide.where || L("tutta Italia", "all of Italy")) }); }
  for (const x of near(events(d.events, "rail"), home, 60).filter((y) => y.p.start > t + HOUR && !y.p.over)) add(x.p.start, "mid", x.p.title, 1);
  return out.sort((a, b) => a.ts - b.ts || b.weight - a.weight);
}
const expected = {
  id: "expected", name: L("In arrivo", "On its way"), italian: true, reach: 20, needs: ["forecasts", "radar", "week", "events", "station", "stormCells"], sources: ["forecasts"], view: (d, home) => around(home, 75),
  build(d, home) {
    const f = centre ? null : d.forecasts || (d.week ? { open: [], recent: [], score: {} } : null);
    if (!f) return { marks: [], items: [], brief: "", empty: L("Le previsioni valgono solo per casa.", "Forecasts are for home only.") };
    const hour = nextHour(d, home), items = [...hour], day = f.open.find((o) => o.kind === "rain_day"), waves = f.open.filter((o) => o.kind === "wave"), marks = [];
    if (!hour.length) items.push({ tone: "quiet", title: L("La prossima ora non è nota", "The next hour is not known"), detail: L("Il radar non ha immagini recenti", "The radar has no recent picture") });
    for (const w of waves) items.unshift({ tone: "bad", rank: 5, title: L(`Piena in viaggio verso ${w.data.below}`, `A wave on its way to ${w.data.below}`), detail: L(`Salita di ${number(w.data.rise, 1)} m a ${w.data.above}. Arrivo tra le ${hourOf(w.due)} e le ${hourOf(w.until)}`, `Up ${number(w.data.rise, 1)} m at ${w.data.above}. Due between ${hourOf(w.due)} and ${hourOf(w.until)}`) });
    if (day) items.push({ tone: day.data.mm >= 1 ? "theme" : "ok", title: day.data.mm >= 1 ? L(`Pioggia nella giornata: circa ${number(day.data.mm, day.data.mm < 10 ? 1 : 0)} mm`, `Rain in the day: about ${number(day.data.mm, day.data.mm < 10 ? 1 : 0)} mm`) : L("Giornata senza pioggia", "A day without rain"), detail: L("Previsione delle 6:00, fino alle 6:00 del giorno dopo", "Said at 6:00, until 6:00 of the next day") });
    const kinds = f.now?.kinds, ahead = kinds?.rain_hour.ahead || [], plan = agenda(d, home), { kmh, from: deg } = f.now || {};
    // The dangers of the next day, then what is already in the calendar.
    const risks = weekOf(d) ? dangers(weekOf(d)) : [];
    items.push(...risks, ...plan.filter((x) => x.weight && !(x.risk && risks.length)).slice(0, 5 - Math.min(risks.length, 3)).map((x) => ({ tone: x.tone, title: x.text, detail: [upper(x.when), x.detail].filter(Boolean).join(". ") })));
    if (weekOf(d) && !plan.some((x) => x.weight)) items.push({ tone: "ok", title: L("Niente di segnato nei prossimi giorni", "Nothing marked in the coming days"), detail: L("Né maltempo, né allerte, né scioperi dei trasporti", "No bad weather, warnings or transport strikes") });
    // The clouds that will be over home in an hour are over that place now: what falls there says what to expect.
    const there = f.now?.there;
    if (there) {
      const at = [there.lon, there.lat], place = there.town ? L(`A ${there.town}`, `At ${there.town}`) : L("Più a monte del vento", "Upwind of here");
      const [title, tone] = { storm: [L(`${place} ora c’è un temporale`, `${place} there is a storm now`), "bad"], rain: [L(`${place} ora piove`, `${place} it is raining now`), "mid"], drizzle: [L(`${place} ora al massimo pioviggina`, `${place} it drizzles at most now`), "theme"], dry: [L(`${place} ora non piove`, `${place} it is dry now`), "ok"], unknown: [L(`${place}: il radar non arriva`, `${place}: out of the radar`), "quiet"] }[there.falls];
      const mark = { id: "drift", at, shape: "arrow", turn: (deg + 180) % 360, tone, size: 1.1, path: [at, home], title, detail: L(`Le nubi che sono lì saranno sopra casa tra circa un’ora: viaggiano a ${kmh} km/h`, `The clouds there will be over home in about an hour: they travel at ${kmh} km/h`), tag: { code: title, who: L("Quelle nubi arrivano qui tra un’ora", "Those clouds are here in an hour"), short: title } };
      marks.push(mark); items.splice(hour.length || 1, 0, mark);
    }
    const score = Object.entries(FORETOLD).filter(([k]) => f.score[k]).map(([k, name]) => { const s = f.score[k], right = s.hit || 0, wrong = s.false || 0, lost = s.miss || 0; return [{ text: name, strong: true }, right, wrong, lost, right + wrong >= 10 ? L(`${number(right / (right + wrong) * 100)} su 100`, `${number(right / (right + wrong) * 100)} in 100`) : L("poche", "too few")]; });
    const radar = reaches(d.radar, home) && d.radar.frames.length && now() - d.radar.frames.at(-1).ts < 2700 ? d.radar : null, top = items.find((x) => x.rank >= 3);
    return { marks, items, picture: radar ? { frames: radar.frames.slice(-1), corners: radar.corners, opacity: 0.8 } : null, brief: top ? (waves.length ? L("piena in arrivo", "wave coming") : hour[0].title.toLowerCase().includes("tempor") || hour[0].title.startsWith("Storm") ? L("temporale", "storm") : L("pioggia", "rain")) : kinds?.rain_hour.wet ? L("piove", "raining") : risks[0] ? risks[0].title.split(":")[0].toLowerCase() : hour.length ? L("niente pioggia", "no rain") : "",
      charts: [table({ title: L("Nei prossimi giorni", "In the coming days"), heads: [L("Quando", "When"), L("Che cosa", "What")], rows: plan.slice(0, 9).map((x) => [{ text: upper(x.when), strong: true, colour: { bad: "#ff7a66", mid: "#ffc55c", ok: GREEN }[x.tone] || "#5d7391" }, x.text]) }), ahead.length > 2 && Math.max(...ahead.map(([, v]) => v)) >= 0.15 ? lineChart({ title: L("Probabilità di pioggia nella prossima ora", "Chance of rain in the next hour"), lines: [{ name: L("Pioggia", "Rain"), colour: BLUE, values: ahead.map(([m, v]) => [f.now.ts + m * 60, v * 100]) }], say: (v) => `${number(v)}%`, stamp: clock, locale: LOCALE }) : null,
        score.length ? table({ title: L("La pagella", "The score"), heads: [L("Previsione", "Forecast"), L("Giuste", "Right"), L("False", "Wrong"), L("Sfuggite", "Missed"), L("Fiducia", "Trust")], rows: score }) : null,
        table({ title: L("Le ultime", "The latest"), heads: [L("Quando", "When"), L("Che cosa", "What"), L("Esito", "Outcome")], rows: f.recent.slice(0, 8).map((o) => [upper(when(o.made)), FORETOLD[o.kind], { text: ENDED[o.outcome][0], colour: ENDED[o.outcome][1] }]) })],
      more: L("La pioggia entro un’ora viene dal movimento delle ultime immagini radar: non vede i temporali che nascono sul posto. Quanto ci azzecca lo dice la pagella, che si riempie da sola.", "Rain within the hour comes from the motion of the last radar pictures: it does not see storms born on the spot. The score, which fills by itself, says how often it is right."),
      news: top ? { rank: top.rank, tone: top.tone, text: top.title } : null };
  },
};
const breeze = {
  id: "wind", name: L("Vento", "Wind"), italian: true, needs: ["breeze", "forecast", "weatherNet", "windStations", "piedmont"], sources: ["wind", "national_stations"], view: (d, home) => around(home, 90),
  build(d, home) {
    const hours = centre ? [] : (list(d.breeze)[0]?.properties.hours || []).filter((h) => h.ts > now() - 1800), [first] = hours, most = hours.reduce((m, h) => (h.kmh > (m?.kmh ?? -1) ? h : m), null);
    const gust = (list(d.forecast).find((f) => f.properties.entity === "home")?.properties.hours || []).filter((h) => h.ts > now() && h.ts < now() + 12 * HOUR).reduce((m, h) => ((h.gust || 0) > (m?.gust ?? 0) ? h : m), null);
    const said = (h) => L(`${number(h.kmh)} km/h ${h.kmh < 2 ? "" : `da ${FROM[Math.round(h.from / 45) % 8]}`}`, `${number(h.kmh)} km/h ${h.kmh < 2 ? "" : `from the ${FROM[Math.round(h.from / 45) % 8]}`}`).trim(), tone = (v) => (v >= 60 ? "bad" : v >= 40 ? "mid" : "theme"), items = [];
    if (first) items.push({ tone: tone(first.kmh), title: first.kmh < 6 ? L("Vento quasi assente a casa", "Hardly any wind at home") : L("Vento a casa", "Wind at home"), detail: `${said(first)}, ${when(first.ts)}` });
    if (most && most !== first) items.push({ tone: tone(most.kmh), title: L("Il più forte nelle prossime 12 ore", "The strongest in the next 12 hours"), detail: `${said(most)}, ${when(most.ts)}` });
    if (gust && !centre) items.push({ tone: gust.gust >= 60 ? "mid" : "theme", title: L("Raffiche", "Gusts"), detail: L(`Fino a ${number(gust.gust)} km/h, ${when(gust.ts)}`, `Up to ${number(gust.gust)} km/h, ${when(gust.ts)}`) });
    const real = near([...list(d.windStations), ...list(d.weatherNet), ...list(d.piedmont)].filter((f) => f.properties.kmh != null && now() - f.properties.ts < 3 * HOUR && (!d.wide || inNw(spot(f)))), home, d.wide ? 220 : 90), force = (x) => (d.wide ? Math.max(x.p.gust || 0, x.p.kmh) : x.p.kmh), windiest = real.reduce((m, x) => (force(x) > (m ? force(m) : -1) ? x : m), null), closest = real.filter((x) => x.p.from != null)[0], where = (deg) => FROM[Math.round(deg / 45) % 8];
    const mark = (x) => ({ id: `wind-${x.p.entity}`, at: x.at, shape: x.p.kmh < 2 || x.p.from == null ? "dot" : "arrow", turn: ((x.p.from || 0) + 180) % 360, tone: x.p.strong ? "bad" : x.p.kmh >= 40 ? "mid" : "theme", size: x.p.kmh < 2 ? 0.6 : 0.7 + Math.min(0.7, x.p.kmh / 80), tag: x.p.strong && x.p.gust > x.p.kmh ? { code: L(`raffica ${number(x.p.gust)} km/h`, `gust ${number(x.p.gust)} km/h`), small: true } : x === windiest || x.p.kmh >= 15 ? { code: `${number(x.p.kmh)} km/h`, small: true } : null, title: x.p.name, detail: x.p.kmh < 2 ? L("Vento assente", "No wind") : L(`${number(x.p.kmh)} km/h${x.p.from == null ? "" : ` da ${where(x.p.from)}`}`, `${number(x.p.kmh)} km/h${x.p.from == null ? "" : ` from the ${where(x.p.from)}`}`) + (x.p.gust > x.p.kmh + 5 ? L(`, raffiche fino a ${number(x.p.gust)} km/h`, `, gusts up to ${number(x.p.gust)} km/h`) : ""), rows: [[L("Raffica", "Gust"), x.p.gust ? `${number(x.p.gust)} km/h` : null], [L("Quota", "Height"), x.p.alt ? `${number(x.p.alt)} m` : null], [L("Misurato", "Measured"), when(x.p.ts)]].filter((r) => r[1]) });
    const marks = real.map(mark), told = (x, title) => ({ ...marks[real.indexOf(x)], title, detail: `${marks[real.indexOf(x)].detail}, ${x.p.name}` });
    if (closest) items.push(told(closest, L(`Misurato a ${number(closest.d)} km da ${centre || "casa"}`, `Measured ${number(closest.d)} km away`)));
    if (windiest && windiest !== closest && windiest.p.kmh >= 10) items[d.wide ? "unshift" : "push"](told(windiest, d.wide ? L(`La raffica più forte nel Nord-Ovest: ${number(force(windiest))} km/h`, `The strongest gust in the north-west: ${number(force(windiest))} km/h`) : L("Il vento più forte misurato qui intorno", "The strongest wind measured around here")));
    const gale = real.find((x) => x.p.strong);
    return { marks, items, news: gale ? { rank: 4, tone: "bad", text: L(`Vento forte: ${gale.p.name}`, `Strong wind: ${gale.p.name}`) } : null, wind: Boolean(list(d.breeze).length), brief: d.wide && windiest ? L(`raffiche fino a ${number(force(windiest))} km/h`, `gusts up to ${number(force(windiest))} km/h`) : first ? `${number(first.kmh)} km/h` : "", empty: L("Nessuna previsione recente.", "No recent forecast."), more: L("I tratti si muovono con il vento e i colori ne indicano la forza. È il modello italiano ICON-2I, a dieci metri da terra. Le frecce invece sono misure vere delle centraline.", "The grains move with the wind and the colours are its strength. It is the Italian model ICON-2I, ten metres above the ground. The arrows are real measurements of the stations.") };
  },
};
const coming = {
  id: "coming", name: L("Pioggia in arrivo", "Rain to come"), italian: true, needs: ["forecast", "stations", "records", "forecasts", "stormCells", "weatherNet"], sources: ["rain_forecast", "national_stations", "arpa_rain"], view: (d, home) => around(home, 48),
  build(d, home) {
    const places = list(d.forecast).map((f) => ({ p: f.properties, at: spot(f), hours: f.properties.hours.filter((h) => h.ts > now()) })), [here] = centre ? [] : places.filter((x) => x.p.entity === "home");
    const sum = (hours) => hours.reduce((s, h) => s + h.mm, 0), items = [], total = here ? sum(here.hours) : 0, wet = here ? here.hours.filter((h) => h.mm >= 0.2) : [], hardest = wet.reduce((m, h) => (h.most > (m?.most ?? 0) ? h : m), null), gust = here ? here.hours.reduce((m, h) => ((h.gust || 0) > (m?.gust ?? 0) ? h : m), null) : null;
    const heavy = total >= 30 || hardest?.most >= 15, windy = gust?.gust >= 60;
    const soon = nextHour(d, home); items.push(...soon);
    if (here?.hours.length) items.push({ tone: heavy ? "bad" : total >= 10 ? "mid" : wet.length ? "theme" : "ok", title: wet.length ? L(`Pioggia dalle ${hourOf(wet[0].ts - HOUR)}`, `Rain from ${hourOf(wet[0].ts - HOUR)}`) : L("Niente pioggia prevista", "No rain expected"),
      detail: wet.length ? L(`Circa ${number(total, total < 10 ? 1 : 0)} mm nelle prossime ${here.hours.length} ore, il massimo verso le ${hourOf(hardest.ts)}`, `About ${number(total, total < 10 ? 1 : 0)} mm in the next ${here.hours.length} hours, most around ${hourOf(hardest.ts)}`) : L(`Nelle prossime ${here.hours.length} ore`, `In the next ${here.hours.length} hours`) });
    if (gust?.gust) items.push({ tone: windy ? "mid" : "ok", title: windy ? L("Vento forte previsto", "Strong wind expected") : L("Niente vento forte previsto", "No strong wind expected"), detail: L(`Raffiche fino a ${number(gust.gust)} km/h verso le ${hourOf(gust.ts)}`, `Gusts up to ${number(gust.gust)} km/h around ${hourOf(gust.ts)}`) });
    const valleys = places.filter((x) => x.p.entity !== "home"), marks = valleys.map((x) => { const mm = sum(x.hours); return { id: `basin-${x.p.entity}`, at: x.at, shape: "drop", tone: mm >= 40 ? "bad" : mm >= 20 ? "mid" : "theme", size: 1.3, tag: { code: x.p.entity, kind: `${number(mm)} mm`, short: `${x.p.entity} ${number(mm)} mm` }, title: L(`Valle ${x.p.entity === "Orba" ? "dell’" : x.p.entity === "Scrivia" ? "dello " : "del "}${x.p.entity}`, `${x.p.entity} valley`).replace("dello Scrivia", "Scrivia"), detail: L(`${number(mm)} mm previsti in media nelle prossime ${x.hours.length} ore`, `${number(mm)} mm expected on average in the next ${x.hours.length} hours`), note: L("L’acqua che cade qui scende verso la pianura di Tortona.", "The water that falls here comes down to the plain of Tortona.") }; });
    if (valleys.length) items.push({ tone: marks.some((m) => m.tone === "bad") ? "bad" : marks.some((m) => m.tone === "mid") ? "mid" : "theme", title: L("Prevista a monte", "Expected upstream"), detail: valleys.map((x) => `${x.p.entity} ${number(sum(x.hours))} mm`).join(", ") });
    const gauges = near(list(d.stations).filter((f) => f.properties.kind === "rain_24h_mm" && now() - f.properties.ts < 5 * HOUR), home, 60), most = gauges.reduce((m, x) => (x.p.value > (m?.p.value ?? -1) ? x : m), null), over = gauges.filter((x) => x.p.level > 0).sort((a, b) => b.p.level - a.p.level);
    if (most) items.push({ tone: over.length ? (over[0].p.level > 1 ? "bad" : "mid") : "theme", title: most.p.value < 0.5 ? L("Quasi niente pioggia nelle ultime 24 ore", "Hardly any rain in the last 24 hours") : L(`Caduti fino a ${number(most.p.value, 1)} mm in 24 ore`, `Up to ${number(most.p.value, 1)} mm fell in 24 hours`), detail: `${over.length ? L(`${over[0].p.name}: superata la soglia di allerta`, `${over[0].p.name}: over the alert threshold`) : most.p.value < 0.5 ? L(`${gauges.length} pluviometri entro 60 km`, `${gauges.length} rain gauges within 60 km`) : most.p.name}, ${when(most.p.ts)}` });
    const wettest = near(list(d.weatherNet).filter((f) => f.properties.mm_1h >= 1 && now() - f.properties.ts < 1.5 * HOUR), home, d.wide || 60).reduce((m, x) => (x.p.mm_1h > (m?.p.mm_1h ?? 0) ? x : m), null);
    if (wettest) items.push({ id: `hour-${wettest.p.entity}`, at: wettest.at, tone: wettest.p.mm_1h >= 30 ? "bad" : wettest.p.mm_1h >= 10 ? "mid" : "theme", title: L(`Nell’ultima ora fino a ${number(wettest.p.mm_1h, 1)} mm`, `Up to ${number(wettest.p.mm_1h, 1)} mm in the last hour`), detail: `${wettest.p.name}, ${away(wettest.d)}, ${when(wettest.p.ts)}` });
    const past = centre ? null : d.records?.rain;
    if (past?.usual != null) items.push({ tone: past.month > 2 * past.usual ? "mid" : "ok", title: L(`Questo mese ${number(past.month)} mm, di solito ${number(past.usual)}`, `${number(past.month)} mm this month, usually ${number(past.usual)}`), detail: L(`${past.name}, confronto con ${past.years} anni. ${past.dry >= 10 ? `Non piove da ${past.dry} giorni.` : `Record in un giorno: ${number(past.most.mm)} mm, ${longDay(past.most.day)}`}`, `${past.name}, against ${past.years} years. ${past.dry >= 10 ? `No rain for ${past.dry} days.` : `Most in a day: ${number(past.most.mm)} mm, ${longDay(past.most.day)}`}`) });
    marks.push(...gauges.map((x) => ({ id: `gauge-${x.p.series}`, at: x.at, shape: "dot", tone: x.p.level > 1 ? "bad" : x.p.level ? "mid" : x.p.value >= 0.5 ? "theme" : "quiet", size: 0.8, title: x.p.name, detail: L(`${number(x.p.value, 1)} mm caduti in 24 ore`, `${number(x.p.value, 1)} mm fell in 24 hours`), rows: [[L("Ora più intensa", "Wettest hour"), x.p.max_1h ? `${number(x.p.max_1h, 1)} mm` : null], [L("Misurato", "Measured"), when(x.p.ts)]].filter((r) => r[1]) })));
    return { marks, items, brief: here ? (wet.length ? L(`${number(total, total < 10 ? 1 : 0)} mm previsti`, `${number(total, total < 10 ? 1 : 0)} mm expected`) : L("niente pioggia", "no rain")) : "", empty: L("Nessuna previsione recente.", "No recent forecast."), more: places.some((x) => x.p.model === "norway") ? L("Il modello italiano è fermo: questa è la previsione dell’istituto meteorologico norvegese, senza raffiche.", "The Italian model has stopped: this is the forecast of MET Norway, without gusts.") : places.some((x) => x.p.model === "main") ? L("Il modello italiano di ogni tre ore è fermo: questa è la previsione del modello principale ICON-2I, ricalcolata due volte al giorno.", "The Italian model of every three hours has stopped: this is the main ICON-2I, made twice a day.") : L("Previsione del modello italiano ICON-2I, ricalcolata ogni tre ore. È una stima: un temporale può spostarsi di qualche chilometro.", "Forecast of the Italian model ICON-2I, made again every three hours. It is an estimate: a storm can move by some kilometres."),
      news: soon.some((x) => x.rank >= 3) ? { rank: soon[0].rank, tone: soon[0].tone, text: soon[0].title } : heavy ? { rank: 4, tone: "bad", text: L("Pioggia intensa prevista", "Heavy rain expected") } : windy ? { rank: 3, tone: "mid", text: L("Vento forte previsto", "Strong wind expected") } : total >= 10 ? { rank: 2, tone: "mid", text: L(`Previsti ${number(total)} mm di pioggia`, `${number(total)} mm of rain expected`) } : null };
  },
};
export const WARNED = ["", ["#ffe066", L("gialla", "yellow")], ["#ff9a3d", L("arancione", "orange")], ["#ff5a4d", L("rossa", "red")]];
const COLOUR = [null, L("Allerta gialla", "Yellow alert"), L("Allerta arancione", "Orange alert"), L("Allerta rossa", "Red alert")];
const RISK = { hydraulic: L("fiumi", "rivers"), hydrogeological: L("frane e allagamenti", "landslides and floods"), thunderstorm: L("temporali", "thunderstorms") };
const warnings = {
  id: "alerts", name: L("Allerte", "Alerts"), italian: true, needs: ["events"], sources: ["dpc_bulletin"], view: (d, home) => around(home, 130),
  build(d, home) {
    const date = (shift) => new Date(Date.now() + shift * DAY * 1000).toLocaleDateString("sv-SE"), days = { [date(0)]: 0, [date(1)]: 1 };
    // One row for each zone and colour, also when the warning lasts both days. First what is feared.
    const zones = new Map();
    for (const x of near(events(d.events, "weather_alert"), home, 160).filter((y) => days[y.p.valid] != null)) { const k = `${x.p.zone}/${x.p.severity}`; if (!zones.has(k)) zones.set(k, { ...x, days: [] }); zones.get(k).days.push(days[x.p.valid]); }
    const all = [...zones.values()].sort((a, b) => b.p.severity - a.p.severity || Math.min(...a.days) - Math.min(...b.days) || a.d - b.d), many = (n) => all.filter((x) => x.p.severity === n).length;
    const lasting = (x) => (x.days.length > 1 ? L("oggi e domani", "today and tomorrow") : x.days[0] ? L("domani", "tomorrow") : L("oggi", "today")), hue = (n) => WARNED[n] || WARNED[1];
    const marks = all.map((x) => {
      const risks = Object.entries(x.p.risks || {}).filter(([, v]) => v).sort((a, b) => b[1] - a[1]), top = risks.filter(([, v]) => v === x.p.severity), less = risks.filter(([, v]) => v < x.p.severity), named = (some) => some.map(([k]) => RISK[k] || k).join(", ");
      return { id: `alert-${x.p.uid}`, at: x.at, shape: "drop", tone: x.p.severity > 1 ? "bad" : "mid", flag: hue(x.p.severity)[0], group: `${COLOUR[x.p.severity] || COLOUR[1]}, ${count(many(x.p.severity), L("zona", "area"), L("zone", "areas"))}`, end: lasting(x), size: 1.4, tag: { code: x.p.zone, who: upper(named(top)) }, title: upper(named(top)) || COLOUR[x.p.severity],
        detail: `${x.p.zone}, ${away(x.d)}${less.length ? `. ${L("Anche", "Also")} ${named(less)} (${hue(less[0][1])[1]})` : ""}`, rows: [[L("Colore", "Colour"), upper(hue(x.p.severity)[1])], [L("Zona", "Area"), x.p.zone], [L("Vale", "Valid"), x.days.includes(0) && x.days.includes(1) ? L("oggi e domani, fino a mezzanotte", "today and tomorrow, until midnight") : x.days[0] ? L("domani, tutto il giorno", "tomorrow, all day") : L("oggi, fino a mezzanotte", "today, until midnight")], ...risks.map(([k, v]) => [upper(RISK[k] || k), hue(v)[1]]), [L("Emessa", "Issued"), when(x.p.ts)]], link: "https://mappe.protezionecivile.gov.it/it/mappe-rischi/bollettino-di-criticita/" };
    });
    return { marks, items: marks.slice(0, 16), brief: all.length ? count(all.length, L("zona", "area"), L("zone", "areas")) : L("nessuna", "none"),
      empty: L("Nessuna allerta della Protezione Civile per oggi e domani entro 160 km.", "No civil protection alert for today or tomorrow within 160 km."),
      news: all.length ? { rank: all[0].p.severity + 1, tone: marks[0].tone, text: `${COLOUR[all[0].p.severity] || COLOUR[1]}: ${all[0].p.zone}`, mark: marks[0] } : null };
  },
};
const waterCameras = {
  id: "watercams", name: L("Telecamere", "Cameras"), needs: ["webcams", "mine"], sources: ["webcams", "my_webcams"], view: (d, home) => around(home, 60),
  build(d, home) {
    const all = near(list(d.webcams), home, 90), wet = all.filter((x) => about(x, "river", "lake", "waterfall", "bridge", "port")), own = mine(d, home, 90), marks = working([...own, ...(wet.length ? wet : all).map((x) => camera(x))]);
    return { marks, items: marks.slice(0, 8), brief: marks.length ? (wet.length && !own.length ? L("lungo l’acqua", "by the water") : L("in zona", "nearby")) : L("nessuna", "none"), empty: L("Nessuna webcam entro 90 km.", "No webcam within 90 km.") };
  },
};

const ROLE = { recon: L("Ricognizione o pattuglia", "Reconnaissance or patrol"), awacs: L("Aereo radar", "Airborne early warning"), tanker: L("Aereo cisterna", "Tanker"), combat: L("Caccia", "Combat"), government: L("Volo di Stato", "Government"),
  police: L("Polizia o guardia costiera", "Police or coast guard"), rescue: L("Soccorso o antincendio", "Rescue or firefighting"), helicopter: L("Elicottero", "Helicopter"), transport: L("Trasporto militare", "Military transport"), trainer: L("Addestramento", "Training"), other: L("Aereo militare", "Military aircraft") };
// Every aircraft in the same words: who flies, then the route or the code, how high, how far.
const height = (feet) => (typeof feet === "number" ? L(`a ${number(Math.round(feet * 0.03048) * 10)} m`, `at ${number(Math.round(feet * 0.03048) * 10)} m`) : "");
const flown = (...parts) => upper(parts.filter(Boolean).join(", "));
const code = (p) => (p.flight ? L(`volo ${p.flight}`, `flight ${p.flight}`) : p.reg ? L(`sigla ${p.reg}`, `registration ${p.reg}`) : "");
// Who flies, short enough for a label. What the list says in English is said in Italian.
const FORCES = { USAF: "US Air Force", "United States Navy": "US Navy", "United States Army": "US Army", "United States Marine Corps": "US Marines", "US Marine Corps": "US Marines", "United States Coast Guard": "US Coast Guard", "Royal Navy Fleet Air Arm": "Royal Navy", "Army Air Corps": "British Army" };
const FORZE = { "Italian Air Force": "Aeronautica Militare", "Italian Navy": "Marina Militare", "Italian Army": "Esercito Italiano", "Italian Coast Guard": "Guardia Costiera", "Italian Fire Service": "Vigili del Fuoco", "Italian Customs Police": "Guardia di Finanza", "Italian Protezione Civile": "Protezione Civile", "Belgian Air Component": "Aeronautica belga", "Hellenic Air Force": "Aeronautica greca", "French Customs": "Dogana francese", "Gendarmerie (French Police)": "Gendarmerie", "Securite Civile": "Sécurité civile", "Qatar Emiri Air Force": "Aeronautica del Qatar", "United Arab Emirates Air Force": "Aeronautica degli Emirati", "Kuwait Air Force": "Aeronautica del Kuwait", "Ukraine Air Force": "Aeronautica ucraina" };
const OF = { French: "francese", German: "tedesca", Spanish: "spagnola", Polish: "polacca", Turkish: "turca", Swiss: "svizzera", Netherlands: "olandese", Austrian: "austriaca", Czech: "ceca", Slovenian: "slovena", Slovak: "slovacca", Swedish: "svedese", Portuguese: "portoghese", Hungarian: "ungherese", Romanian: "rumena", Norwegian: "norvegese", Danish: "danese", Finnish: "finlandese", Canadian: "canadese", Russian: "russa", Algerian: "algerina", Bulgarian: "bulgara", Croatian: "croata", Lithuanian: "lituana", Israeli: "israeliana", Moroccan: "marocchina", Saudi: "saudita", Jordanian: "giordana", Indian: "indiana", Egyptian: "egiziana", Tunisian: "tunisina", Greek: "greca" };
const ARMS = { "Air Force": "Aeronautica", Navy: "Marina", "National Police": "Polizia", Police: "Polizia", "Coast Guard": "Guardia costiera" };
const LANDS = new Intl.DisplayNames([LOCALE], { type: "region" });
export const operator = (p, italian = ITALIAN) => {
  const name = p.operator;
  if (!name) return p.country ? LANDS.of(p.country) : "";
  if (FORCES[name]) return FORCES[name];
  if (!italian) return name;
  const [, nation, arm] = /^(?:Royal )?(\w+) (Air Force|Navy|National Police|Police|Coast Guard|Army)$/.exec(name) || [];
  return FORZE[name] || (OF[nation] ? (arm === "Army" ? `Esercito ${OF[nation].replace(/a$/, "o")}` : `${ARMS[arm]} ${OF[nation]}`) : name);
};
// The label of a controller: code and model, who, height with its trend and speed.
const strip = (p, who) => ({ code: p.flight || p.reg || L("senza sigla", "no code"), kind: p.type || "", who, move: [
  p.alt === "ground" ? L("a terra", "on the ground") : typeof p.alt === "number" ? `${number(Math.round(p.alt * 0.03048) * 10)} m${p.climb > 300 ? " ↑" : p.climb < -300 ? " ↓" : ""}` : "", p.gs >= 1 ? `${number(p.gs * 1.852)} km/h` : ""].filter(Boolean).join("  ·  ") });
const plane = (x) => { const who = x.p.source === "adsb_military" || x.p.role ? ROLE[x.p.role] || ROLE.other : L("Volo civile", "Civil flight");
  return { id: `plane-${x.p.entity}`, at: x.at, shape: x.p.heli || x.p.role === "helicopter" ? "heli" : "plane", turn: x.p.track || 0, tone: ["rescue", "police"].includes(x.p.role) ? "mid" : "theme", size: 1.15, tag: strip(x.p, operator(x.p)),
    title: who, detail: flown(code(x.p), height(x.p.alt), away(x.d)),
    rows: [[L("Di chi è", "Operator"), operator(x.p)], [L("Modello", "Model"), x.p.model || x.p.type], [L("Velocità", "Speed"), x.p.gs ? `${number(x.p.gs * 1.852)} km/h` : null], [L("Visto", "Seen"), when(x.p.ts)]].filter((r) => r[1]) }; };
// What flies over the north-west, each aircraft once: the same for the tile and for its card.
export function flightsNw(d, home) {
  const own = near(freshest(d.planes, d.military), home, 400).filter((x) => inNw(x.at)), known = new Set(own.map((x) => x.p.entity));
  return [...own, ...(moment == null ? near(list(d.airliners), home, 400).filter((x) => inNw(x.at) && now() - x.p.ts < 300 && !known.has(x.p.entity)) : [])].sort((a, b) => a.d - b.d);
}
const freshest = (...docs) => { const best = new Map(); for (const f of docs.flatMap(list)) if (now() - f.properties.ts < 1800 && !(best.get(f.properties.entity)?.properties.ts >= f.properties.ts)) best.set(f.properties.entity, f); return [...best.values()]; };
const AIRLINES = { RYR: "Ryanair", RUK: "Ryanair", MAY: "Malta Air", LDA: "Lauda", ITY: "ITA Airways", EZY: "easyJet", EJU: "easyJet", EZS: "easyJet", WZZ: "Wizz Air", WMT: "Wizz Air", WUK: "Wizz Air", DLH: "Lufthansa", DLA: "Air Dolomiti", CLH: "Lufthansa CityLine", EWG: "Eurowings", AFR: "Air France", BAW: "British Airways", KLM: "KLM", KLC: "KLM", SWR: "Swiss", VLG: "Vueling", IBE: "Iberia", IBS: "Iberia Express", AEA: "Air Europa", TAP: "TAP", UAE: "Emirates", QTR: "Qatar Airways", ETD: "Etihad", THY: "Turkish Airlines", PGT: "Pegasus", AUA: "Austrian", BEL: "Brussels Airlines", SAS: "SAS", FIN: "Finnair", NOZ: "Norwegian", NSZ: "Norwegian", LOT: "LOT", AEE: "Aegean", TRA: "Transavia", TVF: "Transavia", NOS: "Neos", VOE: "Volotea", DHK: "DHL", BCS: "DHL", DHL: "DHL", FDX: "FedEx", UPS: "UPS", NJE: "NetJets", EXS: "Jet2", TOM: "TUI", TUI: "TUI", LGL: "Luxair", ROT: "Tarom", AMC: "Air Malta", KMM: "KM Malta", DAL: "Delta", AAL: "American Airlines", UAL: "United", RAM: "Royal Air Maroc", TAR: "Tunisair", MSR: "EgyptAir", ELY: "El Al", SVA: "Saudia", CPA: "Cathay Pacific", SIA: "Singapore Airlines", CLX: "Cargolux", ICV: "Cargolux Italia", EIN: "Aer Lingus", CTN: "Croatia Airlines", ASL: "Air Serbia", BTI: "airBaltic", ENT: "Enter Air" };
const IN_ITALIAN = { London: "Londra", Paris: "Parigi", Milan: "Milano", Rome: "Roma", Turin: "Torino", Genoa: "Genova", Venice: "Venezia", Naples: "Napoli", Florence: "Firenze", Brussels: "Bruxelles", Cologne: "Colonia", Munich: "Monaco di Baviera", Frankfurt: "Francoforte", Berlin: "Berlino", Hamburg: "Amburgo", Nuremberg: "Norimberga", Stuttgart: "Stoccarda", Zurich: "Zurigo", Geneva: "Ginevra", Basel: "Basilea", Lyon: "Lione", Marseille: "Marsiglia", Toulouse: "Tolosa", Nice: "Nizza", Barcelona: "Barcellona", Seville: "Siviglia", Lisbon: "Lisbona", Copenhagen: "Copenaghen", Stockholm: "Stoccolma", Prague: "Praga", Warsaw: "Varsavia", Krakow: "Cracovia", Bucharest: "Bucarest", Belgrade: "Belgrado", Athens: "Atene", Thessaloniki: "Salonicco", Dublin: "Dublino", Edinburgh: "Edimburgo", Cairo: "Il Cairo", Tunis: "Tunisi", Zagreb: "Zagabria", Ljubljana: "Lubiana", Corfu: "Corfù", Rhodes: "Rodi", Bern: "Berna", Luxembourg: "Lussemburgo" };
const city = (name) => (ITALIAN ? name.replace(/^[A-Z][a-z]+/, (w) => IN_ITALIAN[w] || w).replace(/^(Tenerife) South$/, "$1 Sud").replace(/^(Tenerife) North$/, "$1 Nord") : name);
const airliner = (x) => { const p = x.p, way = p.from ? `${city(p.from)} → ${city(p.to)}` : "";
  return { id: `liner-${p.entity}`, at: x.at, shape: "plane", turn: p.track || 0, tone: "quiet", size: 0.85, tag: strip(p, AIRLINES[p.flight.slice(0, 3)] || ""), title: AIRLINES[p.flight.slice(0, 3)] || L("Altra compagnia", "Other airline"), detail: flown(way || code(p), height(p.alt), away(x.d)),
    rows: [[L("Volo", "Flight"), p.flight], [L("Aereo", "Aircraft"), p.type], [L("Velocità", "Speed"), p.gs ? `${number(p.gs * 1.852)} km/h` : null], [L("Adesso", "Now"), p.climb > 300 ? L("sta salendo", "climbing") : p.climb < -300 ? L("sta scendendo", "descending") : null]].filter((r) => r[1]),
    note: way ? L("È la rotta che questo volo fa di solito.", "This is the route this flight usually takes.") : "", links: [{ text: "Dati FlyItalyADSB, CC BY-SA 4.0", url: "https://flyitalyadsb.com" }] }; };
const overhead = {
  id: "overhead", name: L("Qui sopra", "Overhead"), replay: true, reach: 120, needs: ["planes", "military", "airliners"], sources: ["adsb_area"], view: (d, home) => around(home, 60),
  build(d, home) {
    const far = d.wide || 80, marks = near(freshest(d.planes, d.military), home, d.wide ? 400 : far).filter((x) => !d.wide || inNw(x.at)).map(plane);
    const known = new Set(marks.map((m) => m.id.slice(6))), liners = moment == null ? near(list(d.airliners), home, d.wide ? 400 : far).filter((x) => (!d.wide || inNw(x.at)) && now() - x.p.ts < 300 && !known.has(x.p.entity)).map(airliner) : [], total = marks.length + liners.length;
    return { marks: [...liners, ...marks], items: [...marks.slice(0, 4), ...liners.slice(0, Math.max(3, 7 - marks.length))], brief: total ? count(total, L("in volo", "flying"), L("in volo", "flying")) : L("nessuno", "none"), empty: L("Nessun velivolo tra quelli seguiti, nell’ultima mezz’ora entro 80 km.", "None of the aircraft followed here in the last half hour within 80 km."),
      more: liners.length ? L("I voli di linea sono in grigio; aerei privati esclusi. Dati: FlyItalyADSB e adsb.lol.", "Airliners are in grey; private aircraft are left out. Data: FlyItalyADSB and adsb.lol.") : L("Militari, soccorso, polizia e voli di Stato. I voli di linea non ci sono.", "Military, rescue, police and government. Airliners are left out."),
      news: marks.length ? { rank: 1, tone: "theme", text: `${marks[0].title} ${L("qui vicino", "nearby")}` } : { rank: 0, text: L("Nessun volo particolare qui sopra", "Quiet sky overhead") } };
  },
};
const forces = {
  id: "military", name: L("Militari in volo", "Military flights"), replay: true, usual: "military", needs: ["military", "normal"], sources: ["adsb_military"], view: () => EUROPE,
  build(d, home) {
    const all = near(freshest(d.military), home, 6000), marks = all.map(plane).map((m) => ({ ...m, size: 0.9 })), order = ["awacs", "recon", "tanker", "combat", "government"];
    const picks = all.filter((x) => order.includes(x.p.role)).sort((a, b) => order.indexOf(a.p.role) - order.indexOf(b.p.role)).slice(0, 6).map(plane);
    return { marks, items: picks, brief: L(`${marks.length} in Europa`, `${marks.length} in Europe`), empty: L("Nessun volo particolare adesso.", "No notable flight now."),
      more: L("Solo chi trasmette la propria posizione. Nelle etichette: volo e modello, di chi è, quota e velocità; la freccia dice se sale o scende. Avvicinati per leggerle tutte.", "Only those that broadcast their position. On the labels: flight and model, operator, height and speed; the arrow tells whether it climbs or descends. Zoom in to read them all."), news: marks.length ? { rank: 0, text: L(`${marks.length} voli militari in Europa`, `${marks.length} military flights over Europe`) } : null };
  },
};
const WATERS = [[L("Mar Baltico", "Baltic Sea"), 13, 53, 30.5, 66], [L("Mar Nero", "Black Sea"), 27.5, 40.8, 42, 47], [L("Mediterraneo orientale", "Eastern Mediterranean"), 23, 30, 37, 38], [L("Mediterraneo centrale", "Central Mediterranean"), 10, 30, 23, 46], [L("Mediterraneo occidentale", "Western Mediterranean"), -6, 35, 10, 45], [L("Mare di Barents", "Barents Sea"), 28, 69, 60, 76], [L("Mare del Nord", "North Sea"), -4, 51, 13, 61], [L("Russia occidentale", "Western Russia"), 27, 47, 60, 71]];
const holds = (rings, [x, y]) => rings.reduce((odd, ring) => { for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [a, b] = ring[i], [c, e] = ring[j]; if (b > y !== e > y && x < (c - a) * (y - b) / (e - b) + a) odd = !odd; } return odd; }, false);
const landOf = (countries, at) => list(countries).find(({ geometry: g }) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates).some((rings) => holds(rings, at)))?.properties.code;
// Whether a good part of a square lies over Italy: the rest may be sea or the country next door.
const overItaly = (countries, w, s, e, n) => {
  const land = list(countries).filter((f) => f.properties.code === "IT"), fifths = [0.1, 0.3, 0.5, 0.7, 0.9];
  return land.length > 0 && fifths.flatMap((i) => fifths.map((j) => [w + i * (e - w), s + j * (n - s)])).filter((at) => landOf({ features: land }, at)).length >= 6;
};
const satnav = {
  id: "gps", name: L("GPS disturbato", "Jammed GPS"), replay: true, needs: ["cells", "countries"], sources: ["gnss_europe", "adsb_area"], view: () => [[-10, 35], [42, 68]],
  build(d) {
    const seen = list(d.cells), all = seen.filter((f) => f.properties.level > 0).map((f) => { const [[w, s], , [e, n]] = f.geometry.coordinates[0], at = [(w + e) / 2, (s + n) / 2], code = landOf(d.countries, at), italy = overItaly(d.countries, w, s, e, n); return { f, italy, p: f.properties, at, name: italy ? country("IT") : code ? country(code) : WATERS.find(([, a, b, c, g]) => at[0] >= a && at[0] <= c && at[1] >= b && at[1] <= g)?.[0] || L("Altre zone", "Elsewhere") }; });
    const groups = new Map();
    for (const x of all) { const g = groups.get(x.name) || { name: x.name, bad: 0, rated: 0, worst: x, many: 0 }; g.bad += x.p.degraded; g.rated += x.p.rated; g.many++; if (x.p.level * 1000 + x.p.degraded > g.worst.p.level * 1000 + g.worst.p.degraded) g.worst = x; groups.set(x.name, g); }
    const ranked = [...groups.values()].filter((g) => g.many > 1 || g.worst.p.level > 1).sort((a, b) => b.worst.italy - a.worst.italy || b.bad - a.bad), here = ranked.find((g) => g.worst.italy), share = (g) => L(`${number(100 * g.bad / g.rated)} aerei su 100`, `${number(100 * g.bad / g.rated)} aircraft in 100`), tone = (g) => (g.worst.p.level > 1 ? "bad" : "mid");
    const marks = ranked.map((g, i) => ({ id: `gps-${g.name}`, at: g.worst.at, shape: "dot", tone: tone(g), size: 0.7, tag: i < 9 ? { code: g.name, who: share(g) } : null, title: g.name, detail: L(`Posizione imprecisa per ${share(g)}, in ${count(g.many, "zona", "zone")}`, `Poor position for ${share(g)}, in ${count(g.many, "area", "areas")}`) }));
    const begun = d.cells?.since, young = moment == null && begun && now() - begun < 20 * HOUR, whole = moment != null || d.cells?.whole !== false;
    return { marks, shade: all.map((x) => ({ ...x.f, properties: { tone: x.p.level > 1 ? "bad" : "mid" } })), items: marks.slice(0, 7), legend: [["bad", L("molto disturbato", "much trouble")], ["mid", L("qualche disturbo", "some trouble")]],
      brief: ranked.length && !here ? L("non in Italia", "not in Italy") : ranked.length ? ranked.slice(0, 2).map((g) => g.name).join(", ") : whole ? L("nessuna zona", "none") : L("primo giro", "first round"), empty: whole ? L("Nessuna zona disturbata nei dati raccolti.", "No disturbed area in the data collected.") : L("Primo giro d’Europa in corso: i risultati arrivano tra pochi minuti.", "First round of Europe under way: results come in a few minutes."),
      more: `${!whole ? L("Mancano ancora parti d’Europa.", "Parts of Europe are still missing.") : young ? L(`Dati da adsb.fi, raccolti ${from(begun).toLowerCase()}: il quadro si completa in un giorno.`, `Data from adsb.fi, collected ${from(begun).toLowerCase()}: the picture is complete in a day.`) : L("Ultimo giorno, da adsb.fi.", "The last day, from adsb.fi.")} ${L("Le percentuali contano gli aerei passati nelle zone colorate, non in tutto il Paese. Vicino alle zone di guerra di solito è un disturbo voluto. Dove non volano aerei, come sull’Ucraina, non si vede nulla.", "The shares count the aircraft that crossed the coloured areas, not the whole country. Near war zones it is usually deliberate. Where no aircraft fly, as over Ukraine, nothing can be seen.")}`,
      // Abroad it is the usual state of things: it is told here, and is no news.
      news: here ? { rank: 2, tone: "mid", text: L("GPS disturbato sull’Italia", "Jammed GPS over Italy"), mark: marks[ranked.indexOf(here)] } : null };
  },
};

const FLIGHT = { TS: [L("Temporali", "Thunderstorms"), "mid"], TURB: [L("Turbolenza forte", "Severe turbulence"), "mid"], ICE: [L("Ghiaccio in quota", "Severe icing"), "theme"], MTW: [L("Onde di montagna", "Mountain waves"), "theme"], VA: [L("Cenere vulcanica", "Volcanic ash"), "bad"], TC: [L("Ciclone", "Cyclone"), "bad"], SS: [L("Tempesta di sabbia", "Sandstorm"), "mid"], DS: [L("Tempesta di polvere", "Duststorm"), "mid"], RDOACT: [L("Nube radioattiva", "Radioactive cloud"), "bad"] };
const polygon = (ring, tone) => ({ type: "Feature", properties: { tone }, geometry: { type: "Polygon", coordinates: [ring] } });
const aloft = {
  id: "aloft", name: L("Meteo in quota", "Weather aloft"), needs: ["sigmet"], sources: ["sigmet"], view: () => EUROPE,
  build(d) {
    const rank = ["bad", "mid", "theme"], all = list(d.sigmet).filter((f) => FLIGHT[f.properties.hazard] && f.properties.until > now()).map((f) => ({ p: f.properties, at: spot(f), what: FLIGHT[f.properties.hazard] })).sort((a, b) => rank.indexOf(a.what[1]) - rank.indexOf(b.what[1]));
    const marks = all.map((x) => ({ id: `sig-${x.p.entity}`, at: x.at, shape: "dot", tone: x.what[1], size: 0.9, tag: { code: x.what[0], who: region(x.p.region) }, title: x.what[0], detail: L(`Regione di volo di ${region(x.p.region)}, fino a ${when(x.p.until).replace(/^alle /, "")}`, `Flight region of ${x.p.region}, until ${when(x.p.until).replace(/^at /, "")}`), rows: [[L("Quota", "Height"), x.p.top ? L(`da ${number((x.p.base || 0) * 0.3048)} a ${number(x.p.top * 0.3048)} m`, `${number((x.p.base || 0) * 0.3048)} to ${number(x.p.top * 0.3048)} m`) : null]].filter((r) => r[1]) }));
    const ash = all.find((x) => x.what[1] === "bad");
    return { marks, shade: all.map((x) => polygon(x.p.ring, x.what[1])), items: marks.slice(0, 7), brief: all.length ? count(all.length, L("zona", "area"), L("zone", "areas")) : L("nessuna zona", "none"), empty: L("Nessun avviso per gli aerei in Europa.", "No warning for aircraft over Europe."), more: L("Avvisi per i piloti: gli aerei di linea di solito ci girano intorno.", "Warnings for pilots: airliners usually go around them."),
      news: ash ? { rank: 3, tone: "bad", text: `${ash.what[0]}: ${ash.p.region}` } : null };
  },
};

// INGV writes "2 km NW Roccasparvera (CN)".
const WINDS = { N: "nord", NE: "nord-est", E: "est", SE: "sud-est", S: "sud", SW: "sud-ovest", W: "ovest", NW: "nord-ovest", NNE: "nord", ENE: "est", ESE: "est", SSE: "sud", SSW: "sud", WSW: "ovest", WNW: "ovest", NNW: "nord" };
const placeWords = (text) => (ITALIAN ? text.replace(/^(\d+) km ([NSEW]{1,3}) (?:of )?(?=\S)/, (all, n, w) => (WINDS[w] ? `${n} km a ${WINDS[w]} di ` : all)) : text);
const quakes = {
  id: "quakes", name: L("Terremoti", "Earthquakes"), replay: true, needs: ["events", "tremor", "records"], sources: ["ingv", "emsc", "seismograph"], view: (d, home) => around(home, 190),
  build(d, home) {
    const all = near(events(d.events, "earthquake"), home, 3000).sort((a, b) => b.p.ts - a.p.ts), local = all.filter((x) => (d.wide ? inNw(x.at) : x.d < 300)), beyond = d.wide ? all.filter((x) => x.d < 300 && !local.includes(x)) : [];
    const mark = (x) => ({ id: `quake-${x.p.uid}`, at: x.at, shape: "ring", tone: x.p.magnitude >= 4 ? "bad" : x.p.magnitude >= 3 ? "mid" : "theme", size: Math.min(2.6, 0.8 + x.p.magnitude * 0.3), tag: { code: L(`Magnitudo ${number(x.p.magnitude, 1)}`, `Magnitude ${number(x.p.magnitude, 1)}`), who: when(x.p.ts), short: number(x.p.magnitude, 1) },
      title: L(`Magnitudo ${number(x.p.magnitude, 1)}`, `Magnitude ${number(x.p.magnitude, 1)}`), detail: `${placeWords(x.p.title.replace(/^M\s*[\d.,-]+\s*/, ""))}, ${when(x.p.ts)}`, rows: [[L("Distanza", "Distance"), away(x.d)], [L("Profondità", "Depth"), x.p.depth_km == null ? null : `${number(x.p.depth_km)} km`], [L("Si sente?", "Felt?"), x.p.magnitude < 2.5 ? L("Di solito no", "Usually not") : L("Può essere avvertito", "Possibly")]].filter((r) => r[1]) });
    const strong = local.reduce((m, x) => (x.p.magnitude > (m?.p.magnitude ?? -9) ? x : m), null), big = strong?.p.magnitude >= 3;
    // One station feels lorries too: a shake is told, its reason only if a bulletin gives one.
    const shakes = centre ? [] : near(events(d.events, "ground_shake"), home, 100).sort((a, b) => b.p.ts - a.p.ts).map((x) => { const why = all.find((q) => x.p.ts - q.p.ts > -5 && x.p.ts - q.p.ts < 30 + q.d / 3), fresh = now() - x.p.ts < HOUR;
      return { why, fresh, felt: x.p.felt, item: { id: `shake-${x.p.uid}`, at: x.at, shape: "dot", tone: x.p.felt ? "bad" : fresh ? "mid" : "theme", size: 1.2, title: x.p.felt ? L("Forte vibrazione del terreno", "Strong shaking of the ground") : L("Vibrazione del terreno", "The ground shook"), detail: `${upper(when(x.p.ts))}, ${why ? L(`terremoto di magnitudo ${number(why.p.magnitude, 1)}`, `magnitude ${number(why.p.magnitude, 1)} quake`) : L("causa non nota", "cause not known")}`,
        rows: [[L("Durata", "Lasted"), `${number(x.p.seconds)} s`], [L("Rispetto al rumore di fondo", "Against the usual noise"), `× ${number(x.p.times_noise)}`]], note: L("Lo dice un solo sismografo: può essere un terremoto, un’esplosione, una frana o lavori vicino allo strumento.", "One instrument says so: it may be a quake, a blast, a landslide or works near it.") } }; });
    const [seen] = (d.tremor?.values || []).slice(-1), calm = seen && !centre && !shakes.length ? { tone: "ok", title: L("Il terreno è fermo", "The ground is still"), detail: L(`Sismografo più vicino, ${when(seen[0])}`, `Nearest seismograph, ${when(seen[0])}`) } : null, sudden = shakes.find((x) => x.fresh && !x.why);
    const past = centre || moment != null ? null : d.records?.quakes, history = past ? [{ tone: "quiet", title: L(`Dal ${past.since}, ${count(past.count, "scossa", "scosse")} da magnitudo 3 in su entro ${past.km} km`, `Since ${past.since}, ${count(past.count, "quake", "quakes")} of magnitude 3 or more within ${past.km} km`), detail: L(`La più forte: ${number(past.strongest.magnitude, 1)}, ${new Date(past.strongest.ts * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" })}`, `The strongest: ${number(past.strongest.magnitude, 1)}, ${new Date(past.strongest.ts * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" })}`) }] : [];
    return { marks: [...all.map(mark), ...shakes.map((x) => x.item)], items: [...[...(calm ? [calm] : shakes.slice(0, 2).map((x) => x.item)), ...(local.length || d.wide ? local : all).slice(0, 5).map(mark)], ...beyond.slice(0, 5).map((x) => ({ ...mark(x), group: L("Più lontano, entro 300 km", "Further away, within 300 km") })), ...history.map((m) => (d.wide ? { ...m, group: L("Negli anni", "Over the years") } : m))], brief: local.length ? L(`${local.length} in 2 giorni`, `${local.length} in 2 days`) : d.wide ? L("nessuno nel Nord-Ovest in 2 giorni", "none in the north-west in 2 days") : L("nessuno vicino", "none nearby"), more: centre ? L("Lontano da casa si vedono solo le scosse più forti.", "Far from home only the stronger quakes are shown.") : "", empty: L("Nessuna scossa registrata negli ultimi due giorni.", "No quake recorded in the last two days."),
      news: sudden ? { rank: sudden.felt ? 6 : 2, tone: sudden.felt ? "bad" : "mid", text: L("Vibrazione del terreno appena registrata", "The ground has just shaken") } : strong ? { rank: strong.p.magnitude >= 4 ? 5 : big ? 3 : 0, tone: big ? "mid" : "", text: big ? L(`Scossa di magnitudo ${number(strong.p.magnitude, 1)}`, `Magnitude ${number(strong.p.magnitude, 1)} quake`) : L("Solo scosse lievi", "Only slight tremors") } : { rank: 0, text: L("Nessuna scossa vicina", "No quake nearby") } };
  },
};
const fires = {
  id: "fires", name: L("Incendi", "Fires"), replay: true, needs: ["fires", "firesNow", "seveso", "smoke"], sources: ["fires", "fires_now"], view: (d, home) => around(home, !centre && !moment && d.smoke?.features?.some((f) => f.properties.home != null) ? 45 : 190),
  build(d, home) {
    const all = near(list(d.fires).filter((f) => now() - f.properties.ts < DAY + 5400), home, 2500);
    // Meteosat looks all the time but sees only large fires: where the other satellites saw it too it is one fire.
    const quick = moment ? [] : near(list(d.firesNow).filter((f) => !f.properties.familiar && f.properties.scans > 1 && now() - f.properties.ts < 3 * HOUR), home, 2500), twin = (x) => quick.find((q) => km(q.at, x.at) < 4);
    const burns = (q) => (now() - q.p.ts < 2400 ? L(`Brucia adesso: ${number(q.p.now)} MW, da almeno ${number(Math.max(10, (q.p.ts - q.p.first) / 60))} minuti`, `Burning now: ${number(q.p.now)} MW, for at least ${number(Math.max(10, (q.p.ts - q.p.first) / 60))} minutes`) : L(`Visto l’ultima volta ${when(q.p.ts)}, durava da ${number((q.p.ts - q.p.first) / 60)} minuti`, `Last seen ${when(q.p.ts)}, after ${number((q.p.ts - q.p.first) / 60)} minutes`));
    const live = quick.filter((q) => !all.some((x) => km(q.at, x.at) < 4)).map((q) => ({ x: q, m: { id: `quick-${q.p.entity}`, at: q.at, shape: "flame", tone: q.d < 100 ? "bad" : "mid", size: 1.25, title: L("Grande fuoco, visto più volte", "Large fire, seen several times"), detail: burns(q), rows: [[L("Distanza", "Distance"), away(q.d)], [L("Cominciato", "Began"), when(q.p.first)], [L("Potenza massima", "Highest power"), `${number(q.p.mw)} MW`]], note: L("Dal satellite Meteosat, che guarda ogni dieci minuti e si accorge solo dei fuochi grandi.", "From the Meteosat satellite, which looks every ten minutes and notices only large fires.") } }));
    const mark = (x) => ({ id: `fire-${x.p.entity}`, at: x.at, shape: "flame", tone: x.p.familiar ? "quiet" : x.d < 100 && x.p.mw >= 10 ? "bad" : "mid", size: x.p.familiar ? 0.85 : 1.1, title: x.p.familiar ? L("Fonte di calore abituale", "Usual heat") : L("Nuova fonte di calore", "New heat source"),
      detail: x.p.familiar ? L("Compare spesso qui: di solito un’acciaieria o un impianto", "Often seen here: usually a steelworks or a plant") : L("Vista dal satellite: può essere un incendio, un fuoco controllato o un impianto", "Seen by satellite: a fire, a bonfire or a plant"), rows: [[L("Distanza", "Distance"), away(x.d)], [L("Vista", "Seen"), when(x.p.ts)], [L("Potenza", "Power"), `${number(x.p.mw)} MW`]] });
    const fresh = all.filter((x) => !x.p.familiar), local = fresh.filter((x) => x.d < 100);
    const plants = near(list(d.seveso), home, 150), // Most plants are known only by their town: then it is a hint, never the headline.
      beside = local.filter((x) => x.d < 60).map((x) => ({ x, plant: plants.find((p) => km(p.at, x.at) < (p.p.exact ? 1.5 : 3)) })).filter((x) => x.plant).sort((a, b) => b.plant.p.exact - a.plant.p.exact)[0], sure = beside?.plant.p.exact;
    const danger = beside ? [{ id: "danger", at: beside.x.at, shape: "flame", tone: sure ? "bad" : "mid", size: 1.4, title: sure ? L("Calore vicino a un impianto a rischio", "Heat near a dangerous plant") : L("Calore in un comune con impianti a rischio", "Heat in a town with dangerous plants"), detail: `${beside.plant.p.name}, ${beside.plant.p.town}`, note: L("Impianto con sostanze pericolose (direttiva Seveso). Può essere il suo normale funzionamento: conta quello che dicono i Vigili del Fuoco.", "A plant with dangerous substances (Seveso directive). It may be its normal work: what counts is what the fire brigade says.") }] : [];
    // Only for the present and for home: elsewhere the hours of arrival would be those of another place.
    const plumes = moment || !d.smoke?.active ? [] : d.smoke.features.filter((f) => f.geometry.type === "Polygon"), course = (id) => plumes.find((f) => f.properties.fire === id)?.properties, reach = centre ? null : plumes.map((f) => f.properties).filter((p) => p.home != null).sort((a, b) => a.home - b.home)[0];
    const goes = (p) => (!p ? "" : p.calm ? L("Con poco vento il fumo resterebbe lì", "With little wind smoke would stay there") : L(`Il fumo andrebbe verso ${TOWARDS(p)}`, `Smoke would go ${TOWARDS(p)}`)), soon = reach && (reach.home < 30 ? L("subito", "at once") : L(`verso le ${clock(now() + reach.home * 60)}`, `around ${clock(now() + reach.home * 60)}`));
    const warned = reach ? [{ tone: "mid", title: L("Il vento porterebbe il fumo verso casa", "The wind would carry smoke towards home"), detail: L(`Dalla fonte di calore a ${number(reach.km)} km, ${soon}`, `From the heat source ${number(reach.km)} km away, ${soon}`) }] : [];
    return { shade: plumes.map((f) => ({ ...f, properties: { tone: f.properties.home != null && !centre ? "mid" : "quiet" } })), marks: [...all.map((x) => { const q = !x.p.familiar && twin(x), m = mark(x); return q ? { ...m, rows: [...m.rows, [L("Meteosat", "Meteosat"), burns(q)]] } : m; }), ...live.map((l) => l.m), ...danger], items: [...danger, ...warned, ...live.filter((l) => l.x.d < 300).map((l) => ({ ...l.m, detail: `${upper(away(l.x.d))}. ${l.m.detail}` })), ...fresh.filter((x) => x.d < 300).slice(0, 6).map((x) => { const m = mark(x); return { ...m, detail: [`${away(x.d)}, ${when(x.p.ts)}`, goes(course(x.p.entity))].filter(Boolean).join(". ") }; })], brief: local.length + live.filter((l) => l.x.d < 100).length ? L(`${local.length + live.filter((l) => l.x.d < 100).length} entro 100 km`, `${local.length + live.filter((l) => l.x.d < 100).length} within 100 km`) : L("nessuno vicino", "none nearby"),
      empty: L("Nessuna nuova fonte di calore entro 300 km nell’ultimo giorno.", "No new heat source within 300 km in the last day."), more: L("I satelliti della NASA passano poche volte al giorno e vedono anche i fuochi piccoli; Meteosat guarda ogni dieci minuti ma nota solo quelli grandi. Nessuno vede sotto le nubi.", "The NASA satellites pass a few times a day and see small fires too; Meteosat looks every ten minutes but notices only large ones. None sees through cloud.") + (plumes.length ? L(" Le strisce mostrano dove il vento previsto porterebbe il fumo nelle prossime sei ore: è un calcolo, e può darsi che non stia bruciando nulla.", " The bands show where the forecast wind would carry smoke in the next six hours: it is worked out, and something may not be burning.") : ""),
      news: sure ? { rank: 4, tone: "bad", text: L("Calore vicino a un impianto a rischio", "Heat near a dangerous plant") } : reach && reach.mw >= 10 ? { rank: 3, tone: "mid", text: L("Il vento porterebbe del fumo verso casa", "The wind would carry smoke towards home") } : local.length ? { rank: local.some((x) => x.p.mw >= 10) ? 2 : 1, tone: "mid", text: L(`Fonte di calore vista ${away(local[0].d)}`, `Heat source ${away(local[0].d)}`) } : null };
  },
};
const AIR = [L("buona", "good"), L("discreta", "fair"), L("moderata", "moderate"), L("scarsa", "poor"), L("molto scarsa", "very poor"), L("pessima", "extremely poor")];
const MEASURES = { no2: [L("Biossido di azoto", "Nitrogen dioxide"), "µg/m³"], o3: [L("Ozono", "Ozone"), "µg/m³"], so2: [L("Anidride solforosa", "Sulphur dioxide"), "µg/m³"], pm10: ["PM10", "µg/m³"], pm2_5: ["PM2.5", "µg/m³"], benzene: [L("Benzene", "Benzene"), "µg/m³"], nh3: [L("Ammoniaca", "Ammonia"), "µg/m³"], co: [L("Monossido di carbonio", "Carbon monoxide"), "mg/m³"], hf: [L("Acido fluoridrico", "Hydrogen fluoride"), "µg/m³"], hcl: [L("Acido cloridrico", "Hydrogen chloride"), "µg/m³"] };
const PLANTS = { alder: L("Ontano", "Alder"), birch: L("Betulla", "Birch"), grass: L("Graminacee", "Grasses"), olive: L("Olivo", "Olive"), mugwort: L("Artemisia", "Mugwort"), ragweed: L("Ambrosia", "Ragweed") }, AMOUNT = ["", L("pochi", "low"), L("medi", "medium"), L("molti", "high")];
const longDay = (ymd) => new Date(`${ymd}T12:00:00`).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" });
// Where the ground can slide, beside the rain that has fallen and the rain to come: a hint, not a forecast.
// Water where there should be none, from the radar of Sentinel-1. The rice fields are water too:
// what tells a flood is that it stands in the flood zones of the rivers.
const waterSeen = {
  id: "seen", name: L("Allagamenti dal satellite", "Floods from space"), italian: true, needs: ["floodSeen"], sources: ["flood_seen"], view: (d, home) => around(home, 48),
  build(d, home) {
    const days = d.floodSeen?.active ? d.floodSeen.days : [], last = days.at(-1);
    if (!last) return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: L("Nessuna immagine negli ultimi dieci giorni.", "No picture in the last ten days.") };
    const month = new Date(last.ts * 1000).getMonth(), rice = month >= 2 && month <= 5, fields = Math.max(0, last.km2 - last.rivers), area = (v) => `${number(v, v < 10 ? 1 : 0)} km²`;
    const places = last.flood ? last.places.map((p) => ({ id: `seen-${p.town}`, at: [p.lon, p.lat], shape: "drop", tone: "bad", size: 1.1, tag: { code: p.town, who: "", move: area(p.km2), short: p.town }, title: L(`Acqua vicino a ${p.town}`, `Water near ${p.town}`), detail: `${area(p.km2)}, ${away(km(home, [p.lon, p.lat]))}` })) : [];
    const items = [last.flood ? { tone: "bad", id: "flood-seen", at: places[0]?.at, title: L(`Campi allagati lungo i fiumi: ${area(last.rivers)}`, `Flooded land along the rivers: ${area(last.rivers)}`), detail: L(`Visti ${when(last.ts)}`, `Seen ${when(last.ts)}`) } : { tone: "ok", title: L("Nessuna alluvione vista dal satellite", "No flood seen from space"), detail: L(`Passaggio ${when(last.ts)}`, `Pass ${when(last.ts)}`) }, ...places.map((p) => ({ ...p, tone: "quiet" }))];
    if (fields >= 1) items.push({ tone: "theme", title: rice ? L(`Risaie e campi bagnati: ${area(fields)}`, `Rice fields and wet land: ${area(fields)}`) : L(`Campi bagnati qua e là: ${area(fields)}`, `Wet fields here and there: ${area(fields)}`), detail: rice ? L("Da marzo a giugno è normale: vengono allagate apposta", "Normal from March to June: they are flooded on purpose") : L("Lontano dai fiumi: ristagni, vasche, neve bagnata", "Away from the rivers: puddles, ponds, wet snow") });
    if (last.seen < 60) items.push({ tone: "quiet", title: L(`Visibile solo il ${number(last.seen)}% delle zone allagabili`, `Only ${number(last.seen)}% of the flood zones could be seen`), detail: L("Il resto era fuori dal passaggio, o coperto da case e alberi", "The rest was outside the pass, or hidden by houses and trees") });
    return { marks: places, items, brief: last.flood ? L(`${area(last.rivers)} allagati`, `${area(last.rivers)} flooded`) : L("nessuno", "none"), picture: { frames: days.map((x) => ({ ts: x.ts, url: x.url })).slice(-1), corners: d.floodSeen.corners, opacity: 0.9 },
      charts: days.length > 1 ? [table({ title: L("Gli ultimi passaggi", "The last passes"), heads: [L("Quando", "When"), L("Lungo i fiumi", "Along rivers"), L("Altrove", "Elsewhere")], rows: days.slice(-6).reverse().map((x) => [{ text: upper(when(x.ts)), strong: x.flood }, area(x.rivers), area(Math.max(0, x.km2 - x.rivers))]) })] : [],
      legend: [["#28C8FF", L("acqua lungo i fiumi", "water along the rivers")], ["#96AABE", L("acqua nei campi", "water in the fields")]],
      more: L("Il radar di Sentinel-1 vede anche di notte e sotto le nubi, ma passa qui circa un giorno sì e uno no, e la mappa arriva qualche ora dopo: una piena veloce può sfuggire. Nei paesi e sotto gli alberi l’acqua non si vede.", "The radar of Sentinel-1 sees at night and through cloud, but passes here about every other day, and the map comes some hours later: a quick flood can be missed. In towns and under trees water cannot be seen."),
      news: last.flood && now() - last.ts < 2 * DAY ? { rank: 4, tone: "bad", text: L("Campi allagati lungo i fiumi", "Flooded land along the rivers") } : null };
  },
};
const slides = {
  id: "slides", name: L("Frane", "Landslides"), italian: true, needs: ["slides", "forecast", "stations"], sources: ["slide_zones"], view: (d, home) => around(home, 16),
  build(d, home) {
    const zones = d.slides?.active ? d.slides : null, items = [];
    if (!zones) return { marks: [], items, brief: L("nessun dato", "no data"), empty: L("La carta non è ancora arrivata.", "The map has not come yet.") };
    const level = centre ? null : zones.home, fallen = near(list(d.stations).filter((f) => f.properties.kind === "rain_24h_mm" && now() - f.properties.ts < 5 * HOUR), home, 25).reduce((m, x) => Math.max(m, x.p.value), 0), hours = (list(d.forecast).find((f) => f.properties.entity === "home")?.properties.hours || []).filter((h) => h.ts > now()), due = centre ? 0 : hours.reduce((s, h) => s + h.mm, 0), soaked = fallen + due;
    if (level != null) items.push({ tone: level >= 3 ? "bad" : level ? "mid" : "ok", title: [L("Casa è fuori dalle zone a rischio frana", "Home is outside the landslide zones"), L("Casa è in una zona da tenere d’occhio", "Home is in an area to watch"), L("Casa è in una zona a rischio medio", "Home is in an area of medium hazard"), L("Casa è in una zona a rischio elevato", "Home is in an area of high hazard"), L("Casa è in una zona a rischio molto elevato", "Home is in an area of very high hazard")][level], detail: L("Secondo i piani delle autorità di bacino", "According to the plans of the river basins") });
    items.push({ tone: soaked >= 80 ? "bad" : soaked >= 40 ? "mid" : "ok", title: soaked >= 40 ? L("Terreno molto bagnato in zona", "Very wet ground around here") : L("Poca pioggia in zona", "Little rain around here"), detail: L(`${number(fallen)} mm caduti in 24 ore, ${number(due)} previsti`, `${number(fallen)} mm fell in 24 hours, ${number(due)} to come`) });
    return { marks: centre ? [] : [{ id: "home-slide", at: home, shape: "house", tone: level ? "mid" : "ok", size: 1, title: L("Casa", "Home"), detail: "" }], items, brief: level == null ? "" : level ? L("casa in zona a rischio", "home at risk") : L("casa fuori zona", "home outside"), picture: { frames: [{ ts: zones.ts, url: zones.url }], corners: zones.corners, opacity: 0.6 },
      legend: [["#FAD66E", L("basso", "low")], ["#F0963C", L("medio", "medium")], ["#E2553C", L("elevato", "high")], ["#A02D46", L("molto elevato", "very high")]],
      more: L("In colore i versanti che possono muoversi. La carta non dice se una frana è in corso, e una frana può avvenire anche fuori dalle zone segnate. Per gli avvisi del giorno guarda “Allerte”.", "In colour the slopes that can move. The map does not tell whether a landslide is under way, and one can happen outside the marked zones too. For the warnings of the day see “Warnings”."),
      news: soaked >= 80 ? { rank: 3, tone: "mid", text: L("Molta pioggia sui versanti", "Much rain on the slopes") } : null };
  },
};
const air = {
  id: "air", name: L("Aria", "Air"), usual: "dust", needs: ["air", "airStations", "airYesterday", "records", "pollen", "normal"], sources: ["air"], view: (d, home) => around(home, 70),
  build(d, home) {
    if (!d.air?.active) return { marks: [], items: [], brief: "", empty: L("Nessun dato sull’aria.", "No air data.") };
    const level = (s) => (s.home == null || centre ? -1 : s.limits.findLastIndex((v) => s.home >= v)), all = Object.values(d.air.substances).map((s) => ({ s, level: level(s) })).filter((x) => x.level >= 0).sort((a, b) => b.level - a.level);
    const worst = all[0], tone = (v) => (v >= 4 ? "bad" : v >= 2 ? "mid" : "ok"), shown = worst ? worst.s : Object.values(d.air.substances)[0];
    const real = near([...list(d.airStations).filter((f) => now() - f.properties.ts < 30 * HOUR), ...list(d.airYesterday).filter((f) => now() - f.properties.ts < 3 * DAY)], home, d.wide ? 220 : 80), grade = (p) => (p.worst ? AIR[p.level] : L("nella norma", "as usual")), told = (p) => Object.entries(p.values).map(([k, [, v]]) => `${MEASURES[k][0]} ${number(v, v < 10 ? 1 : 0)}`).join(", ");
    const mark = (x) => ({ id: `air-${x.p.entity}`, at: x.at, shape: "dot", tone: x.p.peaks.length ? "bad" : tone(x.p.level), size: x.p.peaks.length ? 1.6 : 1.1, tag: x.d > 40 ? null : { code: x.p.name.split(/ - |,| v\.| via | loc\.| \(/)[0], who: "", move: L("aria ", "air ") + grade(x.p) }, title: x.p.name, detail: L(`Aria ${grade(x.p)}`, `Air ${grade(x.p)}`), rows: Object.entries(x.p.values).map(([k, [ts, v]]) => [MEASURES[k][0], `${number(v, v < 10 ? 1 : 0)} ${MEASURES[k][1]}${x.p.day ? "" : `, ${when(ts)}`}`]), note: x.p.day ? L(`Valori di ${day(x.p.ts)}: il Piemonte li pubblica il giorno dopo.`, `Values of ${day(x.p.ts)}: Piedmont publishes them the day after.`) : L("Misurato da Arpa Lombardia. Le polveri sono la media di un giorno.", "Measured by Arpa Lombardia. Dust is the mean of a day.") });
    const marks = real.map(mark), first = real[0], peak = real.find((x) => x.p.peaks.length), extra = [];
    if (peak) extra.push({ ...marks[real.indexOf(peak)], title: L(`Valore insolito a ${peak.p.name}`, `Unusual value at ${peak.p.name}`), detail: peak.p.peaks.map((k) => `${MEASURES[k][0]} ${number(peak.p.values[k][1])} ${MEASURES[k][1]}`).join(", ") });
    const live = real.find((x) => !x.p.day);
    for (const x of new Set([first, live].filter(Boolean))) extra.push({ ...marks[real.indexOf(x)], title: L(`${x.p.name}, ${x.d < 1 ? "meno di 1" : number(x.d)} km: ${grade(x.p)}`, `${x.p.name}, ${x.d < 1 ? "under 1" : number(x.d)} km: ${grade(x.p)}`), detail: `${told(x.p)}. ${x.p.day ? L(`Media di ${day(x.p.ts)}`, `Mean of ${day(x.p.ts)}`) : L(`Misurata ${when(x.p.ts)}`, `Measured ${when(x.p.ts)}`)}` });
    const dust = centre ? null : d.records?.dust, plants = centre ? [] : Object.entries(list(d.pollen)[0]?.properties.plants || {}).sort((a, b) => b[1].level - a[1].level);
    if (dust) extra.push({ tone: dust.over > dust.allowed ? "bad" : dust.over > dust.allowed * 0.7 ? "mid" : "ok", title: L(`Quest’anno ${count(dust.over, "giorno", "giorni")} oltre il limite di polveri`, `${count(dust.over, "day", "days")} above the dust limit this year`), detail: L(`${dust.name}: la legge ne ammette ${dust.allowed}`, `${dust.name}: the law allows ${dust.allowed}`) });
    if (plants.length) extra.push({ tone: plants[0][1].level === 3 ? "bad" : plants[0][1].level === 2 ? "mid" : "ok", title: L("Pollini nelle prossime 24 ore", "Pollen in the next 24 hours"), detail: upper(plants.map(([k, v]) => `${PLANTS[k].toLowerCase()} ${AMOUNT[v.level]}`).join(", ")) });
    return { marks, items: [...extra, ...all.map((x) => ({ tone: tone(x.level), title: L(`${x.s.name.replace("Ozone", "Ozono")} a casa, stima: ${AIR[x.level]}`, `${x.s.name} at home, estimate: ${AIR[x.level]}`), detail: `${number(x.s.home, 0)} ${x.s.unit}` }))], brief: worst ? AIR[worst.level] : "",
      picture: { frames: [{ ts: d.air.ts, url: shown.url }], corners: d.air.corners, opacity: 0.45 }, empty: centre ? L("Il valore esatto c’è solo per casa: qui guarda i colori della mappa.", "The exact value is for home only: here look at the colours of the map.") : L("Nessun valore per casa.", "No value for home."),
      legend: AIR.map((name, i) => [["#50C8BE", "#6EC878", "#EBD750", "#F5785A", "#BE3250", "#823C96"][i], name]),
      more: L(`I colori della mappa sono la stima del modello europeo delle ${clock(d.air.ts)}, per ${shown.name}. I punti sono centraline vere: in Lombardia i valori sono di oggi, in Piemonte di ieri.`, `The colours of the map are the estimate of the European model for ${clock(d.air.ts)}, for ${shown.name}. The dots are real stations: those of Lombardy tell today, those of Piedmont yesterday.`),
      news: peak ? { rank: 4, tone: "bad", text: L(`Aria: valore insolito a ${peak.p.name}`, `Air: unusual value at ${peak.p.name}`) } : worst ? { rank: worst.level >= 4 ? 3 : worst.level === 3 ? 2 : 0, tone: tone(worst.level), text: L(`Qualità dell’aria ${AIR[worst.level]}`, `Air quality ${AIR[worst.level]}`) } : null };
  },
};

const WHY = { listed: [L("In un elenco di sanzioni o flotta ombra", "On a sanctions or shadow fleet list"), "bad"], military: [L("Nave militare", "Military ship"), "theme"], authority: [L("Guardia costiera o soccorso", "Coast guard or rescue"), "theme"],
  works: [L("Lavori in mare o dragaggio", "Dredging or underwater works"), "mid"], slow: [L("Quasi ferma, lontano dai porti", "Barely moving, away from ports"), "mid"], traffic: [L("In navigazione", "Under way"), "theme"] };
const ship = (x) => ({ id: `ship-${x.p.entity}`, at: x.at, shape: x.p.still ? "dot" : "ship", turn: x.p.cog || 0, tone: x.p.why === "traffic" ? "theme" : WHY[x.p.why]?.[1] || "theme", size: x.p.why === "traffic" ? (x.p.still ? 0.5 : 0.8) : 1.2, tag: x.p.why === "traffic" ? null : { code: x.p.name || L("Senza nome", "No name"), who: WHY[x.p.why]?.[0] || "" },
  title: x.p.name || L("Nave senza nome", "Unnamed ship"), detail: x.p.why === "traffic" && x.p.still ? L("Ferma", "Stopped") : WHY[x.p.why]?.[0], rows: [[L("Vista", "Seen"), when(x.p.ts)]], ship: x.p.entity });
const afloat = (d, home) => { const box = sea(d, home); return near(list(d.ships).filter((f) => now() - f.properties.ts < HOUR), home, 700).filter((x) => inside(box, x.at)); };
const traffic = {
  id: "ships", name: L("Tutte le navi", "All ships"), usual: "ships", needs: ["ships", "normal"], sources: ["openwaters_ais"], view: sea,
  build(d, home) {
    const all = afloat(d, home), going = all.filter((x) => !x.p.still);
    return { marks: all.map(ship), items: [], brief: L(`${number(all.length)} in vista`, `${number(all.length)} in view`), empty: all.length ? L(`${count(going.length, "nave", "navi")} in navigazione, ${number(all.length - going.length)} ferme. Tocca una nave per sapere chi è e dove va.`, `${count(going.length, "ship", "ships")} under way, ${number(all.length - going.length)} stopped. Tap a ship to see where it is going.`) : L("Nessuna nave con posizione recente.", "No ship with a recent position."),
      news: all.length ? { rank: 0, text: L(`${number(all.length)} navi nel mare più vicino`, `${number(all.length)} ships in the nearest sea`) } : null };
  },
};
const watched = {
  id: "watch", name: L("Da tenere d’occhio", "Worth watching"), replay: true, needs: ["ships"], sources: ["openwaters_ais"], view: sea,
  build(d, home) {
    const order = ["listed", "slow", "works", "military", "authority"], all = afloat(d, home).filter((x) => x.p.why !== "traffic").sort((a, b) => order.indexOf(a.p.why) - order.indexOf(b.p.why)), listed = all.filter((x) => x.p.why === "listed");
    return { marks: all.map(ship), items: all.slice(0, 6).map(ship), brief: all.length ? count(all.length, L("nave", "ship"), L("navi", "ships")) : L("nessuna", "none"), empty: L("Nessuna nave particolare in vista.", "No notable ship in view."),
      news: listed.length ? { rank: 1, tone: "mid", text: L("Una nave sotto sanzioni in vista", "A sanctioned ship in view") } : null };
  },
};
const cables = {
  id: "cables", name: L("Cavi sottomarini", "Undersea cables"), needs: ["infrastructure", "ships"], sources: ["infrastructure"], view: sea,
  build(d, home) {
    const box = sea(d, home), wide = [[box[0][0] - 0.3, box[0][1] - 0.3], [box[1][0] + 0.3, box[1][1] + 0.3]], all = list(d.infrastructure).filter((f) => ["cable", "surveyed", "pipeline"].includes(f.properties.kind) && f.geometry.type === "MultiLineString" && f.geometry.coordinates.some((l) => l.some((p) => inside(wide, p))));
    const name = (f) => f.properties.name, net = [...new Set(all.filter((f) => f.properties.kind === "cable").map(name))], ends = near(list(d.infrastructure).filter((f) => f.properties.kind === "landing"), home, 700).filter((x) => inside(wide, x.at));
    return { lines: all.map((f) => ({ type: "Feature", geometry: f.geometry, properties: { tone: f.properties.kind === "pipeline" ? "quiet" : "theme" } })), marks: ends.map((x) => ({ id: `end-${x.p.id}`, at: x.at, shape: "dot", tone: "theme", size: 0.9, label: region(x.p.name.split(",")[0]), title: region(x.p.name.split(",")[0]), detail: L("Punto di approdo di un cavo Internet", "An Internet cable comes ashore here") })),
      items: net.length ? [{ tone: "theme", title: L(`${count(net.length, "cavo", "cavi")} Internet`, `${count(net.length, "Internet cable", "Internet cables")}`), detail: `${net.join(", ")}` }, ...ends.slice(0, 5).map((x) => ({ id: `end-${x.p.id}`, at: x.at, tone: "theme", title: region(x.p.name.split(",")[0]), detail: `${L("Punto di approdo", "Landing point")}, ${away(x.d)}` }))] : [], brief: net.length ? count(net.length, L("cavo", "cable"), L("cavi", "cables")) : L("nessuno", "none"), more: L("I percorsi sono indicativi: quelli esatti non sono pubblici.", "Routes are rough: the exact ones are not public."), empty: L("Nessun cavo noto qui.", "No known cable here.") };
  },
};
const SUBJECT = { firing: [L("Esercitazioni e tiri", "Firing and exercises"), "bad"], cable: [L("Lavori su cavi", "Work on cables"), "mid"], drilling: [L("Piattaforme e perforazioni", "Platforms and drilling"), "theme"], survey: [L("Rilievi e boe", "Surveys and buoys"), "theme"], danger: [L("Pericolo in mare", "Danger at sea"), "bad"], other: [L("Avviso", "Warning"), "mid"] };
const SEAS = { "Black Sea": "Mar Nero", "Black Sea Northwestern Part": "Mar Nero nord-occidentale", "Central Mediterranean Sea": "Mediterraneo centrale", "Eastern Mediterranean Sea": "Mediterraneo orientale", "Western Mediterranean Sea": "Mediterraneo occidentale", "Mediterranean Sea": "Mediterraneo", "South Ionian Sea": "Ionio meridionale", "Ionian Sea": "Mar Ionio", "Tyrrhenian Sea": "Mar Tirreno", "Ligurian Sea": "Mar Ligure", "Adriatic Sea": "Mare Adriatico", "Aegean Sea": "Mar Egeo", "Sicily Strait": "Stretto di Sicilia", "Sardinia Sea": "Mare di Sardegna", "Alboran Sea": "Mare di Alborán" };
const PAPERS = { "War risk area": "zona a rischio di guerra", "Mines area": "zona minata", "Oceanographic works": "lavori oceanografici", "Entry and exit from ukrainian ports": "entrata e uscita dai porti ucraini", "Seismic survey": "rilievo sismico", "Scientific instruments": "strumenti scientifici", "Rocket launching": "lancio di razzi", "Missile firing": "lancio di missili", "Lights": "fari e luci" };
const notices = {
  id: "notices", name: L("Avvisi ai naviganti", "Warnings to ships"), needs: ["navarea"], sources: ["navarea"], view: () => [[-6, 31], [40, 47]],
  build(d, home) {
    const all = near(list(d.navarea), home, 4000).map((x) => ({ ...x, what: SUBJECT[x.p.what] || SUBJECT.other })), marks = all.map((x) => ({ id: `nav-${x.p.entity}`, at: x.at, shape: "square", tone: x.what[1], size: 1, tag: { code: x.p.what === "other" && x.p.name ? upper(ITALIAN && PAPERS[x.p.name] || x.p.name) : x.what[0], who: ITALIAN && SEAS[x.p.sea] || x.p.sea }, title: x.p.what === "other" && x.p.name ? `${x.what[0]}: ${ITALIAN && PAPERS[x.p.name] || x.p.name}` : x.what[0], detail: `${ITALIAN && SEAS[x.p.sea] || x.p.sea}, ${away(x.d)}`, rows: [[L("Emesso", "Issued"), day(x.p.ts)]], note: x.p.text }));
    return { marks, shade: all.filter((x) => x.p.ring).map((x) => polygon(x.p.ring, x.what[1])), items: marks.slice(0, 7), brief: all.length ? count(all.length, L("in vigore", "in force"), L("in vigore", "in force")) : L("nessuno", "none"), empty: L("Nessun avviso con una posizione.", "No warning with a position."), more: L("Bollettino del Mediterraneo e del Mar Nero. Non usarlo per navigare.", "Bulletin of the Mediterranean and Black Sea. Not for navigation.") };
  },
};
const harbour = {
  id: "harbour", name: L("Il porto dal vivo", "The harbour live"), needs: ["webcams", "ships"], sources: ["webcams"], view: sea,
  build(d, home) {
    const box = sea(d, home), marks = near(list(d.webcams), home, 700).filter((x) => about(x, "port", "beach", "coast", "island", "bay") && inside(box, x.at)).map((x) => camera(x));
    return { marks, items: marks.slice(0, 6), brief: marks.length ? "webcam" : L("nessuna webcam", "no webcam"), empty: L("Nessuna webcam sulla costa tra quelle attive.", "No coastal webcam among the active ones.") };
  },
};

const sirens = {
  id: "sirens", name: L("Allarmi aerei", "Air alerts"), replay: true, usual: "sirens", needs: ["sirens", "ukraine", "normal"], sources: ["sirens"], view: () => [[21, 44], [41, 53]],
  build(d) {
    const on = list(d.sirens).map((f) => ({ f, p: f.properties })).filter((x) => now() - x.p.ts < 1800), fresh = on.filter((x) => !x.p.always).sort((a, b) => b.p.since - a.p.since), codes = new Map(on.map((x) => [x.p.entity, x.p]));
    return { marks: on.map((x) => ({ id: `siren-${x.p.entity}`, at: spot(x.f), shape: "dot", tone: x.p.always ? "quiet" : "bad", size: 0.6, label: region(x.p.name), title: region(x.p.name), detail: x.p.always ? L("Allarme permanente, vicino al fronte", "Permanent alert, near the front") : x.p.whole ? L("Allarme aereo in tutta la regione", "Air alert in the whole region") : L("Allarme aereo in parte della regione", "Air alert in part of the region"), rows: x.p.since ? [[L("Iniziato", "Started"), when(x.p.since)]] : [] })),
      shade: list(d.ukraine).filter((f) => codes.has(f.properties.code)).map((f) => ({ ...f, properties: { tone: codes.get(f.properties.code).always ? "quiet" : "bad" } })),
      items: fresh.slice(0, 6).map((x) => ({ tone: "bad", at: spot(x.f), id: `siren-${x.p.entity}`, title: region(x.p.name), detail: x.p.since ? from(x.p.since) : "" })), brief: fresh.length ? count(fresh.length, L("regione", "region"), L("regioni", "regions")) : L("nessuno nuovo", "none new"),
      more: fresh.length > 6 ? L(`E altre ${fresh.length - 6} regioni ucraine.`, `And ${fresh.length - 6} more regions of Ukraine.`) : "", empty: d.sirens ? L("In Ucraina ora non suona nessun allarme, a parte quelli permanenti nelle zone occupate.", "No alert is sounding in Ukraine now, apart from the permanent ones in the occupied areas.") : L("Lo stato degli allarmi non è noto.", "The state of the alerts is not known."),
      news: fresh.length ? { rank: 1, tone: "bad", text: L(`Allarmi aerei in ${count(fresh.length, "regione ucraina", "regioni ucraine")}`, `Air alerts in ${count(fresh.length, "region", "regions")} of Ukraine`) } : { rank: 0, text: L("Nessun nuovo allarme aereo in Ucraina", "No new air alert in Ukraine") } };
  },
};
const airspace = {
  id: "airspace", name: L("Spazi aerei a rischio", "Skies to avoid"), needs: ["airspace"], sources: ["easa_airspace"], view: () => [[-12, 22], [62, 62]],
  build(d) {
    const marks = list(d.airspace).map((f) => ({ id: `sky-${f.properties.entity}`, at: spot(f), shape: "ring", tone: "bad", size: 1.5, label: airspaceOf(f), title: airspaceOf(f), detail: f.properties.until ? L(`In vigore fino al ${longDay(f.properties.until)}`, `In force until ${longDay(f.properties.until)}`) : "", rows: f.properties.until ? [[L("Fino al", "Until"), day(Date.parse(f.properties.until) / 1000)]] : [], link: f.properties.url }));
    return { marks, items: marks.slice(0, 8), brief: L(`${marks.length} avvisi`, `${marks.length} warnings`), empty: L("Nessun avviso in vigore.", "No warning in force."), more: L("L’agenzia europea per la sicurezza aerea sconsiglia di volare in questi Paesi.", "The European agency for air safety advises against flying over these countries.") + (marks.length > 8 ? L(" Gli altri sono sulla mappa.", " The others are on the map.") : "") };
  },
};
// ---- the Internet: this house, the area, the operator, the service, or everybody? ----
const one = (doc) => list(doc)[0]?.properties;
const nets = (d, scope) => list(d.networks).map((f) => ({ f, p: f.properties, at: spot(f) })).filter((x) => x.p.scope === scope && now() - x.p.ts < 3 * HOUR);
const probes = (d, home, radius) => near(list(d.atlas), home, radius);
const gone = (x) => !x.p.on && now() - x.p.since < 1800;
const minutes = (n) => (n < 90 ? count(Math.round(n), L("minuto", "minute"), L("minuti", "minutes")) : `${number(n / 60, 1)} ${L("ore", "hours")}`);
const LOW = [L("nella norma", "as usual"), L("in calo", "below the usual"), L("in forte calo", "far below the usual")];
const wide = (d, home) => { const all = probes(d, home, 60), off = all.filter(gone); return off.length >= 3 && off.length >= 0.3 * all.length; };
const line = {
  id: "line", name: L("La nostra connessione", "Our line"), usual: "answer", needs: ["line", "atlas", "networks", "normal"], sources: ["home_line"], reach: 5, view: (d, home) => around(home, 45),
  build(d, home) {
    const p = one(d.line);
    if (!p || now() - p.ts > 600) return { marks: [], items: [], brief: L("nessun dato", "no readings"), empty: L("La misura della connessione non è aggiornata.", "The line is not being measured.") };
    const sure = probes(d, home, 60).filter((x) => x.p.on && now() - x.p.ts < HOUR).length >= 3; // without probes nothing can be said of the area
    const items = [], area = wide(d, home), low = nets(d, "asn").filter((x) => x.p.level), sites = Object.entries(p.sites?.ms || {}), silent = sites.filter(([, ms]) => ms == null).map(([name]) => name);
    if (!p.up) items.push({ tone: "bad", title: L("La connessione di casa non funziona", "The line of the house is down"), detail: L(`${from(p.since || p.ts)}. Chainhome si apre lo stesso perché è in casa, ma gli altri dati sono di prima.`, `${from(p.since || p.ts)}. Chainhome still opens because it is in the house, but the other data are older.`) });
    else {
      items.push({ tone: "ok", title: L("La connessione di casa funziona", "The line of the house works"), detail: L(`Tempo di risposta ${number(p.ms)} ms, ${when(p.ts)}`, `Answer in ${number(p.ms)} milliseconds, ${when(p.ts)}`) });
      if (area) items.push({ tone: "bad", title: L("Ma in zona ci sono molte disconnessioni", "But many go down around here"), detail: L("Diverse sonde si sono scollegate insieme nell’ultima mezz’ora.", "Several probes went off together in the last half hour.") });
      if (low.length) items.push({ tone: "mid", title: L(`Operatori con problemi: ${low.map((x) => x.p.name).join(", ")}`, `Operators below the usual: ${low.map((x) => x.p.name).join(", ")}`), detail: L("Una parte delle loro reti non risponde: chi li usa può avere problemi.", "Their customers may have trouble.") });
    }
    if (p.watched_minutes > 5) items.push({ tone: p.down_minutes > 10 ? "mid" : "ok", title: p.down_minutes ? L(`Ferma per ${minutes(p.down_minutes)} nelle ultime 24 ore`, `Down for ${minutes(p.down_minutes)} in the last 24 hours`) : L("Nessuna interruzione", "No interruption"), detail: p.watched_minutes < 1400 ? L(`Misurata da ${minutes(p.watched_minutes)}`, `Measured for ${minutes(p.watched_minutes)}`) : p.down_minutes ? L("Durata totale delle interruzioni", "All interruptions together") : L("Nelle ultime 24 ore", "In the last 24 hours") });
    if (p.up && sites.length) items.push({ tone: silent.length ? "mid" : "ok", title: silent.length ? L(`Da casa non rispondono: ${silent.join(", ")}`, `No answer from: ${silent.join(", ")}`) : L("I siti più usati rispondono", "The most used sites answer"), detail: silent.length ? L("Gli altri siti provati rispondono: il guasto è probabilmente loro.", "The other sites answer, so the fault is probably theirs.") : sites.map(([name]) => name).join(", ") });
    return { marks: [{ id: "line-home", at: home, shape: "house", tone: p.up ? "ok" : "bad", size: 1.4, label: L("Casa", "Home"), title: items[0].title, detail: items[0].detail }], items, brief: p.up ? L("funziona", "working") : L("ferma", "down"),
      news: !p.up ? { rank: 6, tone: "bad", text: L("La connessione Internet di casa non funziona", "The Internet line of the house is down") } : area ? { rank: 4, tone: "bad", text: L("Internet: guasto in zona", "Internet: fault in the area") } : low.length ? { rank: 3, tone: "mid", text: L(`${low[0].p.name}: rete in calo`, `${low[0].p.name}: network below the usual`) } : { rank: 0, text: sure ? L("Internet funziona, qui e in zona", "Internet works, here and around") : L("La connessione di casa funziona", "The line of the house works") } };
  },
};
const aroundUs = {
  id: "area", name: L("Qui intorno", "Around here"), needs: ["atlas", "networks"], sources: ["atlas", "networks"], view: (d, home) => around(home, 65),
  build(d, home) {
    const all = probes(d, home, 300), close = all.filter((x) => x.d <= 60), off = close.filter(gone), on = close.filter((x) => x.p.on), rtt = on.map((x) => x.p.rtt).filter(Boolean).sort((a, b) => a - b);
    const marks = all.map((x) => ({ id: `probe-${x.p.entity}`, at: x.at, shape: "dot", tone: x.p.on ? (x.p.lost ? "mid" : "ok") : gone(x) ? "bad" : "quiet", size: x.p.anchor ? 1.1 : 0.75, title: x.p.operator ? L(`Sonda su rete ${x.p.operator}`, `Probe on ${x.p.operator}`) : L("Sonda di misura", "Measuring probe"),
      detail: x.p.on ? L("Attiva e collegata", "On and connected") : L(`Scollegata, ${when(x.p.since)}`, `Disconnected, ${when(x.p.since)}`), rows: [[L("Distanza", "Distance"), away(x.d)], [L("Risposta", "Answer"), x.p.rtt ? `${number(x.p.rtt)} ms` : null], [L("Rete", "Network"), `AS${x.p.asn}`]].filter((r) => r[1]), note: L("Un piccolo apparecchio in una casa o in un ufficio, che misura la rete per tutti. La posizione è approssimata.", "A small device in a house or an office that measures the network for everybody. Its place is approximate.") }));
    const provinces = near(list(d.networks).filter((f) => f.properties.scope === "region" && now() - f.properties.ts < 3 * HOUR), home, 90), low = provinces.filter((x) => x.p.level);
    marks.push(...provinces.map((x) => ({ id: `net-${x.p.entity}`, at: x.at, shape: "ring", tone: ["ok", "mid", "bad"][x.p.level], size: 1.5, label: x.p.name, title: L(`Reti in provincia di ${x.p.name}`, `Networks around ${x.p.name}`), detail: upper(LOW[x.p.level]), rows: share(x.p) })));
    const items = [];
    if (close.length) items.push({ tone: off.length >= 3 ? "bad" : "ok", title: L(`${on.length} sonde collegate su ${close.length}`, `${on.length} of ${close.length} probes connected`), detail: off.length ? L(`${off.length} si sono scollegate nell’ultima mezz’ora`, `${off.length} went off in the last half hour`) : L("Entro 60 km, nessuna caduta nell’ultima mezz’ora", "Within 60 km, none went off in the last half hour") });
    if (rtt.length) items.push({ tone: "theme", title: L(`Tempo di risposta tipico: ${number(rtt[Math.floor(rtt.length / 2)])} ms`, `Typical answer: ${number(rtt[Math.floor(rtt.length / 2)])} ms`), detail: L("Verso due server centrali di Internet", "To two central servers of the Internet") });
    if (provinces.length) items.push(low.length ? { tone: "mid", title: L(`Reti in calo: ${low.map((x) => x.p.name).join(", ")}`, `Below the usual: ${low.map((x) => x.p.name).join(", ")}`), detail: L("Sono raggiungibili meno reti di ieri", "Fewer networks answer than the day before") } : { tone: "ok", title: L("Province nella norma", "Provinces as usual"), detail: provinces.map((x) => x.p.name).join(", ") });
    return { marks, items, brief: off.length >= 3 || low.length ? L("qualche problema", "some trouble") : close.length || provinces.length ? L("nella norma", "as usual") : L("nessuna sonda", "no probe"), empty: L("Nessuna sonda qui intorno.", "No probe around here.") };
  },
};
// What Cloudflare Radar tells, if there is a token: "what" is outage, anomaly, hijack or leak.
const radar = (d) => list(d.cloudflare).map((f) => ({ f, p: f.properties, at: spot(f) })).filter((x) => x.p.ts <= now()).sort((a, b) => b.p.ongoing - a.p.ongoing || b.p.ts - a.p.ts);
const CAUSE = { CABLE_CUT: L("cavo tranciato", "cable cut"), POWER_OUTAGE: L("mancanza di corrente", "power outage"), GOVERNMENT_DIRECTED: L("blocco deciso dal governo", "ordered by the government"), WEATHER: L("maltempo", "weather"), TECHNICAL_PROBLEM: L("guasto tecnico", "technical problem"), TECHNICAL_PROBLEMS: L("guasto tecnico", "technical problem"), MILITARY_ACTION: L("azione militare", "military action"), CYBERATTACK: L("attacco informatico", "cyberattack"), MAINTENANCE: L("manutenzione", "maintenance"), FIRE: L("incendio", "fire"), EARTHQUAKE: L("terremoto", "earthquake"), UNKNOWN: L("causa non nota", "cause not known") };
const cause = (code) => CAUSE[code] || (code || "").toLowerCase().replaceAll("_", " ");
const share = (p) => [["bgp", L("Reti visibili", "Networks announced")], ["ping-slash24", L("Reti raggiungibili", "Networks answering")]].filter(([k]) => p.methods?.[k]).map(([k, name]) => [name, L(`${number(p.methods[k].share * 100)}% del solito`, `${number(p.methods[k].share * 100)}% of the usual`)]);
// What a report means for who uses the Internet: the names of the faults say little by themselves.
const reported = (x) => {
  const p = x.p, sureness = p.verified ? L("Verificato da Cloudflare", "Verified by Cloudflare") : L("Rilevato in automatico, non ancora verificato", "Detected automatically, not verified yet");
  if (p.what === "hijack") { const strong = p.confidence >= 8; return { tone: strong ? "mid" : "quiet", title: L(`${p.by} annuncia indirizzi di ${p.victims}`, `${p.by} announces addresses of ${p.victims}`), detail: `${strong ? L("Indizi forti di un errore o di un attacco: una parte del traffico può finire nel posto sbagliato", "Strong signs of a mistake or an attack: part of the traffic may end in the wrong place") : L("Di solito è un accordo tra aziende o un errore breve. Nessun effetto atteso su chi naviga", "Usually an agreement between companies or a short mistake. No effect expected for users")}. ${upper(when(p.ts))}` }; }
  if (p.what === "leak") return { tone: "quiet", title: L(`Giro più lungo per una parte del traffico`, "A longer way for part of the traffic"), detail: `${L(`Per un errore di ${p.by}. Può rallentare qualche sito, non toglie la connessione`, `By a mistake of ${p.by}. Some sites may slow down, the connection stays`)}. ${upper(when(p.ts))}` };
  return { tone: "mid", title: L(`${p.name}: meno traffico del solito`, `${p.name}: less traffic than usual`), detail: `${L("Una parte dei clienti potrebbe essere senza Internet", "Some customers may be without Internet")}. ${sureness}, ${when(p.ts)}` };
};
const operators = {
  id: "operators", name: L("Operatori", "Operators"), needs: ["networks", "atlas", "exchanges", "cloudflare"], sources: ["networks", "exchanges"], italian: true, view: () => [[6.5, 37], [18.6, 47.2]],
  build(d, home) {
    const all = nets(d, "asn").sort((a, b) => b.p.level - a.p.level || a.p.name.localeCompare(b.p.name)), low = all.filter((x) => x.p.level), hubs = near(list(d.exchanges), home, 2000), weak = hubs.filter((x) => x.p.low), state = (x) => [L("regolare", "regular"), L("in calo", "below usual"), L("forte calo", "far below")][x.p.level];
    const odd = radar(d).filter((x) => x.p.followed || (x.p.what === "anomaly" && x.p.network)), drops = odd.filter((x) => x.p.what === "anomaly"), others = odd.filter((x) => x.p.what !== "anomaly"), names = (rows) => rows.map((x) => x.p.name).join(", ");
    // First the answer, then what may matter, last what is only for the record.
    const items = [];
    if (low.length) items.push({ tone: low.some((x) => x.p.level > 1) ? "bad" : "mid", title: L(`${names(low)}: rete in calo`, `${names(low)}: network below usual`), detail: L("Da fuori rispondono meno indirizzi di ieri: i clienti possono avere problemi", "Fewer addresses answer than yesterday: customers may have trouble") });
    else if (all.length) items.push({ tone: "ok", title: L("Tutti gli operatori funzionano", "All the operators work"), detail: L(`${names(all)}: le reti rispondono come ieri`, `${names(all)}: the networks answer as yesterday`) });
    items.push(...drops.slice(0, 3).map(reported));
    if (weak.length) items.push({ tone: "bad", title: L("Traffico crollato in un nodo di interscambio", "Traffic collapsed at an exchange"), detail: `${weak.map((x) => x.p.city).join(", ")}. ${L("Può rallentare molti siti in tutta Italia", "Many sites may slow down all over Italy")}` });
    items.push(...others.slice(0, 3).map(reported));
    const marks = hubs.map((x) => ({ id: `hub-${x.p.entity}`, at: x.at, shape: "square", tone: x.p.low ? "bad" : "theme", size: 1.4, label: x.p.city, title: L(`Nodo di interscambio di ${x.p.city}`, `Exchange in ${x.p.city}`), detail: x.p.low ? L("Traffico crollato rispetto a ieri", "Traffic far below yesterday") : L("Traffico regolare", "Regular traffic"),
      rows: [[L("Adesso", "Now"), `${number(x.p.gbps)} Gb/s`], [L("Ieri a quest’ora", "Yesterday"), x.p.yesterday ? `${number(x.p.yesterday)} Gb/s` : null], [L("Massimo del giorno", "Peak of the day"), `${number(x.p.peak)} Gb/s`]].filter((r) => r[1]), note: L(`${x.p.name}: qui le reti italiane si scambiano il traffico. Un crollo vorrebbe dire un guasto grande.`, `${x.p.name}: Italian networks exchange traffic here. A collapse would mean a large fault.`) }));
    const seen = (x) => { const m = x.p.methods?.["ping-slash24"] || x.p.methods?.bgp; return m ? `${number(m.share * 100)}%` : "–"; }, here = (x) => { const mine = list(d.atlas).filter((f) => f.properties.operator === x.p.name), on = mine.filter((f) => f.properties.on).length; return mine.length ? L(`${on} su ${mine.length}`, `${on} of ${mine.length}`) : "–"; }, colour = (n) => ["#3fa66b", "#e8b93c", "#e0524d"][n];
    const charts = [
      table({ title: L("Operatori adesso", "Operators now"), note: L("Risposta: quanti indirizzi rispondono da fuori, 100% è come ieri. Sonde: quelle accese in zona.", "Answer: how many addresses answer from outside, 100% is as yesterday. Probes: those on in the area."), heads: [L("Operatore", "Operator"), L("Stato", "State"), L("Risposta", "Answer"), L("Sonde", "Probes")], rows: all.map((x) => [{ text: x.p.name, colour: colour(x.p.level), strong: true }, x.p.level && x.p.since ? `${state(x)}, ${from(x.p.since).toLowerCase()}` : state(x), seen(x), here(x)]) }),
      table({ title: L("Nodi di interscambio", "Exchanges"), note: L("Dove le reti italiane si passano il traffico, in Gb/s", "Where Italian networks hand traffic over, in Gb/s"), heads: [L("Città", "City"), L("Adesso", "Now"), L("Ieri", "Yesterday")], rows: hubs.map((x) => [{ text: x.p.city, colour: colour(x.p.low ? 2 : 0), strong: true }, number(x.p.gbps), x.p.yesterday ? number(x.p.yesterday) : "–"]) })];
    return { marks, items, charts, brief: low.length || drops.length ? L(`${low.length || drops.length} in calo`, `${low.length || drops.length} below usual`) : all.length ? L("tutti regolari", "all regular") : L("nessun dato", "no data"), empty: L("Nessun dato recente.", "No recent reading."), more: L("Un guasto piccolo può non vedersi: qui si guarda la rete intera di ogni operatore. In grigio le segnalazioni che non dovrebbero toccare chi naviga.", "A small fault may not show: this looks at the whole network of each operator. In grey the reports that should not touch users.") };
  },
};
const services_ = {
  id: "online", name: L("Servizi", "Services"), needs: ["online", "line", "services7", "line24"], sources: ["services"], view: () => EUROPE,
  build(d) {
    const word = [L("Nessun guasto segnalato", "No fault reported"), L("Problema minore", "Minor problem"), L("Guasto", "Fault"), L("Guasto grave", "Serious fault")], all = list(d.online).map((f) => f.properties).sort((a, b) => b.level - a.level), bad = all.filter((p) => p.level), fine = all.filter((p) => !p.level);
    const items = bad.map((p) => ({ tone: p.level > 1 ? "bad" : "mid", title: p.name, detail: `${word[p.level]}${p.text ? `: ${p.text}` : ""}` }));
    if (fine.length) items.push({ tone: "ok", title: word[0], detail: fine.map((p) => p.name).join(", ") });
    const serious = bad.filter((p) => p.level > 1), past = d.services7?.series || {}, ms = list(d.line)[0]?.properties.sites?.ms || {}, answers = Object.entries(ms).sort((a, b) => (b[1] ?? 1e6) - (a[1] ?? 1e6));
    const charts = centre ? [] : [
      statusStrip({ title: L("Gli ultimi sette giorni", "The last seven days"), note: L("Ogni casella dura 6 ore e prende il colore del momento peggiore. Passaci sopra per leggere l’ora.", "Each cell lasts 6 hours and takes the colour of its worst moment. Point at it to read the hour."), today: L("oggi", "today"), locale: LOCALE, days: 7, now: now(), rows: all.map((p) => ({ name: p.name, values: past[`level/${p.name}`] || [] })), names: [L("regolare", "fine"), L("problema minore", "minor problem"), L("guasto", "fault"), L("guasto grave", "serious fault")], none: L("nessun dato", "no data"), stamp: (from, to) => `${day(from)}, ${L("dalle", "from")} ${clock(from)} ${L("alle", "to")} ${clock(to)}` }),
      bars({ title: L("Quanto ci mettono a rispondere, da casa", "How long they take to answer, from home"), note: L("In millisecondi: sotto 100 non te ne accorgi", "In milliseconds: below 100 nobody notices"), rows: answers.map(([name, v]) => ({ name, value: v ?? 0, text: v == null ? L("muto", "silent") : `${number(v)} ms`, colour: v == null ? "#e0524d" : v > 200 ? AMBER : GREEN })) }),
      lineChart({ title: L("La nostra linea nelle ultime 24 ore, in millisecondi", "Our line in the last 24 hours, in milliseconds"), lines: [{ name: L("Risposta", "Answer"), colour: BLUE, values: d.line24?.series?.ms || [] }], say: (v) => number(v), stamp: clock }),
      table({ title: L("Problemi in corso", "Problems now"), heads: [L("Servizio", "Service"), L("Che cosa dice", "What it says"), L("Da", "Since")], rows: bad.map((p) => [{ text: p.name, colour: p.level > 1 ? "#e0524d" : "#e8b93c", strong: true }, p.text || word[p.level], p.since ? when(p.since) : ""]) })];
    return { marks: [], items, charts, wide: true, brief: serious.length ? count(serious.length, L("guasto", "fault"), L("guasti", "faults")) : bad.length ? L("problemi minori", "minor problems") : L("tutto regolare", "fine"), empty: L("Nessuna pagina di stato risponde.", "No status page answers."), more: L("Lo dicono i servizi stessi, spesso in ritardo. WhatsApp e Netflix non hanno una pagina di stato leggibile.", "This is what the services say, often late. WhatsApp and Netflix have no status page that can be read."),
      news: serious.length ? { rank: 3, tone: "bad", text: L(`${serious[0].name}: guasto segnalato`, `${serious[0].name} reports a fault`) } : null };
  },
};
const internet = {
  id: "internet", name: L("Nel mondo", "In the world"), replay: true, needs: ["events", "blocked", "cloudflare"], sources: ["ioda", "blocked", "cf_radar"], view: () => EUROPE,
  build(d) {
    const best = new Map();
    for (const f of events(d.events, "internet_outage").filter((x) => x.properties.source !== "cf_radar")) { const p = f.properties, old = best.get(p.country); if (now() - p.ts < DAY && f.geometry && (!old || p.ongoing > old.properties.ongoing || p.ts > old.properties.ts)) best.set(p.country, f); }
    const marks = [...best.values()].sort((a, b) => b.properties.ongoing - a.properties.ongoing || b.properties.ts - a.properties.ts).map((f) => ({ id: `net-${f.properties.country}`, at: spot(f), shape: "ring", tone: f.properties.ongoing ? "bad" : "mid", size: 1.4, label: country(f.properties.country), title: country(f.properties.country),
      detail: f.properties.ongoing ? L("Calo della rete in corso", "Network drop under way") : L("Calo della rete, ora rientrato", "Network drop, now over"), rows: [[L("Iniziato", "Started"), when(f.properties.ts)]] }));
    // An outage confirmed by people says more than a drop seen by a machine.
    const known = radar(d).filter((x) => x.p.what === "outage"), sure = new Set(known.map((x) => x.p.country));
    const confirmed = known.map((x) => ({ id: `cf-${x.p.entity}`, at: x.at, shape: "ring", tone: x.p.ongoing ? "bad" : "mid", size: 1.7, label: country(x.p.country), title: `${country(x.p.country)}: ${cause(x.p.cause)}`, detail: `${x.p.ongoing ? L("In corso", "Under way") : L("Rientrato", "Over")}. ${x.p.nationwide ? L("Tutto il Paese", "The whole country") : x.p.scope || (x.p.networks || []).join(", ") || L("Solo alcune reti", "Some networks only")}, ${from(x.p.ts).toLowerCase()}`, note: L("Confermato da Cloudflare Radar. Il punto indica solo il Paese.", "Confirmed by Cloudflare Radar. The mark shows only the country."), link: x.p.url }));
    const walls = list(d.blocked).map((f) => ({ id: `wall-${f.properties.country}`, at: spot(f), shape: "square", tone: "mid", size: 1.2, label: best.has(f.properties.country) ? "" : country(f.properties.country), title: country(f.properties.country), detail: L(`Spesso bloccate qui: ${f.properties.apps.join(", ")}`, `Usually not working here: ${f.properties.apps.join(", ")}`), note: L("Più di metà delle prove fatte da volontari negli ultimi giorni è fallita.", "More than half of the tests by volunteers in the last days failed.") }));
    const seen = marks.filter((m) => !sure.has(m.id.slice(4))), live = [...confirmed.filter((m) => m.tone === "bad"), ...seen.filter((m) => m.tone === "bad")];
    return { marks: [...confirmed, ...seen, ...walls], items: [...confirmed.slice(0, 5), ...seen.slice(0, 4), ...walls], brief: live.length ? L(`${live.length} in corso`, `${live.length} under way`) : walls.length ? L(`${walls.length} Paesi con blocchi`, `${walls.length} countries with blocks`) : L("regolare", "normal"), empty: L("Nessun calo segnalato nell’ultimo giorno.", "No drop reported in the last day."), more: marks.length ? L("Un calo visto da fuori non vuol dire che Internet sia fermo in tutto il Paese.", "A drop seen from outside does not mean the whole country is offline.") : "",
      news: live.length ? { rank: 1, tone: "mid", text: L(`Internet in calo, ${live[0].title.replace(": ", ", ")}`, `Internet drop, ${live[0].title.replace(": ", ", ")}`) } : null };
  },
};
const safety = {
  id: "safety", name: L("Sicurezza", "Safety"), needs: ["cyber"], sources: ["cyber"], italian: true, view: (d, home) => around(home, 45),
  build(d) {
    const all = list(d.cyber).map((f) => f.properties).sort((a, b) => b.house - a.house || b.ts - a.ts), mine = all.filter((p) => p.house);
    const item = (p) => ({ id: `cyber-${p.uid}`, tone: p.exploited ? "bad" : p.house ? "mid" : "quiet", title: p.title, detail: `${p.exploited ? L("Già usata per attacchi. ", "Already used in attacks. ") : ""}${upper(when(p.ts))}`, links: [{ text: L("Leggi l’avviso", "Read the warning"), url: p.url }] });
    const lab = all.filter((p) => p.group === "lab"), used = all.filter((p) => p.exploited), FOR = { house: L("Casa", "Home"), lab: L("Server di casa", "Home server"), firms: L("Aziende", "Companies") }, order = ["house", "lab", "firms"], kind = (p) => (p.house ? "house" : p.group || "firms");
    const charts = [
      figures([[String(all.length), L("avvisi in due settimane", "warnings in two weeks")], [String(used.length), L("già usati per attacchi", "already used in attacks"), used.length ? "#ff8a78" : ""], [String(mine.length), L("su prodotti di casa", "about things at home"), mine.length ? "#ffc55c" : ""], [String(lab.length), L("su programmi da server", "about server programs")]]),
      table({ title: L("Tutti gli avvisi, prima quelli che ti riguardano", "All the warnings, first those that concern you"), heads: [L("Per chi", "For whom"), L("Avviso", "Warning"), L("Già sfruttato", "Exploited"), L("Data", "Date")],
        rows: [...all].sort((a, b) => order.indexOf(kind(a)) - order.indexOf(kind(b)) || b.exploited - a.exploited || b.ts - a.ts).slice(0, 40).map((p) => [{ text: FOR[kind(p)], colour: p.exploited ? "#e0524d" : kind(p) === "firms" ? "#5d7391" : "#e8b93c" }, { text: p.title, url: p.url, strong: kind(p) !== "firms" }, p.exploited ? L("sì", "yes") : "", new Date(p.ts * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "short" })]) })];
    return { marks: [], charts, wide: true, items: (mine.length ? mine : all).slice(0, 6).map(item), brief: mine.length ? L(`${mine.length} per la casa`, `${mine.length} for the house`) : L("nulla per la casa", "none for the house"), empty: L("Nessun avviso nelle ultime due settimane.", "No warning in the last two weeks."),
      more: L("Avvisi dell’agenzia italiana per la cybersicurezza. Di solito basta aggiornare il programma o l’apparecchio.", "Warnings of the Italian cybersecurity agency. Usually an update of the program or device is enough.") };
  },
};
const ADVICE = [null, [L("Prudenza in alcune zone", "Care in some areas"), "theme"], [L("Alcune zone da evitare", "Some areas to avoid"), "mid"], [L("Solo viaggi indispensabili", "Essential travel only"), "bad"], [L("Viaggi sconsigliati ovunque", "Advised against all travel"), "bad"]];
const travel = {
  id: "advice", name: L("Viaggi sconsigliati", "Travel warnings"), needs: ["travel", "countries"], sources: ["travel_advice"], view: () => [[-12, 24], [58, 62]],
  build(d) {
    const all = list(d.travel).map((f) => ({ p: f.properties, at: spot(f), what: ADVICE[f.properties.level] })).filter((x) => x.what).sort((a, b) => b.p.level - a.p.level), tones = new Map(all.map((x) => [x.p.country, x.what[1]]));
    const marks = all.map((x) => ({ id: `adv-${x.p.country}`, at: x.at, shape: "dot", tone: x.what[1], size: x.p.level > 2 ? 1.1 : 0.7, label: country(x.p.country), title: country(x.p.country), detail: x.what[0], rows: [[L("Aggiornato", "Updated"), day(x.p.ts)]], link: x.p.url }));
    return { marks, shade: list(d.countries).filter((f) => tones.has(f.properties.code) && f.properties.name !== "Vatican").map((f) => ({ ...f, properties: { tone: tones.get(f.properties.code) } })), items: marks.slice(0, 8), brief: L(`${all.filter((x) => x.p.level > 2).length} Paesi`, `${all.filter((x) => x.p.level > 2).length} countries`), empty: L("Nessun Paese sconsigliato.", "No country with a warning."), more: L("È il parere del governo britannico, pensato per i suoi cittadini. Per gli italiani vale viaggiaresicuri.it.", "This is the view of the British government for its citizens.") };
  },
};
// What the server compares with the same hour of the days before: name, unit, more, less.
const MEASURED = {
  airliners: [L("Aerei di linea sopra il Nord Italia", "Airliners around here")], late_trains: [L("Treni in ritardo in zona", "Late trains nearby")], no_power: [L("Utenze senza corrente nel Nord-Ovest", "Customers without power in the north-west")], queues: [L("Code sulle strade", "Traffic jams")], dust: [L("Polveri sottili", "Fine dust"), " µg/m³"],
  answer: [L("Tempo di risposta della connessione", "Answer time of our line"), " ms"], probes: [L("Sonde Internet collegate in zona", "Internet probes connected nearby")], traffic: [L("Traffico Internet a Milano", "Internet traffic in Milan"), " Gb/s"], ships: [L("Navi nel Mar Ligure", "Ships in the Ligurian Sea")],
  military: [L("Aerei militari sull’Europa", "Military aircraft over Europe")], tankers: [L("Aerei cisterna", "Tanker aircraft")], recon: [L("Ricognitori", "Reconnaissance aircraft")], awacs: [L("Aerei radar", "Radar aircraft")],
  electricity: [L("Consumi elettrici in Italia", "Electricity used in Italy"), " MW"], power_price: [L("Prezzo dell’elettricità", "Price of electricity"), " €/MWh"], power_import: [L("Elettricità dall’estero", "Electricity from abroad"), " MW"], petrol: [L("Prezzo della benzina in zona", "Price of petrol around here"), " €", 3], diesel: [L("Prezzo del gasolio in zona", "Price of diesel around here"), " €", 3],
  sirens: [L("Regioni ucraine in allarme", "Ukrainian regions under alert")], war_news: [L("Notizie di scontri in Ucraina", "Reports of clashes in Ukraine")], baltic: [L("Navi militari nel Baltico", "Military ships in the Baltic")], heat: [L("Nuove fonti di calore", "New heat sources")],
};
const against = (m) => { const [, unit = "", digits = 0] = MEASURED[m.key]; return L(`ultime ${m.hours} ore ${number(m.value, digits)}${unit}, di solito ${number(m.usual, digits)}`, `last ${m.hours} hours ${number(m.value, digits)}${unit}, usually ${number(m.usual, digits)}`); };
// One sentence for the step that shows the same thing. Nothing while still learning.
export const compared = (doc, key, home) => {
  const m = moment == null && (doc?.measures || []).find((x) => x.key === key && x.level != null && (home || !x.near));
  return m ? `${[L("Meno del solito", "Less than usual"), L("Nella norma", "As usual"), L("Più del solito", "More than usual")][m.level + 1]}: ${against(m)}.` : "";
};
const normal = {
  id: "usual", name: L("È normale?", "Is it normal?"), needs: ["normal"], sources: ["adsb_military", "sirens", "gdelt", "openwaters_ais", "roads", "air"], view: () => EUROPE,
  build(d) {
    const all = (d.normal?.measures || []).filter((m) => MEASURED[m.key] && (!centre || !m.near)), known = all.filter((m) => m.level != null), odd = known.filter((m) => m.level), learning = all.filter((m) => m.level == null);
    const items = [...odd, ...known.filter((m) => !m.level)].map((m) => ({ tone: m.level ? "mid" : "ok", title: `${MEASURED[m.key][0]}${m.level ? (m.level > 0 ? L(": più del solito", ": more than usual") : L(": meno del solito", ": less than usual")) : ""}`, detail: upper(against(m)) }));
    items.push(...learning.slice(0, known.length ? 3 : 8).map((m) => ({ tone: "quiet", title: MEASURED[m.key][0], detail: L(`Raccolgo dati: ${m.days} ${m.days === 1 ? "giorno" : "giorni"} su ${m.needed}`, `Still learning: ${m.days} days of ${m.needed}`) })));
    const value = (m, v) => `${number(v, v % 1 && Math.abs(v) < 10 ? 1 : 0)}${MEASURED[m.key][1] || ""}`, charts = [table({ title: L("Adesso, rispetto al solito", "Now, against the usual"), heads: [L("Che cosa", "What"), L("Adesso", "Now"), L("Di solito", "Usually"), L("Giudizio", "Verdict")],
      rows: [...odd, ...known.filter((m) => !m.level), ...learning].map((m) => [{ text: MEASURED[m.key][0], colour: m.level == null ? "#5d7391" : m.level ? "#e8b93c" : GREEN, strong: Boolean(m.level) }, value(m, m.value), m.level == null ? "–" : value(m, m.usual), m.level == null ? L(`imparo: ${m.days} ${m.days === 1 ? "giorno" : "giorni"} su ${m.needed}`, `learning: ${m.days} days of ${m.needed}`) : m.level > 0 ? L("più del solito", "more than usual") : m.level < 0 ? L("meno del solito", "less than usual") : L("nella norma", "as usual")]) })];
    return { marks: [], items, charts, wide: true, brief: odd.length ? count(odd.length, L("fuori dalla norma", "unusual"), L("fuori dalla norma", "unusual")) : known.length ? L("sì", "yes") : L("raccolgo dati", "learning"), empty: L("Nessun dato in questo momento.", "Nothing measured right now."),
      more: L("Confronto con la stessa ora dei giorni passati, fino a otto settimane. Fuori dalla norma non significa pericoloso: può essere una festa o un’esercitazione.", "Compared with the same hour of the days before, up to eight weeks. Unusual does not mean dangerous: it may be a holiday or an exercise."),
      news: odd.length ? { rank: 2, tone: "mid", text: `${MEASURED[odd[0].key][0]}: ${odd[0].level > 0 ? L("più del solito", "more than usual") : L("meno del solito", "less than usual")}` } : null };
  },
};
const power = {
  id: "power", name: L("Rete europea", "European grid"), needs: ["grid", "grid24", "prices", "countries"], sources: ["grid"], view: () => [[-10, 36], [32, 62]],
  build(d) {
    const costs = list(d.prices).map((f) => ({ ...f.properties, at: spot(f) })).filter((p) => now() - p.ts < 1.5 * DAY).sort((a, b) => a.mean - b.mean), fifth = (i) => RAMP[Math.min(4, Math.floor(i / costs.length * 5))], paint = new Map(costs.map((p, i) => [p.country, fifth(i)])), italy = costs.findIndex((p) => p.country === "IT"), cents = (v) => `${number(v / 10, 1)}`, past = d.grid24?.series || {}, mean = past.mean || [], low = Math.min(...(past.low || mean).map((p) => p[1])), high = Math.max(...(past.high || mean).map((p) => p[1]));
    const charts = [
      lineChart({ title: L("Frequenza nelle ultime 24 ore, in hertz", "Frequency in the last 24 hours, in hertz"), lines: [{ name: L("Media", "Mean"), colour: BLUE, values: mean }, { name: L("Minima", "Lowest"), colour: GREY, dash: true, values: past.low || [] }, { name: L("Massima", "Highest"), colour: GREY, dash: true, values: past.high || [] }], say: (v) => number(v, 2), stamp: clock }),
      mean.length > 10 ? figures([[number(low, 2), L("minimo in 24 ore", "lowest in 24 hours")], [number(high, 2), L("massimo in 24 ore", "highest in 24 hours")], ["49,80".replace(",", L(",", ".")), L("qui scattano gli allarmi", "here alarms start")]]) : null,
      table({ title: L("Quanto costa oggi l’elettricità", "What electricity costs today"), note: L("Prezzo all’ingrosso medio, centesimi al kWh", "Mean wholesale price, cents per kWh"), heads: [L("Paese", "Country"), L("Media", "Mean"), L("Minimo", "Lowest"), L("Massimo", "Highest")], rows: costs.map((p) => [{ text: country(p.country), colour: paint.get(p.country), strong: p.country === "IT" }, { text: cents(p.mean), strong: p.country === "IT" }, cents(p.low), cents(p.high)]) })];
    const shade = list(d.countries).filter((f) => paint.has(f.properties.code)).map((f) => ({ ...f, properties: { tone: paint.get(f.properties.code) } })), priced = costs.map((p) => ({ id: `price-${p.country}`, at: p.at, shape: "square", tone: paint.get(p.country), size: 0.55, tag: { code: cents(p.mean), small: true }, title: country(p.country), detail: L(`Oggi in media ${cents(p.mean)} centesimi al kWh all’ingrosso`, `Today ${cents(p.mean)} cents per kWh on average, wholesale`), rows: [[L("Adesso", "Now"), cents(p.now)], [L("Minimo", "Lowest"), cents(p.low)], [L("Massimo", "Highest"), cents(p.high)]] }));
    const rank = italy < 0 ? (costs.length ? [{ tone: "quiet", title: L("Manca il prezzo dell’Italia", "The price of Italy is missing"), detail: L("ENTSO-E oggi non lo ha dato: il motivo è nella pagina delle fonti, alla voce “Prezzi dell’elettricità in Europa”", "ENTSO-E did not give it today: the reason is on the page of the sources") }] : []) : [{ tone: "quiet", title: L(`Oggi in Italia: ${cents(costs[italy].mean)} centesimi al kWh`, `Italy today: ${cents(costs[italy].mean)} cents per kWh`), detail: L(`${italy === costs.length - 1 ? "La più cara" : italy ? `${italy + 1}ª meno cara` : "La meno cara"} su ${costs.length} Paesi. La più economica: ${country(costs[0].country)}, ${cents(costs[0].mean)}`, `${italy + 1} of ${costs.length} countries, cheapest first. The cheapest: ${country(costs[0].country)}, ${cents(costs[0].mean)}`) }];
    const [ts, value] = (d.grid?.values || []).at(-1) || [], off = Math.abs(value - 50), fresh = ts && now() - ts < 1800, tone = off > 0.2 ? "bad" : off > 0.1 ? "mid" : "ok";
    return { marks: priced, shade, charts, more: costs.length ? L("Più il colore è chiaro, più l’elettricità costa oggi. È il prezzo all’ingrosso, senza tasse e trasporto; nei Paesi con più zone ne è mostrata una: per l’Italia il Nord.", "The lighter the colour, the dearer electricity is today. Wholesale price, without taxes and transport; of countries with several zones one is shown: for Italy the north.") : "", brief: fresh ? (tone === "ok" ? L("in equilibrio", "balanced") : L("in difficoltà", "strained")) : L("nessun dato", "no data"), empty: L("Il dato non è aggiornato.", "The reading is not recent."),
      items: fresh ? [{ tone, title: `${number(value, 2)} Hz`, detail: tone === "ok" ? L("La rete europea lavora a 50 Hz. Un valore così vicino indica che produzione e consumi sono in equilibrio.", "The European grid runs at 50 Hz. This close means supply and demand match.") : L("La rete europea lavora a 50 Hz. Uno scarto così è insolito.", "The European grid runs at 50 Hz. Such a gap is unusual.") }, ...rank] : rank,
      news: fresh && tone !== "ok" ? { rank: 3, tone, text: L("Rete elettrica europea in difficoltà", "European power grid strained") } : fresh ? { rank: 0, text: L("Rete elettrica in equilibrio", "The power grid is balanced") } : null };
  },
};

const cuts = {
  id: "cuts", name: L("Corrente in zona", "Electricity nearby"), italian: true, needs: ["cuts"], sources: ["power_cuts"], view: (d, home) => around(home, 48),
  build(d, home) {
    const all = near(list(d.cuts), home, 2000), local = all.filter((x) => x.d <= 60), people = (n) => count(n, L("cliente", "customer"), L("clienti", "customers")), sum = (rows) => rows.reduce((s, x) => s + x.p.customers, 0);
    const mark = (x) => ({ id: `cut-${x.p.entity}`, at: x.at, shape: x.p.fault ? "bolt" : "square", tone: x.p.fault ? (x.p.customers >= 200 || x.d < 6 ? "bad" : "mid") : "quiet", size: x.p.fault ? Math.min(1.8, 0.9 + Math.log10(x.p.customers) * 0.2) : 0.8, tag: x.p.fault ? { code: x.p.name, who: count(x.p.customers, L("cliente senza corrente", "customer without power"), L("clienti senza corrente", "customers without power")) } : null, title: x.p.fault ? L(`Guasto a ${x.p.name}`, `Fault at ${x.p.name}`) : L(`Lavori a ${x.p.name}`, `Works at ${x.p.name}`),
      people: x.p.customers, detail: `${people(x.p.customers)} ${L("senza corrente", "without power")}, ${x.p.until && x.p.until > now() ? L(`ritorno previsto ${when(x.p.until)}`, `back expected ${when(x.p.until)}`) : L("ritorno non ancora indicato", "return not given yet")}`, trend: x.p.trend, rows: [[L("Andamento", "Trend"), say.going(x.p.trend)], [L("Iniziato", "Started"), when(x.p.since)], [L("Distanza", "Distance"), away(x.d)], [L("Provincia", "Province"), x.p.province]].filter((r) => r[1]), note: L("La posizione indica il comune, non il punto del guasto.", "The mark shows the town, not the place of the fault.") });
    const told = (x) => x.p.customers >= 10 || x.d < 6, faults = local.filter((x) => x.p.fault && told(x)).sort((a, b) => a.d - b.d), works = local.filter((x) => !x.p.fault && told(x)).sort((a, b) => b.p.customers - a.p.customers), here = faults.find((x) => x.d < 6), large = faults.find((x) => x.p.customers >= 1000), italy = sum(all.filter((x) => x.p.fault)), wideCut = italy >= 200000;
    const items = faults.slice(0, 5).map(mark), nw = d.wide ? all.filter((x) => x.p.fault && inNw(x.at)) : null, close = new Set(faults.slice(0, 5)), rest = nw?.filter((x) => !close.has(x)).sort((a, b) => b.p.customers - a.p.customers) || [];
    if (!faults.length && all.length) items.push({ tone: "ok", title: L("Nessun guasto esteso entro 60 km", "No wide fault within 60 km"), detail: L("Se la corrente manca solo da te, controlla prima il contatore.", "If only your power is out, look at your meter first.") });
    items.push(...works.slice(0, 3).map(mark));
    if (nw) { for (const m of items) m.group = GROUP_NEAR; items.push(...rest.slice(0, 8).map((x) => ({ ...mark(x), group: GROUP_NW }))); }
    if (all.length) items.push({ group: nw ? L("In tutta Italia", "In all of Italy") : "", tone: wideCut ? "bad" : "quiet", title: L(`In Italia ${people(italy)} senza corrente per guasti`, `${people(italy)} without power for faults in Italy`), detail: L("Rete di e-distribuzione", "Network of e-distribuzione") });
    return { marks: all.map(mark), items, brief: nw ? L(`${number(sum(nw))} utenze senza corrente nel Nord-Ovest`, `${number(sum(nw))} customers without power in the north-west`) : faults.length ? count(faults.length, L("guasto", "fault"), L("guasti", "faults")) : all.length ? L("nessun guasto", "no fault") : L("nessun dato", "no data"), empty: L("La mappa dei guasti non risponde.", "The map of the faults does not answer."), more: L("La mappa si aggiorna ogni mezz’ora: un guasto appena iniziato può non esserci ancora.", "The map is refreshed every half hour: a fault that has just begun may not be there yet."),
      news: wideCut ? { rank: 6, tone: "bad", text: L("Corrente interrotta in molte zone d’Italia", "Power out in many parts of Italy") } : here ? { rank: 5, tone: "bad", text: L(`Guasto elettrico a ${here.p.name}`, `Power cut at ${here.p.name}`), mark: mark(here) } : large ? { rank: 3, tone: "mid", text: L(`Guasto elettrico a ${large.p.name}`, `Power cut at ${large.p.name}`), mark: mark(large) } : all.length ? { rank: 0, text: L("Nessun grosso guasto elettrico in zona", "No large power cut nearby") } : null };
  },
};
const MADE = { gas: L("gas", "gas"), hydro: L("acqua", "water"), solar: L("sole", "sun"), wind: L("vento", "wind"), geothermal: L("calore della terra", "heat of the earth"), biomass: L("biomasse", "biomass"), waste: L("rifiuti", "waste"), coal: L("carbone", "coal"), oil: L("petrolio", "oil"), other: L("altro", "other"), pumped: L("bacini di pompaggio", "pumped storage"), battery: L("batterie", "batteries") };
const LINES = { FR: L("Francia", "France"), CH: L("Svizzera", "Switzerland"), AT: L("Austria", "Austria"), SI: L("Slovenia", "Slovenia") };
const gw = (mw) => `${number(mw / 1000, 1)}\u00a0GW`, NO_KEY = L("Questo dato si attiva con la chiave gratuita di ENTSO-E.", "This needs the free key of ENTSO-E.");
const supply = {
  id: "supply", name: L("Elettricità in Italia", "Electricity in Italy"), italian: true, usual: "electricity", needs: ["italy", "power", "normal"], sources: ["entsoe"], view: () => [[4.5, 41], [16, 47.6]],
  build(d) {
    const p = list(d.italy)[0]?.properties, fresh = p && now() - p.ts < 6 * HOUR, items = [], made = d.power?.entsoe || {};
    if (!fresh) return { marks: [], items, brief: L("nessun dato", "no data"), empty: NO_KEY, news: null };
    const gap = p.plan ? p.load / p.plan - 1 : 0, low = gap < -0.25, abroad = Object.entries(p.from).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])), net = abroad.reduce((s, [, v]) => s + v, 0);
    items.push({ tone: low ? "bad" : "ok", title: L(`L’Italia consuma ${gw(p.load)}`, `Italy is using ${gw(p.load)}`), detail: `${upper(when(p.ts))}. ${!p.plan ? "" : Math.abs(gap) < 0.05 ? L("Come previsto.", "As forecast.") : L(`${number(Math.abs(gap) * 100)}% ${gap < 0 ? "meno" : "più"} del previsto.`, `${number(Math.abs(gap) * 100)}% ${gap < 0 ? "less" : "more"} than forecast.`)}` });
    if (abroad.length) items.push({ tone: "ok", title: net >= 0 ? L(`Dai Paesi a nord arrivano ${gw(net)}`, `${gw(net)} come from the north`) : L(`Verso i Paesi a nord vanno ${gw(-net)}`, `${gw(-net)} go to the north`), detail: L(`Il ${number(Math.abs(net) / p.load * 100)}% dei consumi`, `${number(Math.abs(net) / p.load * 100)}% of the demand`) });
    if (p.clean != null) items.push({ tone: "ok", title: L(`Il ${number(p.clean)}% della produzione è da rinnovabili`, `${number(p.clean)}% of production is renewable`), detail: "" });
    const marks = crossings(p.from).map((c) => ({ id: `flow-${c.code}`, at: c.at, path: c.path, turn: c.turn, shape: "arrow", tone: "theme", size: 0.7 + Math.min(1, Math.abs(c.mw) / 3000), tag: { code: LINES[c.code], who: c.mw >= 0 ? L("ci vende", "sells us") : L("compra da noi", "buys from us"), move: gw(Math.abs(c.mw)), short: `${LINES[c.code]} ${gw(Math.abs(c.mw))}` }, title: LINES[c.code], detail: c.mw >= 0 ? L(`Ci vende ${gw(c.mw)}`, `Sells us ${gw(c.mw)}`) : L(`Compra da noi ${gw(-c.mw)}`, `Buys ${gw(-c.mw)} from us`), note: L("La freccia indica il Paese, non il percorso dei cavi.", "The arrow tells the country, not the path of the cables.") }));
    const since = now() - DAY, rows = Object.entries(p.mix || {}).filter(([, v]) => v > 50).sort((x, y) => y[1] - x[1]).map(([k, v]) => ({ name: upper(MADE[k] || k), value: v, clean: CLEAN.has(k) }));
    return { marks, items, brief: gw(p.load), charts: [
      lineChart({ title: L("Consumi nelle ultime 24 ore, in GW", "Demand in the last 24 hours, in GW"), lines: [{ name: L("Consumo", "Used"), colour: BLUE, values: (made.load || []).filter(([ts]) => ts >= since) }, { name: L("Previsto", "Forecast"), colour: GREY, dash: true, values: (made.plan || []).filter(([ts]) => ts >= since && ts <= now() + 6 * HOUR) }], say: (v) => number(v / 1000), stamp: clock }),
      sourceBars({ title: L("Da dove viene", "Where it comes from"), rows, say: gw, names: [L("Rinnovabile", "Renewable"), L("Altro", "Other")] })],
      more: L("I dati arrivano con una o due ore di ritardo.", "Figures come one or two hours late."), news: low ? { rank: 5, tone: "bad", text: L("In Italia manca molta elettricità", "Italy is short of electricity") } : { rank: 0, text: L("Consumi elettrici nella norma", "Electricity use is normal") } };
  },
};
// A unit is named by its owner in capitals and codes: the town, when known, says more.
const stopped = {
  id: "stopped", name: L("Centrali ferme", "Plants at a stop"), italian: true, needs: ["plants", "power"], sources: ["plants"], view: () => [[5.5, 36.4], [19, 47.2]],
  build(d, home) {
    const all = list(d.plants).map((f) => ({ p: f.properties, at: f.geometry.coordinates, d: f.properties.town ? km(home, f.geometry.coordinates) : null })), fresh = all.some((x) => now() - x.p.ts < 6 * HOUR), past = d.power?.plants || {}, checked = past["gone/forced"]?.at(-1);
    if (!fresh && !(checked && now() - checked[0] < 6 * HOUR)) return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: NO_KEY, news: null };
    const here = all.filter((x) => x.p.state === "now").sort((a, b) => b.p.gone - a.p.gone), sudden = here.filter((x) => x.p.forced), planned = here.filter((x) => !x.p.forced), soon = all.filter((x) => x.p.state === "soon").sort((a, b) => a.p.since - b.p.since), sum = (rows) => rows.reduce((s, x) => s + x.p.gone, 0), bare = (p) => p.name.replace(/^UP[_ ]/, "").replace(/_/g, " "), named = (p) => p.town || bare(p), units = (n) => count(n, L("unità di produzione", "unit"), L("unità di produzione", "units")), items = [], AMBER_MW = 300;
    const recent = sudden.find((x) => now() - x.p.since < DAY && x.p.gone >= AMBER_MW), close = here.filter((x) => x.d != null && x.d <= 100).sort((a, b) => a.d - b.d)[0];
    const until = (p) => L(`Fine prevista ${when(p.until)}`, `Expected end ${when(p.until)}`), last = (p) => /\d+$/.exec(p.name)?.[0] || "";
    // One mark for each plant: its units stand in the same place.
    const mark = (units) => { const [x] = units, gone = sum(units), forced = units.some((u) => u.p.forced); return { id: `plant-${x.p.town}`, at: x.at, shape: "bolt", tone: !forced ? "quiet" : gone >= AMBER_MW ? "mid" : "theme", size: 0.8 + Math.min(0.9, gone / 900), tag: { code: x.p.town, kind: `${number(gone)} MW`, who: "", move: L("fino al ", "until ") + new Date(units.reduce((m, u) => Math.max(m, u.p.until), 0) * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "long" }) }, title: x.p.town, detail: L(`${number(gone)} MW in meno`, `${number(gone)} MW less`),
      rows: [[L("Tipo", "Kind"), upper(MADE[x.p.kind] || x.p.kind)], ...units.map((u) => [L(`Unità ${last(u.p)}`, `Unit ${last(u.p)}`), L(`${number(u.p.gone)} MW su ${number(u.p.nominal)}, ${u.p.forced ? "non programmata" : "programmata"}. ${until(u.p)}`, `${number(u.p.gone)} MW of ${number(u.p.nominal)}, ${u.p.forced ? "not planned" : "planned"}. ${until(u.p)}`)])] }; };
    const plants = new Map(); for (const x of here) if (x.d != null) plants.set(x.p.town, [...(plants.get(x.p.town) || []), x]);
    const marks = [...plants.values()].map(mark), of = (x) => (x.d == null ? {} : marks.find((m) => m.id === `plant-${x.p.town}`) || {});
    if (recent) items.push({ ...of(recent), tone: "mid", title: L(`Ferma da poco: ${named(recent.p)}`, `Stopped lately: ${named(recent.p)}`), detail: L(`${number(recent.p.gone)} MW in meno. ${from(recent.p.since)}`, `${number(recent.p.gone)} MW less. ${from(recent.p.since)}`) });
    items.push({ tone: sudden.length ? "quiet" : "ok", title: sudden.length ? L(`${gw(sum(sudden))} fermi senza programma`, `${gw(sum(sudden))} stopped without a plan`) : L("Nessuna fermata fuori programma", "No stop out of plan"), detail: sudden.length ? units(sudden.length) : "" });
    if (planned.length) items.push({ tone: "quiet", title: L(`${gw(sum(planned))} fermi per lavori programmati`, `${gw(sum(planned))} stopped for planned works`), detail: units(planned.length) });
    if (close && close !== recent) items.push({ ...of(close), tone: "quiet", title: L(`La più vicina: ${named(close.p)}`, `The nearest: ${named(close.p)}`), detail: `${upper(away(close.d))}. ${number(close.p.gone)} MW. ${until(close.p)}` });
    if (soon.length) items.push({ ...of(soon[0]), tone: "quiet", title: L(`Prossima fermata: ${named(soon[0].p)}`, `Next stop: ${named(soon[0].p)}`), detail: `${upper(when(soon[0].p.since))}, ${number(soon[0].p.gone)} MW` });
    const lines = [{ name: L("Non programmati", "Not planned"), colour: AMBER, values: past["gone/forced"] || [] }, { name: L("Programmati", "Planned"), colour: BLUE, values: past["gone/planned"] || [] }], enough = lines[0].values.length > 6;
    return { marks, items, brief: gw(sum(here)), charts: [
      enough ? lineChart({ title: L("Potenza ferma, in GW", "Power at a stop, in GW"), lines, say: (v) => number(v / 1000, 1), stamp: when, locale: LOCALE }) : null,
      table({ title: L("Le fermate più grandi", "The largest stops"), heads: [L("Centrale", "Plant"), "MW", L("Fino al", "Until")], note: L("Arancione: non programmata. Blu: programmata.", "Orange: not planned. Blue: planned."), rows: here.slice(0, 8).map((x) => [{ text: x.p.town ? `${x.p.town}${/\d+$/.exec(x.p.name) ? ` ${/\d+$/.exec(x.p.name)[0]}` : ""}` : bare(x.p), colour: x.p.forced ? AMBER : BLUE }, { text: number(x.p.gone), strong: true }, new Date(x.p.until * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "short" })]) })].filter(Boolean),
      more: L("Le fermate sono dichiarate dai proprietari degli impianti, che indicano una sigla e non il luogo: sulla mappa ci sono gli impianti riconosciuti. “Non programmata” comprende i guasti, ma non dice il motivo. Una centrale ferma non toglie la corrente: le altre la sostituiscono.", "Stops are told by the owners, who give a code and not the place: the map has the plants that are recognised. “Not planned” includes faults, but does not tell the reason. A plant at a stop does not cause a power cut: the others take its place."),
      news: recent?.p.gone >= 800 ? { rank: 2, tone: "mid", text: L(`Centrale ferma all’improvviso: ${recent.p.town || recent.p.name}`, `Power plant stopped suddenly: ${recent.p.town || recent.p.name}`) } : null };
  },
};
const tariff = {
  id: "tariff", name: L("Quando costa meno", "When it costs less"), italian: true, usual: "power_price", needs: ["power", "normal"], sources: ["entsoe"], view: supply.view,
  build(d) {
    const start = new Date(now() * 1000).setHours(0, 0, 0, 0) / 1000, hours = hourly(d.power?.entsoe?.["price/north"] || [], start), here = hours.find(([t]) => t <= now() && now() < t + HOUR), ahead = hours.filter(([t]) => t + HOUR > now()), low = cheapest(hours, now()), items = [];
    if (!here) return { marks: [], items, brief: L("nessun dato", "no data"), empty: NO_KEY, news: null };
    const top = ahead.reduce((m, h) => (h[1] > m[1] ? h : m)), cents = (v) => `${number(v / 10, 1)}\u00a0${L("cent", "cents")}`, tomorrow = (t) => (new Date(t * 1000).toDateString() === new Date(now() * 1000).toDateString() ? L("oggi", "today") : L("domani", "tomorrow"));
    if (low) items.push({ tone: "ok", title: L(`Ore migliori: ${tomorrow(low.from)}, ${clock(low.from)}–${clock(low.to)}`, `Best hours: ${tomorrow(low.from)}, ${clock(low.from)}–${clock(low.to)}`), detail: L(`In media ${cents(low.mean)} al kWh`, `${cents(low.mean)} per kWh on average`) });
    items.push({ tone: here[1] > 1.25 * (low?.mean || here[1]) ? "mid" : "ok", title: L(`Adesso: ${cents(here[1])} al kWh`, `Now: ${cents(here[1])} per kWh`), detail: L(`L’ora più cara sarà ${tomorrow(top[0])} alle ${clock(top[0])}: ${cents(top[1])}`, `The dearest hour is ${tomorrow(top[0])} at ${clock(top[0])}: ${cents(top[1])}`) });
    return { marks: [], items, brief: cents(here[1]), charts: [hourBars({ title: L("Prezzo all’ingrosso, centesimi al kWh", "Wholesale price, cents per kWh"), values: hours, now: now(), good: low?.hours || new Set(), say: (v) => number(v / 10), stamp: (t) => `${tomorrow(t)} ${clock(t)}`, names: [L("Prezzo", "Price"), L("Ore migliori", "Best hours")], locale: LOCALE })],
      more: L("È il prezzo all’ingrosso della zona Nord, senza tasse e trasporto: non è quello della bolletta. Conta per chi ha un contratto a prezzo variabile per ora. I prezzi di domani escono dopo le 13.", "This is the wholesale price of the north, without taxes and transport: not the one on the bill. It matters with an hourly contract. The prices of tomorrow come out after 13.") };
  },
};
const euro = (v) => `${number(v, 3)}\u00a0€`, FUEL = { petrol: L("Benzina", "Petrol"), diesel: L("Gasolio", "Diesel"), lpg: L("GPL", "LPG"), cng: L("Metano", "Methane") };
// Petrol and diesel always together: one is always the cheaper, and alone it says nothing.
const both = (p, code) => (p.petrol || p.diesel) && ({ code, short: [p.petrol, p.diesel].map((v) => (v ? number(v, 3) : "–")).join(" / "), kind: "", who: p.petrol ? `${FUEL.petrol} ${euro(p.petrol)}` : "", move: p.diesel ? `${FUEL.diesel} ${euro(p.diesel)}` : "" });
const other = (p, fuel) => { const f = fuel === "petrol" ? "diesel" : "petrol"; return p[f] ? `${FUEL[f]} ${euro(p[f])}` : ""; };
const fuels = {
  id: "fuels", name: L("Carburanti", "Fuel"), italian: true, usual: "petrol", reach: 25, needs: ["pumps", "power", "normal"], sources: ["fuel"], view: (d, home) => around(home, 11),
  build(d, home) {
    const all = near(list(d.pumps).filter((f) => !f.properties.area), home, d.wide ? 120 : 30), past = d.power?.fuel || {}, last = (k) => past[k]?.at(-1)?.[1], items = [];
    if (!all.length) return { marks: [], items, brief: L("nessun dato", "no data"), empty: L("Nessun prezzo recente.", "No recent price.") };
    const local = all.filter((x) => x.d <= 12), best = (fuel) => local.filter((x) => x.p[fuel]).sort((a, b) => a.p[fuel] - b.p[fuel] || a.d - b.d)[0], told = new Set(), quarter = (fuel) => { const all = local.map((x) => x.p[fuel]).filter(Boolean).sort((a, b) => a - b); return all[Math.floor(all.length / 4)]; }, limit = { petrol: quarter("petrol"), diesel: quarter("diesel") }, low = (x) => ["petrol", "diesel"].some((f) => x.p[f] && x.p[f] <= limit[f]);
    const mark = (x) => ({ id: `pump-${x.p.entity}`, at: x.at, shape: "square", tone: x.p.why ? "mid" : low(x) ? "ok" : "quiet", size: low(x) ? 0.9 : 0.65, tag: both(x.p, x.p.brand || x.p.name), title: x.p.brand || x.p.name, detail: Object.keys(FUEL).filter((f) => x.p[f]).map((f) => `${FUEL[f]} ${euro(x.p[f])}`).join(", "), rows: [[L("Indirizzo", "Address"), `${x.p.address.replace(/ +\d{5}$/, "")}, ${x.p.town}`], [L("Distanza", "Distance"), away(x.d)], [L("Comunicato", "Reported"), new Date(x.p.told * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "long" })]],
      note: (x.p.why || []).map((w) => (w.was ? L(`${FUEL[w.fuel]}: era ${euro(w.was)} nell’ultima settimana.`, `${FUEL[w.fuel]}: it was ${euro(w.was)} in the last week.`) : L(`${FUEL[w.fuel]}: molto diverso dal prezzo della zona, ${euro(w.usual)}.`, `${FUEL[w.fuel]}: far from the price around here, ${euro(w.usual)}.`))).join(" ") });
    const marks = all.map(mark);
    for (const fuel of ["petrol", "diesel"]) { const x = best(fuel); if (!x) continue; const m = marks.find((v) => v.id === `pump-${x.p.entity}`); told.add(x.p.entity); m.size = 1.15; items.push({ ...m, tone: "ok", title: L(`${FUEL[fuel]} meno ${fuel === "petrol" ? "cara" : "caro"}: ${euro(x.p[fuel])}`, `Cheapest ${FUEL[fuel].toLowerCase()}: ${euro(x.p[fuel])}`), detail: `${x.p.brand}, ${x.p.town}, ${away(x.d)}. ${other(x.p, fuel)}` }); }
    const here = last("petrol/home"), italy = last("petrol/italy");
    if (here && italy) items.push({ tone: "quiet", title: L(`Benzina in zona ${euro(here)}, in Italia ${euro(italy)}`, `Petrol ${euro(here)} around here, ${euro(italy)} in Italy`), detail: L(`Gasolio in zona ${euro(last("diesel/home"))}, in Italia ${euro(last("diesel/italy"))}. Prezzo di mezzo, self.`, `Diesel ${euro(last("diesel/home"))} around here, ${euro(last("diesel/italy"))} in Italy. Middle price, self-service.`) });
    const odd = local.filter((x) => x.p.why).slice(0, 3);
    for (const x of odd) { const m = mark(x); items.push({ ...m, title: L(`Prezzo insolito: ${m.title}, ${x.p.town}`, `Unusual price: ${m.title}, ${x.p.town}`), detail: m.note }); }
    return { marks, items, brief: [best("petrol")?.p.petrol, best("diesel")?.p.diesel].filter(Boolean).map((v) => number(v, 3)).join(" / "), charts: [
      ...["petrol", "diesel"].map((fuel) => table({ title: L(`${FUEL[fuel]}: ${fuel === "petrol" ? "la meno cara" : "il meno caro"} entro 12 km`, `${FUEL[fuel]}: the cheapest within 12 km`), heads: [L("Distributore", "Station"), FUEL.petrol, FUEL.diesel, "km"], rows: local.filter((x) => x.p[fuel]).sort((a, b) => a.p[fuel] - b.p[fuel] || a.d - b.d).slice(0, 5).map((x) => [`${x.p.brand || x.p.name}, ${x.p.town}`, ...["petrol", "diesel"].map((f) => ({ text: x.p[f] ? number(x.p[f], 3) : "–", strong: f === fuel })), number(x.d)]) })),
      lineChart({ title: L("Prezzo in zona nell’ultimo anno, € al litro", "Price around here in the last year, € per litre"), months: true, gap: 6 * DAY, locale: LOCALE, lines: [{ name: FUEL.petrol, colour: BLUE, values: past["petrol/home"] || [] }, { name: FUEL.diesel, colour: AMBER, values: past["diesel/home"] || [] }], say: (v) => number(v, 2), stamp: (t) => new Date(t * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "short" }) })],
      more: L("Prezzi comunicati dai gestori al Ministero, aggiornati ogni mattina: alla pompa possono essere già cambiati. Dove lo spazio è poco l’etichetta porta solo i due prezzi, benzina e gasolio. In verde i distributori tra i meno cari entro 12 km, per la benzina o per il gasolio. Il trimestre in corso si riempie quando il Ministero ne pubblica l’archivio.", "Prices reported by the managers to the Ministry, renewed each morning: at the pump they may have changed. Where there is little room the label has only the two prices, petrol and diesel. In green the pumps among the cheapest within 12 km, for petrol or for diesel. The current quarter fills up when the Ministry publishes its archive."), news: null };
  },
};
const plugs = {
  id: "plugs", name: L("Colonnine", "Charging points"), italian: true, reach: 40, needs: ["charging"], sources: ["charging"], view: (d, home) => around(home, 11),
  build(d, home) {
    const all = near(list(d.charging), home, 45), local = all.filter((x) => x.d <= 12), year = (ts) => new Date(ts * 1000).getFullYear(), kinds = (p) => p.plugs.map(([name, kw, n]) => `${n > 1 ? `${n} × ` : ""}${name}${kw ? ` ${number(kw)} kW` : ""}`).join(", ");
    if (!all.length) return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: L("L’elenco non è ancora arrivato.", "The list has not come yet.") };
    const cost = (p) => (p.free ? L("gratuita", "free") : p.euro ? `${number(p.euro, 2)}\u00a0€/kWh` : p.price || L("non indicato", "not given"));
    const mark = (x) => ({ id: `plug-${x.p.entity}`, at: x.at, shape: "bolt", tone: x.p.kw >= 50 ? "theme" : "quiet", size: x.p.kw >= 50 ? 1.1 : 0.8, tag: x.p.kw >= 50 ? { code: `${number(x.p.kw)} kW`, who: (x.p.operator || "").replace(/ ?\(.*\)/, "") } : null, title: x.p.name || x.p.operator, detail: kinds(x.p), rows: [[L("Gestore", "Operator"), x.p.operator], [L("Prezzo", "Price"), `${cost(x.p)}`], [L("Indirizzo", "Address"), [x.p.address, x.p.town].filter(Boolean).join(", ")], [L("Distanza", "Distance"), away(x.d)], [L("Vista l’ultima volta", "Last seen"), String(year(x.p.seen))]].filter((r) => r[1]), note: L("Elenco scritto da volontari: verifica prezzo e funzionamento nell’app del gestore.", "A list written by volunteers: check price and state in the operator’s app.") });
    const marks = all.map(mark), of = (x) => marks[all.indexOf(x)], fast = all.find((x) => x.p.kw >= 50), first = all[0], items = [];
    if (fast) items.push({ ...of(fast), title: L(`Ricarica rapida più vicina: ${number(fast.p.kw)} kW`, `Nearest fast charging: ${number(fast.p.kw)} kW`), detail: `${fast.p.name || fast.p.operator}, ${away(fast.d)}` });
    if (first !== fast) items.push({ ...of(first), title: L("Colonnina più vicina", "Nearest charging point"), detail: `${first.p.name || first.p.operator}, ${away(first.d)}. ${kinds(first.p)}` });
    items.push({ tone: "quiet", title: L(`${count(local.length, "luogo", "luoghi")} entro 12 km, ${local.filter((x) => x.p.kw >= 50).length} con ricarica rapida`, `${count(local.length, "place", "places")} within 12 km, ${local.filter((x) => x.p.kw >= 50).length} with fast charging`), detail: local.some((x) => x.p.price) ? L(`Il prezzo è indicato in ${local.filter((x) => x.p.price).length}`, `The price is given for ${local.filter((x) => x.p.price).length}`) : L("Nessuno indica il prezzo", "None gives its price") });
    return { marks, items, brief: count(local.length, L("luogo", "place"), L("luoghi", "places")), more: L("Da Open Charge Map, un elenco aperto scritto da volontari: può mancare qualcosa e i prezzi sono spesso vecchi. In giallo da 50 kW in su. Non dice se la colonnina è libera.", "From Open Charge Map, an open list written by volunteers: something may be missing and prices are often old. In yellow from 50 kW up. It does not tell whether a point is free."), news: null };
  },
};
const fuelItaly = {
  id: "fuel-italy", name: L("Carburanti in Italia", "Fuel in Italy"), italian: true, needs: ["pumps"], sources: ["fuel"], view: () => [[6.6, 36.6], [18.5, 47.1]],
  build(d, home) {
    const all = list(d.pumps).filter((f) => f.properties.area && f.properties.petrol && f.properties.diesel).map((f) => ({ p: f.properties, at: spot(f), d: km(spot(f), home) })), n = all.length;
    if (!n) return { marks: [], items: [], brief: L("nessun dato", "no data"), empty: L("Nessun prezzo recente.", "No recent price.") };
    const FUELS = ["petrol", "diesel"], italy = { petrol: all[0].p.petrol_italy, diesel: all[0].p.diesel_italy }, order = Object.fromEntries(FUELS.map((f) => [f, [...all].sort((a, b) => a.p[f] - b.p[f])])), rank = (x, f) => order[f].filter((y) => y.p[f] < x.p[f]).length + 1, gap = (x) => FUELS.reduce((s, f) => s + x.p[f] - italy[f], 0), dear = [...all].sort((a, b) => gap(a) - gap(b)), fifth = Math.floor(n / 5), mine = all.reduce((a, b) => (b.d < a.d ? b : a));
    const diff = (x, f) => { const c = (x.p[f] - italy[f]) * 100; return Math.abs(c) < 0.05 ? L("come in Italia", "as in Italy") : L(`${c > 0 ? "+" : "−"}${number(Math.abs(c), 1)} cent sull’Italia`, `${c > 0 ? "+" : "−"}${number(Math.abs(c), 1)} cents against Italy`); };
    const mark = (x) => { const i = dear.indexOf(x), end = i < fifth || i >= n - fifth; return { id: `area-${x.p.area}`, at: x.at, shape: "square", tone: i < fifth ? "ok" : i >= n - fifth ? "mid" : "quiet", size: end ? 0.9 : 0.65, tag: both(x.p, x.p.name), edge: Math.min(i, n - 1 - i), title: L(`Provincia di ${x.p.name}`, `Province of ${x.p.name}`), detail: `${FUEL.petrol} ${euro(x.p.petrol)}, ${FUEL.diesel.toLowerCase()} ${euro(x.p.diesel)}`,
      rows: FUELS.map((f) => [FUEL[f], L(`${rank(x, f)}ª su ${n} dalla meno cara, ${diff(x, f)}`, `${rank(x, f)} of ${n} from the cheapest, ${diff(x, f)}`)]), note: (x.p.why || []).length ? L("In una settimana si è mossa in modo diverso dal resto d’Italia.", "In a week it moved unlike the rest of Italy.") : "" }; };
    const marks = all.map(mark).sort((a, b) => a.edge - b.edge), of = (x) => marks.find((m) => m.id === `area-${x.p.area}`), few = (rows, f) => rows.map((x) => `${x.p.name} ${number(x.p[f], 3)}`).join(", "), odd = all.filter((x) => x.p.why).slice(0, 3);
    const items = [{ ...of(mine), title: L(`Da noi, provincia di ${mine.p.name}`, `Here, province of ${mine.p.name}`), detail: FUELS.map((f) => L(`${FUEL[f]} ${euro(mine.p[f])}, ${diff(mine, f)}`, `${FUEL[f]} ${euro(mine.p[f])}, ${diff(mine, f)}`)).join(". ") },
      ...FUELS.flatMap((f) => [{ tone: "ok", title: L(`${FUEL[f]}, dove costa meno`, `${FUEL[f]}, where it costs less`), detail: few(order[f].slice(0, 3), f) }, { tone: "mid", title: L(`${FUEL[f]}, dove costa di più`, `${FUEL[f]}, where it costs more`), detail: few(order[f].slice(-3).reverse(), f) }]),
      ...odd.map((x) => ({ ...of(x), title: L(`Movimento insolito: ${x.p.name}`, `Unusual change: ${x.p.name}`), detail: of(x).note }))];
    const row = (x) => [{ text: x.p.name, colour: x === mine ? "#7FE0B0" : dear.indexOf(x) < fifth ? "#3fa66b" : AMBER, strong: x === mine }, number(x.p.petrol, 3), number(x.p.diesel, 3)], heads = [L("Provincia", "Province"), FUEL.petrol, FUEL.diesel];
    return { marks, items, charts: [figures([[number(italy.petrol, 3), L("benzina, in Italia", "petrol, in Italy")], [number(italy.diesel, 3), L("gasolio, in Italia", "diesel, in Italy")]]), table({ title: L("Le province meno care", "The cheapest provinces"), heads, rows: dear.slice(0, 5).map(row) }), table({ title: L("Le più care", "The dearest"), heads, rows: dear.slice(-5).reverse().map(row) })],
      brief: `${number(italy.petrol, 3)} / ${number(italy.diesel, 3)}`, more: L("Prezzo di mezzo di tutti i distributori della provincia, self, senza le autostrade. Il colore conta benzina e gasolio insieme: in verde le province meno care, in giallo le più care.", "Middle price of all the pumps of the province, self-service, without motorways. The colour counts petrol and diesel together: in green the cheapest provinces, in yellow the dearest."), news: null };
  },
};
// ---- Europe: storms and disasters ----
const STORM = { wind: L("vento", "wind"), "snow-ice": L("neve e ghiaccio", "snow and ice"), "snow/ice": L("neve e ghiaccio", "snow and ice"), thunderstorm: L("temporali", "thunderstorms"), fog: L("nebbia", "fog"), "high-temperature": L("caldo", "heat"), "high temperature": L("caldo", "heat"), "low-temperature": L("freddo", "cold"), "low temperature": L("freddo", "cold"), coastalevent: L("mareggiate", "coastal event"), "coastal event": L("mareggiate", "coastal event"), "forest-fire": L("rischio incendi", "fire risk"), "forest fire": L("rischio incendi", "fire risk"), avalanches: L("valanghe", "avalanches"), rain: L("pioggia", "rain"), flooding: L("alluvioni", "flooding"), flood: L("alluvioni", "flooding"), "rain-flood": L("pioggia e alluvioni", "rain and floods"), "rain flood": L("pioggia e alluvioni", "rain and floods") };
const storms = {
  id: "storms", name: L("Maltempo", "Bad weather"), needs: ["meteoalarm", "countries"], sources: ["meteoalarm"], view: () => EUROPE,
  build(d) {
    const all = list(d.meteoalarm).filter((f) => f.properties.until > now()).map((f) => ({ p: f.properties, at: spot(f), tone: f.properties.level >= 4 ? "bad" : "mid" })).sort((a, b) => b.p.level - a.p.level || b.p.many - a.p.many), tones = new Map(all.map((x) => [x.p.country, x.tone]));
    const marks = all.map((x) => ({ id: `storm-${x.p.country}`, at: x.at, shape: "sign", tone: x.tone, size: 1, tag: { code: country(x.p.country), who: x.p.kinds.slice(0, 2).map((k) => STORM[k] || k).join(", ") }, title: country(x.p.country), detail: `${x.p.level >= 4 ? L("Allerta rossa", "Red warning") : L("Allerta arancione", "Orange warning")}: ${x.p.kinds.map((k) => STORM[k] || k).join(", ")}; ${count(x.p.many, L("zona", "area"), L("zone", "areas"))}`, rows: [[L("Fino a", "Until"), when(x.p.until)]], note: `${x.p.areas.join(", ")}${x.p.many > x.p.areas.length ? "…" : ""}`, link: "https://meteoalarm.org" })), red = all.filter((x) => x.p.level >= 4);
    return { marks, shade: list(d.countries).filter((f) => tones.has(f.properties.code)).map((f) => ({ ...f, properties: { tone: tones.get(f.properties.code) } })), items: marks.slice(0, 8), brief: all.length ? count(all.length, L("Paese", "country"), L("Paesi", "countries")) : L("nessuna allerta", "none"), empty: L("Nessuna allerta arancione o rossa in Europa.", "No orange or red warning in Europe."), more: L("Allerte arancioni e rosse dei servizi meteo nazionali, da MeteoAlarm. È colorato tutto il Paese anche se riguardano poche zone.", "Orange and red warnings of the national services, from MeteoAlarm. The whole country is coloured even if few areas are warned."),
      news: red.length ? { rank: 1, tone: "bad", text: L(`Allerta meteo rossa: ${country(red[0].p.country)}`, `Red weather warning: ${country(red[0].p.country)}`) } : null };
  },
};
const DISASTER = { earthquake: L("Terremoto", "Earthquake"), cyclone: L("Ciclone", "Cyclone"), flood: L("Alluvione", "Flood"), volcano: L("Eruzione", "Eruption"), wildfire: L("Incendio", "Wildfire"), storm: L("Tempesta", "Storm"), "mass movement": L("Frana", "Landslide"), industrial: L("Incidente industriale", "Industrial accident"), other: L("Emergenza", "Emergency") };
const disasters = {
  id: "disasters", name: L("Grandi emergenze", "Large emergencies"), needs: ["emergencies"], sources: ["emergencies"], view: () => [[-150, -50], [170, 72]],
  build(d) {
    const named = (p) => DISASTER[p.what] || upper(p.what), places = (p) => (p.from === "Copernicus" && p.name.includes(" in ") ? p.name.split(" in ").slice(1).join(" in ") : p.where).split(", ").slice(0, 3).map(translated).join(", ");
    const all = list(d.emergencies).map((f) => ({ p: f.properties, at: spot(f) })).sort((a, b) => b.p.level - a.p.level || b.p.ts - a.p.ts), close = all.filter((x) => inside(EUROPE, x.at));
    const marks = all.map((x) => ({ id: `emg-${x.p.entity}`, at: x.at, shape: "ring", tone: x.p.level > 2 ? "bad" : "mid", size: 1.5, label: named(x.p), title: `${named(x.p)}${x.p.where ? `: ${places(x.p)}` : ""}`, detail: `${x.p.from === "GDACS" ? (x.p.level > 2 ? L("Allarme rosso", "Red alert") : L("Allarme arancione", "Orange alert")) : L("Mappe satellitari d’emergenza in corso", "Emergency satellite maps under way")}, ${from(x.p.ts).toLowerCase()}`, link: x.p.url || undefined }));
    return { marks, items: marks.slice(0, 8), brief: all.length ? String(all.length) : L("nessuna", "none"), empty: L("Nessuna grande emergenza nelle ultime due settimane.", "No large emergency in the last two weeks."), more: L("Allarmi internazionali GDACS e mappe chieste a Copernicus dalle protezioni civili.", "International GDACS alerts, and maps asked of Copernicus by civil protections."),
      news: close.length ? { rank: 2, tone: "bad", text: L(`Emergenza in Europa: ${named(close[0].p).toLowerCase()}`, `Emergency in Europe: ${named(close[0].p).toLowerCase()}`) } : null };
  },
};

// ---- what the local papers say ----
const TOPIC = { crash: [L("Incidente", "Accident"), "mid"], fire: [L("Incendio", "Fire"), "bad"], weather: [L("Maltempo e frane", "Weather and landslides"), "mid"], rescue: [L("Soccorsi", "Rescue"), "mid"], crime: [L("Cronaca", "Crime"), "quiet"], service: [L("Strade e servizi", "Roads and services"), "theme"], event: [L("Eventi", "Events"), "theme"], other: [L("In città", "In town"), "quiet"], memory: [L("Ricordi", "In memory"), "quiet"] };
const told = (p) => `${p.paper}${p.more?.length ? L(` e ${p.more.map((m) => m.paper).join(", ")}`, ` and ${p.more.map((m) => m.paper).join(", ")}`) : ""}`;
const papers = (id, name, topics, empty) => ({
  id, name, needs: ["news"], sources: ["local_news"], replay: true, reach: 60, view: (d, home) => around(home, 45),
  build(d, home) {
    const t = now(), all = near(list(d.news).filter((f) => topics.includes(f.properties.topic) && f.properties.ts <= t && t - f.properties.ts < 3 * DAY), home, d.wide || 60).sort((a, b) => b.p.ts - a.p.ts);
    const story = (x) => ({ id: `news-${x.p.entity}`, ...(x.p.town ? { at: x.at } : {}), tone: TOPIC[x.p.topic][1], title: x.p.title, detail: `${told(x.p)}, ${when(x.p.ts)}`, rows: [[L("Tema", "Topic"), TOPIC[x.p.topic][0]], [L("Dove", "Where"), x.p.town || L("non indicato", "not given")]],
      links: [{ text: L(`Leggi su ${x.p.paper}`, `Read on ${x.p.paper}`), url: x.p.url }, ...(x.p.more || []).map((m) => ({ text: L(`Leggi su ${m.paper}`, `Read on ${m.paper}`), url: m.url }))] });
    const towns = new Map(); // all the stories of a town stand on one point
    for (const x of all) if (x.p.town) { if (!towns.has(x.p.town)) towns.set(x.p.town, []); towns.get(x.p.town).push(x); }
    const rank = ["bad", "mid", "theme", "quiet"], marks = [...towns].map(([town, stories]) => ({ id: `town-${town}`, at: stories[0].at, shape: "page", size: Math.min(1.5, 0.9 + stories.length * 0.1), tag: { code: town, who: count(stories.length, L("notizia", "story"), L("notizie", "stories")) },
      tone: rank[Math.min(...stories.map((x) => rank.indexOf(TOPIC[x.p.topic][1])))], title: town, detail: count(stories.length, L("notizia negli ultimi tre giorni", "story in the last three days"), L("notizie negli ultimi tre giorni", "stories in the last three days")), stories: stories.slice(0, 12).map(story) }));
    const today = all.filter((x) => t - x.p.ts < DAY), hot = today.find((x) => ["fire", "weather", "crash"].includes(x.p.topic)), first = hot || today[0];
    return { marks, items: all.slice(0, 7).map(story), brief: today.length ? L(`${today.length} da ieri`, `${today.length} in a day`) : all.length ? count(all.length, L("notizia", "story"), L("notizie", "stories")) : L("nessuna", "none"), empty,
      more: all.length > 7 ? L("Le altre sono sulla mappa, paese per paese.", "The others are on the map, town by town.") : "",
      news: first && id === "facts" ? { rank: hot && hot.d < 25 && t - hot.p.ts < 6 * HOUR ? 2 : 1, tone: TOPIC[first.p.topic][1] === "quiet" ? "" : TOPIC[first.p.topic][1], text: first.p.title, mark: { shape: "page", size: 1, ...story(first) }, head: L(`${count(today.length, "fatto di cronaca", "fatti di cronaca")} da ieri`, `${count(today.length, "story", "stories")} in a day`) } : null };
  },
});
const facts = papers("facts", L("Che cosa è successo", "What happened"), ["crash", "fire", "weather", "rescue", "crime"], L("Nessuna notizia di cronaca negli ultimi tre giorni entro 60 km.", "No such story in the last three days within 60 km."));
const services = papers("services", L("Strade e servizi", "Roads and services"), ["service"], L("Nessuna notizia su strade e servizi negli ultimi tre giorni.", "No story on roads and services in the last three days."));
const town = papers("town", L("Eventi e città", "Events and town life"), ["event", "other", "memory"], L("Nessuna notizia negli ultimi tre giorni.", "No story in the last three days."));

// ---- what the engine makes of all the rest ----
const say = speak(ITALIAN), OURS = 60; // km
const situation = (s) => {
  const ended = s.closed, tone = say.tone(s), detail = [say.detail(s), ended ? `${when(ended)}, ${say.lasted(s)}` : s.fading ? L("nessun segnale nuovo", "no new sign") : ""].filter(Boolean).map((v) => upper(v).replace(/\.$/, "")).join(". ");
  return { id: `sit-${s.id}`, at: [s.lon, s.lat], shape: SHAPE[s.kind] || "dot", tone, size: s.level >= 2 ? 1.3 : 1.05, tag: { code: say.title(s).split(", ")[0], who: say.title(s).split(", ").slice(1).join(", ") }, title: say.title(s), detail: [ended ? "" : say.sure(s), upper(detail)].filter(Boolean).join(". "), house: s.house, level: s.level, told: s.kind === "power" ? "" : upper(detail), trend: s.facts.trend, sky: s.proofs.some((p) => p.code === "weather" && p.facts.what),
    rows: say.digest(s, now()), warn: say.advice(s),
    proofs: s.proofs.map(say.proof), story: s.story.slice(-8).map((e) => [say.when(e.ts), say.story(e)]),
    note: s.unseen ? L("La fonte che la segue ora non risponde: potrebbe essere finita o peggiorata.", "The source that follows it does not answer now: it may be over, or worse.") : s.kind === "fire" && !s.facts.mw ? L("Il segno è sul paese, non sul punto dell’incendio.", "The mark is the town, not the place of the fire.") : "" };
};
const deaf = (d) => (d.situations?.blind.length ? L(`Ora non rispondono: ${d.situations.blind.map(say.source).join(", ")}. Di loro qui non si sa nulla.`, `Not answering now: ${d.situations.blind.map(say.source).join(", ")}. Nothing is known here from them.`) : "");
// Around home the step of the earthquakes tells them all; from far only those that do damage.
const bigQuakes = { id: "far-quakes", name: L("Terremoti", "Earthquakes"), needs: ["events"], build(d, home) {
  const seen = new Map(), t = now();
  for (const x of near(events(d.events, "earthquake"), home, 4000).filter((y) => t - y.p.ts < 2 * DAY && y.p.magnitude >= 4.5 && inside(EUROPE, y.at)).sort((a, b) => b.p.magnitude - a.p.magnitude)) if (![...seen.values()].some((y) => Math.abs(y.p.ts - x.p.ts) < 90)) seen.set(x.p.uid, x);
  const all = [...seen.values()], [top] = all, tone = (x) => (x.p.magnitude >= 5.5 ? "bad" : "mid");
  return { marks: all.map((x) => ({ id: `far-${x.p.uid}`, at: x.at, shape: "ring", tone: tone(x), size: 1.3, tag: { code: L(`Magnitudo ${number(x.p.magnitude, 1)}`, `Magnitude ${number(x.p.magnitude, 1)}`), who: when(x.p.ts) }, title: L(`Scossa di magnitudo ${number(x.p.magnitude, 1)}`, `Magnitude ${number(x.p.magnitude, 1)} quake`), detail: `${away(x.d)}, ${when(x.p.ts)}` })),
    brief: L("nessuno forte", "none strong"), news: top ? { rank: 2, tone: tone(top), text: L(`Magnitudo ${number(top.p.magnitude, 1)}, ${away(top.d)}`, `Magnitude ${number(top.p.magnitude, 1)}, ${away(top.d)}`) } : null };
} };
const stageOf = (id, name, pick, view, empty) => ({
  id, name, italian: true, reach: 1, needs: ["situations"], sources: ["situations"], view,
  build(d, home) {
    const all = d.situations ? pick(d.situations, home) : [], marks = all.map(situation), first = all.find((s) => !s.fading && !s.closed);
    return { marks, items: marks, brief: marks.length ? String(marks.length) : L("nessuna", "none"), empty, more: id === "ours" ? [L("Ogni situazione unisce i segnali di più fonti. Toccala per vedere le prove a favore e contro.", "Each situation joins the signs of several sources. Tap it to see what speaks for it and against it."), deaf(d)].filter(Boolean).join(" ") : "",
      news: id === "ours" && first ? { rank: 9, tone: say.tone(first), text: say.title(first) } : id === "ours" ? { rank: 0, text: L("Niente in corso intorno a casa", "Nothing going on around home") } : null };
  },
});
const nearUs = (s, home) => s.house > 0 || (s.kind !== "tension" && km(home, [s.lon, s.lat]) <= OURS);
// What the other steps say, in a line each: nothing is hidden only because it is not a situation yet.
const PAINT = { bad: "#ff7a66", mid: "#ffc55c", ok: GREEN };
function glance(d, home, parts, title, taken = new Set()) {
  const rows = [], signs = [], marks = [];
  for (const [stage, label] of parts) {
    let got = null;
    try { if (stage.needs.some((k) => k !== "normal" && k !== "countries" && d[k])) got = stage.build(d, home); } catch { /* the step itself says what is wrong */ }
    const news = got?.news, loud = news?.rank >= 1 && ["bad", "mid"].includes(news.tone), said = news?.text || got?.brief;
    rows.push([{ text: label || stage.name, strong: true, colour: !said || /^(nessun dato|no data|radar non|radar not)/i.test(said) ? "#5d7391" : loud ? PAINT[news.tone] : GREEN }, said ? upper(/^\d+$/.test(said) ? L(`${said} in corso`, `${said} under way`) : said) : L("Nessun dato", "No data")]);
    if (loud && !taken.has(stage.id)) { signs.push({ ...news.mark, tone: news.tone, rank: news.rank, title: news.text, detail: news.mark?.detail || label || stage.name });
      if (news.mark?.at) marks.push(news.mark);
      marks.push(...got.marks.filter((m) => m.tone === "bad" && m.shape !== "house" && m.id !== news.mark?.id).slice(0, 5)); }
  }
  return { signs: signs.sort((a, b) => b.rank - a.rank), marks, chart: table({ title, heads: [L("Che cosa", "What"), L("Adesso", "Now")], rows }) };
}
// Which step tells the same story as a situation.
export const TOLD = { road: ["roads"], trains: ["trains"], power: ["cuts"], line: ["line", "area"], network: ["line", "area"], air: ["air"], fire: ["fires"], quake: ["quakes"], flood: ["rivers", "seen"], storm: ["rain", "wind"], warning: ["alerts"], disaster: ["disasters"], grid: ["power"], gnss: ["gps"], tension: ["usual"] };
const toldBy = (all) => new Set(all.filter((s) => !s.closed).flatMap((s) => TOLD[s.kind] || []));
const odd = (d, close) => (moment != null ? [] : d.normal?.measures || []).filter((m) => m.level && MEASURED[m.key] && Boolean(m.near) === close && (close ? !centre : true)).map((m) => ({ tone: "mid", rank: 1, title: `${MEASURED[m.key][0]}: ${m.level > 0 ? L("più del solito", "more than usual") : L("meno del solito", "less than usual")}`, detail: upper(against(m)) }));
const learning = (d, close) => { const all = (d.normal?.measures || []).filter((m) => MEASURED[m.key] && Boolean(m.near) === close), ready = all.filter((m) => m.level != null).length; return !all.length || centre || ready === all.length ? "" : L(`Chainhome sta ancora imparando che cosa è normale: è pronto su ${ready} misure di ${all.length}.`, `Chainhome is still learning what is normal: it is ready on ${ready} measures of ${all.length}.`); };
// A step of situations, with what the other steps notice and a table of all that is watched.
const wider = (stage, { parts, needs, close, title, none }) => ({
  ...stage, core: stage, italian: close, reach: close ? 60 : undefined, needs: ["situations", "normal", ...needs],
  build(d, home) {
    const doc = stage.build(centre ? { ...d, situations: null } : d, home), mine = !centre && d.situations ? d.situations.open.filter((s) => nearUs(s, home) === close) : [];
    const seen = glance(d, home, parts(), title, toldBy(mine)), more = [...seen.signs, ...odd(d, close)].slice(0, Math.max(3, 8 - doc.items.length)), ids = new Set(doc.marks.map((m) => m.id));
    const calm = doc.items.length || more.length ? [] : [{ tone: "ok", title: none, detail: L("Nella tabella c’è tutto quello che è sotto controllo", "The table has all that is being watched") }];
    return { ...doc, marks: [...doc.marks, ...seen.marks.filter((m) => !ids.has(m.id))], items: [...doc.items, ...more.map(({ rank, ...x }) => x), ...calm], charts: [seen.chart],
      brief: doc.items.length + more.length ? count(doc.items.length + more.length, L("cosa da sapere", "thing to know"), L("cose da sapere", "things to know")) : L("tutto tranquillo", "all quiet"), more: [doc.more, learning(d, close)].filter(Boolean).join(" "),
      news: doc.news?.rank > 0 || !more.length || !close ? doc.news : { rank: 1, tone: more[0].tone, text: more[0].title } };
  },
});
const ours = wider(stageOf("ours", L("Intorno a casa", "Around home"), (r, home) => r.open.filter((s) => nearUs(s, home)), (d, home) => around(home, 48), L("Nessuna situazione in corso entro 60 km, nei dati raccolti.", "No situation within 60 km, in the data collected.")), {
  close: true, title: L("Sotto controllo, intorno a casa", "Being watched, around home"), none: L("Nessun problema intorno a casa", "No problem around home"),
  parts: () => [[rain, L("Tempo", "Weather")], [warnings, L("Allerte", "Alerts")], [rivers], [roads], [trains], [cuts, L("Corrente", "Electricity")], [line, "Internet"], [air], [fires], [quakes], [facts, L("Cronaca", "Local news")]],
  needs: ["events", "lightning", "cities", "week", "station", "stations", "running", "boards", "cuts", "line", "atlas", "networks", "air", "airStations", "fires", "smoke", "news"],
});
const beyond = wider(stageOf("beyond", L("Più lontano", "Further away"), (r, home) => r.open.filter((s) => !nearUs(s, home)), () => EUROPE, L("Nessuna situazione di rilievo in Europa, nei dati raccolti.", "No situation of note in Europe, in the data collected.")), {
  close: false, title: L("L’Europa in breve", "Europe in short"), none: L("Niente di rilievo in Europa", "Nothing of note in Europe"),
  parts: () => [[sirens, L("Ucraina", "Ukraine")], [storms], [bigQuakes], [disasters, L("Emergenze", "Emergencies")], [satnav, "GPS"], [internet, L("Reti Internet", "Internet networks")], [power, L("Rete elettrica", "Power grid")], [forces, L("Voli militari", "Military flights")]],
  needs: ["sirens", "meteoalarm", "events", "emergencies", "cells", "countries", "cloudflare", "blocked", "grid", "military"],
});
const ended = stageOf("ended", L("Concluse in settimana", "Ended this week"), (r) => r.closed, (d, home) => around(home, 90), L("Nessuna situazione conclusa negli ultimi sette giorni.", "No situation ended in the last seven days."));
// The strip at the top of the cover.
export const houseLevel = (doc, home) => ({ level: doc.house, words: say.house(doc.house), tone: ["ok", "mid", "bad", "bad"][doc.house], list: doc.open.filter((s) => nearUs(s, home) && !s.fading).slice(0, 3).map((s) => ({ title: say.title(s), sure: say.sure(s).toLowerCase(), tone: say.tone(s) })), blind: doc.blind.length });

const ICONS = {
  now: "M12 3a9 9 0 1 0 9 9M12 7.500a4.500 4.500 0 1 0 4.500 4.500M12 12l7-7",
  energy: "M13 2L4 14h7l-1 8 9-12h-7z",
  internet: "M2.500 9a14 14 0 0 1 19 0M5.800 12.600a9 9 0 0 1 12.400 0M9 16.200a4.500 4.500 0 0 1 6 0M12 20h.01",
  news: "M4 4h13v14a2 2 0 0 0 2 2H6a2 2 0 0 1-2-2zM17 8h3v10a2 2 0 0 1-2 2M7.500 8h6M7.500 12h6M7.500 16h4",
  travel: "M7 3h10a2 2 0 0 1 2 2v9a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3V5a2 2 0 0 1 2-2zM5 10h14M8 17l-2 4M16 17l2 4", water: "M12 3c4 5.5 6.500 8.500 6.500 12a6.500 6.500 0 0 1-13 0c0-3.500 2.500-6.500 6.500-12z",
  sky: "M12 3l2 7.500 7.500 5v2.200L14 15.500l-.5 4 2.500 1.800v1.200l-4-1-4 1v-1.200l2.500-1.800-.5-4-7.500 2.200v-2.200l7.500-5z", land: "M2 20l7-12 4 6 2.500-3.500L22 20z",
  sea: "M12 3v5M7 8h10v5M4 13h16l-3 6H7zM2 21.500c2-1.500 4 1 6.500 0s4.500 1 7 0 4 1 6.500 0", europe: "M12 2.500a9.500 9.500 0 1 0 0 19 9.500 9.500 0 0 0 0-19zM2.500 12h19M12 2.500c3 3 3.500 6 3.500 9.500s-.5 6.500-3.500 9.500c-3-3-3.500-6-3.500-9.500S9 5.500 12 2.500z",
};
export const THEMES = [
  { id: "now", short: L("Situazioni", "Situations"), name: L("Situazioni", "Situations"), about: L("Che cosa sta succedendo, unendo tutte le fonti.", "What is going on, from all the sources together."), color: "#F4F7FB", stages: [ours, expected, beyond, ended] },
  { id: "news", short: L("Notizie", "News"), name: L("Notizie", "News"), about: L("Che cosa scrivono i giornali della zona, paese per paese.", "What the local papers write, town by town."), color: "#EDE3CB", stages: [facts, services, town] },
  { id: "travel", short: L("Viaggi", "Travel"), name: L("Viaggiare", "Travel"), about: L("Strade e treni in zona, prima di partire.", "Roads and trains nearby, before you leave."), color: "#FFB84D", stages: [roads, fog, trips, trains, roadCameras, strikes] },
  { id: "water", short: L("Meteo", "Weather"), name: L("Meteo e fiumi", "Weather and rivers"), about: L("Che tempo fa, che tempo farà e dove va l’acqua.", "The weather now and to come, and where the water goes."), color: "#74C2F0", stages: [rain, ahead, coming, warmthNearby, breeze, rivers, waterSeen, warnings, waterCameras] },
  { id: "sky", short: L("Cielo", "Sky"), name: L("Sopra di noi", "Above us"), about: L("Chi vola adesso, da qui all’Europa.", "Who is flying now, from here to Europe."), color: "#B7ADFF", stages: [overhead, forces, satnav, aloft] },
  { id: "land", short: L("Terra", "Land"), name: L("Terra e aria", "Land and air"), about: L("Terremoti, frane, incendi e qualità dell’aria.", "What moves, what burns and what we breathe."), color: "#FFA184", stages: [quakes, slides, fires, air] },
  { id: "sea", short: L("Mare", "Sea"), name: L("Il mare", "The sea"), about: L("Navi, cavi sottomarini e avvisi nel mare più vicino.", "The nearest sea, above and below."), color: "#66D6CD", stages: [traffic, watched, cables, notices, harbour] },
  { id: "energy", short: L("Energia", "Energy"), name: L("Energia", "Energy"), about: L("Corrente, prezzi e carburanti: da casa all’Europa.", "Electricity, prices and fuel, from home to Europe."), color: "#FFD84D", stages: [cuts, supply, stopped, tariff, fuels, fuelItaly, plugs, power] },
  { id: "internet", short: L("Internet", "Internet"), name: L("Internet", "Internet"), about: L("Se non funziona, il problema è in casa, in zona o più lontano?", "If something fails: is it home, the area, the operator or the service?"), color: "#A8D86E", stages: [line, aroundUs, operators, services_, internet, safety] },
  { id: "europe", short: L("Europa", "Europe"), name: L("Europa oggi", "Europe today"), about: L("Conflitti, viaggi e segnali da lontano.", "The signals from further away."), color: "#F29CC4", stages: [sirens, storms, disasters, airspace, travel, normal] },
].map((t) => ({ ...t, icon: ICONS[t.id] }));
