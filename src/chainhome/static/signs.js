// The sign of a road, the same everywhere: white on green for motorways, white on blue for the other
// roads, as they stand beside the road. It keeps its own shape, so it stands beside the words, never in
// the middle of them: the name of the road is taken out of the text and becomes the sign.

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
    const name = motorway(road) && /^ \p{Lu}[^,:]*?-\p{Lu}[^,:]*(?=,|$)/u.exec(said.slice(at)); if (name && (out.trim() || said.length > at + name[0].length)) at += name[0].length; }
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
export const ICONS = {
  crash: "M12 2l2.5 6 6-2-3 5.5 5 3.5-6.5 .5L15 22l-3-5-4 5 .5-6.5L2 14l5-3L4 5l6 3z", queue: "M2 10l1.5-5h7L12 10v3H2zM4.5 13v2M9.5 13v2M12 19l1.5-5h7L22 19v3H12zM2 19h7",
  stopped: "M3 12l2.5-6h13L21 12v6H3zM3 12h18M6.5 18v2.500M17.5 18v2.5", works: "M10 3h4l5 16H5zM8.3 9h7.400M6.7 14h10.600M3 20.500h18", closed: "M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18M7 12h10",
  hazard: "M12 4L22 20H2zM12 10v4M12 17v.1", snow: "M12 2v20M3.5 7l17 10M20.5 7l-17 10M9 4l3 3 3-3M9 20l3-3 3 3", fog: "M4 6h16M7 11h13M4 16h12M9 21h10", flood: "M3 8c3-3 6 3 9 0s6 3 9 0M3 14c3-3 6 3 9 0s6 3 9 0M3 20c3-3 6 3 9 0s6 3 9 0",
  slide: "M2 20L10 5l4 6M15 15h3v3h-3zM19 9h2v2h-2zM9 20h13", storm: "M6 13a4 4 0 0 1 1-8 5 5 0 0 1 10 1 3.5 3.5 0 0 1 1 7M13 11l-3 5h4l-3 6", shield: "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM12 8v5M12 16v.1", notice: "M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18M12 11v6M12 7v.1",
  power: "M13 2L5 14h6l-1 8 9-12h-7z", water: "M12 3l6 9a7 7 0 1 1-12 0z", train: "M6 3h12v14H6zM6 11h12M8 17l-2 4M16 17l2 4", planes: "M12 2v20M3 13l9-4 9 4M8 21h8", fire: "M12 3c1 5 6 7 6 12a6 6 0 0 1-12 0c0-3 2-4 2-7 2 1 4-2 4-5z", quake: "M2 12h5l3-8 4 16 3-8h5", air: "M4 9h16M4 14h12M8 19h12M8 4h8", wind: "M3 9h11a3 3 0 1 0-3-3M3 14h15a3 3 0 1 1-3 3",
  rain: "M6 13a4 4 0 0 1 1-8 5 5 0 0 1 10 1 3.5 3.5 0 0 1 1 7zM8 17v3M12 17v4M16 17v3", cameras: "M3 7h12v10H3zM15 11l6-3v8l-6-3", net: "M3 9a13 13 0 0 1 18 0M7 14a7 7 0 0 1 10 0M12 19v.1", temp: "M12 3v10M9 14a4 4 0 1 0 6 0V3H9z", ships: "M3 14h18l-3 6H6zM12 14V4M7 9h10", pumps: "M5 21V4h9v17M3 21h13M7 8h5M14 11h3v6a2 2 0 0 0 4 0V8l-3-3", clock: "M12 7v6l4 2M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18",
};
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
