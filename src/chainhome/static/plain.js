// The Italian sources write for people of the trade. Here the same facts in everyday words;
// what is not recognised stays as it was written.
const DATE = / del (\d{1,2}) ([a-z]+) (\d{4})/g;
const SWAPS = [
  [/personale su strada causa lavori/gi, "operai al lavoro"], [/personale su strada/gi, "operai in strada"], [/mezzi spargisale/gi, "spargisale"], [/materiali dispersi/gi, "oggetti in carreggiata"],
  [/traffico rallentato causa traffico intenso/gi, "traffico intenso e rallentato"], [/ causa /gi, " per "], [/ in direzione /gi, " verso "],
  [/\ballacciamento /gi, "incrocio con "], [/\bsvincolo /gi, "uscita "], [/\bincrocio (?!con )/gi, "incrocio "], [/ a (uscita|incrocio)/g, (_, w) => (w === "uscita" ? " all’uscita" : " all’incrocio")],
  [/ tra (uscita|incrocio)/g, (_, w) => ` tra l’${w}`], [/ e (uscita|incrocio)/g, (_, w) => ` e l’${w}`],
  [/(\d+)[,.](\d+) km\b/g, (_, a, b) => { const v = Math.round(Number(`${a}.${b}`)); return v ? `${v} km` : "meno di 1 km"; }],
];
export function plainRoad(text, today = new Date()) {
  const day = `${today.getDate()} ${today.toLocaleDateString("it-IT", { month: "long" })} ${today.getFullYear()}`;
  let out = text.replace(DATE, (_, d, m, y) => (`${d} ${m} ${y}` === day ? "" : ` del ${d} ${m}`));
  for (const [from, to] of SWAPS) out = out.replace(from, to);
  return out;
}
export function plainCamera(name) {
  const m = name.match(/^([ADT])0*(\d+)\s*km\.?\s*0*(\d+)(?:[,+](\d)\d*)?\s*(.*)$/i);
  if (!m) return name;
  const [, letter, road, km, tenth, rest] = m, side = "(nord|sud|est|ovest)";
  let where = rest.replace(/\b(?:SH\d+|HD|PMV(?:\s*n\.\s*\d+)?)(?=\s|$)/g, "").trim(), towards = "";
  const take = (pattern) => { if (!towards) where = where.replace(new RegExp(pattern, "i"), (_, d) => { towards = `verso ${d.toLowerCase()}`; return ""; }); };
  take(`\\s*\\bit(?:inere|in|i)?\\.?\\s+${side}\\b`); take(`\\s*\\b${side}$`);
  where = where.replace(/\b(?:allacciamento|all\.)\s*/gi, "incrocio ").replace(/\bAdS\b/g, "area di servizio").replace(/\bsvinc(?:olo|\.)/gi, "uscita").replace(/\bviad\./gi, "viadotto").replace(/\bA0(\d)/g, "A$1").trim();
  return [`${letter.toUpperCase() === "D" ? "Diramazione A" : letter.toUpperCase()}${road}`, where, `km ${km}${tenth && tenth !== "0" ? `,${tenth}` : ""}`, towards].filter(Boolean).join(", ");
}

// ---- strikes: the ministry lists who strikes; people want to know what stops, when and where ----
const WHO = [
  [/^personale (?:di |del |della |delle |dei )?/i, ""], [/^enav\b(?: spa)?/i, "controllori di volo"], [/\bACC (\w)/g, (_, c) => `di ${c.toUpperCase()}`], [/\bAPT (?:di )?(\w)/g, (_, c) => `di ${c.toUpperCase()}`],
  [/^techno sky/i, "tecnici dei radar di volo (Techno Sky)"], [/^rfi\b/i, "rete ferroviaria (RFI),"], [/^fs security/i, "sicurezza delle ferrovie (FS Security)"], [/attivita'/gi, "attività"], [/ di (genova|milano|torino|pavia|bologna|alessandria|asti|piacenza|savona|la spezia)\b/gi, (_, c) => ` di ${c.replace(/(^| )\w/g, (x) => x.toUpperCase())}`],
];
const RANK = ["General strike", "Railways", "Several sectors", "Local transport", "Railway contractors", "Air"];
const rank = (s) => (RANK.indexOf(s) + 1 || 9);
const hour = (ts) => { const d = new Date(ts * 1000), m = d.getMinutes(); return m ? `${d.getHours()}:${String(m).padStart(2, "0")}` : String(d.getHours()); };
const at = (word, h) => (h === "0" ? (word === "dalle" ? "da mezzanotte" : "a mezzanotte") : /^1(:|$)/.test(h) ? `${word === "dalle" ? "dall’" : "all’"}${h}` : `${word} ${h}`);
export function strikeHours(p) {
  const round = (ts) => { const m = Math.floor(ts / 60) % 60; return m === 1 ? ts - 60 : m === 59 ? ts + 60 : ts; };
  const start = round(p.start), end = round(p.end), long = (end - start) / 3600;
  if (!p.exact) return /^24 ore$|intera (giornata|prestazione)/i.test(p.how.trim()) ? "tutto il giorno" : "orari diversi, leggi il dettaglio";
  if (long >= 23.9 && hour(start) === "0") return "tutto il giorno";
  const next = new Date(start * 1000).getDate() !== new Date(end * 1000).getDate() && hour(end) !== "0";
  return `${at("dalle", hour(start))} ${at("alle", hour(end))}${next ? " del giorno dopo" : ""}`;
}
export const strikeWho = (who) => WHO.reduce((s, [from, to]) => s.replace(from, to), who).replace(/,$/, "").trim();
// One line for each day and sector: five strikes of controllers on one day are one trouble.
export function strikeDays(list) {
  const groups = new Map();
  for (const p of list) {
    const key = `${new Date(p.start * 1000).toDateString()}|${p.sector}|${p.where || ""}`;
    groups.set(key, [...(groups.get(key) || []), p]);
  }
  return [...groups.values()].map((all) => all.sort((a, b) => (b.end - b.start) - (a.end - a.start)))
    .sort((a, b) => new Date(a[0].start * 1000).setHours(0, 0, 0, 0) - new Date(b[0].start * 1000).setHours(0, 0, 0, 0) || rank(a[0].sector) - rank(b[0].sector));
}

// Some notices shout: "LINEA BERGAMO – BRESCIA" becomes "Linea Bergamo – Brescia".
const SMALL = /^(?:a|ad|al|alla|con|da|dal|dalla|dalle|de|dei|del|della|delle|di|e|ed|fra|il|in|la|le|lungo|nel|nella|per|su|sul|sulla|tra|via)$/;
export function calm(text) {
  const words = (text || "").match(/\p{L}{3,}/gu) || [];
  if (words.filter((w) => w === w.toUpperCase()).length * 2 <= words.length) return text || "";
  return text.replace(/\p{L}+/gu, (w, i) => (/^(?:AV|AC|RFI|II|III)$/.test(w) ? w : i && SMALL.test(w.toLowerCase()) ? w.toLowerCase() : w[0].toUpperCase() + w.slice(1).toLowerCase()));
}
// "Linea Milano - Genova: dalle ore 13:20 circolazione sospesa..." is about "Milano – Genova".
export function railLine(title, stations) {
  const name = /^(Line[ae]|Nodo di)\s+(.*?)\s*(?::|\bcircolazione|\btraffico|\bdalle ore|\bin direzione|\bdirezione|\bper\b|$)/i.exec(title || "");
  const found = name?.[2].replace(/\s+[-–—]\s+/g, " – ").replace(/[\s,.;]+$/, "");
  const several = (found || "").split(/,\s*|\s+ed?\s+/);
  if (several.length > 1 && several.every((x) => x.includes(" – "))) return `${several[0]} e ${several.length > 2 ? `altre ${several.length - 1}` : "un’altra"}`;
  return found ? (/^nodo/i.test(name[1]) ? `nodo di ${found}` : found) : (stations || []).join(" – ");
}
export const railPlace = (title) => /\b((?:tra (?:le stazioni di )?.+? e .+?|in prossimità di .+?|nei pressi di .+?|nella stazione di .+?))(?=\s+(?:dopo|per|a seguito|a causa|in direzione|direzione|dalle|su)\b|[,;:(]|\.\s*$|$)/i.exec(title || "")?.[1] || "";
// Where the traffic goes: "in direzione Genova Voltri" in a bulletin; a place such as "Masone (Genova
// Voltri-Gravellona Toce/A26)" for TomTom, whose lines run with the traffic.
export const roadWay = (text) => /\bin direzione (?:di )?([^,;.]+?)\s*$/i.exec(text || "")?.[1] || "";
export const railWay = (title) => /\b(?:in )?direzione (.+?)(?=\s+(?:dopo|per|a seguito|a causa|dalle|circolazione|in prossimità)\b|[,;:(]|\.\s*$|$)/i.exec(title || "")?.[1] || "";
export const shortPlace = (name) => (name || "").replace(/\s*\([^)]*\)/g, "").split(" / ")[0].trim();
