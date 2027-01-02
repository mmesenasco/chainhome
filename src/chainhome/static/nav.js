// The same bar of addresses on every page. The page of the sources writes the same links by itself.
import { L } from "./themes.js";
import { el, icon } from "./card.js";

// The page with everything on it: it has a button of its own, the others are words.
export const ROOM = "Situation room", ROOM_ICON = "M3 4h18v16H3zM3 14h18M14 4v10";
export const PAGES = [["/desk", ROOM], ["/", L("Percorsi", "Paths")], ["/expert", L("Livelli", "Layers")], ["/status", L("Fonti", "Sources")], ["/settings", L("Impostazioni", "Settings")]];
export const nav = (here) => el("nav", { className: "pages", ariaLabel: L("Pagine", "Pages") }, ...PAGES.map(([href, textContent]) => { const a = href === "/desk" ? el("a", { href, className: "room" }, icon(ROOM_ICON, 19), textContent) : el("a", { href, textContent }); if (href === here) a.setAttribute("aria-current", "page"); return a; }));
