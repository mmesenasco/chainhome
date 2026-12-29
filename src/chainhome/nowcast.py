"""Where the rain is going: the next hour, from the last pictures of the radar.

The picture of now is laid over that of twenty minutes ago and moved until they match: that is the
motion of the rain. Then one looks upstream: what stands now where the air over home will come from
is expected here. It knows nothing of showers that are born or die on the way, so it is worth
something for about an hour, and says how sure it is from how much of the area upstream is wet.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

RAIN, STORM = 25.0, 45.0  # dBZ: rain that reaches the ground, and a downpour
FASTEST = 110.0  # km an hour
LEADS = tuple(range(5, 65, 5))  # minutes
ENOUGH = 40  # wet pixels: fewer say nothing about a motion
MATCH = 0.35  # how alike the two pictures must be once moved


@dataclass(frozen=True)
class Motion:
    east: float  # km an hour
    south: float
    match: float  # 0 to 1

    @property
    def speed(self) -> float:
        return float(np.hypot(self.east, self.south))


def halve(field: np.ndarray) -> np.ndarray:
    rows, cols = (n // 2 * 2 for n in field.shape)
    return field[:rows, :cols].reshape(rows // 2, 2, cols // 2, 2).max((1, 3))


def motion(before: np.ndarray, now: np.ndarray, minutes: float, pixel: float) -> Motion | None:
    """How the rain moved between two pictures. Pixels of so many km, rows from the north."""
    a, b = (np.clip(np.nan_to_num(halve(f), nan=0) - 12, 0, 35) for f in (before, now))
    if min((a > 0).sum(), (b > 0).sum()) < ENOUGH:
        return None
    size = [int(2 ** np.ceil(np.log2(2 * n))) for n in a.shape]
    spectrum = np.conj(np.fft.rfft2(a, size)) * np.fft.rfft2(b, size)
    likeness = np.fft.irfft2(spectrum, size)
    reach = int(FASTEST * minutes / 60 / (2 * pixel)) + 1
    window = np.roll(likeness, (reach, reach), (0, 1))[:2 * reach + 1, :2 * reach + 1]
    y, x = np.unravel_index(int(window.argmax()), window.shape)
    score = float(window[y, x] / np.sqrt((a ** 2).sum() * (b ** 2).sum()))
    dy, dx = float(y - reach), float(x - reach)
    # The top of the hill lies between pixels: a parabola through its neighbours finds it.
    if 0 < y < 2 * reach and 0 < x < 2 * reach:
        for axis, (low, high) in enumerate(((window[y - 1, x], window[y + 1, x]),
                                            (window[y, x - 1], window[y, x + 1]))):
            bend = low - 2 * window[y, x] + high
            shift = 0.5 * (low - high) / bend if bend else 0.0
            dy, dx = (dy + shift, dx) if axis == 0 else (dy, dx + shift)
    if score < MATCH:
        return None
    hourly = 2 * pixel * 60 / minutes
    return Motion(dx * hourly, dy * hourly, score)


def share(field: np.ndarray, row: float, col: float, km: float, pixel: float, floor: float
          ) -> float | None:
    """The part of a circle where the echo is above a value; None if it lies out of the picture."""
    r = km / pixel
    top, left = int(np.floor(row - r)), int(np.floor(col - r))
    bottom, right = int(np.ceil(row + r)) + 1, int(np.ceil(col + r)) + 1
    if top < 0 or left < 0 or bottom > field.shape[0] or right > field.shape[1]:
        return None
    ys, xs = np.ogrid[top:bottom, left:right]
    inside = (ys - row) ** 2 + (xs - col) ** 2 <= r * r
    return float((np.nan_to_num(field[top:bottom, left:right], nan=0)[inside] >= floor).mean())


def ahead(field: np.ndarray, row: float, col: float, move: Motion, pixel: float,
          floor: float = RAIN) -> list[tuple[int, float]]:
    """For each lead in minutes, how likely the echo is over the place then."""
    out = []
    for lead in LEADS:
        east, south = (v * lead / 60 / pixel for v in (move.east, move.south))
        # The farther the look, the wider the circle: the motion is never known exactly.
        found = share(field, row - south, col - east, 2.5 + 0.09 * lead, pixel, floor)
        if found is None:
            break
        out.append((lead, found))
    return out
