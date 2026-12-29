"""What Chainhome knows, on the map of ATAK, WinTAK or iTAK.

A small server that speaks Cursor on Target, in XML over TCP, as a TAK Server does on its plain
port. It only gives: what a phone sends, its own position first of all, is thrown away unread,
except for the ping that keeps the line open. There is no password: it is for the home network
or a VPN, and it is off until CHAINHOME_TAK=true.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from . import smoke
from .config import Config
from .db import Database
from .geo import distance_km
from .words import detail, title

log = logging.getLogger(__name__)
PORT = 8087  # inside the container
EVERY = 30  # seconds between two rounds
CLIENTS = 8
LONGEST = 64 * 1024  # bytes of something received that never ends
BACKLOG = 2_000_000  # bytes a slow phone may leave waiting
AIR, SEA = 900, 3600  # how old a position can be
UNKNOWN = "9999999.0"
RED, ORANGE, YELLOW, GREY, WHITE = 0xFFFF4D4D, 0xFFFF9A3D, 0xFFFFD84D, 0xFFB9C2CF, 0xFFFFFFFF


# What the sources say in one word of English.
ITALIAN = {"listed": "in un elenco di navi segnalate", "military": "militare",
           "authority": "nave di Stato", "works": "lavori in mare", "slow": "ferma o lenta a lungo",
           "rescue": "soccorso", "police": "polizia", "transport": "trasporto",
           "tanker": "aerocisterna", "surveillance": "sorveglianza", "fighter": "caccia",
           "government": "Stato"}


def signed(argb: int) -> str:
    """Colours travel as a 32 bit number with a sign."""
    return str(argb - (1 << 32) if argb >= 1 << 31 else argb)


def moment(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def event(uid: str, kind: str, lat: float, lon: float, now: float, lasts: float,
          how: str = "m-g", metres: float | None = None) -> tuple[ET.Element, ET.Element]:
    e = ET.Element("event", {"version": "2.0", "uid": uid, "type": kind, "how": how,
                             "time": moment(now), "start": moment(now),
                             "stale": moment(now + lasts)})
    ET.SubElement(e, "point", {"lat": f"{lat:.6f}", "lon": f"{lon:.6f}",
                               "hae": UNKNOWN if metres is None else f"{metres:.0f}",
                               "ce": UNKNOWN, "le": UNKNOWN})
    return e, ET.SubElement(e, "detail")


def clean(text: Any) -> str:
    """Only what XML can carry: ship names come from the air, with anything inside."""
    return "".join(c for c in str(text) if c in "\t\n" or " " <= c <= "\ud7ff"
                   or "\ue000" <= c <= "\ufffd" or c > "\uffff").strip()


def words(inside: ET.Element, name: str, remarks: str) -> None:
    ET.SubElement(inside, "contact", {"callsign": clean(name)[:60]})
    ET.SubElement(inside, "remarks").text = clean(remarks)[:900]


def spot(uid: str, lat: float, lon: float, now: float, colour: int, name: str,
         remarks: str) -> ET.Element:
    e, inside = event(uid, "b-m-p-s-m", lat, lon, now, 5 * EVERY, "h-g-i-g-o")
    words(inside, name, remarks)
    ET.SubElement(inside, "color", {"argb": signed(colour)})
    ET.SubElement(inside, "usericon",
                  {"iconsetpath": f"COT_MAPPING_SPOTMAP/b-m-p-s-m/{signed(colour)}"})
    return e


def mover(uid: str, kind: str, r: dict[str, Any], now: float, name: str, remarks: str,
          knots: float | None, course: float | None, feet: float | None = None) -> ET.Element:
    e, inside = event(uid, kind, r["lat"], r["lon"], now, 5 * EVERY,
                      metres=None if feet is None else feet * 0.3048)
    words(inside, name, remarks)
    if knots is not None and course is not None:  # metres a second, degrees
        ET.SubElement(inside, "track", {"speed": f"{knots * 0.5144:.1f}",
                                        "course": f"{course % 360:.1f}"})
    return e


def number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def situations(db: Database, now: int, italian: bool) -> Iterable[ET.Element]:
    for r in db.rows("SELECT * FROM situations WHERE closed IS NULL"):
        data = json.loads(r["data"])
        if data.get("fading"):
            continue
        s = dict(r) | {"facts": data["facts"]}
        colour = RED if r["house"] >= 2 or r["level"] >= 3 else ORANGE if r["house"] else YELLOW
        yield spot(f"chainhome.situation.{r['id']}", r["lat"], r["lon"], now, colour,
                   title(s, italian), detail(s, italian))


def fires(db: Database, config: Config, now: int, italian: bool) -> Iterable[ET.Element]:
    for r in db.rows("SELECT * FROM snapshot WHERE source='fires' AND ts > ?", (now - 86400,)):
        d = json.loads(r["data"])
        if d.get("familiar") or not within(config, r):
            continue
        yield spot(f"chainhome.fire.{r['entity']}", r["lat"], r["lon"], now, ORANGE,
                   "Fonte di calore" if italian else "Heat source",
                   (f"{d['mw']} MW, vista dal satellite alle {clock(r['ts'])}. Può essere un "
                    "incendio, un fuoco controllato o un impianto.") if italian else
                   f"{d['mw']} MW, seen by satellite at {clock(r['ts'])}. A fire, a bonfire or a "
                   "plant.")
    for f in smoke.plumes(db, config, now)["features"]:
        if f["geometry"]["type"] != "Polygon":
            continue
        p, ring = f["properties"], f["geometry"]["coordinates"][0]
        lat, lon = (sum(x[i] for x in ring[:-1]) / (len(ring) - 1) for i in (1, 0))
        e, inside = event(f"chainhome.smoke.{p['fire']}", "u-d-f", lat, lon, now, 5 * EVERY,
                          "h-e")
        for x, y in ring:  # the first point again at the end: that closes it
            ET.SubElement(inside, "link", {"point": f"{y:.5f},{x:.5f}"})
        colour = YELLOW if p["home"] is not None else GREY
        ET.SubElement(inside, "strokeColor", {"value": signed(colour)})
        ET.SubElement(inside, "strokeWeight", {"value": "2.0"})
        ET.SubElement(inside, "fillColor", {"value": signed(colour & 0x00FFFFFF | 0x40000000)})
        ET.SubElement(inside, "labels_on", {"value": "false"})
        words(inside, "Fumo, dove andrebbe" if italian else "Smoke, where it would go",
              "Calcolato con il vento previsto, prossime ore. Può darsi che non bruci nulla."
              if italian else
              "Worked out from the forecast wind, next hours. Something may not be burning.")
        yield e


def clock(ts: int) -> str:
    from .situations import ROME
    return f"{datetime.fromtimestamp(ts, ROME):%H:%M}"


def quakes(db: Database, config: Config, now: int, italian: bool) -> Iterable[ET.Element]:
    seen: list[tuple[int, float, float]] = []
    for r in db.rows("SELECT * FROM events WHERE kind='earthquake' AND private=0 AND ts > ? "
                     "ORDER BY source='ingv' DESC, ts DESC", (now - 86400,)):
        d = json.loads(r["data"])
        if d["magnitude"] < 2 or r["lat"] is None or not within(config, r) or any(
                abs(r["ts"] - t) < 90 and distance_km(r["lat"], r["lon"], a, b) < 60
                for t, a, b in seen):
            continue
        seen.append((r["ts"], r["lat"], r["lon"]))
        yield spot(f"chainhome.quake.{r['source']}.{r['uid']}", r["lat"], r["lon"], now, WHITE,
                   f"M {d['magnitude']}", f"{r['title']}, {clock(r['ts'])}. "
                   + ("Profondità " if italian else "Depth ") + f"{d.get('depth_km', '?')} km")


def told(word: Any, italian: bool) -> str:
    word = str(word or "")
    return "" if word == "other" else ITALIAN.get(word, word) if italian else word


def aircraft(db: Database, config: Config, now: int, italian: bool) -> Iterable[ET.Element]:
    latest: dict[str, tuple[dict[str, Any], bool]] = {}
    for r in db.rows("SELECT source, entity, max(ts) AS ts, lat, lon, data FROM tracks WHERE "
                     "source IN ('adsb_military', 'adsb_area') AND private=0 AND ts > ? "
                     "GROUP BY source, entity", (now - AIR,)):
        army = r["source"] == "adsb_military" or bool(latest.get(r["entity"], (None, False))[1])
        if r["entity"] not in latest or r["ts"] > latest[r["entity"]][0]["ts"]:
            latest[r["entity"]] = (dict(r), army)
        else:
            latest[r["entity"]] = (latest[r["entity"]][0], army)
    for entity, (r, army) in latest.items():
        if not within(config, r):
            continue
        d = json.loads(r["data"])
        # Neutral when civil, unknown when military: nobody here can tell a friend from a foe.
        kind = f"a-{'u' if army else 'n'}-A-{'M' if army else 'C'}-{'H' if d.get('heli') else 'F'}"
        feet = number(d.get("alt"))
        name = d.get("flight") or d.get("reg") or entity
        yield mover(f"chainhome.air.{entity}", kind, r, now, name, ", ".join(
            str(x) for x in (d.get("type"), d.get("reg"), told(d.get("role"), italian),
                             f"{feet:.0f} ft" if feet is not None else None,
                             f"squawk {d['squawk']}" if d.get("squawk") else None, "ADS-B",
                             clock(r["ts"])) if x),
            number(d.get("gs")), number(d.get("track")), feet)


def ships(db: Database, config: Config, now: int, italian: bool) -> Iterable[ET.Element]:
    for r in db.rows("SELECT * FROM snapshot WHERE source='openwaters_ais' AND ts > ?",
                     (now - SEA,)):
        d = json.loads(r["data"])
        if d.get("why") == "traffic" or not within(config, r):
            continue
        army = d.get("why") == "military"
        yield mover(f"chainhome.sea.{r['entity']}", "a-u-S" if army else "a-n-S-X", dict(r), now,
                    d.get("name") or r["entity"], f"MMSI {r['entity']}, "
                    f"{told(d.get('why'), italian)}, AIS {clock(r['ts'])}",
                    number(d.get("sog")), number(d.get("cog")))


def within(config: Config, r: Any) -> bool:
    return distance_km(config.lat, config.lon, r["lat"], r["lon"]) <= config.tak_reach


def picture(db: Database, config: Config, now: int) -> dict[str, bytes]:
    """Everything there is to show, by its name. A part that fails does not hide the others."""
    italian, out = config.profile == "tortona", {}
    for part in (lambda: situations(db, now, italian), lambda: fires(db, config, now, italian),
                 lambda: quakes(db, config, now, italian),
                 lambda: aircraft(db, config, now, italian),
                 lambda: ships(db, config, now, italian)):
        try:
            for e in part():
                out[e.get("uid", "")] = ET.tostring(e, encoding="utf-8") + b"\n"
        except Exception:
            log.exception("a part of the picture for ATAK is missing")
    return out


def gone(uid: str, now: int) -> bytes:
    e, inside = event(f"{uid}.gone", "t-x-d-d", 0, 0, now, 10)
    ET.SubElement(inside, "link", {"uid": uid, "relation": "none", "type": "none"})
    ET.SubElement(inside, "__forcedelete")
    return ET.tostring(e, encoding="utf-8") + b"\n"


def pong(now: int) -> bytes:
    e, _ = event("takPong", "t-x-c-t-r", 0, 0, now, 20)
    return ET.tostring(e, encoding="utf-8") + b"\n"


class Bridge:
    def __init__(self, db: Database, config: Config) -> None:
        self.db, self.config = db, config
        self.clients: set[asyncio.StreamWriter] = set()
        self.shown: dict[str, bytes] = {}

    async def meet(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if len(self.clients) >= CLIENTS:
            writer.close()
            return
        self.clients.add(writer)
        log.info("ATAK: a client has come, %d now", len(self.clients))
        try:
            self.give(writer, b"".join(picture(self.db, self.config, int(time.time())).values()))
            await self.listen(reader, writer)
        except (ConnectionError, TimeoutError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()

    async def listen(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Answers the pings and forgets all the rest."""
        held = b""
        while part := await reader.read(16384):
            held += part
            *whole, held = held.split(b"</event>")
            if any(b'"t-x-c-t"' in x or b"'t-x-c-t'" in x for x in whole):
                self.give(writer, pong(int(time.time())))
            if len(held) > LONGEST:
                return

    def give(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        if writer.transport.get_write_buffer_size() > BACKLOG:
            writer.transport.abort()  # a phone that has gone without saying so
            return
        writer.write(data)

    def round(self, now: int) -> None:
        fresh = picture(self.db, self.config, now)
        data = b"".join([*fresh.values(), *(gone(u, now) for u in self.shown if u not in fresh)])
        self.shown = fresh
        for writer in list(self.clients):
            self.give(writer, data)

    async def run(self) -> None:
        server = await asyncio.start_server(self.meet, self.config.host, PORT)
        log.info("ATAK: listening on port %d", PORT)
        try:
            while True:
                await asyncio.sleep(EVERY)
                if self.clients:
                    self.round(int(time.time()))
        finally:
            server.close()
            for writer in list(self.clients):
                writer.transport.abort()
