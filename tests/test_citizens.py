import json
import shutil
import subprocess  # noqa: S404
from datetime import UTC, datetime
from pathlib import Path

import pytest

from chainhome.collectors.citizens import AirCitizens

NOW = 1798821300
STATIC = Path(__file__).parents[1] / "src/chainhome/static"


def reading(i, lat, lon, pm10, *, ago=60, indoor=0, **more):
    return {"timestamp": f"{datetime.fromtimestamp(NOW - ago, UTC):%Y-%m-%d %H:%M:%S}",
            "location": {"id": i, "latitude": str(lat), "longitude": str(lon), "indoor": indoor},
            "sensordatavalues": [{"value_type": k, "value": str(v)} for k, v in {
                "P1": pm10, "P2": pm10 if pm10 == "unknown" else pm10 / 2, **more}.items()]}


def test_what_cannot_be_true_is_left_out(config, db):
    source = AirCitizens(config, db, None)
    batch = source.build([
        reading(1, 45.4642, 9.1899, 20, temperature=5, humidity=60),
        reading(1, 45.4642, 9.1899, 30, ago=200),
        reading(2, 45.47, 9.2, 24, temperature=4, humidity=99.9),
        reading(3, 45.48, 9.21, 26, temperature=6, humidity=1.0),  # the humidity is broken
        reading(4, 45.49, 9.18, 0.3, temperature=5),  # blind
        reading(5, 45.46, 9.17, 22, temperature=21),  # indoors, undeclared
        reading(6, 45.46, 9.17, 22, indoor=1),
        reading(7, 45.5, 9.19, 277, temperature=-146.9),
        reading(8, 45.5, 9.19, "unknown"),
        reading(9, 45.5, 9.19, 25, ago=7200)], NOW)
    found = {t.entity: t for t in batch.snapshot}
    assert set(found) == {"1", "2", "3", "7"} and batch.note == "4 sensors, 2 left out"
    one = found["1"]
    assert (one.lat, one.lon) == (45.46, 9.19)  # a private house: to a kilometre
    assert one.data["values"] == {"pm10": [NOW - 60, 25.0], "pm2_5": [NOW - 60, 12.5]}
    assert not one.data["damp"] and found["2"].data["damp"]
    assert found["7"].data["alone"] and not one.data["alone"]
    assert not batch.events  # never an alarm from these
    assert {s.ts % 3600 for s in batch.samples} == {0}


def test_the_mean_goes_on_for_an_hour(config, db):
    source = AirCitizens(config, db, None)
    source.build([reading(1, 44.9, 8.6, 10)], NOW)
    [t] = source.build([reading(1, 44.9, 8.6, 30, ago=-540)], NOW + 600).snapshot
    assert t.data["values"]["pm10"][1] == 20 and t.data["name"] == "Alessandria"
    with pytest.raises(ValueError, match="no sensor"):
        source.build([], NOW + 9000)
    assert not source.recent


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_dust_by_town():
    script = """
      globalThis.document = { documentElement: {}, createElement: () => ({ append(...x) {
        this.inner = x; } }), addEventListener() {} };
      globalThis.location = { search: "" };
      const { dusty } = await import("./panels.js"), ts = Date.now() / 1000;
      const one = (lon, lat, v, more) => ({ geometry: { coordinates: [lon, lat] },
        properties: { ts, values: { pm2_5: [ts, v] }, ...more } });
      const lines = dusty({ airCitizens: { features: [one(7.68, 45.07, 4), one(7.6, 45.0, 8),
        one(7.7, 45.1, 90, { alone: true }), one(9.19, 45.46, 20, { damp: true })] } });
      const towns = lines.filter((l) => l.inner?.length);
      console.log(JSON.stringify(towns.map((l) => l.inner.filter(Boolean)
        .map((x) => x.textContent))));
    """
    node = shutil.which("node")
    out = subprocess.run([node, "--input-type=module", "-e", script], cwd=STATIC,  # noqa: S603
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [["Torino", "6 µg/m³"], ["Milano", "20 µg/m³"]]
