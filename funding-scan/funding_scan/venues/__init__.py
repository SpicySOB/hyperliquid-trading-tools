from .arcus import Arcus
from .binance import Binance
from .bybit import Bybit
from .dydx import Dydx
from .extended import Extended
from .hyperliquid import Hyperliquid
from .lighter import Lighter
from .paradex import Paradex
from .risex import Risex
from .txflow import TxFlow
from .variational import Variational

VENUES = {
    "hyperliquid": lambda t: Hyperliquid(None, t),
    "hl-xyz": lambda t: Hyperliquid("xyz", t),
    "binance": lambda t: Binance(t),
    "bybit": lambda t: Bybit(t),
    "lighter": lambda t: Lighter(t),
    "dydx": lambda t: Dydx(t),
    "paradex": lambda t: Paradex(t),
    "extended": lambda t: Extended(t),
    "variational": lambda t: Variational(t),
    "risex": lambda t: Risex(t),
    "arcus": lambda t: Arcus(t),
    "txflow": lambda t: TxFlow(t),
}
DEFAULT_VENUES = list(VENUES)
