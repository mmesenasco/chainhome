"""Headlines of the local papers: what happened, where, and who tells it.

Only the headline, the link and the time are kept, for three days, as a reader of feeds would do;
the text of an article is looked at once to find the town and is never stored. A headline is what a
paper says, not a fact that was checked here.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from collections import defaultdict
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree

from ..collector import Collector
from ..db import Batch, Track
from ..geo import distance_km
from ..roads import plain

KEEP = 3 * 86400
REACH, FAR = 60, 200  # km from home: every story, and only what is serious
SERIOUS = ("crash", "fire", "weather", "rescue")
REGION = (  # one or two papers for each of the other provinces of the north-west
    ("TorinoToday", "https://www.torinotoday.it/rss"),
    ("TargatoCn", "https://www.targatocn.it/rss.xml"),
    ("AostaSera", "https://aostasera.it/feed/"),
    ("NewsBiella", "https://www.newsbiella.it/rss.xml"),
    ("InfoVercelli24", "https://www.infovercelli24.it/rss.xml"),
    ("NovaraToday", "https://www.novaratoday.it/rss"),
    ("VerbanoNews", "https://www.verbanonews.it/feed/"),
    ("La Voce di Asti", "https://www.lavocediasti.it/rss.xml"),
    ("Genova24", "https://www.genova24.it/feed/"),
    ("IVG", "https://www.ivg.it/feed/"),
    ("SanremoNews", "https://www.sanremonews.it/rss.xml"),
    ("Città della Spezia", "https://www.cittadellaspezia.com/feed/"),
    ("MilanoToday", "https://www.milanotoday.it/rss"),
    ("VareseNews", "https://www.varesenews.it/feed/"),
    ("PiacenzaSera", "https://www.piacenzasera.it/feed/"),
)
MOST_BYTES = 3_000_000
TOPICS = (  # the first that matches wins
    ("politics", r"\bpolitica\b|\bcuba\b|trump|governo|\bsindac[oa] \w+ attacca|\blega\b|\bpd\b|"
                 r"consiglio comunale|centrodestra|centrosinistra|elezioni|bilancio"),
    ("sport", r"\bsport|calcio|pallavolo|basket|\bserie [abcd]\d?\b|volley|ciclismo|campionato"),
    ("memory", r"\badd?io a|\blutto\b|in ricordo|anni fa\b|\d anni da|la tragedia che|necrologi"),
    ("crash", r"incident[ei]\b|investit|scontro|schianto|ribalt|tampona|"
              r"auto contro|fuori strada"),
    ("fire", r"incendi|\brogo\b|fiamme|in fumo|vigili del fuoco intervent|"
             r"esplosion[ei]\b(?! di petardi)"),
    ("weather", r"\bfran[ae]\b|alluvion|allagament|maltempo|nevicat|\bneve\b|\bgelo\b|raffiche|"
                r"isolat[ao]\b|allerta|grandin|esonda|smottament"),
    ("crime", r"\bfurt|\bladr|\brub[ao]\b|rubat|rapin|arrest|denunciat|\bdroga|cocaina|hashish|"
              r"aggress|aggredi|\btruff|omicidi|sequestr|spaccio|accoltella|estor|carabinier|\bnera\b"),
    ("rescue", r"soccors|dispers[oi]\b|ricerche|elisoccorso|malore|\bferit[aeio]\b|\bsalvat[oi]\b"),
    ("service", r"viabilit|chius[ao]|chiusur|cantier|\blavori\b|\bstrada|\bponte\b|treni|trasporti|"
                r"sciopero|acquedotto|senz.acqua|blackout|lampioni|divieto|divieti|ordinanz|botti|"
                r"scuole chiuse|petard|rifiuti|parchegg|ospedale|pronto soccorso"),
    ("event", r"\beventi?\b|concert|spettacol|mostra|festa|\bfeste\b|capodanno|teatro|presep|sagra|"
              r"mercatin|cultura|orchestra"),
)
FILED = {  # what the paper itself says it is
    "politics": {"politica", "economia", "pubbliredazionale"},
    "sport": {"sport", "calcio", "altri sport", "basket", "volley"},
    "event": {"eventi", "cultura", "spettacoli", "musica", "serie tv"},
}
# Names of towns that are also everyday words need a word such as "a" or "di" before them.
COMMON = {
    "alba", "bosco", "bruno", "cura", "fascia", "fumo", "gallo", "lecco", "lu", "madonna",
    "massa", "none", "ora", "pero", "prato", "re", "rea", "rosa", "rotta", "sale", "san giorgio",
    "san martino", "san michele", "san rocco", "serra", "solaro", "sommo", "stella", "terzo",
    "zone",
}
GENERIC = {
    "alta", "borghetto", "borgo", "borgoratto", "candia", "canneto", "carbonara", "casa",
    "casal", "cascine", "castel", "castelletto", "castello", "cella", "corte", "costa", "gallo",
    "isola", "mezzana", "molino", "monte", "motta", "pietra", "pieve", "ponte", "rocca",
    "roccaforte", "rocchetta", "sala", "santa", "santo", "terra", "torre", "valle", "villa",
    "villanova",
}
STREETS = {
    "corso", "di", "largo", "piazza", "piazzale", "ponte", "pro", "provincia", "spalto",
    "strada", "via", "viale", "vicolo",
}
LINKS = {"a", "ad", "da", "di", "in", "tra", "per", "verso", "e", "nel", "comune"}
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*|[,:.–-]", re.UNICODE)
STALE = re.compile(r"\b(?:di|del|della|dei|degli|delle|dello|con|per|che|una?|uno|alla?|allo|agli|"
                   r"dal|dalla|sul|sulla|nel|nella|in|il|lo|la|le|gli|i|a|e|da|ex|sua|suo|anni|dopo)\b")


class Towns:
    """Finds the town a headline is about, among those within reach of home."""

    def __init__(self, table: list, lat: float, lon: float, reach: float = REACH * 4) -> None:
        self.names: dict[str, tuple[str, float, float]] = {}
        near = sorted((distance_km(lat, lon, a, b), n, a, b, people) for n, a, b, people in table)
        near = [t for t in near if t[0] <= reach]
        for _, name, a, b, _ in near:  # the nearest of two with the same name
            self.names.setdefault(plain(name), (name, a, b))
        short: dict[str, list] = defaultdict(list)
        for far, name, a, b, people in near:
            first, *rest = plain(name).split(" ")
            if rest and far <= REACH and len(first) > 3 and first not in GENERIC:
                short[first].append((people, name, a, b))
        for first, options in short.items():  # "Novi" is Novi Ligure
            known = self.names.get(first)
            if not known or distance_km(lat, lon, *known[1:]) > REACH:
                self.names[first] = max(options)[1:]

    @classmethod
    def bundled(cls, lat: float, lon: float) -> Towns:
        path = Path(__file__).parent.parent / "towns.json"
        return cls(json.loads(path.read_text("utf-8")), lat, lon)

    def find(self, text: str) -> tuple[str, float, float] | None:
        words = [m[0] for m in WORD.finditer(text)]
        for i, word in enumerate(words):
            if not word[0].isupper():
                continue
            before = plain(words[i - 1]) if i else ""
            if before in STREETS - {"di"} or (before == "di" and i > 1
                                              and plain(words[i - 2]) == "provincia"):
                continue
            for size in (4, 3, 2, 1):
                name = plain(" ".join(words[i:i + size]))
                if name not in self.names or len(words[i:i + size]) < size:
                    continue
                after = words[i + size] if i + size < len(words) else ""
                # After a first name it is a surname; everyday words need more than a capital.
                surname = (i and words[i - 1][0].isupper()
                           and before not in LINKS | self.names.keys())
                if (surname and size == 1) or (
                        name in COMMON and before not in LINKS and after not in (",", ":")):
                    break
                return self.names[name]
        return None


def topic(title: str, categories: list[str]) -> str:
    filed = {plain(c) for c in categories}
    for name, words in FILED.items():
        if filed & words:
            return name
    words = f"{title} | {' | '.join(categories)}".lower()
    return next((name for name, pattern in TOPICS if re.search(pattern, words)), "other")


def stems(title: str) -> set[str]:
    return {w[:5] for w in STALE.sub(" ", plain(title)).split() if len(w) > 2}


def tidy(title: str) -> str:
    """Without control marks, and without the date some papers put before the headline."""
    title = "".join(c for c in html.unescape(title) if c.isprintable())
    title = " ".join(re.sub(r"[\u2000-\u200f\u2060-\u206f]", "", title).split())
    return re.sub(r"^([A-ZÀ-Ù' ]{3,30}) \d{1,2}/\d{1,2}/\d{4}: ",
                  lambda m: f"{m[1].title()}, ", title)[:240]


def parse_feed(blob: bytes, paper: str, host: str, towns: Towns, now: int) -> list[dict[str, Any]]:
    if len(blob) > MOST_BYTES or b"<!ENTITY" in blob or b"<!DOCTYPE" in blob:
        raise ValueError("unexpected feed")
    out = []
    for item in ElementTree.fromstring(blob).iter("item"):  # noqa: S314 - no entities
        title, url = tidy(item.findtext("title") or ""), (item.findtext("link") or "").strip()
        try:
            ts = int(parsedate_to_datetime(item.findtext("pubDate") or "").timestamp())
        except ValueError:
            continue
        # A link must lead to the paper itself.
        parts = urlsplit(url)
        same = (parts.hostname or "").removeprefix("www.") == host.removeprefix("www.")
        if not title or parts.scheme != "https" or not same or not now - KEEP <= ts <= now + 3600:
            continue
        categories = [c.text.strip() for c in item.findall("category") if c.text]
        lead = re.sub(r"<[^>]+>", " ", html.unescape(item.findtext("description") or ""))
        # WordPress ends with "L'articolo ... proviene da <name of the paper>".
        lead = re.split(r"L['’]articolo |The post |Leggi tutto", lead)[0][:300]
        town = towns.find(title) or towns.find(", ".join(categories)) or towns.find(lead)
        out.append({"title": title, "url": url, "paper": paper, "ts": min(ts, now),
                    "topic": topic(title, categories), "town": town})
    return out


def merge(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same story told by several papers becomes one, with the first headline."""
    stories: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda x: x["ts"]):
        mine = stems(item["title"])
        for story in stories:
            place = item["town"] and story["town"]
            same_town = place and tuple(item["town"][:1]) == tuple(story["town"][:1])
            local = stems(item["town"][0]) if item["town"] else set()
            shared = (mine & story["stems"]) - local
            enough = 2 if same_town and item["topic"] == story["topic"] else 3
            if (same_town or not place) and item["ts"] - story["ts"] < 86400 and (
                    len(shared) >= max(enough, 0.3 * min(len(mine), len(story["stems"])))):
                if item["paper"] not in {story["paper"], *(m["paper"] for m in story["more"])}:
                    story["more"].append({k: item[k] for k in ("paper", "url", "title")})
                story["town"] = story["town"] or item["town"]
                break
        else:
            stories.append(item | {"more": list(item.get("more") or []), "stems": mine})
    return stories


class LocalNews(Collector):
    name = "local_news"
    interval = 1800
    max_data_age = 2 * 86400  # small papers rest on holidays
    attribution = "Headlines belong to the papers named beside them; towns from GeoNames, CC BY 4.0"
    local = True

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.news_feeds)

    async def collect(self) -> Batch:
        c, now = self.config, int(time.time())
        towns = Towns.bundled(c.lat, c.lon)
        kept = json.loads(self.db.get_state("news.items") or "[]")
        marks = json.loads(self.db.get_state("news.marks") or "{}")
        fresh, problems = [], []
        feeds = [*c.news_feeds, *(REGION if c.profile == "tortona" else ())]
        for paper, url in feeds:
            asked = {k: v for k, v in zip(("If-None-Match", "If-Modified-Since"),
                                          marks.get(url, ()), strict=False) if v}
            try:
                status, blob, headers = await self.get(url, headers=asked)
                if status == 304:
                    continue
                fresh += parse_feed(blob, paper, urlsplit(url).hostname or "", towns, now)
                marks[url] = [headers.get("ETag"), headers.get("Last-Modified")]
            except Exception as exc:  # one paper must not stop the others
                problems.append(f"{paper}: {type(exc).__name__}")
        if len(problems) == len(feeds):
            raise RuntimeError("; ".join(problems))
        seen = {x["url"]: x for x in kept if x["ts"] > now - KEEP} | {x["url"]: x for x in fresh}
        items = sorted(seen.values(), key=lambda x: -x["ts"])[:900]
        batch = self.build(items, now)
        self.db.set_state("news.items", json.dumps(items, ensure_ascii=False))
        self.db.set_state("news.marks", json.dumps(marks))
        if problems:
            batch.note += "; PARTIAL " + "; ".join(problems)
        return batch

    def build(self, items: list[dict[str, Any]], now: int) -> Batch:
        c = self.config
        batch = Batch(snapshot=[], data_ts=max((x["ts"] for x in items), default=now))
        for s in merge(items):
            town = s["town"]
            away = distance_km(c.lat, c.lon, town[1], town[2]) if town else 0
            if away > FAR or (away > REACH and s["topic"] not in SERIOUS):
                continue
            if not town and s["paper"] in {name for name, _ in REGION}:
                continue  # somewhere in another province: not here
            if not town and s["topic"] in ("other", "event", "politics", "sport", "memory"):
                continue  # without a town it is probably news from elsewhere
            data = {k: s[k] for k in ("title", "url", "paper", "topic")}
            data |= {"town": town[0]} if town else {}
            data |= {"more": s["more"]} if s["more"] else {}
            uid = hashlib.sha256(s["url"].encode()).hexdigest()[:16]
            at = town[1:] if town else (c.lat, c.lon)
            batch.snapshot.append(Track(uid, s["ts"], *at, data))
        batch.note = f"{len(items)} headlines, " \
                     f"{len(batch.snapshot)} stories kept"
        return batch
