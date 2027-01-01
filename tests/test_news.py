"""Headlines of the local papers."""

import asyncio
import time
from datetime import UTC, datetime
from email.utils import format_datetime

import pytest

from chainhome.collectors.news import LocalNews, Towns, merge, parse_feed, tidy, topic
from chainhome.config import _feeds

NOW = int(time.time())
TOWNS = Towns.bundled(44.897, 8.866)


def feed(*items, host="paper.it"):
    out = "".join(
        f"<item><title>{title}</title><link>https://{host}/{i}</link>"
        f"<pubDate>{format_datetime(datetime.fromtimestamp(NOW - age, UTC))}</pubDate>"
        f"<category>{category}</category><description>{lead}</description></item>"
        for i, (title, age, category, lead) in enumerate(items))
    return f"<rss><channel>{out}</channel></rss>".encode()


@pytest.mark.parametrize(("text", "town"), [
    ("Tortona, auto fuori strada", "Tortona"),
    ("Furto a Novi, due denunce", "Novi Ligure"),
    ("Milano, auto contro tram", "Milano"),
    ("Scontro in via Alessandria", None),  # a street, not the town
    ("Sale il prezzo del latte", None),  # an everyday word
    ("Incendio a Sale nella notte", "Sale"),
    ("Premiata Anna Pavia", None),  # a surname
    ("Frana a Carrega Ligure: strada chiusa", "Carrega Ligure"),
])
def test_the_town_of_a_headline(text, town):
    found = TOWNS.find(text)
    assert (found and found[0]) == town


def test_topics():
    assert topic("Scontro tra due auto", []) == "crash"
    assert topic("Auto ribaltata: due persone ferite", []) == "crash"
    assert topic("Capannone in fiamme", ["Cronaca"]) == "fire"
    assert topic("Arrestato un ladro", []) == "crime"
    assert topic("Lavori sul ponte, strada chiusa", []) == "service"
    assert topic("Arrestato il tempo", ["Eventi"]) == "event"  # the paper knows better


def test_a_headline_is_cleaned():
    assert tidy("VOGHERA 28/12/2026: Furto in centro") == "Voghera, Furto in centro"
    assert tidy("\u2063Prova &amp; \u200bfine") == "Prova & fine"


def test_only_recent_items_with_a_link_to_the_paper():
    blob = feed(("Tortona, incendio", 60, "Cronaca", ""), ("Vecchia", 5 * 86400, "Cronaca", ""),
                ("Furto", 60, "Cronaca", "TORTONA - Un furto. L'articolo Furto proviene da Asti"))
    items = parse_feed(blob, "Paper", "www.paper.it", TOWNS, NOW)
    assert [(i["title"], i["town"][0]) for i in items] == [
        ("Tortona, incendio", "Tortona"), ("Furto", "Tortona")]
    assert parse_feed(blob, "Paper", "other.it", TOWNS, NOW) == []
    with pytest.raises(ValueError, match="unexpected"):
        parse_feed(b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>", "Paper", "paper.it", TOWNS, NOW)


def test_the_same_story_is_told_once(config, db):
    first = parse_feed(feed(("Tortona, furto in un appartamento: arrestato un giovane", 900,
                             "Cronaca", "")), "A", "paper.it", TOWNS, NOW)
    other = parse_feed(feed(("Arrestato dopo un furto in appartamento a Tortona", 300, "Nera", ""),
                            ("Tortona, furto di rame alla stazione", 200, "Nera", ""),
                            ("Sanremo, incendio in porto", 100, "Cronaca", ""), host="b.it"),
                       "B", "b.it", TOWNS, NOW)
    stories = merge(first + other)
    assert [len(s["more"]) for s in stories] == [1, 0, 0]
    batch = LocalNews(config, db, None).build(first + other, NOW)
    # Sanremo is far: only what is serious is told from there.
    assert sorted(t.data["town"] for t in batch.snapshot) == ["Sanremo", "Tortona", "Tortona"]
    assert batch.snapshot[0].data["more"][0]["paper"] == "B"


def test_one_silent_paper_does_not_stop_the_others(config, db):
    source = LocalNews(config, db, None)

    async def get(url, **kwargs):
        if "oggicronaca" not in url:
            raise OSError
        return 200, feed(("Tortona, incendio", 60, "Cronaca", ""), host="www.oggicronaca.it"), {}

    source.get = get
    batch = asyncio.run(source.collect())
    assert len(batch.snapshot) == 1
    assert "PARTIAL" in batch.note


def test_feeds_are_checked():
    assert _feeds("A|https://a.it/feed, B|https://b.it/feed") == (
        ("A", "https://a.it/feed"), ("B", "https://b.it/feed"))
    assert _feeds("") == ()
    with pytest.raises(ValueError, match="NEWS_FEEDS"):
        _feeds("http://a.it")


def test_from_other_provinces_only_serious_stories_with_a_place(config, db):
    far = parse_feed(feed(("Sanremo, concerto in piazza", 200, "Eventi", ""),
                          ("Incidente nella notte, due feriti", 100, "Cronaca", "")),
                     "SanremoNews", "paper.it", TOWNS, NOW)
    near = parse_feed(feed(("Incidente nella notte, tre feriti", 100, "Cronaca", "")),
                      "Radio Gold", "paper.it", TOWNS, NOW)
    source = LocalNews(config, db, None)
    assert not source.build(far, NOW).snapshot  # a concert; and nobody knows where
    assert len(source.build(near, NOW).snapshot) == 1
