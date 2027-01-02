// Labels beside the marks, as on the screen of a controller: a small box tied to its mark by
// a line, that looks for a free place around it. Where there is no room only the code stays, then
// nothing; the mark under the pointer always shows all of it.
import { paintSign, plated, wideOf } from "./signs.js";

const INK = "#F1F4F6", DIM = "#C2CACE", BOX = "rgb(11 13 15 / .9)", FONT = "Archivo, system-ui, sans-serif";
const PAD = 7, LINE = 17, NEAR = 20, FAR = 46;
// Up and to the right first, as controllers have it; then around, near and further away.
const SIDES = [[1, -1], [1, 1], [-1, -1], [-1, 1], [1, 0], [-1, 0], [0, -1], [0, 1]];
export const PLACES = [NEAR, FAR].flatMap((far) => SIDES.map(([x, y]) => [x, y, far]));
const hits = (a, b, gap = 0) => a[0] < b[2] + gap && a[2] > b[0] - gap && a[1] < b[3] + gap && a[3] > b[1] - gap;
const box = (x, y, w, h, [dx, dy, far]) => {
  const cx = x + dx * far * (dy ? 0.75 : 1), cy = y + dy * far * (dx ? 0.75 : 1), left = dx > 0 ? cx : dx < 0 ? cx - w : cx - w / 2, top = dy > 0 ? cy : dy < 0 ? cy - h : cy - h / 2;
  return [left, top, left + w, top + h];
};
// Where each label goes. `items` come in order of importance, with x, y and sizes [[w, h] whole, [w, h] short];
// `small` ones only ever get the short size, `mute` ones nothing, unless they are the `first`;
// `walls` are the panels of the page (a `soft` one can have marks under it, not labels); `was` is the place each one had, kept while it is still free.
export function arrange(items, walls, [width, height], was = new Map(), first = null) {
  const planes = items.map((i) => [i.x - 9, i.y - 9, i.x + 9, i.y + 9]), taken = [], out = new Map(), edge = 6;
  const inside = (b) => b[0] >= edge && b[1] >= edge && b[2] <= width - edge && b[3] <= height - edge && !walls.some((w) => hits(b, w, 4));
  // A mark without a label may be covered, but only when there is no other place.
  const free = (b, own, strict) => inside(b) && !taken.some((t) => hits(b, t, 3)) && !planes.some((p, i) => i !== own && (strict || !items[i].mute) && hits(b, p));
  const quiet = items.some((i) => i.mute);
  const order = items.map((_, i) => i).sort((a, b) => (items[b].id === first) - (items[a].id === first));
  for (const i of order) {
    const { id, x, y, sizes, small, mute } = items[i];
    if (mute && id !== first) continue;
    if (x < 0 || y < 0 || x > width || y > height || walls.some((w) => !w.soft && x > w[0] && x < w[2] && y > w[1] && y < w[3])) continue;
    const old = was.get(id), tries = [];
    for (let size = small && id !== first ? 1 : 0; size < sizes.length; size++) {
      if (old && old.size === size) tries.push([size, old.place]);
      for (let place = 0; place < PLACES.length; place++) tries.push([size, place]);
    }
    const spotOf = ([size, place]) => box(x, y, ...sizes[size], PLACES[place]);
    let found = tries.find((t) => free(spotOf(t), i, true)) || (quiet && tries.find((t) => free(spotOf(t), i, false)));
    if (!found && id === first) found = tries.find((t) => inside(spotOf(t)));
    if (!found) continue;
    const at = spotOf(found);
    taken.push(at); out.set(id, { size: found[0], place: found[1], at });
  }
  return out;
}

export function tagsOn(map, walls, back = BOX) {
  const canvas = document.createElement("canvas"), pen = canvas.getContext("2d");
  canvas.className = "tags"; canvas.setAttribute("aria-hidden", "true");
  map.getCanvasContainer().append(canvas);
  let items = [], shown = new Map(), under = null, blocks = [], version = 0, last = "";
  const font = (weight, size) => `${weight} ${size}px ${FONT}`;
  const wide = (text, f) => { pen.font = f; return pen.measureText(text).width; };
  // The road leaves the words and stands beside them as its sign.
  const plate = (t, id) => {
    if (!t) return t; const code = plated(t.code, id), kind = plated(t.kind || "", id), small = plated(t.short || "", id), road = code.roads[0] || kind.roads[0] || ""; if (!road) return t;
    const [first, second] = code.text ? [code.text, kind.text] : [kind.text, ""];
    return { ...t, road, code: first ? first[0].toUpperCase() + first.slice(1) : "", kind: second, short: small.text };
  };
  const measure = (t) => {
    const head = wide(t.code, font(700, 14)) + (t.kind ? 8 + wide(t.kind, font(500, 12.5)) : 0), rows = [t.who, t.move].filter(Boolean), more = t.road ? wideOf(t.road, 32) + 8 : 0, less = t.road ? wideOf(t.road, 24) + 7 : 0;
    return [[Math.ceil(Math.max(head, ...rows.map((r) => wide(r, font(500, 13)))) + PAD * 2 + 3 + more), Math.max(t.road ? 42 : 0, PAD * 2 + LINE * (1 + rows.length) - 3)], [Math.ceil(wide(t.short || t.code, font(700, 13)) + 13 + less), t.road ? 30 : 21]];
  };
  const draw = () => {
    const { clientWidth: w, clientHeight: h } = map.getContainer(), ratio = Math.min(devicePixelRatio, 2);
    if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); canvas.style.width = `${w}px`; canvas.style.height = `${h}px`; }
    // The map draws itself for many reasons, the next picture of the rain or a train that goes on: the
    // labels are drawn again only when something of theirs has changed.
    const c = map.getCenter(), now = [c.lng, c.lat, map.getZoom(), w, h, ratio, version, under, map.isMoving()].join(); if (now === last) return; last = now;
    pen.setTransform(ratio, 0, 0, ratio, 0, 0); pen.clearRect(0, 0, w, h);
    if (!items.length) { shown = new Map(); return; }
    // While the map moves each label follows its mark, in the place it has; a new place is looked for
    // only when the map rests, because with hundreds of marks that takes longer than a picture.
    const going = map.isMoving() && shown.size > 0;
    const placed = (going ? items.filter((i) => shown.has(i.id)) : items).map((i) => { const p = map.project(i.at); return { ...i, ...(i.id === under && i.full ? { tag: i.full, sizes: i.fullSizes ||= measure(i.full) } : null), x: p.x, y: p.y }; });
    if (going) for (const i of placed) { const s = shown.get(i.id); s.at = box(i.x, i.y, ...(i.sizes[s.size] || i.sizes[0]), PLACES[s.place]); }
    else shown = arrange(placed.filter((i) => i.x > -60 && i.y > -60 && i.x < w + 60 && i.y < h + 60), blocks, [w, h], shown, under);
    pen.textBaseline = "alphabetic";
    for (const i of placed) {
      const s = shown.get(i.id); if (!s) continue;
      const [l, t, r, b] = s.at, ex = Math.max(l, Math.min(i.x, r)), ey = Math.max(t, Math.min(i.y, b)), far = Math.hypot(ex - i.x, ey - i.y) || 1;
      pen.strokeStyle = i.color; pen.lineWidth = 1.3; pen.globalAlpha = 0.85; pen.beginPath(); pen.moveTo(i.x + (ex - i.x) * Math.min(1, 11 / far), i.y + (ey - i.y) * Math.min(1, 11 / far)); pen.lineTo(ex, ey); pen.stroke(); pen.globalAlpha = 1;
      pen.fillStyle = back; pen.beginPath(); pen.roundRect(l, t, r - l, b - t, 5); pen.fill();
      if (i.id === under) { pen.strokeStyle = i.color; pen.stroke(); }
      pen.fillStyle = i.color; pen.fillRect(l, t + 4, 2.5, b - t - 8);
      pen.fillStyle = INK;
      if (s.size) { const on = i.tag.road; if (on) paintSign(pen, on, l + 6, t + 3, 24); pen.fillStyle = INK; pen.font = font(700, 13); pen.fillText(i.tag.short || i.tag.code, l + 8 + (on ? wideOf(on, 24) + 5 : 0), t + (on ? 19.5 : 15)); continue; }
      const rows = [[i.tag.who, DIM], [i.tag.move, INK]].filter(([row]) => row), tall = LINE * (1 + rows.length) - 3, x = l + PAD + 3 + (i.tag.road ? wideOf(i.tag.road, 32) + 8 : 0); let y = t + (b - t - tall) / 2 + 11;
      if (i.tag.road) { paintSign(pen, i.tag.road, l + PAD + 2, t + (b - t - 32) / 2, 32); pen.fillStyle = INK; }
      pen.font = font(700, 14); pen.fillText(i.tag.code, x, y);
      if (i.tag.kind) { const at = x + pen.measureText(i.tag.code).width + 8; pen.font = font(500, 12.5); pen.fillStyle = DIM; pen.fillText(i.tag.kind, at, y); }
      pen.font = font(500, 13);
      for (const [row, ink] of rows) { y += LINE; pen.fillStyle = ink; pen.fillText(row, x, y); }
    }
  };
  const again = () => { version++; blocks = items.length ? walls() : []; draw(); };
  map.on("render", draw); map.on("resize", again); map.on("moveend", again);
  document.fonts?.ready.then(() => { for (const i of items) { i.sizes = i.tag && measure(i.tag); i.fullSizes = null; } again(); });
  return {
    set(marks) { items = marks.map((x) => ({ ...x, tag: plate(x.tag, x.id), full: plate(x.full, x.id) })).map((m) => ({ id: m.id, at: m.at, color: m.color, tag: m.tag, full: m.full, small: m.tag?.small, mute: !m.tag, sizes: m.tag ? measure(m.tag) : [] })); if (!items.some((i) => i.id === under)) under = null; again(); },
    again,
    // The mark whose label is at this point of the map.
    find({ x, y }) { for (const [id, s] of shown) if (x >= s.at[0] && x <= s.at[2] && y >= s.at[1] && y <= s.at[3]) return id; return null; },
    point(id) { if (id === under) return; under = id; draw(); },
  };
}
