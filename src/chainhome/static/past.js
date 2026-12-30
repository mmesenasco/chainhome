// The day as it was: the data of now is turned into the data of a past moment, so that every
// stage can describe it with the same words it uses for the present.
import { sea } from "./themes.js";

const HOUR = 3600, list = (doc) => doc?.features || [], fc = (features) => ({ type: "FeatureCollection", features });
const point = (at, properties) => ({ type: "Feature", geometry: { type: "Point", coordinates: at }, properties });

// Between two reports close in time it is assumed to have gone straight.
function whereWas(points, at) {
  const i = points.findLastIndex((p) => p[0] <= at);
  if (i < 0) return null;
  const [ts, lon, lat, heading] = points[i], next = points[i + 1];
  if (next && next[0] - ts <= 2400) {
    const f = (at - ts) / (next[0] - ts);
    return { at: [lon + (next[1] - lon) * f, lat + (next[2] - lat) * f], heading, ts };
  }
  return at - ts <= 1800 ? { at: [lon, lat], heading, ts } : null;
}
function movers(doc, at) {
  const planes = [], military = [], ships = [];
  for (const m of doc.movers) {
    const w = whereWas(m.points, at);
    if (!w) continue;
    if (m.kind === "ship") { ships.push(point(w.at, { ...m.data, entity: m.entity, ts: w.ts, cog: w.heading ?? 0, still: false })); continue; }
    const plane = point(w.at, { ...m.data, entity: m.entity, ts: w.ts, track: w.heading ?? 0, source: m.military ? "adsb_military" : "adsb_area" });
    (m.military ? military : planes).push(plane);
  }
  return { planes: fc(planes), military: fc(military), ships: fc(ships) };
}
function cells(doc, at) {
  const sums = new Map();
  for (const [ts, cell, bad, rated] of doc.gnss) {
    if (ts > at || at - ts > 3 * HOUR) continue;
    const c = sums.get(cell) || [0, 0]; c[0] += bad; c[1] += rated; sums.set(cell, c);
  }
  return fc([...sums].map(([cell, [degraded, rated]]) => {
    const [s, w] = cell.split(",").map(Number), side = doc.gnss_size || 0.5, share = (degraded - 1) / rated;
    return { type: "Feature", properties: { degraded, rated, level: degraded < 3 || share < 0.05 ? 0 : share >= 0.12 ? 2 : 1 }, geometry: { type: "Polygon", coordinates: [[[w, s], [w + side, s], [w + side, s + side], [w, s + side], [w, s]]] } };
  }));
}
function levels(doc, stations, at) {
  return fc(list(stations).flatMap((f) => {
    const p = f.properties, known = doc.levels[`${p.source} ${p.series}`], was = known?.findLast(([ts]) => ts <= at);
    if (!was || at - was[0] > 4 * HOUR) return [];
    const limits = p.thresholds || [], over = limits.some((x) => x != null) ? limits.reduce((n, x, i) => (x != null && was[1] >= x ? i + 1 : n), 0) : null;
    return [{ ...f, properties: { ...p, value: was[1], ts: was[0], change_1h: null, over } }];
  }));
}
function sirens(doc, regions, at) {
  const names = new Map(list(regions).map((f) => [f.properties.code, f.properties]));
  return fc(Object.entries(doc.alerts).flatMap(([code, changes]) => {
    const was = changes.findLast(([ts]) => ts <= at), r = names.get(code);
    return was?.[1] && r ? [point([r.lon, r.lat], { entity: code, name: r.name, ts: at, since: was[1] === 3 ? null : was[0], whole: was[1] >= 2, always: was[1] === 3 })] : [];
  }));
}
const until = (pictures, at) => pictures && { ...pictures, wet: null, frames: (pictures.frames || []).filter((f) => f.ts <= at) };

export function dayAt(live, { replay, radarDay }, at, home) {
  const { every, flashes } = replay.lightning;
  return {
    ...live, ...movers(replay, at), box: live.ships ? sea(live, home) : null, cells: cells(replay, at), stations: levels(replay, live.stations, at), sirens: sirens(replay, live.ukraine, at), cities: null,
    events: fc(list(live.events).filter((f) => f.properties.ts <= at).map((f) => (f.properties.duration ? { ...f, properties: { ...f.properties, ongoing: at < f.properties.ts + f.properties.duration } } : f))),
    news: live.news, // the stage itself leaves out what was not published yet
    fires: fc(list(live.fires).filter((f) => f.properties.first <= at).map((f) => ({ ...f, properties: { ...f.properties, ts: Math.min(f.properties.ts, at) } }))),
    lightning: { flashes: flashes.filter(([ts]) => ts <= at && at - ts < Math.max(HOUR, every)) }, radar: until(radarDay, at), clouds: until(live.clouds, at),
  };
}
