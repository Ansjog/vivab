"""Data models for the pickup schedule of Vivab.

Vivab describes every container in Swedish, like "Kärl 140 l" with "Matavfall".
The functions here turn that text into a kind of waste, a picture and a volume,
and keep the text itself for display.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
import re


class Waste(StrEnum):
    """What a container holds, as the integration names it."""

    FOOD = "food_waste"
    RESIDUAL = "residual_waste"
    FOOD_AND_RESIDUAL = "food_and_residual_waste"
    PAPER_AND_PLASTIC = "paper_and_plastic_packaging"
    GLASS_AND_METAL = "glass_and_metal_packaging"
    GLASS = "glass_packaging"
    METAL = "metal_packaging"
    GARDEN = "garden_waste"
    FOUR_COMPARTMENT_1 = "four_compartment_bin_1"
    FOUR_COMPARTMENT_2 = "four_compartment_bin_2"
    SLUDGE = "sludge"
    GREASE = "grease"
    LATRINE = "latrine"
    OTHER = "other"


class EventKind(StrEnum):
    """What happens on a date in the schedule. Vivab only lists emptyings."""

    EMPTYING = "emptying"
    DELIVERY = "delivery"
    TAKEBACK = "takeback"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Address:
    """A building in the customer portal of a municipality."""

    municipality: str
    building_id: str
    street: str
    city: str

    @property
    def unique_id(self) -> str:
        """Return an ID that stays the same however Vivab writes the address."""
        return f"{self.municipality}_{self.building_id}"

    @property
    def city_name(self) -> str:
        """Return the town in normal case. Vivab mostly writes it in capitals."""
        return self.city.title() if self.city.isupper() else self.city

    @property
    def title(self) -> str:
        """Return the address on one line, like Storgatan 1, Varberg."""
        return f"{self.street}, {self.city_name}"


@dataclass(frozen=True, slots=True)
class Pickup:
    """One date, or week, in the schedule of a container.

    Sludge is emptied on some day within a week, so every pickup has an end. The end is exclusive, like an all-day event.
    """

    uid: str
    start: date
    end: date
    job: str
    kind: EventKind = EventKind.EMPTYING
    extra: bool = False
    weeks: str | None = None
    # Worked out from the frequency, not published by Vivab yet.
    preliminary: bool = False

    @property
    def last_day(self) -> date:
        """Return the last day of the pickup."""
        return self.end - timedelta(days=1)

    @property
    def is_window(self) -> bool:
        """Return True when the pickup happens some day within a window."""
        return (self.end - self.start).days > 1

    def is_upcoming(self, today: date) -> bool:
        """Return True until the last day of the pickup has passed."""
        return self.end > today


@dataclass(frozen=True, slots=True)
class Container:
    """A container, tank or sack that Vivab empties."""

    id: str
    content_type: str
    container_type: str
    description: str = ""
    frequency: str | None = None
    per_year: int | None = None
    pickups: tuple[Pickup, ...] = ()
    waste: Waste = field(init=False)
    picture: str = field(init=False)
    liters: int | None = field(init=False)
    cubic_meters: float | None = field(init=False)

    def __post_init__(self) -> None:
        """Classify the container from the text of Vivab."""
        waste = classify_waste(
            self.content_type, self.container_type, self.description, self.per_year
        )
        liters, cubic_meters = parse_volume(self.container_type)
        object.__setattr__(self, "waste", waste)
        object.__setattr__(self, "liters", liters)
        object.__setattr__(self, "cubic_meters", cubic_meters)
        object.__setattr__(
            self, "picture", pick_picture(waste, self.container_type, liters)
        )

    @property
    def volume(self) -> str | None:
        """Return the volume like 140 l or 5 m³."""
        if self.liters is not None:
            return f"{self.liters} l"
        if self.cubic_meters is not None:
            return f"{self.cubic_meters:g} m³"
        return None

    def upcoming(self, today: date) -> list[Pickup]:
        """Return every pickup that hasn't passed, including other jobs."""
        return [pickup for pickup in self.pickups if pickup.is_upcoming(today)]

    def upcoming_emptyings(self, today: date) -> list[Pickup]:
        """Return the emptyings that haven't passed."""
        return [
            pickup
            for pickup in self.upcoming(today)
            if pickup.kind is EventKind.EMPTYING
        ]

    def next_emptying(self, today: date) -> Pickup | None:
        """Return the next emptying, or the one going on in a window."""
        return next(iter(self.upcoming_emptyings(today)), None)


# The drawings in frontend/images, one for each kind of container.
PICTURES = frozenset(
    {
        "bin-brown",
        "bin-green",
        "bin-green-black-lid",
        "bin-grey",
        "closed-tank",
        "container-660",
        "fni-food-residual",
        "fni-glass",
        "fni-glass-metal",
        "fni-paper-plastic",
        "four-compartment-1",
        "four-compartment-2",
        "garden-bin",
        "grease-trap",
        "latrine",
        "metal-box",
        "phosphorus-trap",
        "sack",
        "septic-tank",
        "treatment-plant",
    }
)


def _words(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _four_compartment(text: str, per_year: int | None) -> Waste | None:
    """Return which bin of Närsortering a text is about, if any.

    Bin 1 is emptied every other week and bin 2 every fourth, which tells them
    apart when the text has no number.
    """
    if match := re.search(
        r"(?:fyrfack\w*|kärl|närsortering)\s*(?:nr\.?|nummer)?\s*([12])\b(?!\s*st\b)",
        text,
    ):
        first = match.group(1) == "1"
    elif re.search(r"fyrfack|närsort", text) and per_year:
        first = per_year > 17
    else:
        return None
    return Waste.FOUR_COMPARTMENT_1 if first else Waste.FOUR_COMPARTMENT_2


def classify_waste(
    content_type: str,
    container_type: str = "",
    description: str = "",
    per_year: int | None = None,
) -> Waste:
    """Return what a container holds, from the texts of Vivab."""
    content = _words(content_type)
    container = _words(container_type)

    everything = " | ".join((content, container, _words(description)))
    if (waste := _four_compartment(everything, per_year)) is not None:
        return waste
    if "slam" in content or re.search(r"\b(tank|slamavskiljare|minirening)", container):
        return Waste.SLUDGE
    if "fett" in content or "fettavskiljare" in container:
        return Waste.GREASE
    if "latrin" in content or "latrin" in container:
        return Waste.LATRINE
    if "trädgård" in content or "trädgård" in container:
        return Waste.GARDEN
    if "mat" in content and "rest" in content:
        return Waste.FOOD_AND_RESIDUAL
    glass = "glas" in content or "färgat" in content
    if glass and "metall" in content:
        return Waste.GLASS_AND_METAL
    if glass:
        return Waste.GLASS
    if "metall" in content:
        return Waste.METAL
    if "papper" in content or "plast" in content or "förpackning" in content:
        return Waste.PAPER_AND_PLASTIC
    if content.startswith("mat"):
        return Waste.FOOD
    if "rest" in content or "hushåll" in content or "osorterat" in content:
        return Waste.RESIDUAL
    return Waste.OTHER


def parse_volume(container_type: str) -> tuple[int | None, float | None]:
    """Return the volume in liters or cubic meters, like 140 or 5.0."""
    text = _words(container_type)
    if match := re.search(r"(\d+)\s*(?:liter|l)\b", text):
        return int(match.group(1)), None
    if match := re.search(r"(\d+(?:[.,]\d+)?)\s*(?:kbm|m3|m³)", text):
        return None, float(match.group(1).replace(",", "."))
    return None, None


def _bin_picture(container: str, liters: int | None, default: str) -> str:
    if liters is not None and liters >= 500:
        return "container-660"
    if "svart lock" in container:
        return "bin-green-black-lid"
    if "brun" in container or re.search(r"\bmat\b", container):
        return "bin-brown"
    if "grön" in container:
        return "bin-green"
    if "grå" in container or "svart" in container:
        return "bin-grey"
    return default


def pick_picture(waste: Waste, container_type: str, liters: int | None = None) -> str:
    """Return the name of the picture that looks most like the container."""
    container = _words(container_type)
    if "sopmaja" in container or "säck" in container:
        return "sack"
    match waste:
        case Waste.SLUDGE:
            if "minirening" in container:
                return "treatment-plant"
            if "fosfor" in container:
                return "phosphorus-trap"
            if "tank" in container:
                return "closed-tank"
            return "septic-tank"
        case Waste.GREASE:
            return "grease-trap"
        case Waste.LATRINE:
            return "latrine"
        case Waste.GARDEN:
            return "garden-bin"
        case Waste.FOOD_AND_RESIDUAL:
            return "fni-food-residual"
        case Waste.PAPER_AND_PLASTIC:
            return "fni-paper-plastic"
        case Waste.GLASS_AND_METAL:
            return "fni-glass-metal"
        case Waste.GLASS:
            return "fni-glass"
        case Waste.METAL:
            return "metal-box"
        case Waste.FOUR_COMPARTMENT_1:
            return "four-compartment-1"
        case Waste.FOUR_COMPARTMENT_2:
            return "four-compartment-2"
        case Waste.FOOD:
            return _bin_picture(container, liters, "bin-brown")
        case Waste.RESIDUAL:
            return _bin_picture(container, liters, "bin-green")
    return _bin_picture(container, liters, "bin-grey")
