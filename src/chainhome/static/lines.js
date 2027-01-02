// The railway lines around here, to say where trains are late. A train goes on the line that has most
// of the stops it still has to make; the boards do not tell its line.
const LINES = [
  ["Milano-Genova", "milano pavia voghera tortona arquata ronco busalla genova"],
  ["Torino-Genova", "torino asti felizzano alessandria novi arquata ronco busalla genova"],
  ["Milano-Bologna", "milano lodi codogno casalpusterlengo piacenza fidenza parma reggio modena bologna"],
  ["Torino-Piacenza", "torino asti alessandria tortona voghera stradella broni casteggio piacenza"],
  ["Torino-Milano", "torino chivasso santhia vercelli novara magenta rho milano"],
  ["Genova-Ventimiglia", "genova arenzano varazze savona finale albenga alassio diano imperia taggia sanremo bordighera ventimiglia"],
  ["Genova-La Spezia", "genova recco camogli santa rapallo chiavari lavagna sestri levanto monterosso spezia"],
  ["Milano-Mortara-Alessandria", "milano abbiategrasso vigevano mortara valenza alessandria"],
  ["Torino-Cuneo-Savona", "torino carmagnola savigliano fossano cuneo mondovi ceva savona"],
  ["Novara-Alessandria", "novara mortara valenza alessandria"], ["Alessandria-Acqui-Ovada", "alessandria acqui ovada"],
  ["Pavia-Alessandria", "pavia torreberetti valenza alessandria"],
].map(([name, stops]) => ({ name, stops: stops.split(" ") }));
const plain = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/^(?:la|san|santa) /, (m) => (m === "santa " ? "santa " : "")).split(/[\s-]/)[0];

export function lineOf(train, now) {
  const ahead = train.stops.filter(([, ts], i, all) => ts > now || all[i + 1]?.[1] > now).map(([name]) => plain(name)), ends = [train.from, train.to].map((s) => plain(s || ""));
  let best = null;
  for (const l of LINES) {
    const many = new Set(ahead.filter((s) => l.stops.includes(s))).size, both = ends.filter((s) => l.stops.includes(s)).length;
    if (many < 2) continue;
    const score = many * 2 + both; if (!best || score > best.score) best = { name: l.name, score };
  }
  return best?.name || null;
}
// The line with most trains late; with the same number, the one that loses more minutes.
export function worstLine(trains, now, least = 5) {
  const all = new Map();
  for (const t of trains) { const name = lineOf(t, now); if (!name) continue; const l = all.get(name) || { name, all: 0, late: 0, minutes: 0 }; l.all++; if (t.late >= least) { l.late++; l.minutes += t.late; } all.set(name, l); }
  return [...all.values()].filter((l) => l.late).sort((a, b) => b.late - a.late || b.minutes - a.minutes)[0] || null;
}
// One late train is nobody's business but of those who wait for it. Several on the same line are a fact:
// at least three by ten minutes or more, and no fewer than two in five of those that run there.
export const LATE_MIN = 10;
export function troubled(trains, now) {
  const all = new Map();
  for (const t of trains) { const name = lineOf(t, now); if (name) all.set(name, [...(all.get(name) || []), t]); }
  return [...all].map(([name, list]) => { const late = list.filter((t) => t.late >= LATE_MIN).sort((a, b) => b.late - a.late); return { name, all: list.length, late, worst: late[0]?.late || 0, middle: late[Math.floor(late.length / 2)]?.late || 0 }; })
    .filter((l) => l.late.length >= 3 && l.late.length / l.all >= 0.4).sort((a, b) => b.late.length - a.late.length || b.middle - a.middle);
}
