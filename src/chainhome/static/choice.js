// What one wants to see on the map of the desk: nineteen things in four groups, each on or off. The
// facts of the list are always drawn, whatever is chosen here.
import { L } from "./themes.js";
import { el, icon } from "./card.js";

// `of`: the layer of facts.js a row is a part of, when it is not the whole of it.
export const GROUPS = [
  { id: "weather", name: L("Meteo", "Weather"), rows: [["rain", L("Pioggia, dal radar", "Rain, from the radar")], ["temps", L("Temperature in città", "Temperatures in the towns")], ["stations", L("Stazioni meteo", "Weather stations")], ["wind", L("Vento, animato", "Wind, moving"), "breeze"], ["gusts", L("Stazioni del vento", "Wind stations"), "wind"], ["storms", L("Temporali", "Storms")], ["fogs", L("Nebbia", "Fog")]] },
  { id: "land", name: L("Acqua e terra", "Water and land"), rows: [["rivers", L("Fiumi", "Rivers")], ["quakes", L("Terremoti", "Earthquakes")], ["fires", L("Incendi", "Fires")]] },
  { id: "travel", name: L("Trasporti", "Transport"), rows: [["trains", L("Treni", "Trains")], ["halts", L("Stazioni ferroviarie", "Railway stations"), "trains"], ["planes", L("Aerei", "Aircraft")], ["ships", L("Navi", "Ships")], ["cameras", L("Telecamere", "Cameras")], ["pumps", L("Distributori di benzina", "Fuel stations")]] },
  { id: "power", name: L("Energia e TLC", "Energy and telecoms"), rows: [["cuts", L("Guasti elettrici", "Power cuts")], ["works", L("Lavori elettrici", "Planned electrical works"), "cuts"], ["probes", L("Sonde Internet", "Internet probes")]] },
].map((g) => ({ ...g, rows: g.rows.map(([id, name, of = id]) => ({ id, name, of })) }));
export const ROWS = GROUPS.flatMap((g) => g.rows);
// At first what tells of trouble; what goes by all day is there for who asks for it.
export const START = ["rain", "temps", "storms", "cuts", "quakes", "fires"];
// The row a mark belongs to. Steelworks, always hot, are no fires; a probe that has been off for long
// says nothing of now.
export const rowOf = (layer, m) => (layer === "wind" ? "gusts" : layer === "cuts" && m.tone === "quiet" ? "works" : layer === "trains" && !m.run ? "halts" : (layer === "fires" && m.tone === "quiet") || (layer === "probes" && (m.tone === "quiet" || !m.id.startsWith("probe-"))) ? "" : layer);
export const layersOf = (on) => new Set(ROWS.filter((r) => on.has(r.id)).map((r) => r.of));
export const clean = (ids) => new Set((Array.isArray(ids) ? ids : START).filter((id) => ROWS.some((r) => r.id === id)));

// `o`: on() the chosen ids, set(ids), count(id) how many are drawn ("" when it makes no sense),
// signs the drawings, past() whether an earlier hour is shown.
export function choice(box, o) {
  const rows = new Map(), notes = el("p", { className: "drawer-note" }), back = el("button", { className: "reset", textContent: L("Torna alla scelta iniziale", "Back to the first choice") });
  back.onclick = () => { o.set(START); rows.get(START[0]).focus(); };
  box.replaceChildren(...GROUPS.flatMap((g) => {
    const only = el("button", { className: "solo", textContent: L("solo questi", "only these"), ariaLabel: L(`Mostra solo: ${g.name}`, `Show only: ${g.name}`) }), ids = g.rows.map((r) => r.id);
    only.onclick = () => o.set(ids);
    return [el("div", { className: "group" }, el("h3", { textContent: g.name }), only), ...g.rows.map((r) => {
      const b = el("button", { className: "choice" }, icon(o.signs[r.id], 17), el("span", { textContent: r.name }), el("em"), el("i")); b.setAttribute("role", "switch"); rows.set(r.id, b);
      b.onclick = () => { const on = new Set(o.on()); if (!on.delete(r.id)) on.add(r.id); o.set([...on]); };
      return b;
    })];
  }), notes, back);
  const draw = () => {
    const on = o.on();
    for (const [id, b] of rows) { b.setAttribute("aria-checked", String(on.has(id))); b.querySelector("em").textContent = on.has(id) && !o.past() ? o.count(id) : ""; }
    box.classList.toggle("idle", o.past()); back.hidden = on.size === START.length && START.every((id) => on.has(id));
    notes.textContent = o.past() ? L("Di un’ora passata la mappa mostra solo gli eventi in lista.", "Of an earlier hour the map shows only the events of the list.") : L("Gli eventi in lista restano sempre sulla mappa. Da lontano, di telecamere, stazioni e distributori ne vedi solo alcuni: avvicinati per vederli tutti.", "The events of the list always stay on the map. From afar only some of the cameras, stations and fuel stations are drawn: come closer to see them all.");
  };
  draw();
  return draw;
}
