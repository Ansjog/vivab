"""Constants for the Vivab integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

DOMAIN: Final = "vivab"
# Same as in manifest.json and the card.
VERSION: Final = "1.0.0"
LOGGER = logging.getLogger(__package__)

SCHEDULE_URL: Final = (
    "https://www.vivab.se/återvinning-avfall/hushallsavfall/hämtning-av-hushållsavfall"
)

# Every municipality has its own installation of the customer portal.
PORTALS: Final[dict[str, str]] = {
    "varberg": "https://minasidor.vivab.info/FutureWebVarberg/SimpleWastePickup",
    "falkenberg": "https://minasidor.vivab.info/FutureWebFalken/SimpleWastePickup",
}

CONF_QUERY: Final = "query"
CONF_MUNICIPALITY: Final = "municipality"
CONF_BUILDING_ID: Final = "building_id"
CONF_STREET: Final = "street"
CONF_CITY: Final = "city"
CONF_PICTURES: Final = "pictures"
CONF_ADVANCE_DAYS: Final = "advance_days"
CONF_SELECTION: Final = "selection"

DEFAULT_PICTURES: Final = True
# How many days before a pickup the reminder starts. 0 is on the day itself.
DEFAULT_ADVANCE_DAYS: Final = 1
MAX_ADVANCE_DAYS: Final = 14

UPDATE_INTERVAL: Final = timedelta(hours=6)

# How many upcoming pickups the sensors list for the card. A year of weekly
# pickups fits, and the list is left out of the recorder.
MAX_LISTED_PICKUPS: Final = 60

# How many addresses the setup lists. More than that means a vague search.
MAX_CANDIDATES: Final = 50

# Where the card and the container pictures are served.
URL_BASE: Final = f"/{DOMAIN}"
CARD_FILENAME: Final = "vivab-card.js"
IMAGES_URL: Final = f"{URL_BASE}/images"
