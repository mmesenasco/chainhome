"""All collectors, in the order they are shown."""

from .adsb import AdsbArea, AdsbMilitary, Overhead
from .alerts import Emergencies, MeteoAlarm
from .archive import ArpaArchive
from .arpa_radar import ArpaRadar
from .arpa_stations import ArpaStations
from .cameras import Cameras, MyWebcams, Webcams
from .charging import Charging
from .cloudflare import CloudflareRadar
from .dpc import DpcBulletin
from .easa import Easa
from .entsoe import Entsoe, PowerPrices
from .europe import Emsc, Navarea, Sigmet, TravelAdvice
from .exposed import FloodZones, SlideZones
from .fires import Fires
from .floodmap import FloodMap
from .fog import Fog
from .forecast import RainForecast, Wind
from .fuel import Fuel
from .gdelt import Gdelt
from .gnss import Gnss
from .grid import Grid
from .infrastructure import Infrastructure
from .ingv import Ingv
from .internet import (
    Atlas,
    Blocked,
    Cyber,
    Exchanges,
    HomeLine,
    Networks,
    Services,
)
from .ioda import Ioda
from .lists import AircraftList, ShipLists
from .local_weather import HomeStation, Thermometers, Week
from .measured import AirMeasured, WindMeasured
from .meshmonitor import MeshMonitor
from .meteosat import QuickFires, StormCells
from .national import NationalStations
from .news import LocalNews
from .noaa import NoaaScales
from .omirl import Omirl
from .openwaters import OpenWaters
from .outages import PowerCuts
from .piedmont import AirPiedmont
from .plants import Plants
from .pollen import Pollen
from .rail import Rail, Strikes, Trains
from .rainfall import ArpaRain
from .rivers import ArpaRivers, EmiliaRivers, LombardyRivers
from .satellite import Clouds, Lightning
from .scenes import Scenes
from .seismograph import Seismograph
from .sirens import Sirens
from .situations import Alerts, Forecasts, Situations
from .telecom import Telecom
from .tomtom import TomTom
from .traffic import RoadFlow, Roads
from .weather import Air, Weather

ALL = [
    AircraftList, ShipLists,
    ArpaRadar, AdsbMilitary, AdsbArea, Overhead, Gnss,
    Gdelt, Ioda, Grid, NoaaScales, Ingv, DpcBulletin, Omirl,
    ArpaRivers, EmiliaRivers, LombardyRivers, Weather, Week, HomeStation, Thermometers,
    ArpaStations, Air,
    Roads, RoadFlow, TomTom, Rail, Trains, Strikes, Cameras, Webcams, MyWebcams, LocalNews,
    HomeLine, Atlas, Networks, Exchanges, Services, Blocked, Cyber,
    CloudflareRadar, Telecom,
    Emsc, Sigmet, Navarea, TravelAdvice,
    PowerCuts, Entsoe, PowerPrices, Plants, Fuel, Seismograph, ArpaRain, RainForecast, Wind,
    ArpaArchive, AirPiedmont, Pollen, Charging,
    NationalStations,
    AirMeasured, WindMeasured, FloodZones, SlideZones, FloodMap, Fog, Scenes, MeteoAlarm,
    Emergencies,
    Lightning, StormCells, Clouds, Fires, QuickFires, Sirens, Easa,
    Infrastructure, OpenWaters, MeshMonitor,
    Forecasts,
    Situations,  # it reads what the others wrote
    Alerts,  # last: it tells what the situations say
]
