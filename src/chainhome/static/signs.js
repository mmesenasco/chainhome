// The sign of a road, the same everywhere: white on green for motorways, white on blue for the other
// roads, as they stand beside the road. It keeps its own shape, so it stands beside the words, never in
// the middle of them: the name of the road is taken out of the text and becomes the sign.

import { GLYPHS } from "./glyphs.js";

const ROAD = /(?<![\p{L}\d-])(A\d{1,2}|T[1-4]|S[SP] ?\d{1,3}(?:bis|ter|var)?)(?![\p{L}\d])/gu;
const LINKS = /(?:^|\s)(?:sulla|sulle|sull['’]|dalla|della|nella|alla|on the|of the)\s*$/i;
export const GREEN_SIGN = "#00843d", BLUE_SIGN = "#0a58a8";
const motorway = (road) => /^[AT]/.test(road), spaced = (road) => road.replace(/^([A-Z]+) ?/, "$1 ");
export const ground = (road) => (motorway(road) ? GREEN_SIGN : BLUE_SIGN);
// "Nebbia, A15 Parma-La Spezia" becomes { text: "Nebbia, Parma-La Spezia", roads: ["A15"] }.
export function apart(title) {
  const roads = []; let out = "", at = 0; const said = String(title ?? "");
  for (const m of said.matchAll(ROAD)) { out += said.slice(at, m.index).replace(LINKS, " "); at = m.index + m[0].length; const road = m[1].replace(" ", ""); if (!roads.includes(road)) roads.push(road);
    // "A15 Parma-La Spezia": the name of the motorway says again what the sign says.
    const name = motorway(road) && /^ \p{Lu}[^,:]*?\s?-\s?\p{Lu}[^,:]*(?=,|$)/u.exec(said.slice(at)); if (name && (out.trim() || said.length > at + name[0].length)) at += name[0].length; }
  if (!roads.length) return { text: said, roads };
  const text = (out + said.slice(at)).replace(/\(\s*\)/g, "").replace(/\s+/g, " ").replace(/(?:\s*[,:]\s*)+([,:])/g, "$1").replace(/\s+([,.:])/g, "$1").replace(/^[\s,:]+|[\s,:]+$/g, "");
  return { text: text.replace(/^./u, (c) => c.toUpperCase()), roads };
}
const SVG = "http://www.w3.org/2000/svg";
const node = (tag, props, ...inside) => { const n = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(props)) n.setAttribute(k, v); n.append(...inside); return n; };
// Measures on a side of 100, as the sign of the motorways is drawn: a square with a frame of eight sides.
const FRAME = "M14 9L50 2.5L86 9Q91 10 92 14L97.5 50L92 86Q91 90 86 91L50 97.5L14 91Q9 90 8 86L2.5 50L8 14Q9 10 14 9Z";
export const shape = (road) => { const n = spaced(road).length, wide = motorway(road) ? 100 : 44 + n * 21; return { wide, frame: motorway(road) ? FRAME : `M9 5H${wide - 9}Q${wide - 5} 5 ${wide - 5} 9V91Q${wide - 5} 95 ${wide - 9} 95H9Q5 95 5 91V9Q5 5 9 5Z`, letters: motorway(road) ? (n > 3 ? 40 : 50) : 40, text: spaced(road) }; };
export function shield(road, size = 34) {
  const s = shape(road);
  return node("svg", { class: "shield", width: Math.round(size * s.wide / 100), height: size, viewBox: `0 0 ${s.wide} 100`, role: "img", "aria-label": s.text },
    node("rect", { width: s.wide, height: 100, rx: 3, fill: ground(road) }), node("path", { d: s.frame, fill: "none", stroke: "#fff", "stroke-width": size < 30 ? 4 : 3 }),
    node("text", { x: s.wide / 2, y: 50 + s.letters * 0.36, "text-anchor": "middle", fill: "#fff", "font-size": s.letters, "font-weight": 700, "font-family": "Archivo, system-ui, sans-serif", textLength: Math.min(s.wide - 22, s.text.length * s.letters * 0.56), lengthAdjust: "spacingAndGlyphs" }, s.text));
}
// The signs of a title, to stand on its side.
export const shields = (roads, size = 32) => { const box = document.createElement("span"); box.className = "plates"; box.append(...roads.slice(0, 3).map((r) => shield(r, size))); return box; };
// The same sign on a canvas, with its corner at x, y.
export function paintSign(pen, road, x, y, size) {
  const s = shape(road); pen.save(); pen.translate(x, y); pen.scale(size / 100, size / 100);
  pen.fillStyle = ground(road); pen.fillRect(0, 0, s.wide, 100); pen.strokeStyle = "#fff"; pen.lineWidth = 4; pen.stroke(new Path2D(s.frame));
  pen.fillStyle = "#fff"; pen.font = `700 ${s.letters}px Archivo, system-ui, sans-serif`; pen.textAlign = "center"; pen.fillText(s.text, s.wide / 2, 50 + s.letters * 0.36, s.wide - 20); pen.restore();
}
export const wideOf = (road, size) => size * shape(road).wide / 100;

// ---- the icon of an event: what it is, before reading. The same on the map and in the lists ----
export const ICONS = { ...GLYPHS,
  air: "M4 9h16M4 14h12M8 19h12M8 4h8", net: "M3 9a13 13 0 0 1 18 0M7 14a7 7 0 0 1 10 0M12 19v.1", temp: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z", clock: "M12 7v6l4 2M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18",
};
// The tile of an event is a small road sign: its ground says how serious it is.
export const TILE = { bad: ["#d0161b", "#ffffff"], mid: ["#f5b94a", "#15110a"] };
export const tile = (tone) => TILE[tone] || (/^#/.test(tone || "") ? [tone, "#15110a"] : ["#14181b", "#c9d1d6"]);
// An icon on a canvas, on a square of 24.
export function paintIcon(c, d, ink, w = 2.3) {
  const g = typeof d === "string" ? { s: d, w } : d;
  if (g.f) { c.fillStyle = ink; c.fill(new Path2D(g.f), "evenodd"); }
  if (g.s) { c.lineWidth = g.w; c.strokeStyle = ink; c.stroke(new Path2D(g.s)); }
}
// The sign of an event for a map: a picture of 80 dots, twice as dense as the screen. `on` is the open one.
export function paintTile(c, d, tone, on = false) {
  const side = on ? 33 : 30, from = (40 - side) / 2, [back, line] = tile(tone), round = (grow, r) => { c.beginPath(); c.roundRect(from - grow, from - grow, side + grow * 2, side + grow * 2, r); };
  round(on ? 2.5 : 1, 5); c.fillStyle = on ? "#ffffff" : "#0b0d0f"; c.fill(); round(0, 4); c.fillStyle = back; c.fill(); round(-1.6, 2.6); c.lineWidth = 1.4; c.strokeStyle = line; c.stroke();
  const size = side * 0.7; c.translate(20 - size / 2, 20 - size / 2); c.scale(size / 24, size / 24); c.lineCap = "butt"; paintIcon(c, d, line);
}
const BY_ID = { cut: "power", river: "water", gauge: "water", train: "train", rail: "train", line: "train", quake: "quake", shake: "quake", fire: "fire", air: "air", plane: "planes", liner: "planes", ship: "ships", cam: "cameras", wind: "wind", storm: "storm", cell: "storm", bolt: "storm", alert: "shield", town: "shield", siren: "shield", probe: "net", pump: "pumps", temp: "temp", trip: "clock" };
const BY_WORD = [[/^(?:incident|accident)/i, "crash"], [/^(?:cod[ae]|traffico|rallentament|queue|traffic|jam|slow)/i, "queue"], [/^(?:veicolo|stopped|broken)/i, "stopped"], [/^(?:lavori|corsia|works|roadworks|lane)/i, "works"], [/neve|ghiaccio|snow|\bice\b/i, "snow"], [/nebbia|\bfog/i, "fog"], [/frana|landslide/i, "slide"], [/allaga|alluvion|flood/i, "flood"],
  [/chius|closed|closure/i, "closed"], [/temporal|fulmin|thunder|lightning/i, "storm"], [/piogg|rain/i, "rain"], [/vento|raffic|wind|gust/i, "wind"], [/allert|warning/i, "shield"], [/guasto|corrente|power/i, "power"], [/terremot|scoss|quake/i, "quake"], [/incendi|fire/i, "fire"], [/\btren[oi]|\btrain/i, "train"], [/pericolo|ostacol|hazard|obstacle|animali|oggett/i, "hazard"]];
const BY_KIND = { road: "hazard", train: "train", power: "power", weather: "rain", water: "water", sky: "planes", fire: "fire", quake: "quake", air: "air", net: "net" };
export function iconOf({ id = "", title = "", kind = "", detail = "" } = {}) {
  const known = BY_ID[/^([a-z]+)-/.exec(id)?.[1]]; if (known) return known;
  const word = BY_WORD.find(([says]) => says.test(title))?.[1]; if (word) return word;
  // A plain notice says what it is in its first words: "Oggetti in carreggiata".
  if (/^(?:road|jam)-/.test(id)) { const start = detail.split(" ").slice(0, 3).join(" "); return BY_WORD.find(([says]) => says.test(start))?.[1] || "notice"; }
  return BY_KIND[kind] || "";
}
// Names of places hold the name of a road too ("Rubiera SS 9" is a gauge): only what stands on a road has its sign.
export const plated = (title, id = "") => (/^(?:river|gauge|air|st|temp|wind|cut|pump|plug|plane|liner|train|line)-/.test(id) ? { text: title, roads: [] } : apart(title));

// Where each motorway of the north of Italy goes.
export const GOES = { A1: "Milano-Napoli", A4: "Torino-Trieste", A5: "Torino-Aosta", A6: "Torino-Savona", A7: "Milano-Genova", A8: "Milano-Varese", A9: "Lainate-Chiasso", A10: "Genova-Ventimiglia", A11: "Firenze-Pisa", A12: "Genova-Rosignano", A13: "Bologna-Padova", A14: "Bologna-Taranto", A15: "Parma-La Spezia", A21: "Torino-Brescia", A22: "Modena-Brennero", A26: "Genova-Gravellona", A32: "Torino-Bardonecchia", A33: "Asti-Cuneo", A35: "Brescia-Milano", A36: "Pedemontana Lombarda", A50: "Tangenziale Ovest di Milano", A51: "Tangenziale Est di Milano", A52: "Tangenziale Nord di Milano", A55: "Tangenziale di Torino", A58: "Tangenziale Est Esterna di Milano" };
