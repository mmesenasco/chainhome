// What lies under the marks: the dark map, the map of the Region, or a picture from space. Of a
// picture the page always says when it was taken, by whom, and how much of it is only cloud.
import { L, LOCALE, clock, now } from "./themes.js";
import { el } from "./card.js";

const GROUPS = [
  { id: "paper", name: L("Mappe e foto di base", "Maps and plain photographs") },
  { id: "now", name: L("Dal satellite, ogni 10 minuti", "From space, every 10 minutes"), about: L("Meteosat, dettaglio 1-2 km", "Meteosat, detail 1-2 km") },
  { id: "daily", name: L("Dal satellite, una volta al giorno", "From space, once a day"), about: L("NASA, dettaglio 250-750 m", "NASA, detail 250-750 m") },
  { id: "sharp", name: L("Dal satellite, da vicino", "From space, close up"), about: L("Ogni pochi giorni, dettaglio 10-100 m", "Every few days, detail 10-100 m") },
];
const WAYS = {
  clear: [L("Foto senza nubi", "Photograph without clouds"), L("Mosaico di un anno intero: per vedere i luoghi, non il momento", "Made of a whole year: to see places, not a moment")],
  region: [L("Carta della Regione", "Map of the Region"), L("Strade, case e boschi, solo Piemonte", "Roads, houses and woods, Piedmont only")],
  now: [L("Visibile", "Visible"), L("Nubi e terreno; di notte le luci delle città sono un disegno fisso", "Clouds and ground; at night the city lights are a fixed drawing")],
  now_heat: [L("Termico", "Thermal"), L("Chiaro è freddo: le nubi alte", "Light is cold: the high clouds")],
  now_fog: [L("Nebbia e nubi basse", "Fog and low clouds"), L("Solo col buio: nebbia e nubi basse in verde chiaro", "Only in the dark: fog and low clouds in pale green")],
  day: [L("Visibile", "Visible"), L("Il passaggio del primo pomeriggio", "The pass of the early afternoon")],
  snow: [L("Neve e nubi", "Snow and clouds"), L("Neve in azzurro, nubi basse in bianco, boschi in verde", "Snow in light blue, low clouds in white, woods in green")],
  night_heat: [L("Termico di notte", "Thermal at night"), L("Verso le due: chiaro è caldo", "About two in the morning: light is warm")],
  lights: [L("Luci notturne", "Lights at night"), L("Verso le due: città, strade illuminate, nubi sotto la luna", "About two in the morning: towns, lit roads, clouds under the moon")],
  colour: [L("Visibile", "Visible"), L("Colori naturali: campi, boschi, paesi; non le singole case", "Natural colours: fields, woods, towns; not single houses")],
  infrared: [L("Infrarosso", "Infrared"), L("Piante vive in rosso, acqua in nero", "Living plants in red, water in black")],
  green: [L("Vigore delle piante", "Strength of the plants"), L("Indice NDVI; anche le nubi vengono rosse", "NDVI index; clouds come out red too")],
  water: [L("Umidità e bruciato", "Moisture and burns"), L("Acqua in blu scuro, piante in verde, terra nuda o bruciata in rosa e bruno", "Water in dark blue, plants in green, bare or burnt ground in pink and brown")],
  heat: [L("Termico", "Thermal"), L("Temperatura del suolo a metà mattina, 100 m", "Temperature of the ground in mid morning, 100 m")],
  radar: [L("Radar (SAR)", "Radar (SAR)"), L("Vede di notte e sotto le nubi: acqua nera, case chiare", "Sees at night and under cloud: water black, houses bright")],
  radar_colour: [L("Radar a colori", "Radar in colour"), L("Campi in viola, boschi e colline in giallo e verde, case chiare", "Fields in purple, woods and hills in yellow and green, houses bright")],
};
const SCALES = { green: ["#a50026,#f46d43,#fee08b,#d9ef8b,#66bd63,#006837", () => [L("terra, acqua", "soil, water"), L("piante fitte", "thick plants")]], heat: ["#000004,#420a68,#932667,#dd513a,#fca50a,#fcffa4", (o) => [`${o.lo ?? -5}°`.replace("-", "−"), `${o.hi ?? 25}°`]] };
const SATELLITE = { "sentinel-2a": "Sentinel-2A", "sentinel-2b": "Sentinel-2B", "sentinel-2c": "Sentinel-2C", "sentinel-1a": "Sentinel-1A", "sentinel-1c": "Sentinel-1C", "sentinel-1d": "Sentinel-1D", "landsat-8": "Landsat 8", "landsat-9": "Landsat 9" };
export const wayName = (id) => WAYS[id]?.[0] || L("Mappa scura", "Dark map");

const date = (o, options) => (o.ts ? new Date(o.ts * 1000) : new Date(`${o.day}T12:00:00`)).toLocaleDateString(LOCALE, options), upper = (s) => s.replace(/^./, (c) => c.toUpperCase());
const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(), percent = (v) => `${Math.round(v * 100)}%`;
export function age(o) {
  if (o.ts && now() - o.ts < 6 * 3600) { const m = Math.round((now() - o.ts) / 60); return m < 60 ? L(`${m} minuti fa`, `${m} minutes ago`) : L(`${Math.round(m / 60)} ${Math.round(m / 60) === 1 ? "ora" : "ore"} fa`, `${Math.round(m / 60)} h ago`); }
  const days = Math.round((midnight(new Date(now() * 1000)) - midnight(o.ts ? new Date(o.ts * 1000) : new Date(`${o.day}T12:00:00`))) / 86400000);
  return days <= 0 ? L("oggi", "today") : days === 1 ? L("ieri", "yesterday") : L(`${days} giorni fa`, `${days} days ago`);
}
// The picture to show first: new, but also clear and whole. A tenth of the area missing weighs as
// much as five days, a tenth under cloud as four.
const weight = (o) => (o.ts ? (now() - o.ts) / 86400 : (Date.now() - Date.parse(o.day)) / 86400000) + 50 * (1 - (o.cover ?? 1)) + 40 * (o.cloud ?? 0);
export const best = (kind) => (kind.group === "paper" ? kind.looks[0] : kind.looks.reduce((m, o) => (!m || weight(o) < weight(m) ? o : m), undefined));
export const taken = (o) => (o.year ? L(`Edizione ${o.year}`, `Edition of ${o.year}`) : `${upper(date(o, { weekday: "long", day: "numeric", month: "long" }))}${o.ts ? L(`, ore ${clock(o.ts)}`, `, ${clock(o.ts)}`) : ""}`);
export function told(kind, o) {
  if (kind.group === "paper") return "";
  const who = kind.group === "now" ? "Meteosat" : kind.group === "daily" ? "NOAA-20" : SATELLITE[o.sat] || o.sat, seen = o.cover == null ? "" : o.cover > 0.97 ? "" : L(`vede il ${percent(o.cover)} della zona`, `sees ${percent(o.cover)} of the area`);
  return [who, seen, o.cloud == null ? "" : o.cloud < 0.03 ? L("senza nubi", "no cloud") : L(`${percent(o.cloud)} sotto le nubi`, `${percent(o.cloud)} under cloud`)].filter(Boolean).join(", ");
}

export function menu(space, chosen, pick) {
  const option = (id, name, line, when, off) => { const b = el("button", { className: "way", disabled: off }, el("i"), el("span", {}, el("b", { textContent: name }), el("small", { textContent: line })), el("em", { textContent: when })); b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(chosen === id)); b.onclick = () => pick(id); return b; };
  return GROUPS.flatMap((g) => {
    const kinds = (space?.kinds || []).filter((k) => k.group === g.id), rows = kinds.map((k) => { const o = best(k); return option(k.id, ...WAYS[k.id], !o ? L("non ancora", "not yet") : o.year ? String(o.year) : k.group === "now" ? clock(o.ts) : date(o, { day: "numeric", month: "short" }), !o); });
    if (g.id === "paper") rows.unshift(option("", L("Mappa scura", "Dark map"), L("Quella di sempre, fa risaltare i segnali", "The usual one, it brings out the signs"), ""));
    return rows.length ? [el("h3", { textContent: g.name }, g.about ? el("small", { textContent: g.about }) : ""), ...rows] : [];
  });
}

// What to lay beside a picture: the best one that is older; if it is the oldest, the best of the rest.
export function earlier(kind, o) {
  const when = (x) => x.ts ?? Date.parse(x.day) / 1000, rest = kind.looks.filter((x) => x.id !== o.id), old = rest.filter((x) => when(x) < when(o) && (kind.group !== "now" || when(o) - when(x) >= 3600));
  return best({ ...kind, looks: old.length ? old : rest });
}
export const brief = (kind, o) => (kind.group === "now" ? clock(o.ts) : date(o, { day: "numeric", month: "short" }));

// The same label when its window is shut: what it is, when it was taken, whose it is.
export function slim(kind, o, open) {
  const b = el("button", { className: "chip-stamp", title: L("Cambia sfondo o data", "Change background or date") }, el("span", {}, el("b", { textContent: wayName(kind.id) }), o.year ? taken(o) : `${taken(o)}, ${age(o)}`), el("small", { textContent: credit(kind, o) }));
  b.onclick = open; return b;
}
const credit = (kind, o) => kind.credit.replace("{year}", new Date(o.ts ? o.ts * 1000 : Date.now()).getFullYear());
// The label of the picture: first of all its date.
export function stamp(kind, o, { pick, close, bare, toggle, other, compare, pickOther }) {
  const scale = SCALES[kind.id], shut = el("button", { className: "close", ariaLabel: L("Chiudi, lo sfondo resta", "Close, the background stays"), title: L("Chiudi, lo sfondo resta", "Close, the background stays"), textContent: "×" }), only = el("button", { className: "only", ariaPressed: String(bare), textContent: L("Solo immagine", "Picture only") });
  const both = el("button", { className: "only", ariaPressed: String(Boolean(other)), textContent: L("Confronta", "Compare") });
  shut.onclick = close; only.onclick = toggle; both.onclick = compare;
  const row = (chosen, act) => (kind.looks.length > 1 ? el("div", { className: "looks" }, ...kind.looks.slice(0, 30).map((x) => {
    const b = el("button", { ariaPressed: String(x.id === chosen.id), title: `${taken(x)}. ${told(kind, x)}` }, el("b", { textContent: kind.group === "now" ? clock(x.ts) : date(x, { day: "numeric", month: "short" }) }), kind.group === "sharp" ? el("small", { textContent: x.cloud != null ? L(`nubi ${percent(x.cloud)}`, `cloud ${percent(x.cloud)}`) : clock(x.ts) }) : "");
    b.onclick = () => act(x.id); return b;
  })) : "");
  const named = (name, x) => el("h4", {}, name, el("b", { textContent: brief(kind, x) }), el("span", { textContent: told(kind, x) })), choices = other ? [named(L("A sinistra", "Left"), other), row(other, pickOther), named(L("A destra", "Right"), o), row(o, pick)] : [row(o, pick)];
  const bar = scale ? el("div", { className: "scale-bar" }, el("span", { textContent: scale[1](o)[0] }), el("i"), el("span", { textContent: scale[1](o)[1] })) : ""; if (bar) bar.children[1].style.background = `linear-gradient(90deg,${scale[0]})`;
  return [el("div", { className: "when" }, el("span", {}, el("strong", { textContent: taken(o) }), o.year ? "" : el("em", { textContent: age(o) })), kind.looks.length > 1 ? both : "", other ? "" : only, shut), el("p", { textContent: [wayName(kind.id), kind.metres ? L("un punto è ", "one dot is ") + (kind.metres < 1000 ? `${kind.metres} m` : `${kind.metres / 1000} km`) : "", told(kind, o)].filter(Boolean).join(", ") }), other ? "" : el("p", { className: "about", textContent: WAYS[kind.id][1] }), bar, ...choices, el("small", { textContent: credit(kind, o) })];
}
export const tiles = (kind, o) => ({ type: "raster", tiles: [kind.tiles || `${location.origin}/api/space/${kind.id}/${o.id}/{z}/{x}/{y}.png`], tileSize: kind.tiles || kind.group === "sharp" ? 256 : 512, minzoom: kind.zooms[0], maxzoom: kind.zooms[1] });
