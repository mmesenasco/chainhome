"""SQLite storage: one file, WAL mode, no external service."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  source TEXT NOT NULL, uid TEXT NOT NULL, kind TEXT NOT NULL,
  ts INTEGER NOT NULL, first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL,
  lat REAL, lon REAL, severity INTEGER NOT NULL, title TEXT NOT NULL,
  private INTEGER NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (source, uid)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS events_ts ON events (ts);
CREATE TABLE IF NOT EXISTS samples (
  source TEXT NOT NULL, series TEXT NOT NULL, ts INTEGER NOT NULL, value REAL NOT NULL,
  PRIMARY KEY (source, series, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tracks (
  source TEXT NOT NULL, entity TEXT NOT NULL, ts INTEGER NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, private INTEGER NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (source, entity, ts)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS tracks_ts ON tracks (ts);
CREATE TABLE IF NOT EXISTS cells (
  source TEXT NOT NULL, ts INTEGER NOT NULL, cell TEXT NOT NULL,
  total INTEGER NOT NULL, degraded INTEGER NOT NULL, rated INTEGER NOT NULL,
  PRIMARY KEY (source, ts, cell)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snapshot (
  source TEXT NOT NULL, entity TEXT NOT NULL, ts INTEGER NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (source, entity)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reference (
  source TEXT NOT NULL, key TEXT NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (source, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS places (
  source TEXT NOT NULL, series TEXT NOT NULL, name TEXT NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, data TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (source, series)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS source_status (
  source TEXT PRIMARY KEY, last_attempt INTEGER, last_ok INTEGER, data_ts INTEGER,
  failures INTEGER NOT NULL DEFAULT 0, error TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS situations (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL,
  start INTEGER NOT NULL, seen INTEGER NOT NULL, closed INTEGER,
  level INTEGER NOT NULL, top INTEGER NOT NULL, house INTEGER NOT NULL, sure INTEGER NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS forecasts (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, made INTEGER NOT NULL, due INTEGER NOT NULL,
  until INTEGER NOT NULL, chance REAL, data TEXT NOT NULL, outcome TEXT, settled INTEGER);
CREATE TABLE IF NOT EXISTS alerts (
  id TEXT NOT NULL, ts INTEGER NOT NULL, what TEXT NOT NULL, kind TEXT NOT NULL,
  house INTEGER NOT NULL, level INTEGER NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL,
  sent INTEGER NOT NULL, PRIMARY KEY (id, ts, what));
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Event:
    uid: str
    kind: str
    ts: int
    title: str
    severity: int = 0  # 0 information, 1 minor, 2 moderate, 3 severe, 4 extreme
    lat: float | None = None
    lon: float | None = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Sample:
    series: str
    ts: int
    value: float


@dataclass(frozen=True)
class Place:
    """Where the instrument behind a series stands."""

    series: str
    name: str
    lat: float
    lon: float
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Track:
    entity: str
    ts: int
    lat: float
    lon: float
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Cell:
    cell: str
    ts: int
    total: int  # aircraft seen
    rated: int  # aircraft that report usable navigation quality
    degraded: int  # rated aircraft whose navigation quality is low


@dataclass
class Batch:
    """What one collector run produced."""

    events: list[Event] = field(default_factory=list)
    samples: list[Sample] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    cells: list[Cell] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)
    snapshot: list[Track] | None = None  # everything seen now; replaces the previous one
    reference: dict[str, Any] | None = None  # a list to look things up in; replaced as a whole
    data_ts: int | None = None  # time of the newest data, by the provider's clock
    note: str = ""


class Database:
    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        columns = {r["name"] for r in self.conn.execute("PRAGMA table_info(places)")}
        if "data" not in columns:  # databases made by 0.2 to 0.4
            self.conn.execute("ALTER TABLE places ADD COLUMN data TEXT NOT NULL DEFAULT '{}'")

    def close(self) -> None:
        self.conn.close()

    def store(self, source: str, batch: Batch, *, private: bool, now: int | None = None) -> None:
        """Write a run and mark the source healthy, in one transaction."""
        now = now or int(time.time())
        with self.conn:
            self.conn.executemany(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT (source, uid) DO UPDATE SET kind=excluded.kind, ts=excluded.ts, "
                "last_seen=excluded.last_seen, lat=excluded.lat, lon=excluded.lon, "
                "severity=excluded.severity, title=excluded.title, private=excluded.private, "
                "data=excluded.data",
                [
                    (source, e.uid, e.kind, e.ts, now, now, e.lat, e.lon, e.severity, e.title,
                     private, json.dumps(e.data, ensure_ascii=False))
                    for e in batch.events
                ],
            )
            self.conn.executemany(
                "INSERT OR REPLACE INTO samples VALUES (?,?,?,?)",
                [(source, s.series, s.ts, s.value) for s in batch.samples],
            )
            self.conn.executemany(
                "INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?,?,?)",
                [
                    (source, t.entity, t.ts, t.lat, t.lon, private,
                     json.dumps(t.data, ensure_ascii=False))
                    for t in batch.tracks
                ],
            )
            self.conn.executemany(
                "INSERT OR REPLACE INTO cells VALUES (?,?,?,?,?,?)",
                [(source, c.ts, c.cell, c.total, c.degraded, c.rated) for c in batch.cells],
            )
            self.conn.executemany(
                "INSERT OR REPLACE INTO places VALUES (?,?,?,?,?,?)",
                [(source, p.series, p.name, p.lat, p.lon,
                  json.dumps(p.data, ensure_ascii=False)) for p in batch.places],
            )
            if batch.snapshot is not None:
                self.conn.execute("DELETE FROM snapshot WHERE source=?", (source,))
                self.conn.executemany(
                    "INSERT OR REPLACE INTO snapshot VALUES (?,?,?,?,?,?)",
                    [(source, t.entity, t.ts, t.lat, t.lon,
                      json.dumps(t.data, ensure_ascii=False)) for t in batch.snapshot],
                )
            if batch.reference is not None:
                self.conn.execute("DELETE FROM reference WHERE source=?", (source,))
                self.conn.executemany(
                    "INSERT INTO reference VALUES (?,?,?)",
                    [(source, k, json.dumps(v, ensure_ascii=False))
                     for k, v in batch.reference.items()],
                )
            self.conn.execute(
                "INSERT INTO source_status VALUES (?,?,?,?,0,NULL,?) "
                "ON CONFLICT (source) DO UPDATE SET last_attempt=excluded.last_attempt, "
                "last_ok=excluded.last_ok, data_ts=COALESCE(excluded.data_ts, data_ts), "
                "failures=0, error=NULL, note=excluded.note",
                (source, now, now, batch.data_ts, batch.note),
            )

    def move(self, km: float) -> None:
        """Home is somewhere else: what was chosen for the old place must be chosen again."""
        keys = ["forecast.run", "wind.run"]
        if km > 3:  # a finer position of the same house changes nothing else
            keys += ["archive.%", "piedmont.%", "%.sensors", "%.past", "fuel.day", "fuel.groups",
                     "fuel.week", "wind_measured.asked", "atlas.state", "networks.state"]
        with self.conn:
            for key in keys:
                self.conn.execute("DELETE FROM state WHERE key LIKE ?", (key,))

    def fail(self, source: str, error: str, now: int | None = None) -> None:
        now = now or int(time.time())
        with self.conn:
            self.conn.execute(
                "INSERT INTO source_status (source, last_attempt, failures, error) "
                "VALUES (?,?,1,?) ON CONFLICT (source) DO UPDATE SET "
                "last_attempt=excluded.last_attempt, failures=failures+1, error=excluded.error",
                (source, now, error[:500]),
            )

    def get_state(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, value))

    def lookup(self, source: str, key: str) -> Any:
        """An entry of a reference list, or None."""
        row = self.conn.execute(
            "SELECT data FROM reference WHERE source=? AND key=?", (source, key)).fetchone()
        return json.loads(row["data"]) if row else None

    def rows(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, tuple(params)).fetchall()

    def prune(
        self, retention_days: int, track_retention_days: int, now: int | None = None,
        sample_days: dict[str, int] | None = None, cell_days: dict[str, int] | None = None,
        keep: Iterable[str] = (),
    ) -> None:
        now = now or int(time.time())
        with self.conn:
            for source, days in (cell_days or {}).items():
                self.conn.execute("DELETE FROM cells WHERE source=? AND ts < ?",
                                  (source, now - days * 86400))
            for source, days in (sample_days or {}).items():
                self.conn.execute("DELETE FROM samples WHERE source=? AND ts < ?",
                                  (source, now - days * 86400))
            spared = tuple(keep)
            for table in ("events", "samples"):
                self.conn.execute(
                    f"DELETE FROM {table} WHERE ts < ? AND source NOT IN "
                    f"({','.join('?' * len(spared))})", (now - retention_days * 86400, *spared)
                )
            for table in ("tracks", "cells"):
                self.conn.execute(
                    f"DELETE FROM {table} WHERE ts < ?", (now - track_retention_days * 86400,)
                )
