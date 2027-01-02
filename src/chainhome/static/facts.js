// The list of the desk: at most ten facts, the gravest and the nearest first. They are what the
// steps of the guided paths already find, in the same words, and what the engine joins together.
import { GOES, apart } from "./signs.js";
import { L, LOCALE, THEMES, TOLD, km } from "./themes.js";
import { inside } from "./panels.js";

export const MOST = 10;
const HOUR = 3600;
// Each step whose findings can be a fact: what kind they are, and how far from home they still matter.
// The last word marks those that can be told for an earlier hour too. What the papers write is not
// here: most of it is not going on now, and the engine already uses the accidents and the fires.
const STEPS = [
  ["now/ours", "", 400, true], ["travel/roads", "road", 60, true], ["travel/fog", "road", 60], ["travel/trains", "train", 60], ["energy/cuts", "power", 60],
  ["water/rivers", "water", 60, true], ["water/seen", "water", 60], ["water/alerts", "weather", 60], ["water/wind", "weather", 60], ["land/fires", "fire", 60, true], ["land/quakes", "quake", 150, true],
  ["internet/line", "net", 60], ["internet/area", "net", 60],
];
const KIND = { quake: "quake", storm: "weather", flood: "water", fire: "fire", power: "power", line: "net", network: "net", trains: "train", road: "road", air: "air", warning: "weather", grid: "power", gnss: "sky", space: "sky", tension: "sky", aircraft: "sky", disaster: "quake" };
export const KINDS = { road: L("Strade", "Roads"), train: L("Treni", "Trains"), power: L("Corrente", "Power"), weather: L("Meteo", "Weather"), water: L("Fiumi", "Rivers"), fire: L("Incendi", "Fires"), quake: L("Terra", "Earth"), air: L("Aria", "Air"), net: "Internet", sky: L("Cielo", "Sky") };
const stageOf = (path) => { const [theme, step] = path.split("/"), s = THEMES.find((t) => t.id === theme).stages.find((x) => x.id === step); return s.core || s; };
export const NEEDS = [...new Set(STEPS.flatMap(([path]) => stageOf(path).needs))].filter((k) => !["jams", "normal", "records", "flood", "seveso"].includes(k));

// All that the list is made of, read in one way for every page that shows it.
export async function collect(gather, home) {
  const data = { ...await gather([...NEEDS, "cuts", "news"]), wide: 170 };
  data.roads = answer(stageOf("travel/roads"), data, home).doc?.marks || [];
  return data;
}
const RANK = { bad: 0, mid: 1, quiet: 2 };
export const upper = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const far = (d) => (d < 1 ? L("vicino a casa", "close to home") : L(`a ${Math.round(d).toLocaleString(LOCALE)} km da casa`, `${Math.round(d).toLocaleString(LOCALE)} km from home`));
// A small fault at the door is serious for us, not in itself: the reason says which of the two.
export const why = (f) => f.tone === "bad" && f.mark?.house >= 2 && f.mark.level < 3 ? L("In lista perché è molto vicino a casa.", "Listed because it is very close to home.") : f.tone === "quiet" && !f.of ? L(`In lista perché è su un’autostrada, ${far(f.km)}.`, `Listed because it is on a motorway, ${far(f.km)}.`) : L(`In lista perché ${{ bad: "grave", mid: "da seguire", quiet: "ancora aperta, senza segnali nuovi" }[f.tone]}, ${far(f.km)}.`, `Listed because it is ${{ bad: "serious", mid: "worth following", quiet: "still open, with no new sign" }[f.tone]}, ${far(f.km)}.`);

// The situations as they were: those begun by then and not over yet.
export const situationsAt = (doc, at) => doc && { ...doc, open: [...doc.open, ...doc.closed].filter((s) => s.start <= at && (!s.closed || s.closed > at)).map((s) => ({ ...s, closed: null, fading: false })), closed: [] };

export function facts(data, home, past = false) {
  const out = [], kinds = new Map((data.situations?.open || []).map((s) => [`sit-${s.id}`, s.kind]));
  for (const [path, kind, reach, told] of STEPS) {
    if (past && !told) continue;
    const stage = stageOf(path);
    let doc = null;
    try { if (stage.needs.some((k) => k !== "normal" && data[k])) doc = stage.build(data, home); } catch (error) { console.warn(path, error); }
    for (const item of doc?.items || []) {
      // A notice on a motorway is light, but worth knowing before one leaves: it goes to the end.
      const light = stage.id === "roads" && item.tone === "theme", m = light ? { ...item, tone: "quiet" } : item;
      const at = m.at || (path === "internet/line" ? home : null), d = at ? km(home, at) : null;
      // The desk looks at the whole north-west; the light notices only close to home.
      const limit = data.wide && kind === "road" && !light ? data.wide : reach;
      if (!at || d > limit || (d > reach && !inside(at)) || !(m.tone in RANK) || (m.tone === "quiet" && !light && path !== "now/ours")) continue;
      if (m.run) continue; // one late train matters only to those who wait for it: its line is what counts
      if (m.people < FEW && d > DOOR) continue; // nor do a dozen houses without power an hour away
      const of = kinds.get(m.id);
      // One signal is told once: the situation that already holds it comes first.
      if (!of && out.some((f) => f.of && (TOLD[f.of] || []).includes(stage.id) && km(f.at, at) < 12)) continue;
      if (out.some((f) => f.id === m.id)) continue;
      out.push({ id: m.id, kind: KIND[of] || kind, of, tone: m.tone, title: upper(m.title), line: m.detail || "", km: d, at, mark: { ...m, at } });
    }
  }
  return together(out).sort((a, b) => b.weight - a.weight || a.km - b.km);
}
// How much a fact matters here: how serious it is, for how many, and how far. Snow on a pass at 160 km
// is serious where it falls, but a queue on the way out of town is what one wants to know first. What
// is serious for a whole region keeps its place from any distance.
const FEW = 50, DOOR = 12, GRAVE = { bad: 3, mid: 2, quiet: 0.7 };
export function weigh({ tone, km: d, mark: m = {} }) {
  const wide = m.level >= 3 || m.people >= 3000 ? 3 : m.people >= 500 ? 1.5 : 1;
  return (GRAVE[tone] || 0.5) * wide / (1 + d / (wide === 3 ? 200 : 45));
}
// The notices of one motorway are one line of the list: its sign, and inside it each notice.
function together(all) {
  const ways = new Map(), out = [];
  for (const f of all) { f.weight = weigh(f); const [road] = f.kind === "road" ? apart(f.title).roads : []; if (/^A\d/.test(road || "")) ways.set(road, [...(ways.get(road) || []), f]); else out.push(f); }
  for (const [road, list] of ways) {
    if (list.length < 2) { out.push(...list); continue; }
    list.sort((a, b) => b.weight - a.weight);
    const kinds = new Map(), [first] = list, near_ = list.reduce((a, b) => (b.km < a.km ? b : a)), tone = ["bad", "mid", "quiet"].find((t) => list.some((f) => f.tone === t));
    for (const f of list) { const k = apart(f.title).text.split(",")[0]; kinds.set(k, (kinds.get(k) || 0) + 1); }
    const ends = new Set(list.map((f) => /(?:verso|towards) ([^,]+)$/.exec(f.title)?.[1])), [end] = ends, towards = ends.size === 1 && end ? L(`, verso ${end}`, `, towards ${end}`) : "";
    const title = `${[...kinds].map(([k, n], i) => `${i ? k.toLowerCase() : k}${n > 1 ? ` ×${n}` : ""}`).join(", ")}${towards}, ${road}`, line = list.slice(0, 2).map((f) => f.line.replace(/\.$/, "")).filter(Boolean).join(". ");
    out.push({ id: `way-${road}`, kind: "road", tone, title, line, km: near_.km, at: first.at, parts: list, weight: first.weight * (1 + 0.1 * (list.length - 1)),
      mark: { id: `way-${road}`, at: first.at, tone, title, detail: L(`${list.length} eventi sulla ${road} ${GOES[road] || ""}`.trim(), `${list.length} events on the ${road} ${GOES[road] || ""}`.trim()), points: list.map((f) => f.at), stories: list.map((f) => ({ ...f.mark, title: f.title, detail: f.line })) } });
  }
  return out;
}
// A fact of the list, or one of those that stand together in it.
export const known = (all, id) => all.find((f) => f.id === id) || all.flatMap((f) => f.parts || []).find((f) => f.id === id);

// How many facts the list had at the end of each of the last 24 hours: the same list, so the same
// number that one finds by going back to that hour. `then` gives the data as it was.
// `known` keeps the hours already worked out: they do not change any more, apart from the last two.
export function counts(data, home, now, then, present, known = new Map()) {
  const start = (Math.floor(now / HOUR) - 23) * HOUR;
  return Array.from({ length: 24 }, (_, i) => {
    const ts = start + i * HOUR;
    if (i === 23) return { ts, n: present };
    if (i > 21 || !known.has(ts)) known.set(ts, facts(then(ts + HOUR), home, true).length);
    return { ts, n: known.get(ts) };
  });
}
// Without the recording of the day what is known of it is what has a date: notices, earthquakes,
// fires and situations.
export function rough(data, at) {
  const until = (doc, key) => doc && { ...doc, features: doc.features.filter((f) => f.properties[key] <= at) };
  return { events: until(data.events, "ts"), fires: until(data.fires, "first"), smoke: null, situations: situationsAt(data.situations, at) };
}

// What can be drawn on the map besides the facts: nothing until it is asked for.
const tidy = (marks) => marks.filter((m) => m.at && m.shape !== "house" && m.title);
export const SHOWN = [
  { id: "cameras", name: L("Telecamere", "Cameras"), steps: ["travel/cameras"] },
  { id: "trains", name: L("Treni", "Trains"), steps: ["travel/trains"], rails: true },
  { id: "stations", name: L("Stazioni meteo", "Weather stations"), steps: ["water/temperatures"] },
  { id: "ships", name: L("Navi", "Ships"), steps: ["sea/ships"] },
  { id: "planes", name: L("Aerei", "Aircraft"), steps: ["sky/overhead", "sky/military"] },
  { id: "rivers", name: L("Fiumi", "Rivers"), steps: ["water/rivers"], sign: "water" },
  { id: "wind", name: L("Vento", "Wind"), steps: ["water/wind"], sign: "" },
  { id: "storms", name: L("Temporali", "Storms"), steps: ["water/rain"], sign: "weather" },
  { id: "fogs", name: L("Nebbia", "Fog"), steps: ["travel/fog"], sign: "" },
  { id: "cuts", name: L("Guasti elettrici", "Power cuts"), steps: ["energy/cuts"], sign: "power" },
  { id: "quakes", name: L("Terremoti", "Earthquakes"), steps: ["land/quakes"], sign: "quake" },
  { id: "fires", name: L("Incendi", "Fires"), steps: ["land/fires"], sign: "fire" },
  { id: "pumps", name: L("Distributori", "Fuel stations"), steps: ["energy/fuels"], sign: "pumps", needs: ["pumps"] },
  { id: "probes", name: L("Sonde Internet", "Internet probes"), steps: ["internet/area"], sign: "net", needs: ["atlas"] },
].map((l) => ({ ...l, needs: l.needs || [...new Set(l.steps.flatMap((p) => stageOf(p).needs))].filter((k) => k !== "normal") }));
export function things(layer, data, home) {
  const out = new Map();
  for (const path of layer.steps) {
    try { for (const m of tidy(stageOf(path).build(data, home).marks)) if (!out.has(m.id)) out.set(m.id, m); } catch (error) { console.warn(path, error); }
  }
  return [...out.values()];
}

// From afar a thousand stations would hide the map, and make it slow: some are enough, all those
// close to home, those with trouble and the official ones first. Gives the ids of those to keep.
export function sparse(marks, home, apart = 17, all = 25) {
  const kept = [], ids = new Set(), grave = (m) => ["bad", "mid"].includes(m.tone), rank = (m) => (grave(m) ? 0 : /-mnw-/.test(m.id) ? 2 : 1);
  for (const m of [...marks].sort((a, b) => rank(a) - rank(b))) if (grave(m) || km(home, m.at) <= all || kept.every((k) => km(k, m.at) >= apart)) { kept.push(m.at); ids.add(m.id); }
  return ids;
}
// Everything else, in one line each: the answer that each step of the guided paths gives.
export const step = (path) => { const s = stageOf(path); return { path, name: path === "news/facts" ? L("Notizie", "News") : path === "internet/internet" ? L("Internet nel mondo", "The Internet in the world") : path === "land/fires" ? L("Incendi", "Fires") : path === "energy/cuts" ? L("Corrente", "Electricity") : path === "europe/storms" ? L("Maltempo in Europa", "Bad weather in Europe") : s.name, needs: s.needs, sources: s.sources || [], view: s.view, build: (data, home) => s.build(data, home) }; };
export function answer(one, data, home) {
  let doc = null;
  try { doc = one.build(data, home); } catch (error) { console.warn(one.path, error); }
  const tone = doc?.news?.rank > 0 && ["bad", "mid"].includes(doc.news.tone) ? doc.news.tone : "";
  return { doc, tone, brief: doc ? doc.brief || doc.items[0]?.title || L("nessun dato", "no data") : L("nessun dato", "no data") };
}

// ---- a question in plain words ----
const WORDS = [
  [/^(?:telecamer[ae]|webcam|cams?|cameras?)$/, { layer: "cameras" }], [/^(?:tren[oi]|ferrovi[ae]|trains?|railways?)$/, { kind: "train", layer: "trains", step: "travel/trains" }],
  [/^(?:strad[ae]|autostrad[ae]|incident[ei]|cod[ae]|traffico|roads?|motorways?|accidents?|queues?|traffic)$/, { kind: "road", step: "travel/roads" }], [/^(?:corrente|guast[oi]|elettricita|blackout|luce|power|electricity)$/, { kind: "power", step: "energy/cuts" }],
  [/^(?:temperatur[ae]|gradi|freddo|caldo|termometr[oi]|stazion[ei]|temperatures?|cold)$/, { layer: "stations", step: "water/temperatures" }], [/^(?:meteo|tempo|piogg[ei]a?|piove|neve|temporal[ei]|weather|rain|snow)$/, { kind: "weather", step: "water/rain" }],
  [/^(?:previsioni|domani|forecast|tomorrow)$/, { step: "water/week" }], [/^(?:nebbia|visibilit[aà]|fog)$/, { kind: "road", step: "travel/fog" }], [/^(?:vento|raffiche|wind)$/, { kind: "weather", step: "water/wind" }], [/^(?:fium[ei]|pien[ae]|livell[oi]|rivers?|floods?)$/, { kind: "water", step: "water/rivers" }],
  [/^(?:incendi[o]?|fumo|fires?|smoke)$/, { kind: "fire", step: "land/fires" }], [/^(?:terremot[oi]|scoss[ae]|earthquakes?)$/, { kind: "quake", step: "land/quakes" }], [/^(?:aria|smog|polveri|inquinamento|air)$/, { kind: "air", step: "land/air" }],
  [/^(?:internet|connessione|linea|rete)$/, { kind: "net", step: "internet/line" }], [/^(?:serviz[io]+|services?)$/, { step: "internet/online" }], [/^(?:nav[ei]|traghett[oi]|ships?|ferry|ferries)$/, { layer: "ships", step: "sea/watch" }],
  [/^(?:aere[io]|elicotter[oi]|vol[oi]|cielo|aircraft|planes?|helicopters?|flights?)$/, { kind: "sky", layer: "planes", step: "sky/overhead" }], [/^(?:militar[ei]|military)$/, { layer: "planes", step: "sky/military" }],
  [/^(?:benzina|gasolio|diesel|carburant[ei]|distributor[ei]|petrol|fuel)$/, { step: "energy/fuels" }], [/^(?:prezz[oi]|tariff[ae]|prices?)$/, { step: "energy/tariff" }], [/^(?:notizi[ae]|giornal[ei]|news)$/, { step: "news/facts" }], [/^(?:sirene|allarmi|sirens?)$/, { step: "europe/sirens" }],
];
const EMPTY_WORDS = new Set("a ad al alla alle ai in nel nella su sul sulla sulle per da dal di del della con e o il lo la le gli i un una verso vicino intorno cosa che succede c'e ci sono dove quanto come oggi adesso ora the of on in at to near is are what where now".split(" "));
const plain = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[’`]/g, "'");
const NAMED = { train: L("treni", "trains"), road: L("strade", "roads"), power: L("corrente", "electricity"), weather: L("meteo", "weather"), water: L("fiumi", "rivers"), fire: L("incendi", "fires"), quake: L("terremoti", "earthquakes"), air: L("aria", "air"), net: "Internet", sky: L("cielo", "sky") };
export function understand(text) {
  const words = plain(text).replace(/\b(a|ss|sp|sr)\s(\d{1,3})\b/g, "$1$2").split(/[^\p{L}\d']+/u).filter(Boolean), out = { kinds: new Set(), layers: new Set(), steps: new Set(), late: false, rest: [], said: [] };
  for (const w of words) {
    const known = WORDS.find(([r]) => r.test(w))?.[1];
    if (known) { if (known.kind) out.kinds.add(known.kind); if (known.layer) out.layers.add(known.layer); if (known.step) out.steps.add(known.step); const name = NAMED[known.kind] || SHOWN.find((l) => l.id === known.layer)?.name.toLowerCase() || step(known.step).name.toLowerCase(); if (!out.said.includes(name)) out.said.push(name); }
    else if (/^(?:ritard[oi]|late|delay(?:s|ed)?)$/.test(w)) out.late = true;
    else if (!EMPTY_WORDS.has(w)) out.rest.push(w);
  }
  if (out.late) { out.said.push(L("in ritardo", "late")); if (!out.kinds.size) { out.kinds.add("train"); out.layers.add("trains"); } }
  out.topic = out.kinds.size + out.layers.size + out.steps.size > 0;
  return out;
}
// Whether the words that are not a topic are in the text: "A7" is not in "A71".
export const says = (rest, ...texts) => { const t = ` ${plain(texts.join(" ")).replace(/[^\p{L}\d']+/gu, " ")} `; return rest.every((w) => (/\d$/.test(w) ? t.includes(` ${w} `) : t.includes(` ${w}`))); };
const spoken = (m) => [m.title, m.detail, ...(m.rows || []).flat(), ...(m.board || []).map((t) => t.to)].filter((x) => typeof x === "string");
export function find(asked, all, layers, home) {
  const wanted = (m) => says(asked.rest, ...spoken(m)) && (!asked.late || m.run?.train.late >= 5);
  const hits = all.filter((f) => (!asked.topic || asked.kinds.has(f.kind)) && wanted(f.mark)), ids = new Set(hits.map((f) => f.id)), marks = new Map();
  for (const id of asked.layers) for (const m of layers[id] || []) if (!ids.has(m.id) && !marks.has(m.id) && wanted(m) && (id !== "trains" || m.run)) marks.set(m.id, { mark: m, layer: id, km: km(home, m.at) });
  return { facts: hits, things: [...marks.values()].sort((a, b) => a.km - b.km), steps: [...new Set([...asked.steps, ...(asked.late ? ["travel/trains"] : [])])] };
}
