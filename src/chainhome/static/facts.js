// The list of the desk: at most ten facts, the gravest and the nearest first. They are what the
// steps of the guided paths already find, in the same words, and what the engine joins together.
import { L, LOCALE, THEMES, TOLD, km } from "./themes.js";

export const MOST = 10;
const HOUR = 3600;
// Each step whose findings can be a fact: what kind they are, and how far from home they still matter.
// The last word marks those that can be told for an earlier hour too. What the papers write is not
// here: most of it is not going on now, and the engine already uses the accidents and the fires.
const STEPS = [
  ["now/ours", "", 400, true], ["travel/roads", "road", 60, true], ["travel/trains", "train", 60], ["energy/cuts", "power", 60],
  ["water/rivers", "water", 60, true], ["water/alerts", "weather", 60], ["water/wind", "weather", 60], ["land/fires", "fire", 60, true], ["land/quakes", "quake", 150, true],
  ["internet/line", "net", 60], ["internet/area", "net", 60],
];
const KIND = { quake: "quake", storm: "weather", flood: "water", fire: "fire", power: "power", line: "net", network: "net", trains: "train", road: "road", air: "air", warning: "weather", grid: "power", gnss: "sky", space: "sky", tension: "sky", aircraft: "sky", disaster: "quake" };
export const KINDS = { road: L("Strade", "Roads"), train: L("Treni", "Trains"), power: L("Corrente", "Power"), weather: L("Meteo", "Weather"), water: L("Fiumi", "Rivers"), fire: L("Incendi", "Fires"), quake: L("Terra", "Earth"), air: L("Aria", "Air"), net: "Internet", sky: L("Cielo", "Sky") };
const stageOf = (path) => { const [theme, step] = path.split("/"), s = THEMES.find((t) => t.id === theme).stages.find((x) => x.id === step); return s.core || s; };
export const NEEDS = [...new Set(STEPS.flatMap(([path]) => stageOf(path).needs))].filter((k) => !["jams", "normal", "records", "flood", "seveso"].includes(k));

const late = (m) => m.run?.train.late ?? Infinity;
const RANK = { bad: 0, mid: 1, quiet: 2 };
const upper = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const far = (d) => (d < 1 ? L("vicino a casa", "close to home") : L(`a ${Math.round(d).toLocaleString(LOCALE)} km da casa`, `${Math.round(d).toLocaleString(LOCALE)} km from home`));
export const why = (f) => L(`In lista perché ${{ bad: "grave", mid: "da seguire", quiet: "ancora aperta, senza segnali nuovi" }[f.tone]}, ${far(f.km)}.`, `Listed because it is ${{ bad: "serious", mid: "worth following", quiet: "still open, with no new sign" }[f.tone]}, ${far(f.km)}.`);

// The situations as they were: those begun by then and not over yet.
export const situationsAt = (doc, at) => doc && { ...doc, open: [...doc.open, ...doc.closed].filter((s) => s.start <= at && (!s.closed || s.closed > at)).map((s) => ({ ...s, closed: null, fading: false })), closed: [] };

export function facts(data, home, past = false) {
  const out = [], kinds = new Map((data.situations?.open || []).map((s) => [`sit-${s.id}`, s.kind]));
  for (const [path, kind, reach, told] of STEPS) {
    if (past && !told) continue;
    const stage = stageOf(path);
    let doc = null;
    try { if (stage.needs.some((k) => k !== "normal" && data[k])) doc = stage.build(data, home); } catch (error) { console.warn(path, error); }
    for (const m of doc?.items || []) {
      const at = m.at || (path === "internet/line" ? home : null), d = at ? km(home, at) : null;
      if (!at || d > reach || !(m.tone in RANK) || (m.tone === "quiet" && path !== "now/ours")) continue;
      if (late(m) < 10) continue; // a few minutes are no news
      const of = kinds.get(m.id);
      // One signal is told once: the situation that already holds it comes first.
      if (!of && out.some((f) => f.of && (TOLD[f.of] || []).includes(stage.id) && km(f.at, at) < 12)) continue;
      if (out.some((f) => f.id === m.id)) continue;
      out.push({ id: m.id, kind: KIND[of] || kind, of, tone: m.tone, title: upper(m.title), line: m.detail || "", km: d, at, mark: { ...m, at } });
    }
  }
  return out.sort((a, b) => RANK[a.tone] - RANK[b.tone] || a.km - b.km);
}
// What was already seen goes to the bottom, unless it has become worse since.
export const seenNow = (f, seen) => seen[f.id] != null && RANK[seen[f.id].tone] <= RANK[f.tone];
export const inOrder = (all, seen) => [...all.filter((f) => !seenNow(f, seen)), ...all.filter((f) => seenNow(f, seen))];

// How many signals began in each of the last 24 hours, for the line of time.
export function hours(data, home, now) {
  const start = (Math.floor(now / HOUR) - 23) * HOUR, out = Array.from({ length: 24 }, (_, i) => ({ ts: start + i * HOUR, n: 0 }));
  const add = (ts) => { const i = Math.floor((ts - start) / HOUR); if (i >= 0 && i < 24) out[i].n++; };
  const REACH = { road: 60, rail: 60, earthquake: 150 };
  for (const { geometry, properties: p } of data.events?.features || []) if (REACH[p.kind] && p.what !== "cleared" && !p.over && geometry?.type === "Point" && km(home, geometry.coordinates) <= REACH[p.kind]) add(p.ts);
  for (const s of [...(data.situations?.open || []), ...(data.situations?.closed || [])]) if (km(home, [s.lon, s.lat]) <= 60) add(s.start);
  return out;
}

// What can be drawn on the map besides the facts: nothing until it is asked for.
const tidy = (marks) => marks.filter((m) => m.at && m.shape !== "house" && m.title);
export const SHOWN = [
  { id: "cameras", name: L("Telecamere", "Cameras"), steps: ["travel/cameras"] },
  { id: "trains", name: L("Treni", "Trains"), steps: ["travel/trains"], rails: true },
  { id: "stations", name: L("Stazioni meteo", "Weather stations"), steps: ["water/temperatures"] },
  { id: "ships", name: L("Navi", "Ships"), steps: ["sea/ships"] },
  { id: "planes", name: L("Aerei", "Aircraft"), steps: ["sky/overhead", "sky/military"] },
].map((l) => ({ ...l, needs: [...new Set(l.steps.flatMap((p) => stageOf(p).needs))].filter((k) => k !== "normal") }));
export function things(layer, data, home) {
  const out = new Map();
  for (const path of layer.steps) {
    try { for (const m of tidy(stageOf(path).build(data, home).marks)) if (!out.has(m.id)) out.set(m.id, m); } catch (error) { console.warn(path, error); }
  }
  return [...out.values()];
}
