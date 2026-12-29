"""Which situations are worth a message on the phone, and what was already told.

Few and certain: a message when a situation begins, one if it gets worse, one when it is over.
Without a channel the same messages are only written down, so that one can see how many they
would have been before letting them ring.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .db import Database
from .situations import DAY, HOUR, LIKELY, ROME
from .words import detail, title

RULES = ("off", "few", "more")
NIGHT = (23, 7)
MOST = 6  # messages in an hour: beyond this something is wrong with the rules, not with the world
FRESH = 12 * HOUR  # an end told later than this helps nobody


@dataclass(frozen=True)
class Message:
    id: str
    what: str  # start, worse, over, test
    kind: str
    house: int
    level: int
    title: str
    text: str
    critical: bool = False

    def payload(self) -> dict[str, Any]:
        return {"id": self.id, "what": self.what, "kind": self.kind, "house": self.house,
                "level": self.level, "title": self.title, "message": self.text,
                "critical": self.critical}


def worth(s: dict[str, Any], rule: str) -> bool:
    """"few": what asks something of the house. "more": also what is worth watching nearby."""
    if rule == "off" or s["sure"] < LIKELY or s["house"] < 1:
        return False
    return s["house"] >= 2 or (rule == "more" and s["level"] >= 2)


def urgent(s: dict[str, Any]) -> bool:
    """Reason enough to wake somebody up."""
    return s["house"] >= 3 or (s["house"] >= 2 and s["level"] >= 3)


def asleep(now: int) -> bool:
    hour = datetime.fromtimestamp(now, ROME).hour
    return hour >= NIGHT[0] or hour < NIGHT[1]


def due(db: Database, rule: str, night: bool, now: int, italian: bool,
        channel: bool = True) -> list[Message]:
    """What should be told now. Nothing is written: that happens once it has left.

    With a channel, what was only written down before it was there does not count as told.
    """
    if rule == "off":
        return []
    told: dict[str, dict[str, Any]] = {}
    for r in db.rows("SELECT * FROM alerts WHERE ts > ? ORDER BY ts", (now - 30 * DAY,)):
        if channel and not r["sent"]:
            continue
        one = told.setdefault(r["id"], {"house": 0, "level": 0, "over": False})
        one["house"], one["level"] = max(one["house"], r["house"]), max(one["level"], r["level"])
        one["over"] = r["what"] == "over"
    out = []
    rows = [dict(r) | {"data": json.loads(r["data"])} for r in db.rows(
        "SELECT * FROM situations WHERE closed IS NULL OR closed > ?", (now - FRESH - 7 * DAY,))]
    for r in rows:
        s = r | {"facts": r["data"]["facts"]}
        before, quiet = told.get(r["id"]), night and asleep(now)
        if r["closed"] is not None:
            # A fact that stays quiet for a while is closed late: the time of the end counts.
            if before and not before["over"] and not quiet \
                    and now - r["closed"] < FRESH + r["data"]["quiet"]:
                out.append(Message(r["id"], "over", r["kind"], 0, 0,
                                   ("Finita: " if italian else "Over: ") + title(s, italian),
                                   ending(r, italian)))
            continue
        if r["data"].get("fading") or not worth(s, rule) or (quiet and not urgent(s)):
            continue
        if before and not before["over"] and r["house"] <= before["house"] \
                and r["level"] <= before["level"]:
            continue
        what = "worse" if before and not before["over"] else "start"
        name = title(s, italian)
        out.append(Message(r["id"], what, r["kind"], r["house"], r["level"], name if what == "start"
                           else ("Più grave: " if italian else "Worse: ") + name,
                           detail(s, italian), r["house"] >= 3))
    past = db.rows("SELECT count(*) AS n FROM alerts WHERE ts > ?", (now - HOUR,))[0]["n"]
    out.sort(key=lambda m: (not m.critical, -m.house, -m.level, m.id))
    return [m for i, m in enumerate(out) if m.critical or past + i < MOST]


def ending(r: dict[str, Any], italian: bool) -> str:
    if r["data"].get("unseen"):
        return ("Non arrivano più dati su questa situazione: potrebbe non essere finita."
                if italian else "No more data about this: it may not be over.")
    end = datetime.fromtimestamp(r["closed"], ROME)
    return f"Ultimo segnale alle {end:%H:%M}." if italian else f"Last sign at {end:%H:%M}."


def note(db: Database, m: Message, sent: bool, now: int) -> None:
    with db.conn:
        db.conn.execute("INSERT OR REPLACE INTO alerts VALUES (?,?,?,?,?,?,?,?,?)", (
            m.id, now, m.what, m.kind, m.house, m.level, m.title, m.text, int(sent)))


def report(db: Database, now: int) -> dict[str, Any]:
    """What the page of the settings shows: the messages of two weeks, and since when."""
    rows = [dict(r) for r in db.rows(
        "SELECT ts, what, kind, house, level, title, text, sent FROM alerts WHERE ts > ? "
        "ORDER BY ts DESC", (now - 14 * DAY,))]
    since = db.get_state("alerts.since")
    return {"since": int(since) if since else None, "count": len(rows), "recent": rows[:12]}


def rehearse(db: Database, night: bool, now: int) -> dict[str, int]:
    """How many situations of the last two weeks each rule would have told: starts only, and with
    the gravity they had at the end, so it is a rough count."""
    rows = [dict(r) for r in db.rows(
        "SELECT start, top, level, house, sure FROM situations WHERE start > ?",
        (now - 14 * DAY,))]
    out = {}
    for rule in RULES[1:]:
        found = [r for r in rows if worth(r | {"level": r["top"]}, rule)]
        out[rule] = sum(1 for r in found if not (night and asleep(r["start"]))
                        or urgent(r | {"level": r["top"]}))
    first = min((r["start"] for r in rows), default=now)
    return out | {"days": min(14, max(1, round((now - first) / DAY)))}
