// The card of one thing: a picture, a level, the proofs, the links. The same on the guided page and on the desk.
import { L, LOCALE, now, when } from "./themes.js";
import { play } from "./live.js";
import { ICONS, iconOf, plated, shields, tile } from "./signs.js";
import { course } from "./situations.js";

export const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((c) => c != null && c !== ""));
  return node;
};
const SVG = "http://www.w3.org/2000/svg";
export const icon = (d, size = 22) => {
  const svg = document.createElementNS(SVG, "svg"), line = (props) => { const path = document.createElementNS(SVG, "path"); for (const [k, v] of Object.entries(props)) path.setAttribute(k, v); svg.append(path); };
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" })) svg.setAttribute(k, v);
  if (typeof d === "string") line({ d });
  else { if (d.f) line({ d: d.f, fill: "currentColor", "fill-rule": "evenodd", stroke: "none" }); if (d.s) line({ d: d.s, "stroke-width": d.w }); }
  return svg;
};
export function gauge({ value, thresholds }) {
  const top = thresholds.at(-1), low = Math.min(value, thresholds[0] - (top - thresholds[0]) * 1.5), high = Math.max(value, top) + (top - low) * 0.12, at = (v) => (v - low) / (high - low) * 100;
  const bar = el("div", { className: "bar" }), stops = [low, ...thresholds, high];
  stops.slice(0, -1).forEach((from, i) => { const part = el("i"); part.style.width = `${at(stops[i + 1]) - at(from)}%`; part.dataset.level = i; bar.append(part); });
  const dot = el("b"); dot.style.left = `${Math.min(97, Math.max(3, at(value)))}%`; bar.append(dot);
  const f = (v) => v.toLocaleString(LOCALE, { maximumFractionDigits: 2 }).replace("-", "−");
  return el("div", { className: "gauge", role: "img", ariaLabel: L(`Livello ${f(value)} metri, soglie ${thresholds.map(f).join(", ")}`, `Level ${f(value)} metres, thresholds ${thresholds.map(f).join(", ")}`) }, bar,
    el("p", {}, el("span", { textContent: L("adesso", "now") + ` ${f(value)} m` }), el("span", { textContent: L("attenzione", "attention") + ` ${f(thresholds[0])}` }), el("span", { textContent: L("pericolo", "danger") + ` ${f(top)}` })));
}
export const outside = (href, text) => el("a", { href, target: "_blank", rel: "noopener noreferrer", textContent: text });
const minute = () => Math.floor(now() / 60);
export function media(m) {
  const box = el("div", { className: "media" }), failed = () => box.replaceChildren(el("p", { textContent: L("Immagine non disponibile.", "The picture does not open now.") }));
  if (m.windy) {
    box.append(el("p", { textContent: L("Carico l’immagine…", "Asking for the picture…") }));
    fetch(`/api/webcams/${m.windy}`).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then((doc) => {
      box.replaceChildren(doc.picture ? el("a", { href: doc.page, target: "_blank", rel: "noopener noreferrer" }, el("img", { src: doc.picture, alt: "", referrerPolicy: "no-referrer" })) : "",
        el("p", {}, `${doc.ts ? `${when(doc.ts)}. ` : ""}`, L("Webcam di ", "Webcams provided by "), outside("https://www.windy.com/", "windy.com"), ", ", outside("https://www.windy.com/webcams/add", L("aggiungi una webcam", "add a webcam"))));
    }).catch(failed);
  } else if (m.live) {
    const video = el("video"); play(video, m.live, failed);
    box.append(video, el("p", { textContent: L(`In diretta, si ferma dopo cinque minuti. © ${m.credit}`, `Live, it stops after five minutes. © ${m.credit}`) }));
  } else if (m.video) {
    const video = el("video", { src: `${m.video}?${minute()}`, autoplay: true, muted: true, loop: true, controls: true, playsInline: true });
    video.onerror = failed;
    box.append(video, el("p", { textContent: `© ${m.credit}` }));
  } else if (m.pictures?.length) {
    const picture = el("img", { src: `${m.pictures[0]}${m.pictures[0].includes("?") ? "&" : "?"}${minute()}`, alt: "", referrerPolicy: "no-referrer" });
    picture.onerror = failed;
    box.append(picture, el("p", { textContent: `© ${m.credit}` }));
  } else failed();
  return box;
}
// Why a situation is believed, and what speaks against it.
function grounds({ proofs, story }) {
  const box = el("div", { className: "proofs" });
  for (const [side, name] of [[1, L("Prove a favore", "What speaks for it")], [-1, L("Prove contro", "What speaks against it")], [0, L("Da sapere", "Worth knowing")]]) {
    const some = proofs.filter((p) => p.side === side);
    if (some.length) box.append(el("h3", { textContent: name }), ...some.map((p) => el("p", {}, el("i", { textContent: side > 0 ? "+" : side < 0 ? "−" : "i", ariaHidden: "true" }), el("span", {}, p.url ? outside(p.url, p.text) : p.text, el("small", { textContent: `${p.source}, ${p.at}` })))));
  }
  if (story.length > 1) box.append(el("h3", { textContent: L("Come è andata", "How it went") }), el("dl", {}, ...story.flatMap(([ts, text]) => [el("dt", { textContent: ts }), el("dd", { textContent: text })])));
  return box;
}
// The customers without power, reading after reading: a bar each, the last one bright.
function bars(trend) {
  const c = course(trend); if (!c || c.points.length < 3) return "";
  const at = (ts) => new Date(ts * 1000).toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" }), n = (v) => v.toLocaleString(LOCALE);
  const row = el("div", { className: "columns" }, ...c.points.map(([ts, v]) => { const b = el("i", { title: `${at(ts)}: ${n(v)}` }); b.style.height = `${Math.max(3, Math.round(v / Math.max(1, c.top[1]) * 100))}%`; return b; }));
  return el("div", { className: "trend", role: "img", ariaLabel: L(`Utenze senza corrente: massimo ${n(c.top[1])} alle ${at(c.top[0])}, ora ${n(c.last[1])}`, `Customers without power: at most ${n(c.top[1])} at ${at(c.top[0])}, now ${n(c.last[1])}`) }, row, el("p", {}, el("span", { textContent: at(c.points[0][0]) }), el("span", { textContent: L(`massimo ${n(c.top[1])}`, `at most ${n(c.top[1])}`) }), el("span", { textContent: at(c.last[0]) })));
}
// Everything under the title and the first line; `open` is called for a story inside another card.
// `boxed`: the page keeps in one box what is known of the thing itself, and puts what is around it
// between the box and the rest. Gives then the three parts: picture, box, rest.
// The icon of an event, framed in the colour of how serious it is, as on the map.
export function emblem(m, tone = m.tone) {
  const d = ICONS[iconOf(m)]; if (!d) return el("i", { className: "plain" });
  const box = el("i", { className: "emblem" }, icon(d, 22)), [back, ink] = tile(m.flag || tone); box.style.background = back; box.style.color = ink; return box;
}
export function content(m, open, boxed = false) {
  const facts = el("dl", {}, ...(m.rows || []).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]));
  const picture = m.media ? media(m.media) : "", level = m.gauge ? gauge(m.gauge) : "", warn = m.warn ? el("p", { className: "warn", textContent: m.warn }) : "";
  const board = [m.board ? el("ul", {}, ...(m.board.length ? m.board.map((t) => el("li", {}, el("b", { textContent: t.at }), el("span", { textContent: t.to }), el("em", { textContent: t.cancelled ? L("soppresso", "cancelled") : t.late > 0 ? `+${t.late}′` : L("in orario", "on time"), className: t.cancelled || t.late >= 5 ? "late" : "" }))) : [el("li", { textContent: L("Nessuna partenza in programma.", "No departure in sight.") })])) : "",
    m.stories ? el("div", { className: "stories" }, ...m.stories.map((s) => { const t = plated(s.title, s.id), row = el("button", {}, emblem(s, s.tone), el("span", {}, el("b", { textContent: t.text }), el("small", { textContent: s.detail })), t.roads.some((r) => !plated(m.title, m.id).roads.includes(r)) ? shields(t.roads, 30) : ""); row.onclick = () => open(s); return row; })) : ""].filter(Boolean);
  // Who says so: one click away when the box has already told who confirms it.
  const proofs = m.proofs?.length ? (boxed ? el("details", { className: "why" }, el("summary", { textContent: L("Da dove lo sappiamo", "How we know") }), grounds(m)) : grounds(m)) : "";
  const rest = [m.links ? el("div", { className: "links" }, ...m.links.map((l) => outside(l.url, l.text))) : "",
    m.note && !boxed ? el("p", { className: "note", textContent: m.note }) : "", m.link ? el("p", {}, outside(m.link, L("Pagina della fonte", "Page of the source"))) : ""].filter(Boolean);
  return boxed ? { picture, box: [level, facts, bars(m.trend), m.proofs ? "" : warn, ...board, m.note ? el("p", { className: "note", textContent: m.note }) : "", proofs].filter(Boolean), rest } : [picture, level, warn, facts, proofs, ...board, ...rest].filter(Boolean);
}
// What is known of a ship is asked for when its card is opened.
export function enrich(m, box, still) {
  if (m.ship) fetch(`/api/ships/${m.ship}`).then((r) => (r.ok ? r.json() : null)).then((d) => {
    if (!d || !still()) return;
    for (const [k, v] of [[L("Tipo", "Type"), d.type_name], [L("Bandiera", "Flag"), d.flag], [L("Destinazione", "Bound for"), d.port?.name || d.destination], [L("Lunghezza", "Length"), d.length ? `${d.length} m` : null]]) if (typeof v === "string" && v) box.querySelector("dl")?.append(el("dt", { textContent: k }), el("dd", { textContent: v }));
  }).catch(() => {});
}
