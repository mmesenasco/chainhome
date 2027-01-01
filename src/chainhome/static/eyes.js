// The cameras by where they are: near home, along a motorway, around a place of one's own, or inside
// what the map shows. The choice is kept, and rules both the strip under the map and the grid.
import { L, LOCALE, km } from "./themes.js";
import { el } from "./card.js";
import { inside, watched } from "./panels.js";
import { glimpse } from "./live.js";

const PLACES = [["Alessandria", 8.62, 44.91], ["Genova", 8.9, 44.42], [L("Milano", "Milan"), 9.14, 45.45], [L("Torino", "Turin"), 7.69, 45.07], ["Savona", 8.47, 44.31], ["Piacenza", 9.69, 45.04], ["Novara", 8.63, 45.45], ["Aosta", 7.32, 45.73], ["Bardonecchia", 6.75, 45.07]];
export const roadOf = (m) => { const f = /(?:^|[^A-Z])([AD])\s?0?(\d{1,2})(?=\b|[^\d])/.exec(m.title || ""); return f ? `A${f[2]}` : null; };
const along = (m) => { const f = /km\.?\s*(\d+)/i.exec(m.title || ""); return f ? Number(f[1]) : null; };
export function roads(cameras) {
  const count = new Map(); for (const m of cameras) { const r = roadOf(m); if (r) count.set(r, (count.get(r) || 0) + 1); }
  return [...count].filter(([, n]) => n >= 3).map(([r]) => r).sort((a, b) => Number(a.slice(1)) - Number(b.slice(1)));
}
export const choiceName = (c) => (c.road ? c.road : c.name || (c.id === "home" ? L("Vicino a casa", "Near home") : c.id === "map" ? L("Nella mappa", "On the map") : L("Nord-Ovest", "North-west")));
const spread = (rows, i) => Math.max(...rows.map((x) => x.m.at[i])) - Math.min(...rows.map((x) => x.m.at[i])); // of longitude or latitude
// The cameras of a choice, in the order in which one meets them.
export function pick(cameras, choice, { home, bounds, facts = [] }) {
  const by = (at) => cameras.map((m) => ({ m, name: m.title, d: km(at, m.at) })).sort((a, b) => a.d - b.d);
  if (choice.road) { const all = by(home).filter((x) => roadOf(x.m) === choice.road); return all.every((x) => along(x.m) != null) ? all.sort((a, b) => along(a.m) - along(b.m)) : all.sort(((i) => (a, b) => b.m.at[i] - a.m.at[i])(spread(all, 0) * 0.71 > spread(all, 1) ? 0 : 1)); }
  if (choice.at) return by(choice.at);
  if (choice.id === "home") return by(home);
  if (choice.id === "map" && bounds) { const [[w, s], [e, n]] = bounds, middle = [(w + e) / 2, (s + n) / 2]; return by(middle).filter(({ m: { at: [x, y] } }) => x >= w && x <= e && y >= s && y <= n); }
  return watched(cameras, facts, 12).map((x) => ({ ...x, d: km(home, x.m.at) }));
}
const fresh = (url) => `${url}${url.includes("?") ? "&" : "?"}${Math.floor(Date.now() / 60000)}`;
const seen = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver((rows) => { for (const r of rows) if (r.isIntersecting) { seen.unobserve(r.target); r.target.look?.(); } });
// A live camera in a list: five seconds of it, asked for when the tile comes into sight.
function short(url) {
  const video = el("video", { autoplay: true, muted: true, loop: true, playsInline: true });
  video.look = () => glimpse(url).then(({ picture, clip }) => { video.poster = picture; if (clip) video.src = clip; }, () => video.onerror?.());
  seen?.observe(video); return video;
}
export function eye({ m, name, fact, d }, open, full = false) {
  const b = el("button", { className: `eye ${fact ? "fact" : ""}`, title: m.title }, m.media.live ? short(m.media.live) : m.media.video ? el("video", { src: fresh(m.media.video), autoplay: true, muted: true, loop: true, playsInline: true, preload: "metadata" }) : el("img", { src: fresh(m.media.pictures[0]), alt: "", referrerPolicy: "no-referrer", loading: "lazy" }),
    el("span", {}, el("b", { textContent: name }), m.media.live ? el("em", { textContent: L("diretta", "live") }) : "", full ? el("small", { textContent: `${Math.round(d).toLocaleString(LOCALE)} km` }) : ""));
  b.firstChild.onerror = () => b.remove();
  b.onclick = () => open(m);
  return b;
}
export const usable = (marks) => marks.filter((m) => m.at && inside(m.at) && (m.media?.video || m.media?.live || m.media?.pictures?.length));

const KEY = "chainhome-eyes", read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } };
// The strip and the grid. `o`: grid, strip (may be missing), cameras(), home, bounds(), facts(), open(m).
export function eyes(o) {
  const saved = read(), state = { choice: saved.choice || { id: "mix" }, own: Array.isArray(saved.own) ? saved.own : [], most: 12, all: [], shown: "", at: 0 };
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ choice: state.choice, own: state.own })); } catch { /* private window */ } };
  const chosen = () => pick(state.all, state.choice, { home: o.home, bounds: o.bounds(), facts: o.facts() });
  const choose = (c) => { state.choice = c; state.most = 12; save(); draw(); };
  const isOn = (c) => (c.road || c.name || c.id) === (state.choice.road || state.choice.name || state.choice.id);
  function strip(force) {
    if (!o.strip) return;
    const rows = chosen().slice(0, 10), key = state.choice.id + rows.map((x) => x.m.id).join(); if (!force && key === state.shown && Date.now() - state.at < 180_000) return; // three minutes: the clips are made again slowly
    state.shown = key; state.at = Date.now();
    const more = el("button", { className: "wider", title: L("Scegli da dove, e apri la griglia", "Choose where from, and open the grid") }, el("small", { textContent: L("Telecamere", "Cameras") }), el("b", { textContent: choiceName(state.choice) }), el("span", { textContent: L("Apri la griglia", "Open the grid") }));
    more.onclick = () => show(true);
    o.strip.replaceChildren(more, ...(rows.length ? rows.map((x) => eye(x, o.open)) : [el("p", { textContent: L("Nessuna telecamera qui.", "No camera here.") })]));
  }
  function grid() {
    if (o.grid.hidden) return;
    const rows = chosen(), chip = (c, own) => { const b = el("button", { ariaPressed: String(isOn(c)), textContent: choiceName(c) }); b.onclick = () => choose(c); if (!own) return b; const x = el("button", { className: "drop", ariaLabel: L(`Togli ${c.name}`, `Remove ${c.name}`), textContent: "×" }); x.onclick = () => { state.own = state.own.filter((p) => p.name !== c.name); if (isOn(c)) state.choice = { id: "mix" }; save(); draw(); }; return el("span", { className: "own" }, b, x); };
    const input = el("input", { type: "search", placeholder: L("Aggiungi un luogo", "Add a place"), ariaLabel: L("Aggiungi un luogo", "Add a place"), enterKeyHint: "search", autocomplete: "off" }), form = el("form", {}, input, el("button", { textContent: L("Aggiungi", "Add") })), said = el("small", { role: "status" });
    form.onsubmit = async (e) => {
      e.preventDefault(); const q = input.value.trim(); if (q.length < 2) return; said.textContent = L("Cerco…", "Looking…");
      const [p] = await fetch(`/api/search?q=${encodeURIComponent(q)}&lang=${LOCALE.slice(0, 2)}`).then((r) => (r.ok ? r.json() : [])).catch(() => []);
      if (!p) { said.textContent = L("Nessun luogo con questo nome.", "No place with this name."); return; }
      const place = { name: p.name.split(",")[0], at: [Number(p.lon), Number(p.lat)] }; state.own = [...state.own.filter((x) => x.name !== place.name), place].slice(-12); choose(place);
    };
    const shut = el("button", { className: "close", ariaLabel: L("Chiudi la griglia", "Close the grid"), textContent: "×" }); shut.onclick = () => show(false);
    const at = o.grid.querySelector(".tiles")?.scrollTop || 0, same = o.grid.dataset.key === JSON.stringify(state.choice); o.grid.dataset.key = JSON.stringify(state.choice);
    const more = rows.length > state.most ? el("button", { className: "more", textContent: L(`Mostra altre ${Math.min(12, rows.length - state.most)}`, `Show ${Math.min(12, rows.length - state.most)} more`) }) : ""; if (more) more.onclick = () => { state.most += 12; grid(); };
    o.grid.replaceChildren(el("header", {}, el("h2", { textContent: L("Telecamere", "Cameras") }), el("small", { textContent: `${choiceName(state.choice)}, ${rows.length}` }), form, said, shut),
      el("div", { className: "chips-row", role: "group", ariaLabel: L("Dove", "Where") }, ...[{ id: "mix" }, { id: "map" }, { id: "home" }].map((c) => chip(c)), ...state.own.map((c) => chip(c, true)), el("i"), ...PLACES.map(([name, lon, lat]) => chip({ name, at: [lon, lat] })), el("i"), ...roads(state.all).map((road) => chip({ road }))),
      el("div", { className: "tiles" }, ...rows.slice(0, state.most).map((x) => eye(x, (m) => { show(false); o.open(m); }, true)), rows.length ? "" : el("p", { textContent: L("Nessuna telecamera qui: sposta la mappa o scegli un altro luogo.", "No camera here: move the map or choose another place.") }), more));
    if (same) o.grid.querySelector(".tiles").scrollTop = at;
  }
  const draw = (force) => { strip(force); grid(); };
  async function refresh(force) { state.all = usable(await o.cameras()); draw(force); }
  function show(on) { o.grid.hidden = !on; if (on) { grid(); o.grid.querySelector(".close").focus({ preventScroll: true }); } else o.grid.replaceChildren(); o.toggled?.(on); }
  let wait = null;
  const moved = () => { if (state.choice.id === "map") { clearTimeout(wait); wait = setTimeout(draw, 700); } };
  return { refresh, show, moved, choose, get open() { return !o.grid.hidden; } };
}
