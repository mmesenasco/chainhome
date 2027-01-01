"""A situation in a line or two, for what leaves the pages: alerts on the phone, marks for ATAK.

The pages have their own words, in static/situations.js, with every proof. Here only the title and
the few facts that one needs without opening anything.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

OVER = (("sotto le soglie", "below the thresholds"),
        ("sopra la soglia di attenzione", "above the attention level"),
        ("sopra la soglia di guardia", "above the warning level"),
        ("sopra la soglia di pericolo", "above the danger level"))
COLOUR = (("", ""), ("gialla", "yellow"), ("arancione", "orange"), ("rossa", "red"))
SPACE = {"G": ("Tempesta geomagnetica", "Geomagnetic storm"),
         "R": ("Disturbi radio dal Sole", "Radio blackout from the Sun"),
         "S": ("Tempesta di radiazione solare", "Solar radiation storm")}
ROAD = {"accident": ("Incidente", "Accident"), "hazard": ("Pericolo", "Hazard"),
        "queue": ("Coda", "Queue")}
WHERE = {"house": ("Il guasto sembra in casa o sulla nostra linea",
                   "The fault seems to be here or on our line"),
         "power": ("Manca anche la corrente in zona", "Power is out in the area too"),
         "area": ("Il guasto riguarda tutta la zona", "The fault is in the whole area"),
         "operator": ("Anche un operatore ha problemi", "An operator is in trouble too")}
SURE = (("da confermare", "to be confirmed"), ("probabile", "likely"), ("confermata", "confirmed"))
ADVICE = {
    "quake": ("Dopo una scossa forte esci senza ascensore, lontano da muri e cornicioni.",
              "After a strong shake go out without the lift, away from walls and ledges."),
    "storm": ("Resta in casa, lontano da alberi e strutture leggere.",
              "Stay indoors, away from trees and light structures."),
    "flood": ("Non scendere in cantina o in garage, evita i sottopassi.",
              "Do not go down to cellars or garages, avoid underpasses."),
    "fire": ("Se vedi fumo o fiamme chiama il 112.", "If you see smoke or flames call 112."),
    "power": ("Tieni chiusi frigo e congelatore.", "Keep fridge and freezer closed."),
}


def number(value: float, italian: bool, digits: int = 0) -> str:
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if italian else text


def title(s: dict[str, Any], italian: bool) -> str:
    f, i = s["facts"], 0 if italian else 1

    def say(it: str, en: str) -> str:
        return it if italian else en
    kind = s["kind"]
    if kind == "quake":
        m = f.get("magnitude")
        return say("Scossa sentita dal sismografo vicino", "Shake felt by the nearby seismograph") \
            if m is None else say("Terremoto di magnitudo ", "Earthquake of magnitude ") \
            + number(m, italian, 1)
    if kind == "flood" and f.get("seen"):
        return say("Campi allagati lungo i fiumi", "Flooded land along the rivers")
    if kind == "storm" and f.get("due") and f.get("flash_km") is None and not f.get("mm"):
        return say("Temporale in arrivo", "Thunderstorm on its way")
    if kind == "flood":
        return f"{f['river']} " + (OVER[f["over"]][i] if f.get("over")
                                   else say("in rapida salita", "rising fast"))
    if kind == "fire":
        return say("Incendio: ", "Fire: ") + f["town"] if f.get("town") \
            else say("Possibile incendio", "Possible fire")
    if kind == "network":
        return say("Internet in difficoltà in zona", "Internet trouble in the area") \
            if f.get("where") == "area" else say("Un operatore Internet in difficoltà",
                                                 "An Internet operator in trouble")
    if kind == "trains":
        if f.get("stopped") and f.get("line"):
            return say("Treni fermi, linea ", "Trains stopped, line ") + f["line"]
        return say("Linea ferroviaria interrotta", "Railway line stopped") if f.get("stopped") \
            else say("Treni in forte ritardo", "Trains very late")
    if kind == "road":
        what = say("Strada chiusa", "Road closed") if f.get("closed") \
            else ROAD.get(f.get("what", ""), ("Problema", "Problem"))[i]
        goes = say(", verso ", ", towards ") + f["way"] if f.get("way") else ""
        return f"{what}, {f['road']}{goes}" if f.get("road") else what
    if kind == "air":
        return say("Acido nell’aria a Spinetta sopra il solito",
                   "Acid in the air at Spinetta above the usual") if f.get("acid") \
            else say("Polveri sottili alte", "High fine dust")
    if kind == "warning":
        return say(f"Allerta {COLOUR[f['level']][0]} per oggi",
                   f"{COLOUR[f['level']][1].capitalize()} warning for today")
    if kind == "space":
        return SPACE[f["scale"]][i]
    if kind == "aircraft":
        return say("Un aereo segnala un’emergenza", "An aircraft signals an emergency") \
            if f.get("what") == "emergency" else say("Un velivolo di soccorso gira in tondo",
                                                     "A rescue aircraft is circling")
    if kind == "disaster":
        return say("Grande emergenza: ", "Large emergency: ") \
            + str(f.get("where") or f.get("name") or "")
    return {"storm": say("Maltempo in zona", "Bad weather around here"),
            "power": say("Manca la corrente in zona", "Power cut in the area"),
            "line": say("Internet di casa non funziona", "The Internet line of the house is down"),
            "grid": say("Rete elettrica europea sotto sforzo", "European power grid under strain"),
            "gnss": say("GPS disturbato per gli aerei in zona",
                        "GPS disturbed for aircraft in the area"),
            "tension": say("Attività militare sopra il solito",
                           "Military activity above the usual")}[kind]


def detail(s: dict[str, Any], italian: bool) -> str:
    """The facts that help to decide, the certainty, and one piece of advice when it is close."""
    f, i = s["facts"], 0 if italian else 1
    out = []
    if s["kind"] == "flood" and f.get("metres") is not None:
        out.append(f"{f['name']}, {number(f['metres'], italian, 2)} m")
    if s["kind"] == "flood" and f.get("seen"):
        out.append((f"{number(f['km2'], italian)} km² visti dal satellite, {f['towns']}",
                    f"{number(f['km2'], italian)} km² seen from space, {f['towns']}")[i])
    if s["kind"] == "storm" and f.get("mm"):
        out.append((f"{round(f['mm'])} mm in un giorno a {f['name']}",
                    f"{round(f['mm'])} mm in a day at {f['name']}")[i])
    if s["kind"] == "storm" and f.get("due"):
        clock = datetime.fromtimestamp(f["due"], ZoneInfo("Europe/Rome"))
        out.append((f"qui intorno alle {clock:%H:%M}", f"here around {clock:%H:%M}")[i])
    if s["kind"] == "power" and f.get("customers"):
        out.append(f"{f.get('name', '')}: {int(f['customers'])} "
                   + ("utenze", "customers")[i])
    if s["kind"] == "line" and f.get("where") in WHERE:
        out.append(WHERE[f["where"]][i])
    if s["kind"] in ("warning", "air") and (f.get("zone") or f.get("town")):
        out.append(str(f.get("zone") or f.get("town")))
    if f.get("km") is not None and s["kind"] in ("quake", "fire", "road", "aircraft", "air"):
        out.append((f"a {round(f['km'])} km da casa", f"{round(f['km'])} km from home")[i]
                   if f["km"] >= 1 else ("a meno di 1 km da casa", "under 1 km from home")[i])
    if s["kind"] == "storm" and f.get("flash_km") is not None:
        out.append((f"fulmini a {round(f['flash_km'])} km",
                    f"lightning {round(f['flash_km'])} km away")[i])
    out.append(("situazione ", "")[i] + SURE[s["sure"]][i])
    text = ", ".join(x for x in out if x)
    text = text[:1].upper() + text[1:] + "."
    if s["house"] >= 2 and s["kind"] in ADVICE:
        text += " " + ADVICE[s["kind"]][i]
    return text
