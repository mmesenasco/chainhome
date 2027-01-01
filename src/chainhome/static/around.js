// What there is around a point: the camera that looks at it, the weather, the other facts.
import { L, LOCALE, km, when } from "./themes.js";

const list = (doc) => doc?.features || [], HOUR = 3600;
const spot = (f) => f.geometry.coordinates;
const number = (v, d = 0) => v.toLocaleString(LOCALE, { maximumFractionDigits: d }).replace("-", "−");
export const apart = (d) => (d < 1 ? L("a meno di 1 km", "less than 1 km away") : L(`a ${number(d)} km`, `${number(d)} km away`));
export const roadCode = (text) => /\b(A|SS|SP|SR)\s?(\d{1,3})\b/i.exec(text || "")?.slice(1).join("").toUpperCase() || "";

// The data that this needs: loaded when the first card is opened.
export const NEEDS_AROUND = ["weatherNet", "thermometers", "piedmont", "cities", "windStations"];

// The cameras that may show the place. One on the same road comes first: another, even if nearer, looks elsewhere.
export function cameras(marks, at, about, most = 3) {
  const road = roadCode(about);
  return marks.filter((m) => m.media).map((m) => ({ m, d: km(at, m.at), same: Boolean(road) && roadCode(m.title) === road })).filter((x) => x.d <= (x.same ? 15 : 7)).sort((a, b) => b.same - a.same || a.d - b.d).slice(0, most);
}
// The nearest measures, each with its place: nothing is worked out in between.
export function weather(data, at, now) {
  const near = (docs, ok, reach) => docs.flatMap(list).filter((f) => now - f.properties.ts < 3 * HOUR && ok(f.properties)).map((f) => ({ p: f.properties, d: km(at, spot(f)) })).filter((x) => x.d <= reach).sort((a, b) => a.d - b.d)[0];
  const warm = near([data.weatherNet, data.thermometers, data.piedmont, data.cities], (p) => p.temp != null, 25), windy = near([data.weatherNet, data.windStations, data.cities], (p) => (p.kmh ?? p.wind) != null, 30), rows = [];
  const where = (x) => `${x.p.name}, ${apart(x.d)}, ${when(x.p.ts)}`;
  if (warm) rows.push([L("Temperatura", "Temperature"), `${number(warm.p.temp, 1)}° (${where(warm)})`]);
  if (windy) rows.push([L("Vento", "Wind"), `${number(windy.p.kmh ?? windy.p.wind)} km/h${windy.p.gust > (windy.p.kmh ?? windy.p.wind) + 5 ? L(`, raffiche a ${number(windy.p.gust)}`, `, gusts at ${number(windy.p.gust)}`) : ""} (${where(windy)})`]);
  return rows;
}
// The other facts close by: the nearest first, and not the one that is open.
export const others = (facts, at, id, reach = 20, most = 4) => facts.filter((f) => f.id !== id).map((f) => ({ f, d: km(at, f.at) })).filter((x) => x.d <= reach).sort((a, b) => a.d - b.d).slice(0, most);

// What was already recorded here, in one sentence. Notices less than two hours apart tell the same
// case, and those of the last three hours are most likely the fact that is open.
export function past({ since, km: reach, found }, kind, now, self) {
  const days = Math.max(1, Math.round((now - since) / 86400)), old = [];
  for (const x of found.filter((f) => f.ts < (self || now) - 3 * HOUR).sort((a, b) => b.ts - a.ts)) {
    const last = old.at(-1);
    if (last && last.first - x.ts < 2 * HOUR) { last.first = x.ts; last.crash ||= x.what === "accident"; } else old.push({ ts: x.ts, first: x.ts, crash: x.what === "accident" });
  }
  const many = old.length, crashes = old.filter((x) => x.crash).length;
  const span = L(days === 1 ? "nell’ultimo giorno" : `negli ultimi ${days} giorni`, days === 1 ? "in the last day" : `in the last ${days} days`), here = L(`entro ${reach} km da qui`, `within ${reach} km of here`);
  if (!many) return L(`Nessun altro caso registrato ${here} ${span}.`, `No other case recorded ${here} ${span}.`);
  return L(`${many === 1 ? "Un altro caso registrato" : `Altri ${many} casi registrati`} ${here} ${span}${crashes ? `, ${crashes === 1 ? "uno era un incidente" : `${crashes} erano incidenti`}` : ""}. L’ultimo ${when(old[0].ts)}.`, `${many} other ${many === 1 ? "case" : "cases"} recorded ${here} ${span}${crashes ? `, ${crashes} of them accidents` : ""}. The last ${when(old[0].ts)}.`);
}
