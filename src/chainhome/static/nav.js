// The same bar of addresses on every page. The page of the sources writes the same links by itself.
import { L } from "./themes.js";
import { el } from "./card.js";

export const PAGES = [["/desk", L("Adesso", "Now")], ["/", L("Percorsi", "Paths")], ["/expert", L("Livelli", "Layers")], ["/status", L("Fonti", "Sources")], ["/settings", L("Impostazioni", "Settings")]];
export const nav = (here) => el("nav", { className: "pages", ariaLabel: L("Pagine", "Pages") }, ...PAGES.map(([href, textContent]) => { const a = el("a", { href, textContent }); if (href === here) a.setAttribute("aria-current", "page"); return a; }));
