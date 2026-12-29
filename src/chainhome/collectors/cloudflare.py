"""Cloudflare Radar: outages confirmed by people, drops in traffic, and routes that go astray.

Off until a token is set. The shape of the answers follows the public reference of the API.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited, parse_utc
from ..db import Batch, Event, Track
from ..geo import COUNTRY_POINTS

API = "https://api.cloudflare.com/client/v4/radar"
DAY = 86400
CONFIDENT = 5  # of a hijack; Cloudflare calls 5 to 7 medium and more than that high
MANY = 100  # prefixes: a leak smaller than this matters only if it touches a followed operator


def stamp(text: Any) -> int | None:
    try:
        return parse_utc(text)
    except (TypeError, ValueError):
        return None


class CloudflareRadar(Collector):
    name = "cf_radar"
    interval = 1800
    max_data_age = 3 * 3600
    attribution = "Cloudflare Radar, CC BY-NC 4.0"

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.cloudflare_token)

    async def collect(self) -> Batch:
        asks = {
            "annotations": ("annotations/outages", {"dateRange": "7d", "limit": "200"}),
            "trafficAnomalies": ("traffic_anomalies", {"dateRange": "2d", "limit": "200"}),
            "hijacks": ("bgp/hijacks/events", {
                "dateRange": "2d", "involvedCountry": "IT", "minConfidence": str(CONFIDENT),
                "per_page": "50"}),
            "leaks": ("bgp/leaks/events", {
                "dateRange": "2d", "involvedCountry": "IT", "per_page": "100"}),
        }
        found, problems = {}, []
        for name, (path, params) in asks.items():
            try:
                _, body, _ = await self.get(f"{API}/{path}", params=params | {"format": "json"},
                                            headers={"Authorization":
                                                     f"Bearer {self.config.cloudflare_token}"})
                found[name] = json.loads(body)["result"]
            except RateLimited:
                raise
            except aiohttp.ClientResponseError as exc:
                if exc.status in (400, 401, 403) and not found:
                    # Said once and plainly, never with the token in it.
                    raise RuntimeError(f"Cloudflare refuses the request ({exc.status}): check the "
                                       "token and its Account > Radar > Read permission") from None
                problems.append(f"{name}: {exc.status}")
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as exc:
                problems.append(f"{name}: {type(exc).__name__}")
        if not found:
            raise RuntimeError("; ".join(problems))
        batch = self.build(found, int(time.time()))
        if problems:
            batch.note += "; PARTIAL " + "; ".join(problems)
        return batch

    def build(self, found: dict[str, dict[str, Any]], now: int) -> Batch:
        batch, skipped = Batch(data_ts=now, snapshot=[]), 0
        for name, key, read in (
            ("annotations", "annotations", self.outage),
            ("trafficAnomalies", "trafficAnomalies", self.anomaly),
            ("hijacks", "events", self.hijack), ("leaks", "events", self.leak)):
            result = found.get(name) or {}
            who = {i["asn"]: i.get("org_name") or f"AS{i['asn']}"
                   for i in result.get("asn_info") or []}
            who |= {number: label for label, number in self.config.operators}
            skipped += self.each(result.get(key) or [], read, who, batch, now)
        kinds = [t.data["what"] for t in batch.snapshot]
        batch.note = ", ".join(f"{kinds.count(k)} {k}s" for k in
                               ("outage", "anomaly", "hijack", "leak")).replace("anomalys",
                                                                              "anomalies")
        if skipped:
            batch.note += f"; {skipped} not understood"
        return batch

    @staticmethod
    def each(rows: list[dict[str, Any]], read: Callable, who: dict[int, str], batch: Batch,
             now: int) -> int:
        """One odd row must not hide the others; the note says how many were left out."""
        odd = 0
        for row in rows:
            try:
                for event, track in read(row, who, now):
                    batch.events.append(event)
                    if track.data["ongoing"] or now - (track.data["end"] or track.ts) < DAY:
                        batch.snapshot.append(track)
            except (KeyError, TypeError, ValueError, IndexError):
                odd += 1
        return odd

    def one(self, uid: str, kind: str, code: str, start: int, end: int | None, severity: int,
            title: str, data: dict[str, Any], *, ongoing: bool | None = None
            ) -> tuple[Event, Track]:
        lat, lon = COUNTRY_POINTS[code]
        data = {"country": code, "end": end, "ongoing": end is None if ongoing is None else ongoing,
                "datasource": "Cloudflare Radar"} | data
        data["duration"] = (end or int(time.time())) - start
        return (Event(uid=uid, kind=kind, ts=start, severity=severity, lat=lat, lon=lon,
                      title=title[:240], data=data), Track(uid, start, lat, lon, data))

    def outage(self, r: dict[str, Any], who: dict[int, str], now: int) -> list[tuple]:
        start, end = parse_utc(r["startDate"]), stamp(r.get("endDate"))
        if end and end > now:
            end = None
        kind = r.get("outage") or {}
        cause = kind.get("outageCause") or "UNKNOWN"
        wide = kind.get("outageType") == "NATIONWIDE"
        networks = [a["name"] for a in r.get("asnsDetails") or []][:3]
        url = r.get("linkedUrl") or ""
        data = {"what": "outage", "cause": cause, "nationwide": wide, "scope": r.get("scope"),
                "networks": networks, "text": (r.get("description") or "")[:300],
                "url": url if url.startswith("https://") else None}
        names = {x["code"]: x["name"] for x in r.get("locationsDetails") or []}
        return [self.one(f"out-{r['id']}-{code}", "internet_outage", code, start, end,
                         2 if wide else 1,
                         f"{names.get(code, code)}: outage confirmed by Cloudflare, "
                         f"{cause.lower().replace('_', ' ')}", data)
                for code in r.get("locations") or [] if code in COUNTRY_POINTS]

    def anomaly(self, r: dict[str, Any], who: dict[int, str], now: int) -> list[tuple]:
        if r.get("outageId"):
            return []  # already told as an outage
        network, place = r.get("asnDetails") or {}, r.get("locationDetails") or {}
        followed = {n for _, n in self.config.operators}
        if r["type"] == "AS":
            number = int(network["asn"])
            code = (network.get("location") or {}).get("code")
            if number not in followed:
                return []
            name, code = who[number], code if code in COUNTRY_POINTS else "IT"
        elif r["type"] == "LOCATION" and place.get("code") in COUNTRY_POINTS:
            name, code = place["name"], place["code"]
        else:
            return []
        sure = r.get("status") in ("VERIFIED", "TP")
        return [self.one(f"drop-{r['uuid']}", "network_drop", code, parse_utc(r["startDate"]),
                         stamp(r.get("endDate")), 1 if sure else 0,
                         f"Cloudflare sees less traffic: {name}"
                         + ("" if sure else ", not verified"),
                         {"what": "anomaly", "name": name, "network": r["type"] == "AS",
                          "verified": sure, "until": stamp(r.get("endDate")) or now})]

    def hijack(self, r: dict[str, Any], who: dict[int, str], now: int) -> list[tuple]:
        followed = {n for _, n in self.config.operators}
        victims, by = r.get("victim_asns") or [], r["hijacker_asn"]
        ours = bool(followed & {by, *victims})
        names = ", ".join(who.get(v, f"AS{v}") for v in victims[:3])
        going = bool(r.get("on_going_count")) and not r.get("is_stale")
        start = parse_utc(r["min_hijack_ts"])
        end = stamp(r.get("max_hijack_ts")) or start
        return [self.one(f"hijack-{r['id']}", "route_anomaly", "IT", start, end,
                         2 if ours else 0,
                         f"Possible route hijack: addresses of {names} announced by "
                         f"{who.get(by, f'AS{by}')}",
                         {"what": "hijack", "victims": names, "by": who.get(by, f"AS{by}"),
                          "followed": ours, "confidence": r["confidence_score"],
                          "prefixes": (r.get("prefixes") or [])[:5], "until": end}, ongoing=going)]

    def leak(self, r: dict[str, Any], who: dict[int, str], now: int) -> list[tuple]:
        followed = {n for _, n in self.config.operators}
        path, by = r.get("leak_seg") or [], r["leak_asn"]
        ours = bool(followed & {by, *path})
        if not ours and r.get("prefix_count", 0) < MANY:
            return []
        start = parse_utc(r.get("min_ts") or r["detected_ts"])
        end = stamp(r.get("max_ts")) or start
        return [self.one(f"leak-{r['id']}", "route_anomaly", "IT", start, end, 1 if ours else 0,
                         f"Route leak by {who.get(by, f'AS{by}')}, {r['prefix_count']} prefixes",
                         {"what": "leak", "by": who.get(by, f"AS{by}"), "followed": ours,
                          "through": [who.get(a, f"AS{a}") for a in path[:3]],
                          "count": r["prefix_count"], "until": end},
                         ongoing=not r.get("finished", True))]
