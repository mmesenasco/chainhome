# Bring Chainhome to your area

Out of the box Chainhome works anywhere in Europe: earthquakes, aircraft, ships, lightning, weather, air,
fires, Internet, warnings for aviators and sailors. What it lacks elsewhere are the *local* sources: rivers,
roads, trains, the radar of your region. This page says what to change, from the easiest to the hardest.

## 1. Only settings, five minutes

```yaml
environment:
  CHAINHOME_PROFILE: europe
  CHAINHOME_LAT: "48.14"
  CHAINHOME_LON: "11.58"
  CHAINHOME_OPERATORS: "Telekom|3320,Vodafone|3209"
```

- Two decimals of latitude and longitude, about a kilometre, are enough.
- `CHAINHOME_OPERATORS` takes the number of the network (AS) of your operator. Find it on
  [bgp.tools](https://bgp.tools).
- In Italy turn on what covers the whole country too:
  `CHAINHOME_ENABLED: ingv,dpc_bulletin,rail,trains,strikes,local_news,networks,exchanges,cyber`, then set
  `CHAINHOME_SEISMIC_STATION` to the nearest station of INGV, `CHAINHOME_STATIONS` to your railway stations and `CHAINHOME_NEWS_FEEDS` to the RSS feeds of your papers.
  The local news know only Italian towns for now.

Look at `/status` after ten minutes. Steps of the guided view whose sources are missing say so; nothing breaks.

## 2. Find a source

Search for the open data portal of your region with the words *river level*, *traffic*, *datex*, *radar*,
*webcam*. A good source:

- answers without a login, or with a free key
- has a licence that allows reuse, or terms that do not forbid it. Write to them if it is not clear
- says when each value was measured: without a time nobody can tell old data from new
- can be asked rarely. Ask as often as the data change, never more

Pages made only for people, protections against robots and forbidden uses are a no, even when the data are
useful.

## 3. Write the collector

One file in `src/chainhome/collectors/`, one class. This is a whole one, for river levels:

```python
import json

from ..collector import Collector, parse_utc
from ..db import Batch, Place, Sample

URL = "https://example.org/levels.json"


class MyRivers(Collector):
    name = "my_rivers"
    interval = 900          # seconds between requests
    max_data_age = 3 * 3600  # older than this is shown as stale
    sample_days = 90
    local = True            # off unless somebody turns it on
    attribution = "Example Agency, CC BY 4.0"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(URL)
        return self.build(json.loads(body))

    def build(self, rows: list[dict]) -> Batch:
        batch = Batch()
        for r in rows:
            series, ts = f"level_m/{r['id']}", parse_utc(r["time"])
            batch.places.append(Place(series, r["name"], r["lat"], r["lon"], {"river": r["river"]}))
            batch.samples.append(Sample(series, ts, r["level"]))
            batch.data_ts = max(batch.data_ts or 0, ts)
        if not batch.samples:
            raise ValueError("no station: has the format changed?")
        batch.note = f"{len(batch.samples)} stations"
        return batch
```

Then:

1. Add the class to `ALL` in `collectors/__init__.py`, and its name to `LOCAL` in `tests/test_core.py`.
2. Try it: `uv run chainhome once my_rivers`.
3. Add its name to `sources` of the step that should show it, in `static/themes.js`. Rivers use
   `level_m/…` series and appear by themselves.
4. Write a test that gives `build` a small, invented answer: one good row, one broken one.
5. Add a row to the table of sources in [the guide](guide.md#sources).

What a collector may return:

| In the batch | For |
|---|---|
| `samples` with `places` | Values in time at a fixed point: rivers, rain, speed of traffic |
| `events` | Something that happened: a quake, an accident. A new kind needs a name in `static/app.js` |
| `snapshot` | How things stand now, replaced each time: cameras, open warnings |
| `tracks` | Things that move |

Let errors out: the loop around the collector counts them, waits longer each time and shows the source as
blind. A source that hides its errors makes a quiet map that is not true.

## 4. Send it back

Open a pull request with the collector, its test and a link to the terms of the source. Local sources stay
off for everybody else. There is no promise of support, and a source that breaks and that nobody fixes is
removed.
