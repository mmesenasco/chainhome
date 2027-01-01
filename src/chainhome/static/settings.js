// The page of the settings: home, trips, stations, sources. Keys are never shown nor asked here.
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { choice, dayNow, look, style } from "./relief.js";
import { speak } from "./situations.js";

const IT = (navigator.language || "en").toLowerCase().startsWith("it"), L = (it, en) => (IT ? it : en), LOCALE = IT ? "it-IT" : "en-GB";
const SVG = "http://www.w3.org/2000/svg";
const icon = (d, size = 20) => { const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path"); for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: size, height: size, "aria-hidden": "true" })) svg.setAttribute(k, v); path.setAttribute("d", d); svg.append(path); return svg; };
const el = (tag, props = {}, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside); return e; };
const $ = (id) => document.getElementById(id), CLOSE = "M6 6l12 12M18 6L6 18", HOUSE = "M3 11.500L12 4l9 7.500V21H3z";
let now, draft, map, pin, told = null;

const trips = (list) => list.map((t) => `${t.name}|${t.lat}|${t.lon}`).join(",");
const off = (doc) => doc.groups.flatMap((g) => g.sources).filter((s) => !s.on).map((s) => s.id).sort().join(",");
const asText = (doc) => ({ LAT: doc.lat.toFixed(5), LON: doc.lon.toFixed(5), TRIPS: trips(doc.trips), STATIONS: doc.stations.join(","), DISABLED: off(doc), ALERTS: doc.alerts, ALERTS_NIGHT: String(doc.night) });
function changes() {
  const before = asText(now), after = asText(draft), out = Object.fromEntries(Object.keys(after).filter((k) => after[k] !== before[k]).map((k) => [k, after[k]]));
  if (out.LAT || out.LON) { out.LAT = after.LAT; out.LON = after.LON; }
  return out;
}
function bar(message = "", bad = false) {
  const some = Object.keys(changes()).length, box = $("save");
  box.hidden = !some && !message;
  if (box.hidden) return;
  const save = el("button", { className: "main", textContent: L("Salva e riavvia", "Save and restart"), disabled: !some }), undo = el("button", { textContent: L("Annulla", "Undo") });
  save.onclick = () => store(changes()); undo.onclick = () => { draft = structuredClone(now); draw(); bar(); };
  box.replaceChildren(el("p", { className: bad ? "bad" : "", role: "status", textContent: message || L("Chainhome si riavvia da solo e torna in pochi secondi.", "Chainhome starts again by itself, in a few seconds.") }), ...(some ? [undo, save] : []));
}
async function store(values) {
  const box = $("save"); box.hidden = false;
  box.replaceChildren(el("p", { role: "status", textContent: L("Salvo e riavvio…", "Saving and starting again…") }));
  try {
    const response = await fetch("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values) });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || `${response.status}`);
    // What the first page remembers belongs to the old place.
    if (values.LAT !== undefined) try { for (const k of Object.keys(localStorage)) if (/^chainhome-(cover|scene)/.test(k)) localStorage.removeItem(k); } catch { /* private window */ }
    await new Promise((done) => setTimeout(done, 1500));
    for (let i = 0; i < 40; i++) {
      if (await read().then(() => true, () => false)) { draw(); bar(L("Salvato. I dati nuovi arrivano nei prossimi minuti.", "Saved. New data will come in the next minutes.")); return; }
      await new Promise((done) => setTimeout(done, 1000));
    }
    throw new Error(L("Chainhome non è tornato: guarda i log del contenitore.", "Chainhome did not come back: look at the log of the container."));
  } catch (error) { bar(`${L("Non salvato", "Not saved")}: ${error.message}`, true); }
}
async function read() {
  const response = await fetch("/api/settings", { cache: "no-store", signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error(response.status);
  now = await response.json(); plays = await fetch(`/api/drills?lang=${LOCALE.slice(0, 2)}`).then((r) => (r.ok ? r.json() : [])).catch(() => []); told = await fetch("/api/alerts", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null); draft = structuredClone(now);
}

// A place by name, with the results to choose from.
function finder(label, pick) {
  const input = el("input", { type: "search", placeholder: label, ariaLabel: label }), list = el("ul", { className: "found" }), go = el("button", { type: "submit", textContent: L("Cerca", "Find") }), form = el("form", { className: "add" }, input, go);
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (input.value.trim().length < 2) return;
    list.replaceChildren(el("li", { className: "dim", textContent: L("Cerco…", "Searching…") }));
    const found = await fetch(`/api/search?q=${encodeURIComponent(input.value.trim())}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    list.replaceChildren(...(found?.length ? found.slice(0, 5).map((p) => { const b = el("button", { type: "button", textContent: p.name.split(", ").slice(0, 4).join(", ") }); b.onclick = () => { list.replaceChildren(); input.value = ""; pick(p); }; return el("li", {}, b); }) : [el("li", { className: "dim", textContent: found ? L("Nessun luogo trovato.", "No place found.") : L("La ricerca non risponde.", "The search does not answer.") })]));
  };
  return [form, list];
}
const back = (names) => { // the value of the environment comes back
  if (!names.some((n) => now.saved.includes(n)) || !now.editable) return "";
  const b = el("button", { textContent: L("Torna al valore di Portainer", "Back to the value of Portainer") });
  b.onclick = () => store(Object.fromEntries(names.map((n) => [n, null])));
  return el("div", {}, b);
};
const chips = (list, name, remove) => el("div", { className: "chips" }, ...list.map((x, i) => { const b = el("button", { ariaLabel: `${L("Togli", "Remove")} ${name(x)}` }, icon(CLOSE, 16)); b.onclick = () => remove(i); return el("span", {}, name(x), now.editable ? b : ""); }));

function place() {
  const lat = el("input", { type: "text", inputMode: "decimal", value: draft.lat.toFixed(5) }), lon = el("input", { type: "text", inputMode: "decimal", value: draft.lon.toFixed(5) }), box = el("div", { id: "map" });
  const set = (a, b, move = true) => { draft.lat = +a.toFixed(5); draft.lon = +b.toFixed(5); lat.value = draft.lat.toFixed(5); lon.value = draft.lon.toFixed(5); pin?.setLngLat([b, a]); if (move) map?.easeTo({ center: [b, a], zoom: Math.max(map.getZoom(), 13) }); bar(); };
  const typed = () => { const a = Number(lat.value.replace(",", ".")), b = Number(lon.value.replace(",", ".")); if (lat.value.trim() && lon.value.trim() && Math.abs(a) <= 85 && Math.abs(b) <= 180) set(a, b); else { lat.value = draft.lat.toFixed(5); lon.value = draft.lon.toFixed(5); } };
  lat.onchange = lon.onchange = typed; lat.readOnly = lon.readOnly = !now.editable;
  requestAnimationFrame(() => {
    map?.remove();
    map = new maplibregl.Map({ container: box, style: style(now.tiles), center: [draft.lon, draft.lat], zoom: 12.5, attributionControl: { compact: true }, dragRotate: false });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    map.on("load", () => look(map, dayNow([draft.lon, draft.lat]), "cover"));
    map.on("error", (e) => console.warn(e.error?.message));
    pin = new maplibregl.Marker({ element: el("div", { className: "pin" }, icon(HOUSE, 38)), draggable: now.editable, anchor: "center" }).setLngLat([draft.lon, draft.lat]).addTo(map);
    pin.on("dragend", () => { const p = pin.getLngLat(); set(p.lat, p.lng, false); });
    if (now.editable) map.on("click", (e) => set(e.lngLat.lat, e.lngLat.lng, false));
  });
  return el("section", {}, el("h2", { textContent: L("Casa", "Home") }), el("div", { className: "place" }, el("div", {},
    el("p", { textContent: L("È il centro di tutto: mappe, distanze, avvisi. Cerca un indirizzo, trascina la casetta o scrivi le coordinate.", "The centre of everything: maps, distances, warnings. Look for an address, drag the house or write the coordinates.") }),
    ...(now.editable && now.geocoder ? finder(L("Via e paese", "Street and town"), (p) => set(p.lat, p.lon)) : []),
    el("div", { className: "pair" }, el("label", {}, L("Latitudine", "Latitude"), lat), el("label", {}, L("Longitudine", "Longitude"), lon)),
    el("p", { className: "dim", textContent: L("Resta sul tuo server. Le fonti che hanno bisogno di un luogo ricevono la posizione arrotondata a circa un chilometro, TomTom a cento metri per i tempi di viaggio. Cambiando casa di molto, i confronti con il passato ripartono da zero; fiumi, treni e strade regionali coprono la zona di Tortona.", "It stays on your server. Sources that need a place get the position rounded to about a kilometre, TomTom to a hundred metres for the travel times. If home moves far, comparisons with the past start again; regional rivers, trains and roads cover the area of Tortona.") }), back(["LAT", "LON"])), box));
}
function journeys() {
  const redraw = () => { fresh.replaceWith(fresh = journeys()); bar(); }; let fresh;
  fresh = el("section", {}, el("h2", { textContent: L("Dove vai di solito", "Where you usually go") }), el("p", { textContent: L("Per i tempi di viaggio in auto, con la chiave di TomTom. Al massimo sei.", "For the travel times by car, with the key of TomTom. Six at most.") }),
    chips(draft.trips, (t) => t.name, (i) => { draft.trips.splice(i, 1); redraw(); }),
    ...(now.editable && now.geocoder && draft.trips.length < 6 ? finder(L("Aggiungi un luogo", "Add a place"), (p) => { draft.trips.push({ name: p.name.split(",")[0].replace(/[|]/g, " ").trim().slice(0, 40), lat: +p.lat.toFixed(4), lon: +p.lon.toFixed(4) }); redraw(); }) : []), back(["TRIPS"]));
  return fresh;
}
function platforms() {
  let fresh; const redraw = () => { fresh.replaceWith(fresh = platforms()); bar(); }, input = el("input", { type: "text", placeholder: L("Nome della stazione", "Name of the station"), ariaLabel: L("Nome della stazione", "Name of the station") }), form = el("form", { className: "add" }, input, el("button", { type: "submit", textContent: L("Aggiungi", "Add") }));
  form.onsubmit = (e) => { e.preventDefault(); const name = input.value.replace(/,/g, " ").trim(); if (name && !draft.stations.includes(name)) { draft.stations.push(name); redraw(); } };
  fresh = el("section", {}, el("h2", { textContent: L("Stazioni dei treni", "Train stations") }), el("p", { textContent: L("Quelle da cui si leggono arrivi, partenze e ritardi. Scrivi il nome come appare sui tabelloni. Al massimo sedici.", "Where arrivals, departures and delays are read. Write the name as on the boards. Sixteen at most.") }),
    chips(draft.stations, (s) => s, (i) => { draft.stations.splice(i, 1); redraw(); }), now.editable && draft.stations.length < 16 ? form : "", back(["STATIONS"]));
  return fresh;
}
// Which situations ring, and what they would have told so far.
function rings() {
  let fresh; const redraw = () => { fresh.replaceWith(fresh = rings()); bar(); }, t = told, many = (n) => L(n === 1 ? "1 situazione" : `${n} situazioni`, n === 1 ? "1 situation" : `${n} situations`), at = (ts) => new Date(ts * 1000).toLocaleString(LOCALE, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const days = t?.rehearsal[String(draft.night)].days, rate = (id) => (t && id !== "off" ? L(`${many(t.rehearsal[String(draft.night)][id])} negli ultimi ${days === 1 ? "due giorni" : `${days} giorni`}`, `${many(t.rehearsal[String(draft.night)][id])} in the last ${days === 1 ? "two days" : `${days} days`}`) : "");
  const names = { off: [L("Spenti", "Off"), L("Nessun avviso.", "No alert.")], few: [L("Pochi", "Few"), L("Solo quello che chiede di fare qualcosa a casa: prepararsi, o agire.", "Only what asks something of the house: to get ready, or to act.")], more: [L("Di più", "More"), L("Anche le situazioni serie nei dintorni, da tenere d’occhio.", "Serious situations nearby too, worth watching.")] };
  const pick = el("div", { className: "rules", role: "radiogroup", ariaLabel: L("Quali avvisi", "Which alerts") }, ...Object.entries(names).map(([id, [name, what]]) => { const b = el("button", { type: "button", role: "radio", ariaChecked: String(draft.alerts === id), disabled: !now.editable }, el("b", { textContent: name }), el("span", { textContent: what }), el("small", { textContent: rate(id) })); b.onclick = () => { draft.alerts = id; redraw(); }; return b; }));
  const night = el("input", { type: "checkbox", checked: draft.night, disabled: !now.editable }); night.onchange = () => { draft.night = night.checked; redraw(); };
  const said = el("span", { className: "dim", role: "status" }), trial = el("button", { type: "button", textContent: L("Manda una prova", "Send a trial") });
  trial.onclick = async () => {
    trial.disabled = true; said.textContent = L("Mando…", "Sending…");
    const r = await fetch("/api/alerts/test", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(() => null), why = r && !r.ok ? (await r.json().catch(() => ({}))).error : "";
    said.textContent = r?.ok ? L("Partita. Se sul telefono non arriva, l’automazione di Home Assistant è spenta o l’indirizzo ha un altro codice: Home Assistant risponde di sì comunque.", "It has left. If the phone stays silent, the automation of Home Assistant is off or the address has another code: Home Assistant says yes anyway.") : `${L("Non è partita", "It has not left")}${why ? `: ${why}` : ""}`;
    setTimeout(() => { trial.disabled = false; }, 10000);
  };
  fresh = el("section", {}, el("h2", { textContent: L("Avvisi sul telefono", "Alerts on the phone") }),
    el("p", { textContent: L("Un messaggio quando una situazione comincia, uno se peggiora, uno quando finisce. Mai per quelle ancora da confermare.", "A message when a situation begins, one if it gets worse, one when it is over. Never for those still to be confirmed.") }), pick,
    el("label", { className: "line" }, night, el("span", { textContent: L("Silenzio dalle 23 alle 7, tranne per ciò che è grave", "Silence from 23 to 7, except for what is serious") })),
    t?.channel ? el("div", { className: "trial" }, trial, said) : el("p", { className: "note", textContent: L("Non è ancora collegato nessun telefono: gli avvisi vengono solo annotati qui sotto. Per riceverli metti in Portainer CHAINHOME_ALERT_WEBHOOK, l’indirizzo di un webhook di Home Assistant. Le istruzioni sono nel README, sotto “Alerts on the phone”.", "No phone is connected yet: alerts are only written down below. To get them put CHAINHOME_ALERT_WEBHOOK in Portainer, the address of a webhook of Home Assistant. The README tells how, under “Alerts on the phone”.") }),
    ...(t ? [el("h3", { textContent: t.recent.length ? L(`Ultimi avvisi, ${t.count} in due settimane`, `Latest alerts, ${t.count} in two weeks`) : L("Ancora nessun avviso", "No alert yet") }), ...(t.recent.length ? [el("ul", { className: "told" }, ...t.recent.map((a) => el("li", {}, el("time", { textContent: at(a.ts) }), el("div", {}, el("b", { textContent: a.title }), el("span", { textContent: a.text })), el("small", { textContent: a.sent ? L("inviato", "sent") : L("solo annotato", "only noted") }))))] : [])] : []), back(["ALERTS", "ALERTS_NIGHT"]));
  return fresh;
}
// Emergencies that never happened: what the pages would show, and which messages would leave.
let plays = null, staged = null, dark = false;
function trials() {
  let fresh; const redraw = () => fresh.replaceWith(fresh = trials()), say = speak(LOCALE === "it-IT"), HOUSE = [L("casa tranquilla", "house: quiet"), L("da sapere", "house: to know"), L("prepararsi", "house: get ready"), L("agire", "house: act")];
  const after = (m) => (m < 60 ? L(`dopo ${m} min`, `after ${m} min`) : L(`dopo ${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60}` : ""}`, `after ${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60}` : ""}`));
  const run = async (id) => { staged = { id }; redraw(); const q = new URLSearchParams({ lang: LOCALE.slice(0, 2), rule: draft.alerts, night: String(draft.night), at: dark ? "night" : "day" }), doc = await fetch(`/api/drills/${id}?${q}`).then((r) => (r.ok ? r.json() : null)).catch(() => null); staged = { id, doc, failed: !doc }; redraw(); };
  const hour = el("input", { type: "checkbox", checked: dark }); hour.onchange = () => { dark = hour.checked; if (staged) run(staged.id); };
  const step = (s) => el("li", { className: `house${s.house}` }, el("time", { textContent: s.minute ? after(s.minute) : L("inizio", "start") }), el("div", {}, ...(s.open.length ? s.open.flatMap((o) => [el("b", { textContent: say.title(o) }), el("span", { textContent: [say.detail(o), L(`Prove: ${o.proofs.filter((p) => p.weight > 0).map((p) => say.proof(p).text).join("; ")}`, `Proofs: ${o.proofs.filter((p) => p.weight > 0).map((p) => say.proof(p).text).join("; ")}`)].filter(Boolean).join(". ") })]) : [el("span", { textContent: L("Nessuna situazione", "No situation") })]), ...s.messages.map((m) => el("p", { className: "phone" }, el("b", { textContent: m.title }), el("span", { textContent: m.message })))), el("small", { textContent: HOUSE[s.house] }));
  const sent = staged?.doc ? staged.doc.steps.reduce((n, s) => n + s.messages.length, 0) : 0;
  fresh = el("section", { className: "drills" }, el("h2", { textContent: L("Prove di emergenza", "Emergency drills") }), el("p", { textContent: L("Emergenze finte, fatte passare dalle regole vere. Servono a vedere che cosa direbbe Chainhome e quali avvisi manderebbe. Non toccano i dati e non parte nessun messaggio.", "Emergencies that never happened, put through the real rules. They show what Chainhome would say and which alerts it would send. They touch no data, and no message leaves.") }),
    el("div", { className: "rules" }, ...(plays || []).map((d) => { const b = el("button", { type: "button", ariaPressed: String(staged?.id === d.id) }, el("b", { textContent: d.name }), el("span", { textContent: d.about })); b.onclick = () => run(d.id); return b; })),
    el("label", { className: "line" }, hour, el("span", { textContent: L("Fai cominciare la prova alle 2 di notte", "Let the drill begin at 2 in the night") })),
    ...(!staged ? [] : staged.failed ? [el("p", { role: "alert", textContent: L("La prova non è riuscita.", "The drill failed.") })] : !staged.doc ? [el("p", { role: "status", textContent: L("Faccio la prova…", "Playing…") })] : [el("h3", { role: "status", textContent: sent ? L(sent === 1 ? "Sarebbe partito un avviso" : `Sarebbero partiti ${sent} avvisi`, sent === 1 ? "One alert would have left" : `${sent} alerts would have left`) : L("Non sarebbe partito nessun avviso", "No alert would have left") }), ...(draft.alerts === "off" ? [el("p", { className: "note", textContent: L("Gli avvisi sono spenti: qui vedi solo le situazioni.", "Alerts are off: here you see only the situations.") })] : []), el("ol", { className: "told play" }, ...staged.doc.steps.map(step))]));
  return fresh;
}
const STATE = { blind: [L("non risponde", "no answer"), "bad"], stale: [L("dati vecchi", "old data"), "old"], starting: [L("in avvio", "starting"), ""] };
const springs = () => el("section", {}, el("h2", { textContent: L("Fonti", "Sources") }), el("p", {}, L("Spegni quelle che non ti servono. Lo stato di ognuna è nella pagina ", "Switch off those you do not need. The state of each is on the page "), el("a", { href: "/status", textContent: L("Fonti dei dati", "Data sources") }), "."),
  ...draft.groups.flatMap((g) => [el("h3", { textContent: g.name }), el("div", { className: "sources" }, ...g.sources.map((s) => {
    const box = el("input", { type: "checkbox", checked: s.on, disabled: !now.editable }), said = s.key ? [L("serve una chiave", "needs a key"), ""] : s.on && STATE[s.state];
    box.onchange = () => { s.on = box.checked; bar(); };
    return el("label", {}, box, el("span", { textContent: s.name }), said ? el("small", { className: said[1], textContent: said[0] }) : "");
  }))]), back(["DISABLED"]));
const keys = () => el("section", {}, el("h2", { textContent: L("Chiavi", "Keys") }), el("p", { textContent: L("Per sicurezza si mettono solo in Portainer, tra le variabili dello stack: questa pagina non ha una password e non le mostra.", "For safety they go only in Portainer, among the variables of the stack: this page has no password and does not show them.") }),
  el("div", { className: "keys" }, ...now.keys.flatMap((k) => [el("b", { textContent: k.opens.join(", ") }), el("code", { textContent: k.variable }), k.present ? el("span", { className: "yes", textContent: L("presente", "present") }) : k.where ? el("a", { href: k.where, target: "_blank", rel: "noopener noreferrer", textContent: L("richiedila, è gratuita", "ask for it, it is free") }) : el("span", { className: "dim", textContent: L("assente", "missing") })])));
function looks() {
  const names = [["auto", L("Secondo l’ora", "After the hour")], ["day", L("Più chiaro", "Lighter")], ["night", L("Più scuro", "Darker")]], box = el("div", { className: "looks" });
  const draw = () => box.replaceChildren(...names.map(([id, name]) => { const b = el("button", { textContent: name, ariaPressed: String(choice.get() === id) }); b.onclick = () => { choice.set(id); draw(); }; return b; }));
  draw();
  return el("section", {}, el("h2", { textContent: L("Aspetto", "Look") }), el("p", { textContent: L("Vale solo per questo browser.", "Only for this browser.") }), box);
}
function draw() {
  document.documentElement.lang = LOCALE.slice(0, 2); document.title = `${L("Impostazioni", "Settings")}, Chainhome`;
  $("bar").replaceChildren(el("a", { className: "brand", href: "/" }, icon("M2 12h20M4 12L7 3l3 9-3 9zM13.500 12l3-9 3 9-3 9z", 28), "Chainhome"), ...[["/", L("Pagina principale", "Home page")], ["/status", L("Fonti", "Sources")], ["/expert", L("Modalità esperto", "Expert view")]].map(([href, textContent]) => el("a", { className: "plain", href, textContent })));
  $("page").replaceChildren(el("h1", { textContent: L("Impostazioni", "Settings") }), ...(now.editable ? [] : [el("section", {}, el("p", { textContent: L("Le modifiche sono chiuse da CHAINHOME_SETTINGS=false.", "Changes are closed by CHAINHOME_SETTINGS=false.") }))]),
    place(), journeys(), platforms(), rings(), trials(), springs(), keys(), looks(), el("p", { className: "dim", textContent: `Chainhome ${now.version}` }));
}
read().then(draw).then(() => { document.body.dataset.ready = "yes"; }).catch((error) => { console.error(error); $("page").replaceChildren(el("p", { role: "alert", textContent: L("Chainhome non risponde. Riprova tra poco.", "Chainhome does not answer. Try again shortly.") })); });
