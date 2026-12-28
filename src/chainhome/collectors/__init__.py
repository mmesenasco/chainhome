"""All collectors, in the order they are shown."""

from .adsb import AdsbArea, AdsbMilitary
from .arpa_radar import ArpaRadar
from .dpc import DpcBulletin
from .gdelt import Gdelt
from .ingv import Ingv
from .ioda import Ioda
from .meshmonitor import MeshMonitor
from .noaa import NoaaScales
from .omirl import Omirl
from .openwaters import OpenWaters

ALL = [
    ArpaRadar, AdsbMilitary, AdsbArea, Gdelt, Ioda, NoaaScales, Ingv, DpcBulletin, Omirl,
    OpenWaters, MeshMonitor,
]
