// Small charts for both pages, and the arrows of the electricity that crosses the border.
import { shield } from "./signs.js";
const NS = "http://www.w3.org/2000/svg";
export const BLUE = "#4f8fe8", AMBER = "#d98a1f", GREEN = "#3fa66b", GREY = "#8b979e";
const INK = "#edf1f3", DIM = "#a3aeb4", GRID = "rgb(139 151 158 / .24)", W = 320;
const svg = (name, props, ...inside) => { const e = document.createElementNS(NS, name); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...inside); return e; };
const div = (className, ...inside) => { const e = document.createElement("div"); e.className = className; e.append(...inside); return e; };
const words = (x, y, text, anchor = "start", fill = DIM) => svg("text", { x, y, fill, "font-size": 11, "text-anchor": anchor }, text);
const steps = (low, high, n = 4) => { // round numbers for the axis
  const raw = (high - low) / n, ten = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map((m) => m * ten).find((s) => s >= raw), out = [];
  for (let v = Math.ceil(low / step - 1e-9) * step; v <= high + step * 1e-6; v += step) out.push(v + 0 || 0);
  return { step, out };
};
const ticks = (from, to, months, locale) => { // hours of the day, some days, or the first of some months
  const out = [], d = new Date(from * 1000);
  if (months) { d.setDate(1); d.setHours(0, 0, 0, 0); for (d.setMonth(d.getMonth() + 1); d / 1000 < to; d.setMonth(d.getMonth() + 3)) out.push([d / 1000, d.toLocaleDateString(locale, { month: "short" })]); return out; }
  if (to - from > 3 * 86400) { const every = Math.ceil((to - from) / 86400 / 5); d.setHours(24, 0, 0, 0); for (; d / 1000 <= to - every * 21600; d.setDate(d.getDate() + every)) out.push([d / 1000, d.toLocaleDateString(locale, { day: "numeric", month: "short" })]); return out; }
  for (d.setMinutes(0, 0, 0); d / 1000 <= to; d.setHours(d.getHours() + 1)) if (d.getHours() % 6 === 0 && d / 1000 >= from) out.push([d / 1000, String(d.getHours()).padStart(2, "0")]);
  return out;
};
// A line of words above the chart tells what is under the finger; without one, what each mark is.
function frame(title, H, keys, svgRoot, read) {
  const said = div("chart-said"), rest = () => said.replaceChildren(...keys.map(([name, colour, dash]) => { const i = document.createElement("i"); i.style.borderTopColor = colour; if (dash) i.style.borderTopStyle = "dashed"; const s = document.createElement("span"); s.append(i, name); return s; }));
  const head = document.createElement("b"); head.textContent = title; rest();
  const mark = svg("line", { y1: 6, y2: H - 18, stroke: INK, "stroke-width": 1, opacity: 0 }); svgRoot.append(mark);
  const at = (e) => { const box = svgRoot.getBoundingClientRect(), found = read((e.clientX - box.left) / box.width * W); if (!found) return; mark.setAttribute("x1", found.x); mark.setAttribute("x2", found.x); mark.setAttribute("opacity", 0.6); said.textContent = found.text; };
  svgRoot.addEventListener("pointermove", at); svgRoot.addEventListener("pointerdown", at);
  svgRoot.addEventListener("pointerleave", () => { mark.setAttribute("opacity", 0); rest(); });
  return div("chart", head, said, svgRoot);
}
const room = (labels) => 8 + Math.max(...labels.map((l) => l.length)) * 6.2;

// lines: [{ name, colour, dash, values: [[ts, v]] }]; a hole longer than "gap" seconds is left open.
export function lineChart({ title, lines, say, stamp, gap = 7200, months = false, H = 132, locale }) {
  lines = lines.filter((l) => l.values.length > 1);
  if (!lines.length) return null;
  const all = lines.flatMap((l) => l.values), t0 = Math.min(...all.map((p) => p[0])), t1 = Math.max(...all.map((p) => p[0])), lo = Math.min(...all.map((p) => p[1])), hi = Math.max(...all.map((p) => p[1])), pad = (hi - lo || 1) * 0.08;
  const { out } = steps(lo - pad, hi + pad), left = room(out.map(say)), x = (t) => left + (t - t0) / (t1 - t0) * (W - left - 6), y = (v) => H - 20 - (v - lo + pad) / (hi - lo + 2 * pad) * (H - 30);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title}: ${lines.map((l) => `${l.name} ${say(l.values.at(-1)[1])}`).join(", ")}` });
  for (const v of out) root.append(svg("line", { x1: left, x2: W - 6, y1: y(v), y2: y(v), stroke: GRID }), words(left - 6, y(v) + 4, say(v), "end"));
  for (const [t, name] of ticks(t0, t1, months, locale)) root.append(words(x(t), H - 4, name, "middle"));
  for (const l of lines) root.append(svg("path", { d: l.values.map(([t, v], i) => `${i && t - l.values[i - 1][0] <= gap ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}`).join(""), fill: "none", stroke: l.colour, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round", ...(l.dash ? { "stroke-dasharray": "4 4" } : {}) }));
  const [end] = lines;
  for (const l of lines) if (!l.dash) root.append(svg("circle", { cx: x(l.values.at(-1)[0]), cy: y(l.values.at(-1)[1]), r: 4, fill: l.colour, stroke: "#171c1f", "stroke-width": 2 }));
  return frame(title, H, lines.map((l) => [l.name, l.colour, l.dash]), root, (px) => {
    const t = t0 + (px - left) / (W - left - 6) * (t1 - t0), close = (l) => l.values.reduce((a, b) => (Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a)), main = close(end);
    return { x: x(main[0]), text: `${stamp(main[0])}: ${lines.map((l) => [l, close(l)]).filter(([, p]) => Math.abs(p[0] - main[0]) <= gap).map(([l, p]) => `${l.name} ${say(p[1])}`).join(", ")}` };
  });
}
// One bar an hour. Hours gone by are faint, the cheapest are green.
export function hourBars({ title, values, now, good, say, stamp, names, H = 126, locale }) {
  if (values.length < 3) return null;
  const top = Math.max(1, ...values.map((p) => p[1])), low = Math.min(0, ...values.map((p) => p[1])), { out } = steps(low, top), left = room(out.map(say)), wide = (W - left - 4) / values.length, y = (v) => H - 20 - (v - low) / (top * 1.05 - low) * (H - 28), x = (i) => left + i * wide;
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": title });
  for (const v of out) root.append(svg("line", { x1: left, x2: W - 4, y1: y(v), y2: y(v), stroke: GRID }), words(left - 6, y(v) + 4, say(v), "end"));
  values.forEach(([t, v], i) => {
    root.append(svg("rect", { x: x(i) + 0.75, width: Math.max(1, wide - 1.5), y: Math.min(y(v), y(0)), height: Math.max(1, Math.abs(y(v) - y(0))), rx: Math.min(2, wide / 3), fill: good.has(t) ? GREEN : BLUE, opacity: t + 3600 <= now ? 0.35 : 1 }));
    const h = new Date(t * 1000).getHours();
    if (h % 6 === 0) root.append(words(x(i) + wide / 2, H - 4, h ? String(h).padStart(2, "0") : new Date(t * 1000).toLocaleDateString(locale, { weekday: "short" }), "middle"));
  });
  return frame(title, H, [[names[0], BLUE], [names[1], GREEN]].filter(([name]) => name), root, (px) => { const i = Math.min(values.length - 1, Math.max(0, Math.floor((px - left) / wide))); return { x: x(i) + wide / 2, text: `${stamp(values[i][0])}: ${say(values[i][1])}` }; });
}
// What electricity is made of: a bar for each source, renewables in green.
export function sourceBars({ title, rows, say, names }) {
  if (!rows.length) return null;
  const top = Math.max(...rows.map((r) => r.value)), box = div("chart"), head = document.createElement("b"), said = div("chart-said");
  head.textContent = title;
  said.append(...[[names[0], GREEN], [names[1], GREY]].map(([name, colour]) => { const s = document.createElement("span"), i = document.createElement("i"); i.style.borderTopColor = colour; s.append(i, name); return s; }));
  box.append(head, said, ...rows.map((r) => { const bar = document.createElement("i"), line = div("chart-row", Object.assign(document.createElement("span"), { textContent: r.name }), div("chart-track", bar), Object.assign(document.createElement("span"), { textContent: say(r.value) })); bar.style.width = `${Math.max(1, r.value / top * 100)}%`; bar.style.background = r.clean ? GREEN : GREY; return line; }));
  return box;
}
const node = (tag, props = {}, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside); return e; };
// One bar for each thing measured now: rows of { name, value, text, colour }.
export function bars({ title, rows, note = "" }) {
  if (!rows.length) return null;
  const top = Math.max(...rows.map((r) => r.value), 1), box = div("chart", node("b", { textContent: title }), div("chart-said", note));
  for (const r of rows) { const bar = document.createElement("i"); bar.style.width = `${Math.max(1, r.value / top * 100)}%`; bar.style.background = r.colour || BLUE; box.append(div("chart-row", node("span", { textContent: r.name }), div("chart-track", bar), node("span", { textContent: r.text }))); }
  return box;
}
// A row of days for each service, as status pages do. rows: { name, values: [[ts, level]] }.
const STATE = [GREEN, "#e8b93c", "#e8803c", "#e0524d"];
export function statusStrip({ title, note = "", rows, days, now, names, none, stamp, today, locale, parts = 4 }) {
  // Whole days of the reader, today last: each has its name under it. What has not come yet stays empty.
  const midnight = (back) => { const d = new Date(now * 1000); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - back); return d.getTime() / 1000; };
  const week = Array.from({ length: days }, (_, i) => [midnight(days - 1 - i), midnight(days - 2 - i)]), said = div("chart-said"), rest = () => said.replaceChildren(...[...names.map((n, i) => [n, STATE[i]]), [none, "#33445f"]].map(([n, colour]) => { const i = document.createElement("i"); i.style.borderTopColor = colour; return node("span", {}, i, n); }));
  rest();
  const box = div("chart strip", node("b", { textContent: title }), ...(note ? [div("chart-said", note)] : []), said);
  for (const r of rows) {
    const line = div("strip-cells");
    for (const [start, end] of week) {
      const one = div("strip-day");
      for (let c = 0; c < parts; c++) {
        const span = (end - start) / parts, from = start + c * span, to = from + span, some = r.values.filter(([t]) => t >= from && t < to).map((p) => p[1]), worst = some.length ? Math.max(...some) : null, cell = document.createElement("i");
        if (from > now) cell.className = "later"; else { cell.style.background = worst == null ? "#33445f" : STATE[Math.min(3, Math.round(worst))]; cell.onpointerenter = () => { said.textContent = `${r.name}, ${stamp(from, to)}: ${worst == null ? none : names[Math.min(3, Math.round(worst))]}`; }; }
        one.append(cell);
      }
      line.append(one);
    }
    line.onpointerleave = rest;
    box.append(div("strip-row", node("span", { textContent: r.name }), line));
  }
  box.append(div("strip-row strip-days", node("span"), div("strip-cells", ...week.map(([start], i) => { const d = new Date(start * 1000); return node("span", { className: "strip-day", textContent: i === days - 1 ? today : `${d.toLocaleDateString(locale, { weekday: "short" })} ${d.getDate()}` }); }))));
  return box;
}
// heads: names of the columns; rows: cells as text, or { text, url, colour, strong }.
export function table({ title, heads, rows, note = "" }) {
  if (!rows.length) return null;
  const cell = (c) => { const v = c && typeof c === "object" ? c : { text: c }, td = node("td", { className: v.strong ? "strong" : "" }); if (v.colour) { const i = document.createElement("i"); i.style.background = v.colour; td.append(i); } td.append(v.url ? node("a", { href: v.url, target: "_blank", rel: "noopener noreferrer", textContent: v.text }) : v.road ? shield(v.road, 28) : v.text ?? ""); return td; };
  return div("chart sheet-table", node("b", { textContent: title }), ...(note ? [div("chart-said", note)] : []), node("table", {}, node("thead", {}, node("tr", {}, ...heads.map((h) => node("th", { textContent: h })))), node("tbody", {}, ...rows.map((r) => node("tr", {}, ...r.map(cell))))));
}
// A few numbers that sum up the rest.
export const figures = (list) => div("chart figures", ...list.map(([value, name, colour]) => { const b = node("strong", { textContent: value }); if (colour) b.style.color = colour; return node("div", {}, b, node("span", { textContent: name })); }));
// From cheap to dear, in one hue: the darker, the cheaper.
export const RAMP = ["#23466b", "#2f669a", "#4a8bc4", "#86b6e0", "#cfe3f6"];

// Fifteen-minute prices, one value for each hour from the start of today.
export function hourly(values, from) {
  const hours = new Map();
  for (const [t, v] of values) if (t >= from) { const h = t - t % 3600; hours.set(h, [...(hours.get(h) || []), v]); }
  return [...hours].map(([h, v]) => [h, v.reduce((a, b) => a + b) / v.length]).sort((a, b) => a[0] - b[0]);
}
// The cheapest hours on end still to come.
export function cheapest(hours, now, n = 3) {
  const ahead = hours.filter(([t]) => t + 3600 > now); let best = null;
  for (let i = 0; i + n <= ahead.length; i++) {
    const run = ahead.slice(i, i + n), mean = run.reduce((s, p) => s + p[1], 0) / n;
    if (run[n - 1][0] - run[0][0] === (n - 1) * 3600 && (!best || mean < best.mean)) best = { from: run[0][0], to: run[n - 1][0] + 3600, mean, hours: new Set(run.map((p) => p[0])) };
  }
  return best;
}
export const CLEAN = new Set(["biomass", "geothermal", "hydro", "sea", "solar", "wind"]);
const BORDERS = { FR: [[5.4, 45.5], [7.5, 44.9]], CH: [[8.5, 47.0], [8.9, 45.6]], AT: [[11.9, 47.6], [11.4, 46.1]], SI: [[15.0, 46.2], [13.0, 45.9]] };
// An arrow for each neighbour, from who sells to who buys: not where the cables are.
export function crossings(from) {
  return Object.entries(from).filter(([code]) => BORDERS[code]).map(([code, mw]) => {
    const [a, b] = mw >= 0 ? BORDERS[code] : [...BORDERS[code]].reverse(), across = (b[0] - a[0]) * Math.cos(46 * Math.PI / 180), up = b[1] - a[1];
    return { code, mw, path: [a, b], at: b, turn: (Math.atan2(across, up) * 180 / Math.PI + 360) % 360 };
  });
}
