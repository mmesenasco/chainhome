"""Configuration, read once from environment variables."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import settings

# Around Tortona, and where fast trains that do not stop there do stop.
OPERATORS = ("Eolo|35612,TIM|3269,Fastweb|12874,Vodafone|30722,WindTre|1267,Iliad|29447,"
             "Tiscali|8612")
NEWS_FEEDS = ("Oggi Cronaca|https://www.oggicronaca.it/feed/,"
              "Tortona Oggi|https://www.tortonaoggi.it/feed/,"
              "Radio Gold|https://radiogold.it/feed/,"
              "Il Piccolo|https://www.ilpiccolo.net/feed/,"
              "Giornale7|https://www.giornale7.it/feed/,"
              "VogheraNews|https://vogheranews.it/feed/,"
              "Alessandria Oggi|https://www.alessandriaoggi.info/sito/feed/")
TRIPS = "Milano|45.464|9.190,Genova|44.407|8.934,Alessandria|44.913|8.615,Piacenza|45.052|9.693"
STATIONS = ("Tortona,Voghera,Novi Ligure,Alessandria,Arquata Scrivia,Pavia,Milano Rogoredo,"
            "Milano Centrale,Genova Piazza Principe,Asti,Piacenza")


_saved: dict[str, str] = {}  # from the page of the settings


def _env(name: str, default: str) -> str:
    if name in _saved:
        return _saved[name]  # an empty one is a choice: no source switched off, no trip
    # An empty value (common in Compose files) means "use the default".
    return os.environ.get(f"CHAINHOME_{name}", "").strip() or default


def _secret(name: str) -> str:
    """Read NAME, or the file named by NAME_FILE (Docker secrets)."""
    path = _env(f"{name}_FILE", "")
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    return _env(name, "")


def _bool(name: str, default: str) -> bool:
    return _env(name, default).lower() in {"1", "true", "yes", "on"}


def _bbox(name: str, default: str) -> tuple[float, float, float, float]:
    parts = tuple(float(p) for p in _env(name, default).split(","))
    if len(parts) != 4 or parts[0] >= parts[2] or parts[1] >= parts[3]:
        raise ValueError(f"CHAINHOME_{name} must be south,west,north,east")
    return parts  # type: ignore[return-value]


def _degrees(name: str, default: str, most: float) -> float:
    value = float(_env(name, default))
    if not abs(value) <= most:
        raise ValueError(f"CHAINHOME_{name} is not a place on Earth")
    return value


def _names(name: str) -> frozenset[str]:
    return frozenset(n.strip() for n in _env(name, "").split(",") if n.strip())


PROFILES = ("tortona", "europe")


def _profile() -> str:
    profile = _env("PROFILE", "tortona").lower()
    if profile not in PROFILES:
        raise ValueError(f"CHAINHOME_PROFILE must be one of: {', '.join(PROFILES)}")
    # Without this, somebody else's station would quietly watch the sky over Tortona.
    if profile != "tortona" and not (_env("LAT", "") and _env("LON", "")):
        raise ValueError(f"CHAINHOME_PROFILE={profile} needs CHAINHOME_LAT and CHAINHOME_LON")
    return profile


def _operators(text: str) -> tuple[tuple[str, int], ...]:
    """'Name|number' pairs separated by commas; at most twelve."""
    pairs = [x.split("|") for x in text.split(",") if x.strip()]
    if any(len(p) != 2 or not p[1].strip().isdigit() for p in pairs):
        raise ValueError("CHAINHOME_OPERATORS: write Name|AS number, separated by commas")
    return tuple((name.strip(), int(number)) for name, number in pairs)[:12]


def _trips(text: str) -> tuple[tuple[str, float, float], ...]:
    """'Name|latitude|longitude' separated by commas; at most six."""
    try:
        found = [(name.strip(), float(lat), float(lon)) for name, lat, lon in (
            x.split("|") for x in text.split(",") if x.strip())]
    except ValueError:
        found = [("", 0.0, 0.0)]
    if any(not name or abs(lat) > 90 or abs(lon) > 180 for name, lat, lon in found):
        raise ValueError("CHAINHOME_TRIPS: write Name|latitude|longitude, separated by commas")
    return tuple(found[:6])


def _feeds(text: str) -> tuple[tuple[str, str], ...]:
    """'Name|https://address' pairs separated by commas; at most twelve."""
    pairs = [x.split("|", 1) for x in text.split(",") if x.strip()]
    if any(len(p) != 2 or not p[1].strip().startswith("https://") for p in pairs):
        raise ValueError("CHAINHOME_NEWS_FEEDS: write Name|https://address, separated by commas")
    return tuple((name.strip(), url.strip()) for name, url in pairs)[:12]


def _station(text: str) -> str:
    network, _, code = text.upper().partition(".")
    if not (network.isalnum() and code.isalnum()):
        raise ValueError("CHAINHOME_SEISMIC_STATION: write NETWORK.CODE, such as IV.SARZ")
    return f"{network}.{code}"


@dataclass(frozen=True)
class Webcam:
    """A webcam chosen by who runs the program: its picture opens from the owner's own site."""

    name: str
    lat: float
    lon: float
    picture: str
    owner: str
    page: str


LINK = re.compile(r"https?://[\w.-]+(:\d+)?/[^\s\"'<>,]*")


def _webcams(text: str) -> tuple[Webcam, ...]:
    """'Name|latitude|longitude|picture|owner|page' separated by ; or new lines; at most forty."""
    found = []
    for line in re.split(r"[;\n]", text):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("|")]
        try:
            name, lat, lon, picture, owner, *page = parts
            webcam = Webcam(name, float(lat), float(lon), picture, owner, page[0] if page else "")
        except ValueError:
            webcam = None
        # The addresses end up in the security policy of the page: nothing odd may get there.
        links = webcam and [webcam.picture] + ([webcam.page] if webcam.page else [])
        if (not webcam or len(parts) > 6 or not (name and owner) or abs(webcam.lat) > 90
                or abs(webcam.lon) > 180
                or not all(LINK.fullmatch(u) for u in links)):
            raise ValueError("CHAINHOME_MY_WEBCAMS: write Name|latitude|longitude|address of the "
                             f"picture|owner|page, separated by ;  Wrong: {line.strip()[:80]}")
        found.append(webcam)
    return tuple(found[:40])


def _choice(name: str, default: str, choices: tuple[str, ...]) -> str:
    value = _env(name, default).lower()
    if value not in choices:
        raise ValueError(f"CHAINHOME_{name} must be one of: {', '.join(choices)}")
    return value


def _web(value: str, name: str) -> str:
    """An address, or nothing. It can hold a secret: the message never repeats it."""
    if value and not re.fullmatch(r"https?://[^\s/]+(/\S*)?", value):
        raise ValueError(f"CHAINHOME_{name} must begin with http:// or https://")
    return value


@dataclass(frozen=True)
class Config:
    data_dir: Path
    host: str
    port: int
    log_level: str
    # Centre of the rings. The default is Tortona town centre, not a home address.
    lat: float
    lon: float
    theatre: tuple[float, float, float, float]
    omirl_bbox: tuple[float, float, float, float]
    profile: str
    enabled: frozenset[str]
    disabled: frozenset[str]
    expose_private: bool
    geocoder: bool
    settings: bool  # may the page of the settings change anything?
    retention_days: int
    track_retention_days: int
    radar_retention_days: int
    radar_max_gb: float
    min_free_gb: float
    meshmonitor_url: str
    meshmonitor_token: str
    meshmonitor_source: str
    windy_key: str
    my_webcams: tuple[Webcam, ...]
    cloudflare_token: str
    wunderground_key: str
    wunderground_station: str
    flyitaly_key: str
    entsoe_token: str
    tomtom_key: str
    trips: tuple[tuple[str, float, float], ...]  # where one drives to
    tak: bool  # give the picture to ATAK
    tak_reach: float  # km from home
    alerts: str  # off, few, more
    alerts_night: bool  # keep quiet from 23 to 7, except for what is urgent
    alert_webhook: str
    seismic_station: str  # network and code, as INGV writes them
    stations: tuple[str, ...]
    operators: tuple[tuple[str, int], ...]  # name and number of the network
    news_feeds: tuple[tuple[str, str], ...]  # name of the paper, address of its feed

    @property
    def db_path(self) -> Path:
        return self.data_dir / "chainhome.db"

    @property
    def radar_dir(self) -> Path:
        return self.data_dir / "radar"

    @property
    def frames_dir(self) -> Path:
        return self.data_dir / "radar_frames"

    @classmethod
    def from_env(cls, saved: dict[str, str] | None = None) -> Config:
        """From the environment and the page of the settings; "saved" tries other values."""
        _saved.clear()
        _saved.update(settings.saved() if saved is None else saved)
        return cls(
            data_dir=Path(_env("DATA_DIR", "/data")),
            host=_env("HOST", "0.0.0.0"),
            port=int(_env("PORT", "8080")),
            log_level=_env("LOG_LEVEL", "INFO").upper(),
            lat=_degrees("LAT", "44.897", 85),
            lon=_degrees("LON", "8.866", 180),
            theatre=_bbox("THEATRE_BBOX", "34,-25,72,45"),
            omirl_bbox=_bbox("OMIRL_BBOX", "44.35,8.6,44.95,9.4"),
            profile=_profile(),
            enabled=_names("ENABLED"),
            disabled=_names("DISABLED"),
            expose_private=_bool("EXPOSE_PRIVATE", "false"),
            geocoder=_bool("GEOCODER", "true"),
            settings=_bool("SETTINGS", "true"),
            retention_days=int(_env("RETENTION_DAYS", "730")),
            track_retention_days=int(_env("TRACK_RETENTION_DAYS", "180")),
            radar_retention_days=int(_env("RADAR_RETENTION_DAYS", "5")),
            radar_max_gb=float(_env("RADAR_MAX_GB", "50")),
            min_free_gb=float(_env("MIN_FREE_GB", "5")),
            meshmonitor_url=_env("MESHMONITOR_URL", "").rstrip("/"),
            meshmonitor_token=_secret("MESHMONITOR_TOKEN"),
            meshmonitor_source=_env("MESHMONITOR_SOURCE", "default"),
            my_webcams=_webcams(_env("MY_WEBCAMS", "")),
            windy_key=_secret("WINDY_KEY"),
            cloudflare_token=_secret("CLOUDFLARE_TOKEN"),
            wunderground_key=_secret("WUNDERGROUND_KEY"),
            wunderground_station=_env("WUNDERGROUND_STATION", ""),
            flyitaly_key=_secret("FLYITALY_KEY"),
            entsoe_token=_secret("ENTSOE_TOKEN"),
            tomtom_key=_secret("TOMTOM_KEY"),
            trips=_trips(_env("TRIPS", TRIPS if _profile() == "tortona" else "")),
            tak=_bool("TAK", "false"),
            tak_reach=float(_env("TAK_REACH_KM", "300")),
            alerts=_choice("ALERTS", "few", ("off", "few", "more")),
            alerts_night=_bool("ALERTS_NIGHT", "true"),
            alert_webhook=_web(_secret("ALERT_WEBHOOK"), "ALERT_WEBHOOK"),
            seismic_station=_station(_env("SEISMIC_STATION", "IV.SARZ")),
            stations=tuple(n for x in _env(
                "STATIONS", STATIONS).split(",")
                if (n := x.strip()))[:16],
            operators=_operators(_env("OPERATORS", OPERATORS)),
            news_feeds=_feeds(_env("NEWS_FEEDS", NEWS_FEEDS)),
        )
