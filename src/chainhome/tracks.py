"""The way along the rails between two stations, from the tracks of OpenStreetMap.

`rails.json` holds the railways of northern Italy and just beyond (43.4-46.7 N, 6.5-13.9 E), taken
from the tiles of OpenFreeMap of 27 December 2026: one line for each railway, however many tracks it
has, cut where lines meet. Railways closed for works are not in it.
"""

from __future__ import annotations

import heapq
import json
import math
from collections import defaultdict
from functools import cached_property
from pathlib import Path

from .geo import distance_km

Point = tuple[float, float]  # latitude, longitude
NEAR = 0.35  # km from a station to its tracks
FAR = 1.0  # the same when none is nearer: a station in a tunnel, with its entrance in town
SIZE = 0.05  # degrees, side of the squares that index the lines


def nearest(line: list[Point], at: Point) -> tuple[float, int, Point]:
    """Distance in km, segment and point of a line closest to a place."""
    k = math.cos(math.radians(at[0]))
    best = (math.inf, 0, line[0])
    for i, (a, b) in enumerate(zip(line, line[1:], strict=False)):
        ay, ax = a[0] - at[0], (a[1] - at[1]) * k
        dy, dx = b[0] - a[0], (b[1] - a[1]) * k
        size = dx * dx + dy * dy
        f = max(0.0, min(1.0, -(ax * dx + ay * dy) / size)) if size else 0.0
        off = math.hypot(ax + f * dx, ay + f * dy) * 111.2
        if off < best[0]:
            best = (off, i, (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])))
    return best


def length(line: list[Point]) -> float:
    return sum(distance_km(*a, *b) for a, b in zip(line, line[1:], strict=False))


class Tracks:
    def __init__(self, lines: list[list[Point]]):
        self.lines = lines
        self.squares: dict[tuple[int, int], set[int]] = defaultdict(set)
        self.at: dict[Point, list[int]] = defaultdict(list)
        self.size = [length(x) for x in lines]
        for n, line in enumerate(lines):
            self.at[line[0]].append(n)
            self.at[line[-1]].append(n)
            for a, b in zip(line, line[1:], strict=False):
                steps = int(max(abs(a[0] - b[0]), abs(a[1] - b[1])) / SIZE) + 1
                for s in range(steps + 1):
                    f = s / steps
                    self.squares[(int((a[0] + f * (b[0] - a[0])) // SIZE),
                                  int((a[1] + f * (b[1] - a[1])) // SIZE))].add(n)
        self.known: dict[tuple[Point, Point], list[Point] | None] = {}

    @classmethod
    def bundled(cls) -> Tracks:
        raw = json.loads((Path(__file__).parent / "rails.json").read_text("utf-8"))
        return cls([list(zip(x[::2], x[1::2], strict=True)) for x in raw])

    @cached_property
    def _entries(self) -> dict[Point, list[tuple[int, int, Point, float]]]:
        return {}

    def entries(self, at: Point) -> list[tuple[int, int, Point, float]]:
        """Every track that passes at a station: parallel ones are not joined in the data."""
        if at not in self._entries:
            y, x = int(at[0] // SIZE), int(at[1] // SIZE)
            close = {n for i in (-1, 0, 1) for j in (-1, 0, 1)
                     for n in self.squares.get((y + i, x + j), ())}
            found = []
            for n in close:
                off, i, p = nearest(self.lines[n], at)
                if off <= FAR:
                    found.append((n, i, p, off))
            closest = min((x[3] for x in found), default=0)
            found = [x for x in found if x[3] <= max(NEAR, closest)]
            self._entries[at] = found
        return self._entries[at]

    def way(self, a: Point, b: Point) -> list[Point] | None:
        """Along the rails, or nothing when no reasonable way is known."""
        if (a, b) not in self.known:
            if (b, a) in self.known:
                back = self.known[(b, a)]
                self.known[(a, b)] = back[::-1] if back else None
            else:
                self.known[(a, b)] = self._way(a, b)
        return self.known[(a, b)]

    def _way(self, a: Point, b: Point) -> list[Point] | None:
        limit = distance_km(*a, *b) * 1.7 + 3
        goals = {n: (i, p) for n, i, p, _ in self.entries(b)}
        if not goals:
            return None
        done: dict[Point, float] = {}
        queue: list[tuple[float, int, Point | None, list[Point]]] = []
        count = 0
        best: tuple[float, list[Point]] | None = None
        for n, i, p, off in self.entries(a):
            line = self.lines[n]
            if n in goals:
                j, q = goals[n]
                part = [p, *line[i + 1:j + 1], q] if (i, distance_km(*line[i], *p)) <= (
                    j, distance_km(*line[j], *q)) else [p, *line[j + 1:i + 1][::-1], q]
                if best is None or length(part) < best[0]:
                    best = (length(part), part)
            for part in ([p, *line[i + 1:]], [p, *line[:i + 1][::-1]]):
                count += 1
                heapq.heappush(queue, (length(part) + off, count, part[-1], part))
        while queue:
            far, _, node, path = heapq.heappop(queue)
            if far > limit or (best and far >= best[0]):
                break
            if node in done:
                continue
            done[node] = far
            for n in self.at.get(node, ()):
                line = self.lines[n]
                forward = line[0] == node
                if n in goals:
                    j, q = goals[n]
                    part = [*line[:j + 1], q] if forward else [*line[j + 1:][::-1], q]
                    total = far + length(part)
                    if best is None or total < best[0]:
                        best = (total, path + part[1:])
                end = line[-1] if forward else line[0]
                if end not in done:
                    count += 1
                    heapq.heappush(queue, (far + self.size[n], count, end,
                                           path + (line[1:] if forward else line[-2::-1])))
        return best[1] if best and best[0] <= limit else None
