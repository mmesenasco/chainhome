// One alphabet for both views: the same thing has the same shape and the same colour everywhere.
export const NIGHT = "#0B0D0F";
export const TONES = { bad: "#FF7A66", mid: "#FFC55C", ok: "#6FDCA4", quiet: "#8B979E" };

// Drawn on a square of 40, pointing north.
export const SHAPES = {
  dot: "M10 20a10 10 0 1 0 20 0a10 10 0 1 0-20 0z", ring: "M9 20a11 11 0 1 0 22 0a11 11 0 1 0-22 0z",
  arrow: "M20 4L33 20H25V36H15V20H7z",
  square: "M16 10h8a6 6 0 0 1 6 6v8a6 6 0 0 1-6 6h-8a6 6 0 0 1-6-6v-8a6 6 0 0 1 6-6z",
  drop: "M20 6C27 15 31 19 31 24A11 11 0 0 1 9 24C9 19 13 15 20 6z", flame: "M21 5C22 13 31 15 31 24A11 11 0 0 1 9 24C9 18 14 17 14 11C18 13 20 11 21 5z",
  camera: "M11 12h10a5 5 0 0 1 5 5v2l9-5v13l-9-5v2a5 5 0 0 1-5 5H11a5 5 0 0 1-5-5v-7a5 5 0 0 1 5-5z",
  plane: "M20 3L23 15L36 23V27L23 23L22 31L26 35L20 34L14 35L18 31L17 23L4 27V23L17 15z",
  heli: "M20 9c4 0 6 3.500 6 8s-2 7.500-4.300 9.500l-.7 6.500h3.500v3h-9v-3H19l-.7-6.500C16 24.500 14 21.500 14 17s2-8 6-8zM6.500 5L35 28l-2 2.500L4.500 7.500zM33.500 5l2 2.500L7 30.500L5 28z",
  ship: "M20 4C27 12 28 18 28 34H12C12 18 13 12 20 4z", house: "M20 6L34 18H30V33H10V18H6z", page: "M14 8h12a4 4 0 0 1 4 4v16a4 4 0 0 1-4 4H14a4 4 0 0 1-4-4V12a4 4 0 0 1 4-4z",
  bolt: "M23 4L9 23H18L15 36L31 16H21z", sign: "M20 7L34.500 31.500H5.500z",
  train: "M13 5h14a5 5 0 0 1 5 5v15a5 5 0 0 1-4 4.900L31 35h-4.500l-2.300-4.500h-8.400L13.500 35H9l3-5.100A5 5 0 0 1 8 25V10a5 5 0 0 1 5-5z",
};
// What is written on some of them, in the colour of the night.
const INSIDE = { page: "M14.500 15h11M14.500 20h11M14.500 25h6.500", sign: "M20 15.500v7.500M20 27v.1", train: "M13 12h14v6.500H13zM14.500 25h.1M25.500 25h.1" };

export function picture(shape, fill) {
  const canvas = Object.assign(document.createElement("canvas"), { width: 80, height: 80 }), c = canvas.getContext("2d");
  if (SHAPES[shape]) { // any other name is a mark that can be touched but not seen
    const path = new Path2D(SHAPES[shape]);
    c.scale(2, 2); c.lineJoin = c.lineCap = "round"; c.strokeStyle = NIGHT; c.fillStyle = fill;
    if (shape === "ring") { c.lineWidth = 7; c.stroke(path); c.lineWidth = 3.5; c.strokeStyle = fill; c.stroke(path); c.globalAlpha = 0.25; c.fill(path); }
    else { c.lineWidth = 5; c.stroke(path); c.fill(path); }
    if (INSIDE[shape]) { c.lineWidth = 2.6; c.strokeStyle = NIGHT; c.stroke(new Path2D(INSIDE[shape])); }
  }
  return c.getImageData(0, 0, 80, 80);
}
// The same shape for a line of a list.
export const drawing = (shape, fill) => `<svg viewBox="2 2 36 36" aria-hidden="true"><path d="${SHAPES[shape]}" ${shape === "ring" ? `fill="${fill}" fill-opacity=".25" stroke="${fill}" stroke-width="4"` : `fill="${fill}"`}/>${INSIDE[shape] ? `<path d="${INSIDE[shape]}" fill="none" stroke="${NIGHT}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>` : ""}</svg>`;

// ---- trains: a string of carriages lying on the rails ----
const km = ([a, b], [c, d]) => Math.hypot((c - a) * Math.cos((b + d) * Math.PI / 360), d - b) * 111.2;
const between = (a, b, k) => [0, 1].map((i) => a[i] + (b[i] - a[i]) * k);
const LENGTHS = new WeakMap();
function lengths(way) {
  if (!LENGTHS.has(way)) { const sums = [0]; for (let i = 1; i < way.length; i++) sums.push(sums[i - 1] + km(way[i - 1], way[i])); LENGTHS.set(way, sums); }
  return LENGTHS.get(way);
}
// Nobody gives its position: between two stations it is assumed to run at one speed.
function place(train, ways, at) {
  const { hops } = train, h = hops.findIndex(([, , end]) => at < end);
  if (!ways[(hops[h] || hops.at(-1))?.[0]]?.length) return null; // no rails known here
  if (h < 0) { // it stays a minute where it arrived
    const last = hops.at(-1);
    return last && at - last[2] < 60 ? { h: hops.length - 1, i: ways[last[0]].length - 1, head: ways[last[0]].at(-1) } : null;
  }
  const [n, start, end] = hops[h], way = ways[n];
  if (at < start) return h === 0 && start - at > 300 ? null : { h, i: 1, head: way[0] };
  const sums = lengths(way), stop = Math.min(45, (end - start) / 4); // it waits a little before leaving again
  const goal = Math.min(1, (at - start) / (end - start - stop || 1)) * sums.at(-1), i = Math.max(1, sums.findIndex((s) => s >= goal - 1e-9));
  return { h, i, head: way.length < 2 ? way[0] : between(way[i - 1], way[i], (goal - sums[i - 1]) / (sums[i] - sums[i - 1] || 1)) };
}
export const trainAt = (train, ways, at) => place(train, ways, at)?.head || null;
// Adds points until the length is reached; gives back what is missing.
function walk(line, points, left) {
  for (const p of points) {
    const step = km(line.at(-1), p);
    if (step >= left) { line.push(between(line.at(-1), p, left / step)); return 0; }
    if (step > 0) { line.push(p); left -= step; }
  }
  return left;
}
// From the front to the rear, along the rails it has just run on, round every bend.
export function trainBody(train, ways, at, length) {
  const now = place(train, ways, at);
  if (!now) return null;
  const line = [now.head];
  let left = length;
  for (let h = now.h; h >= 0 && left > 0; h--) {
    const way = ways[train.hops[h][0]];
    left = walk(line, way.slice(0, h === now.h ? now.i : way.length).reverse(), left);
  }
  if (left > 0.001) { // about to leave the first station: it stands ahead of the point where it starts
    const ahead = [now.head];
    walk(ahead, ways[train.hops[now.h][0]].slice(now.i), left);
    line.unshift(...ahead.slice(1).reverse());
  }
  return line.length > 1 ? line : null;
}
const LONG = /^(FR|FA|FB|ES|IC|EC|EN|NI|TGV|ITA)/i;
// Long enough to be seen from afar; from close by, as long as a real one.
export function trainLength(kind, zoom, lat) {
  const pixel = 78.27 * Math.cos(lat * Math.PI / 180) / 2 ** zoom; // km
  return Math.max(LONG.test(kind || "") ? 0.3 : 0.16, pixel * Math.min(48, Math.max(14, 14 + (zoom - 7) * 8)));
}
export const lateTone = (late) => (late >= 30 ? "bad" : late >= 5 ? "mid" : "ok");
// Two features for each train: all of it, and its front.
export function trainFeatures(train, ways, at, zoom, properties = {}) {
  const head = trainAt(train, ways, at);
  if (!head) return [];
  const length = trainLength(train.kind, zoom, head[1]), body = trainBody(train, ways, at, length);
  if (!body) return [];
  const nose = [body[0]]; walk(nose, body.slice(1), length * 0.16);
  const made = (part, coordinates) => ({ type: "Feature", geometry: { type: "LineString", coordinates }, properties: { ...properties, part, color: TONES[lateTone(train.late)] } });
  return [made("body", body), made("nose", nose)];
}
const WIDTH = [[7, 3.4], [9, 6], [11, 8], [14, 10], [17, 16]], wide = (f) => ["interpolate", ["linear"], ["zoom"], ...WIDTH.flatMap(([z, w]) => [z, f(w)])];
// Italian trains keep to the left: two that meet run side by side.
export const trainLayers = (id, source, minzoom = 6.5) => {
  const part = (name, what, layout, paint) => ({ id: `${id}-${name}`, type: "line", source, minzoom, filter: ["all", ["==", ["geometry-type"], "LineString"], ["==", ["get", "part"], what]], layout: { "line-join": "round", ...layout }, paint: { "line-offset": wide((w) => w * 0.5), ...paint } });
  return [
    part("edge", "body", { "line-cap": "round" }, { "line-color": NIGHT, "line-width": wide((w) => w + 3.5) }),
    part("cars", "body", {}, { "line-color": ["get", "color"], "line-width": wide((w) => w), "line-dasharray": [1.5, 0.22] }),
    part("nose", "nose", { "line-cap": "round" }, { "line-color": "#F4F8FF", "line-width": wide((w) => w * 0.72) }),
  ];
};
