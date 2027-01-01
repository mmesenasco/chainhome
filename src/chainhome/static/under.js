// What lies under the marks, for every map that has them: the button, its menu, the label with the
// date, and the second map of the comparison.
import { L } from "./themes.js";
import { el } from "./card.js";
import { best, brief, earlier, menu, slim, stamp, tiles, wayName } from "./ground.js";

const keep = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window */ } };
const kept = (key) => { try { return JSON.parse(localStorage.getItem(key)) || ""; } catch { return ""; } };
// A photograph without clouds, made of a whole year: for looking at places, not at a moment.
const CLEAR = { id: "clear", group: "paper", metres: 10, zooms: [0, 14], credit: "Sentinel-2 cloudless 2025, EOX (cloudless.eox.at)", looks: [{ id: "2025", year: 2025 }], tiles: "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg" };

// `o`: library, map(), style() and dress(map) for the second map, load() for the list, nodes
// {button, ways, stamp, before} (without a button the menu is always there, and the page shows or
// hides what holds it), key, above (the layer over the picture), roads, marks(layer),
// small and calm (media queries), wide() to show the whole region, changed();
// opened() and closed() tell a page that has a column for the menu what was done with the label.
export function background(o) {
  const floor = { space: null, kind: null, look: null, follow: true, bare: false, open: false, slim: true, other: null, split: 50 }, { button, ways, stamp: box, before } = o.nodes;
  let drawn = "", twin = null, hidden = false;
  const lie = (map, kind, look) => {
    if (map.getLayer("floor")) { map.removeLayer("floor"); map.removeSource("floor"); }
    map.addSource("floor", { ...tiles(kind, look), ...(kind.tiles ? {} : { bounds: floor.space.bounds }) });
    map.addLayer({ id: "floor", type: "raster", source: "floor", paint: { "raster-fade-duration": 150, "raster-resampling": kind.metres >= 1000 ? "linear" : "nearest" } }, o.above);
  };
  function lay() {
    const map = o.map(); if (!map) return;
    const { kind, look } = floor, key = kind && look ? `${kind.id}/${look.id}` : "";
    if (drawn !== key) { drawn = key; if (key) lie(map, kind, look); else if (map.getLayer("floor")) { map.removeLayer("floor"); map.removeSource("floor"); } for (const id of o.roads) map.setPaintProperty(id, "line-opacity", key ? 0.4 : 1); } // a picture already has its roads
    beside();
    const hide = Boolean(key && (floor.bare || floor.other));
    if (hide || hidden) for (const l of map.getStyle().layers) if (o.marks(l)) { if (hide) { if (!was.has(l.id)) was.set(l.id, map.getLayoutProperty(l.id, "visibility") || "visible"); map.setLayoutProperty(l.id, "visibility", "none"); } else if (was.has(l.id)) map.setLayoutProperty(l.id, "visibility", was.get(l.id)); }
    if (!hide) was.clear(); hidden = hide;
    document.body.classList.toggle("bare", hide); document.body.classList.toggle("pictured", Boolean(key));
  }
  const was = new Map();
  function beside() {
    const { kind, other, look } = floor, map = o.map(); before.hidden = !other;
    if (!other) { if (twin) { twin.off(); twin.map.remove(); twin = null; } return; }
    if (!twin) {
      const pane = el("div", { className: "pane" }), line = el("button", { className: "split" }, el("i")), left = el("b", { className: "side left" }), right = el("b", { className: "side right" });
      line.setAttribute("role", "slider"); line.setAttribute("aria-label", L("Linea tra le due immagini", "Line between the two pictures"));
      before.replaceChildren(pane, line, left, right);
      const second = new o.library.Map({ container: pane, style: o.style(), center: map.getCenter(), zoom: map.getZoom(), attributionControl: false, interactive: false, pixelRatio: Math.min(devicePixelRatio, 2) });
      const follow = () => second.jumpTo({ center: map.getCenter(), zoom: map.getZoom(), padding: map.getPadding() }), size = new ResizeObserver(() => { second.resize(); follow(); });
      map.on("move", follow); size.observe(before);
      const put = (v) => { floor.split = Math.max(4, Math.min(96, v)); before.style.setProperty("--split", `${floor.split}%`); line.setAttribute("aria-valuenow", Math.round(floor.split)); }; put(floor.split);
      line.onpointerdown = (e) => { line.setPointerCapture(e.pointerId); line.onpointermove = (m) => { const r = before.getBoundingClientRect(); put((m.clientX - r.left) / r.width * 100); }; };
      line.onpointerup = line.onpointercancel = () => { line.onpointermove = null; };
      line.onkeydown = (e) => { const step = { ArrowLeft: -2, ArrowRight: 2 }[e.key]; if (step) { put(floor.split + step); e.preventDefault(); e.stopPropagation(); } };
      twin = { map: second, left, right, key: "", off: () => { map.off("move", follow); size.disconnect(); } };
      const mine = twin; second.once("load", () => { if (twin !== mine) return; mine.ready = true; o.dress(second); for (const id of o.roads) second.setPaintProperty(id, "line-opacity", 0.4); beside(); });
    }
    twin.left.textContent = brief(kind, other); twin.right.textContent = brief(kind, look);
    const key = `${kind.id}/${other.id}`; if (!twin.ready || twin.key === key) return;
    twin.key = key; lie(twin.map, kind, other);
  }
  const redraw = () => { lay(); ground(); o.changed?.(); };
  function choose(id, { stay = false, shut = false } = {}) {
    const k = kinds().find((x) => x.id === id) || null;
    Object.assign(floor, { kind: k, look: k && best(k), follow: true, open: false, slim: shut, other: null, bare: false }); keep(o.key, id); redraw(); if (k && !stay) near(k); if (!shut) o.picked?.();
  }
  const kinds = () => [...(floor.space?.kinds || []).filter((k) => k.group === "paper"), CLEAR, ...(floor.space?.kinds || []).filter((k) => k.group !== "paper")];
  function ground() {
    const { kind, look } = floor;
    if (button) {
      button.hidden = false; button.replaceChildren(el("small", { textContent: L("Sfondo", "Background") }), el("b", { textContent: kind ? wayName(kind.id) : L("Mappa scura", "Dark map") })); button.setAttribute("aria-expanded", String(floor.open));
      button.onclick = () => { floor.open = !floor.open; ground(); }; ways.hidden = !floor.open;
    }
    if (floor.open || !button) { const top = ways.scrollTop, focus = ways.contains(document.activeElement); ways.replaceChildren(...menu({ kinds: kinds() }, kind?.id || "", (id) => choose(id))); ways.scrollTop = top; if (focus) ways.querySelector('[aria-checked="true"]')?.focus({ preventScroll: true }); }
    box.hidden = !kind; if (!kind) return;
    box.classList.toggle("slim", floor.slim);
    if (floor.slim) { box.replaceChildren(slim(kind, look, () => { fold(false); o.opened?.(); })); return; }
    const at = box.querySelector(".looks")?.scrollLeft || 0;
    box.replaceChildren(...stamp(kind, look, { other: floor.other, compare: () => { floor.other = floor.other ? null : earlier(kind, look); redraw(); }, pickOther: (id) => { floor.other = kind.looks.find((x) => x.id === id); redraw(); },
      bare: floor.bare, toggle: () => { floor.bare = !floor.bare; redraw(); }, close: () => { fold(true); o.closed?.(); }, pick: (id) => { floor.look = kind.looks.find((x) => x.id === id); floor.follow = floor.look === best(kind); redraw(); } }));
    if (at) box.querySelector(".looks").scrollLeft = at; else { const on = box.querySelector('.looks [aria-pressed="true"]'); if (on && on.offsetLeft > 200) box.querySelector(".looks").scrollLeft = on.offsetLeft - 120; }
  }
  // With the window shut the picture stays, but nothing is compared and the marks are back.
  function fold(on) { if (floor.slim === on) return; floor.slim = on; if (on) { floor.other = null; floor.bare = false; } redraw(); }
  // A picture of ten metres says nothing from afar: the map goes to the area around home.
  function near(kind) {
    const map = o.map(), [south, west, north, east] = floor.space?.box || [], ms = o.calm.matches ? 0 : 900;
    if (kind.group === "sharp" && south != null && map.getZoom() < 8.4) { const sight = map.cameraForBounds([[west, south], [east, north]], { padding: o.small.matches ? 0 : 20 }); map.easeTo({ ...sight, zoom: Math.max(8.1, sight.zoom), duration: ms }); } // below 8 these do not exist
    else if (["now", "daily"].includes(kind.group) && map.getZoom() > 9) o.wide();
  }
  async function refresh() {
    const first = !floor.space, space = await o.load(); floor.space = space?.active ? space : floor.space || { kinds: [], bounds: [-180, -85, 180, 85] };
    if (first) { const id = kept(o.key); if (id && kinds().some((k) => k.id === id && best(k))) { choose(id, { stay: o.stay?.(), shut: true }); return; } }
    if (floor.kind) { const k = kinds().find((x) => x.id === floor.kind.id) || floor.kind; floor.kind = k; floor.look = (!floor.follow && k.looks.find((x) => x.id === floor.look?.id)) || best(k); if (floor.other) floor.other = k.looks.find((x) => x.id === floor.other.id) || null; }
    lay(); ground();
  }
  return { refresh, choose, fold, get on() { return Boolean(floor.kind); }, get id() { return floor.kind?.id || ""; }, shut: () => { if (floor.open) { floor.open = false; ground(); return true; } return false; } };
}
