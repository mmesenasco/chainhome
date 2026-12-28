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
