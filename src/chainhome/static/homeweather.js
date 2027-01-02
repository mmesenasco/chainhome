// The weather of home on the desk: now, hour by hour, and the next days. One point only: that of home.
import { L, LOCALE, clock, now } from "./themes.js";
import { el, icon } from "./card.js";

const HOUR = 3600, DAY = 86400, number = (v, d = 0) => (Math.round(v * 10 ** d) / 10 ** d || 0).toLocaleString(LOCALE, { maximumFractionDigits: d }).replace("-", "−");
const CLOUD = "M7 17a4 4 0 0 1 .6-7.95A5.5 5.5 0 0 1 18 10.5 3.3 3.3 0 0 1 17.5 17z", HIGH = "M7 13.500a3.7 3.7 0 0 1 .6-7.35A5.2 5.2 0 0 1 17.6 7.5 3 3 0 0 1 17.2 13.500z";
const DRAWN = {
  sun: "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.600l1.4 1.400M17 17l1.4 1.400M5.6 18.400l1.4-1.400M17 7l1.4-1.4", moon: "M19 14.500A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.500z",
  part: "M8 6.500a3.5 3.5 0 0 1 6.5 1.200M8.5 2v1.500M3.5 7H5M4.8 3.300l1.1 1.100M9 19a3.5 3.5 0 0 1 .5-6.95A4.8 4.8 0 0 1 18.7 13.5 2.9 2.9 0 0 1 18.3 19z", cloud: CLOUD, fog: "M4 8h16M6 12h12M4 16h16",
  rain: `${HIGH}M8.5 17l-1 3M12.5 17l-1 3M16.5 17l-1 3`, drizzle: `${HIGH}M9 17.500v1.500M15 17.500v1.5`, snow: `${HIGH}M8 18v.1M12 20v.1M16 18v.1M12 16.500v.1`, storm: `${HIGH}M13 14.500l-3 4h3.500l-2 3.5`,
};
// The codes of the World Meteorological Organization, as Open-Meteo gives them.
export const sky = (code) => (code == null ? null : code <= 1 ? ["sun", L("sereno", "clear")] : code === 2 ? ["part", L("poco nuvoloso", "partly cloudy")] : code === 3 ? ["cloud", L("coperto", "overcast")] : code <= 48 ? ["fog", L("nebbia", "fog")] : code <= 57 ? ["drizzle", L("pioviggine", "drizzle")] : code <= 67 ? ["rain", L("pioggia", "rain")] : code <= 77 ? ["snow", L("neve", "snow")] : code <= 82 ? ["rain", L("rovesci", "showers")] : code <= 86 ? ["snow", L("neve", "snow")] : ["storm", L("temporale", "storm")]);
const picture = (code, night, size) => { const s = sky(code); if (!s) return el("i"); const name = night && s[0] === "sun" ? "moon" : s[0], svg = icon(DRAWN[name], size); svg.removeAttribute("aria-hidden"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", s[1]); svg.setAttribute("class", `sky ${name}`); return svg; };
const dark = (ts, days) => { const d = days.findLast((x) => x.ts <= ts); return d?.sunrise ? ts < d.sunrise - 1800 || ts > d.sunset : false; };
// Below a fifth nobody takes the umbrella: a dash leaves the eye free for the hours that matter.
const wet = (x) => (x.snow >= 0.1 ? `${number(x.snow, 1)} cm` : x.mm >= 0.1 ? `${number(x.mm, 1)} mm` : x.chance >= 20 ? `${number(x.chance)}%` : "–");
const named = (ts) => { const a = new Date(ts * 1000), b = new Date(now() * 1000), days = Math.round((new Date(a.getFullYear(), a.getMonth(), a.getDate()) - new Date(b.getFullYear(), b.getMonth(), b.getDate())) / 864e5); return days === 0 ? L("Oggi", "Today") : days === 1 ? L("Domani", "Tomorrow") : a.toLocaleDateString(LOCALE, { weekday: "long", day: "numeric" }).replace(/^./, (c) => c.toUpperCase()); };
const heads = (...names) => el("div", { className: "sky-heads" }, ...names.map((n) => el("span", { textContent: n })));

export function choose(d, t = now()) {
  const w = (d.week?.features || [])[0]?.properties, own = (d.station?.features || [])[0]?.properties;
  if (!w) return null;
  const hours = w.hours.filter((h) => h.ts > t - HOUR), days = w.days.filter((x) => x.ts > t - DAY);
  return { hours, days, made: w.ts ?? t, all: w.days, own: own && t - own.ts < HOUR ? own : null };
}
export function homeWeather(d, { live = [], nearby = [] } = {}) {
  const w = choose(d); if (!w || !w.hours.length) return null;
  const [h] = w.hours, { own } = w, later = w.hours.find((x) => x.ts >= h.ts + 3 * HOUR), rise = later && h.pressure != null ? later.pressure - h.pressure : 0, temp = own?.temp ?? h.temp, says = sky(h.code);
  const facts = [[L("Percepiti", "Feels like"), h.feels == null ? "" : `${number(h.feels)}°`], [L("Umidità", "Humidity"), own?.humidity ?? h.humidity, "%"], [L("Vento", "Wind"), own?.wind, " km/h"], [L("Raffiche", "Gusts"), own?.gust ?? h.gust, " km/h"],
    [L("Visibilità", "Visibility"), h.visibility == null ? "" : h.visibility >= 10000 ? "> 10 km" : `${number(h.visibility / 1000, 1)} km`], [L("Pressione", "Pressure"), own?.pressure ?? h.pressure, ` hPa${rise > 1 ? " ↑" : rise < -1 ? " ↓" : ""}`]].filter(([, v]) => v != null && v !== "");
  const old = now() - w.made > 4 * HOUR ? el("p", { className: "warn", textContent: L(`La previsione è di ${Math.round((now() - w.made) / HOUR)} ore fa: la fonte non ha ancora risposto di nuovo.`, `The forecast is ${Math.round((now() - w.made) / HOUR)} hours old: the source has not answered again yet.`) }) : "";
  const top = el("section", { className: "digest" }, el("div", { className: "sky-now" }, picture(h.code, dark(now(), w.all), 44), el("strong", { textContent: `${number(temp, own ? 1 : 0)}°` }), el("span", {}, el("b", { textContent: (says?.[1] || "").replace(/^./, (c) => c.toUpperCase()) }), el("small", { textContent: own ? L(`dalla tua stazione, ${clock(own.ts)}`, `from your station, ${clock(own.ts)}`) : L("previsto per quest’ora", "expected at this hour") }))),
    el("dl", { className: "sky-facts" }, ...facts.flatMap(([k, v, unit]) => [el("div", {}, el("dt", { textContent: k }), el("dd", { textContent: unit ? `${number(v)}${unit}` : v }))])), ...live.map((m) => el("p", {}, `${m.title}. `, el("small", { textContent: m.detail || "" }))), ...nearby.map(([k, v]) => el("p", { className: "less", textContent: `${k}: ${v}` })));
  // Twelve hours are in sight, the others one click away.
  const line = (x, i, rows) => { const fresh = i && new Date(x.ts * 1000).getHours() === 0; return [fresh ? el("p", { className: "sky-day", textContent: named(x.ts) }) : "", el("div", { className: `sky-row${x.mm >= 0.1 || x.chance >= 50 ? " wet" : ""}` }, el("span", { textContent: rows === 0 && i === 0 ? L("Ora", "Now") : clock(x.ts) }), picture(x.code, dark(x.ts, w.all), 20), el("b", { textContent: `${number(x.temp)}°` }), el("span", { textContent: wet(x) }), el("span", { className: x.gust >= 60 ? "bad" : x.gust >= 40 ? "mid" : "", textContent: x.gust == null ? "–" : `${number(x.gust)} km/h` }))]; };
  const first = w.hours.slice(0, 12), rest = w.hours.slice(12, 36), more = el("details", {}, el("summary", { textContent: L("Mostra le 24 ore successive", "Show the next 24 hours") }), ...rest.flatMap((x, i) => line(x, i + 1, 1)));
  const days = w.days.slice(0, 6), low = Math.min(...days.map((x) => x.min)), high = Math.max(...days.map((x) => x.max)), at = (v) => (v - low) / (high - low || 1) * 100;
  const daily = days.map((x) => { const bar = el("i", { className: "sky-range" }, el("u")); bar.firstChild.style.left = `${at(x.min)}%`; bar.firstChild.style.right = `${100 - at(x.max)}%`; return el("div", { className: `sky-week${x.mm >= 1 ? " wet" : ""}` }, el("span", {}, el("b", { textContent: named(x.ts) }), el("small", { textContent: [sky(x.code)?.[1], x.gust >= 45 ? L(`raffiche ${number(x.gust)} km/h`, `gusts ${number(x.gust)} km/h`) : ""].filter(Boolean).join(", ") })), picture(x.code, false, 24), el("em", { textContent: `${number(x.min)}°` }), bar, el("b", { textContent: `${number(x.max)}°` }), el("span", { className: "fall", textContent: wet(x) })); });
  const sun = w.days[0]?.sunrise ? el("p", { className: "less", textContent: L(`Sole dalle ${clock(w.days[0].sunrise)} alle ${clock(w.days[0].sunset)}.`, `Sun from ${clock(w.days[0].sunrise)} to ${clock(w.days[0].sunset)}.`) }) : "";
  return [old, top, el("h3", { textContent: L("Ora per ora", "Hour by hour") }), el("div", { className: "sky-list" }, heads("", "", L("Temp.", "Temp."), L("Pioggia", "Rain"), L("Raffiche", "Gusts")), ...first.flatMap((x, i) => line(x, i, 0)), rest.length ? more : ""),
    el("h3", { textContent: L("Oggi e i prossimi cinque giorni", "Today and the next five days") }), el("div", { className: "sky-list" }, ...daily), sun, el("p", { className: "note", textContent: L("Previsione di Open-Meteo per il punto di casa, rifatta ogni ora. Dal quarto giorno è indicativa.", "Forecast of Open-Meteo for the point of home, made again every hour. From the fourth day it is only a hint.") })];
}
