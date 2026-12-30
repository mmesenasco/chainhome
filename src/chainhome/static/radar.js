// The radar: home stands still in the middle, and only the distance decides what is shown.
// From far what crosses countries, then what threatens the area, close by what moves in the streets.
import { ITALIAN, L, LOCALE, THEMES, km } from "./themes.js";

const dry = (d) => ({ ...d, radar: null }); // from far the clouds say more than a radar of 170 km
const big = (m) => m.size >= 0.95 || m.path;
// Each part is a step of a path: "path/step", which marks to keep, and what to change in the data.
const PARTS = {
  europe: [["europe/storms"], ["europe/sirens"], ["sky/military"], ["sky/gps"], ["land/quakes"], ["europe/disasters"], ["internet/internet"], ["water/rain", null, dry]],
  north: [["now/ours"], ["water/rain"], ["water/alerts"], ["land/quakes"], ["land/fires"], ["sky/military"], ["water/rivers", (m) => m.tone === "mid" || m.tone === "bad"]],
  zone: [["now/ours"], ["water/rain"], ["water/rivers"], ["travel/roads", big], ["travel/trains", (m) => !m.run], ["energy/cuts"], ["land/fires"], ["sky/overhead"], ["land/air"]],
  around: [["now/ours"], ["water/rain"], ["travel/roads"], ["travel/trains"], ["sky/overhead"], ["water/rivers"], ["energy/cuts"], ["travel/cameras"]],
  home: [["now/ours"], ["internet/line"], ["travel/roads"], ["travel/trains"], ["sky/overhead"], ["energy/fuels"], ["energy/plugs"], ["travel/cameras"], ["water/watercams"]],
};
const NAMES = { europe: L("Europa", "Europe"), north: L("Nord Italia e dintorni", "The wider region"), zone: L("La nostra zona", "Our area"), around: L("Qui intorno", "Around here"), home: L("Vicino a casa", "Close to home") };
const BELOW = { europe: 5.6, north: 7.5, zone: 9.3, around: 11.4, home: 99 };
const find = (path) => { const [theme, step] = path.split("/"), t = THEMES.find((x) => x.id === theme); return { theme: t, stage: ((s) => s.core || s)(t.stages.find((s) => s.id === step)) }; };

// Steps told by how many of their marks are in sight, not by what they say of a wider area.
const COUNTED = new Set(["ours", "roads", "trains", "overhead", "cameras", "watercams", "cuts", "fires", "quakes", "military", "plugs", "fuels", "disasters"]);
const TWICE = new Set(["drop", "sign", "ring", "bolt", "train", "house"]); // situations that another step already draws
export const RADAR = {
  id: "radar", name: "Radar", about: "", color: "#7FE0B0", icon: "M12 3a9 9 0 1 0 9 9M12 7.500a4.500 4.500 0 1 0 4.500 4.500M12 12l7-7",
  stages: Object.entries(PARTS).map(([id, parts]) => {
    const all = parts.map(([path, keep, change]) => ({ ...find(path), keep, change }));
    return { id, name: NAMES[id], below: BELOW[id], parts: all, live: all.some((p) => p.stage.live), needs: [...new Set(all.flatMap((p) => p.stage.needs))] };
  }),
};
export const FIRST = 8.3, NEAREST = 14, FARTHEST = 3.4;
// A little slack, so that a zoom near the edge does not flicker between two scales.
export function bandAt(zoom, now) {
  const all = RADAR.stages, slack = 0.12;
  if (now != null && zoom < all[now].below + slack && (!now || zoom > all[now - 1].below - slack)) return now;
  return all.findIndex((b) => zoom < b.below);
}
const own = (tone, theme) => (tone === "theme" ? theme.color : tone); // marks of several paths together keep their colour
const RANK = ["ok", "quiet", "mid", "bad"];
export function compose(band, data, build, home) {
  const doc = { marks: [], items: [], lines: [], shade: [], picture: null, brief: "", empty: "", readout: [] }, seen = new Set();
  for (const { stage, theme, keep, change } of band.parts) {
    const got = build(stage, change ? change(data) : data);
    const marks = got.marks.filter((m) => m.at && (!keep || keep(m)));
    for (const m of marks) if (!(stage.id === "ours" && TWICE.has(m.shape)) && !seen.has(m.id)) { seen.add(m.id); doc.marks.push({ ...m, tone: own(m.tone, theme), ...(["bad", stage.id === "air" ? "" : "mid"].includes(m.tone) && (band.id !== "europe" || m.tone === "bad") ? null : { label: "", tag: null }) }); }
    for (const kind of ["lines", "shade"]) doc[kind].push(...(got[kind] || []).map((f) => ({ ...f, properties: { ...f.properties, tone: own(f.properties.tone, theme) } })));
    doc.picture ||= got.picture || null; doc.flow ||= got.flow || false;
    if (!got.brief && !got.down) continue;
    const worst = got.news?.rank > 0 && RANK.includes(got.news.tone) ? got.news.tone : "";
    doc.readout.push({ name: stage.id === "ours" ? L("Situazioni", "Situations") : stage.name, text: got.brief, tone: got.down ? "quiet" : worst, color: theme.color,
      far: !got.down && (COUNTED.has(stage.id) || stage.id === "rivers") ? (stage.id === "rivers" ? got.marks : marks).filter((m) => stage.id === "ours" || !["quiet", "ok"].includes(m.tone) || !["roads", "trains"].includes(stage.id)).map((m) => ({ d: km(home, m.at), tone: m.tone })) : null, river: stage.id === "rivers", to: `#/${theme.id}/${theme.stages.findIndex((s) => s.id === stage.id) + 1}` });
  }
  return doc;
}

// The same list for what lies within some kilometres.
export function within(readout, reach) {
  return readout.map((r) => {
    if (!r.far) return r;
    const some = r.far.filter((m) => m.d <= reach), tone = some.some((m) => m.tone === "bad") ? "bad" : some.some((m) => m.tone === "mid") ? "mid" : "";
    if (r.river) { const high = some.filter((m) => ["mid", "bad"].includes(m.tone)).length; return { ...r, tone, text: high ? L(`${high} sopra soglia`, `${high} above threshold`) : some.length ? L("sotto le soglie", "below thresholds") : L("nessun dato", "no readings") }; }
    return { ...r, tone, text: String(some.length) };
  });
}

// ---- rings at round distances ----
const STEPS = [1, 2, 5, 10, 25, 50, 100, 200, 500, 1000, 2000];
export const reachAt = (map) => { const box = map.getContainer(), c = map.getCenter(); return Math.min(box.clientWidth, box.clientHeight) / 2 * 78.27152 * Math.cos(c.lat * Math.PI / 180) / 2 ** map.getZoom(); };
function circle([lon, lat], km) {
  const r = Math.PI / 180, d = km / 6371, a = lat * r;
  return Array.from({ length: 145 }, (_, i) => {
    const b = i * 2.5 * r, y = Math.asin(Math.sin(a) * Math.cos(d) + Math.cos(a) * Math.sin(d) * Math.cos(b));
    return [lon + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(a), Math.cos(d) - Math.sin(a) * Math.sin(y)) / r, y / r];
  });
}
export function rings(home, reach) {
  const fit = STEPS.filter((km) => km > reach * 0.16 && km < reach * 1.05).slice(-3);
  return { key: fit.join(), features: fit.flatMap((km) => { const line = circle(home, km); return [
    { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: line } },
    { type: "Feature", properties: { label: `${km.toLocaleString(LOCALE)} km` }, geometry: { type: "Point", coordinates: line[72] } }]; }) };
}
export const reachWords = (km) => { const v = km < 10 ? Math.round(km * 2) / 2 : km < 100 ? Math.round(km / 5) * 5 : Math.round(km / 50) * 50; return ITALIAN ? `Fino a ${v.toLocaleString(LOCALE)} km da casa` : `Up to ${v.toLocaleString(LOCALE)} km from home`; };
