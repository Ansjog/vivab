"""Read the answers of the Vivab customer portal.

The portal is an installation of EDP Future. This module only turns its
answers into models. It needs neither Home Assistant nor a network.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
import re
from typing import Any

from .models import Address, Container, Pickup

MONTHS = {
    name: number
    for number, name in enumerate(
        "jan feb mar apr maj jun jul aug sep okt nov dec".split(), start=1
    )
}
_MONTH = "|".join(MONTHS)

# What the portal calls the waste, in words that people use.
CONTENT_NAMES = {"mat": "Matavfall", "hushåll": "Hushållsavfall", "slam": "Slam"}

# A date in the schedule and the next date can differ this much when a holiday
# moved the pickup in only one of them. It must stay below the shortest gap
# between two real pickups.
HOLIDAY_SHIFT = timedelta(days=2)

_BUILDING = re.compile(
    r"^(?P<street>.+?)(?:,\s*(?P<city>[^,()]+?))?\s*\((?P<id>[^()]+)\)\s*$"
)
# A service, or a date. The weekday is required, so the day the PDF was made is
# not read as a pickup.
_PDF_PART = re.compile(
    r"Tj[äa]nst:\s*(?P<service>\d+)"
    r"|\b(?:mån|tis|ons|tor|fre|lör|sön)[a-zåäö]*\.?\s+"
    rf"(?P<day>\d{{1,2}})\s+(?P<month>{_MONTH})[a-z]*\.?\s+(?P<year>\d{{4}})",
    re.IGNORECASE,
)

WEEKDAYS = ["måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag"]
_FREQUENCY = re.compile(
    rf"(?P<weekday>{'|'.join(WEEKDAYS)}) (?P<weeks>varje|jämn|udda) vecka",
    re.IGNORECASE,
)
# How far ahead the dates that Vivab has not published yet are worked out.
PROJECTION = timedelta(weeks=12)


def normalize_query(query: str) -> tuple[str, str]:
    """Split what someone typed into a street and a town.

    The portal finds nothing when a town follows the street, so
    "Storgatan 1a, 432 41 Varberg" becomes ("Storgatan 1a", "Varberg").
    """
    street, _, rest = query.partition(",")
    street = re.sub(r"\s+", " ", street).strip()
    city = re.sub(r"[\d\s]+", " ", rest).strip()
    return street, city


def spellings(street: str) -> list[str]:
    """Return the ways a street with a house letter can be written.

    The portal writes "52 A" at most addresses, but not at all of them.
    """
    match = re.fullmatch(r"(.*\d)\s*([A-Za-zÅÄÖåäö])", street)
    if match is None:
        return [street]
    number, letter = match.groups()
    return list(dict.fromkeys([street, f"{number} {letter}", f"{number}{letter}"]))


def street_key(street: str) -> str:
    """Return a street the same way however it was written."""
    return re.sub(r"\s+", "", street).casefold()


def parse_buildings(body: Any, municipality: str) -> list[Address]:
    """Return the addresses in the answer of a search."""
    buildings = body.get("Buildings") if isinstance(body, dict) else None
    addresses: list[Address] = []
    for text in buildings or []:
        if not isinstance(text, str) or (match := _BUILDING.match(text)) is None:
            continue
        addresses.append(
            Address(
                municipality=municipality,
                building_id=match["id"].strip(),
                street=re.sub(r"\s+", " ", match["street"]).strip(),
                city=(match["city"] or municipality.title()).strip(),
            )
        )
    return addresses


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def _number(value: Any) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _stopped(service: dict[str, Any], today: date) -> bool:
    """Return True for a service that has ended."""
    if service.get("IsActive") is False:
        return True
    match = re.search(r"Date\((-?\d+)", str(service.get("StopDate") or ""))
    # A date in the year 1 means that there is none.
    if match is None or (stamp := int(match.group(1))) <= 0:
        return False
    return datetime.fromtimestamp(stamp / 1000, UTC).date() < today


def _week(year: int, week: int) -> tuple[date, date] | None:
    try:
        start = date.fromisocalendar(year, week, 1)
    except ValueError:
        return None
    return start, start + timedelta(days=7)


def parse_when(text: str, today: date) -> tuple[date, date, str | None] | None:
    """Return the first day, the day after the last, and the week of a pickup.

    Bins have a date. Sludge has a week, like "v18 Maj 2027", or a month.
    """
    text = _text(text)
    if not text:
        return None
    if re.match(r"\d{4}-\d{2}-\d{2}", text):
        try:
            day = date.fromisoformat(text[:10])
        except ValueError:
            return None
        # The year 1 means that there is no date.
        return (day, day + timedelta(days=1), None) if day.year > 1 else None

    match = re.fullmatch(
        rf"v(?:ecka|\.)?\s*(\d{{1,2}})\s+({_MONTH})[a-z]*\.?\s+(\d{{4}})", text, re.I
    )
    if match:
        week, month = int(match[1]), MONTHS[match[2].lower()]
        year = int(match[3])
        # The first and last weeks can belong to the year on the other side.
        if week >= 52 and month == 1:
            year -= 1
        elif week == 1 and month == 12:
            year += 1
        window = _week(year, week)
        return (*window, f"v. {week} {year}") if window else None

    if match := re.fullmatch(r"v(?:ecka|\.)?\s*(\d{1,2})", text, re.I):
        week = int(match[1])
        this_year = today.isocalendar().year
        for year in (this_year, this_year + 1):
            window = _week(year, week)
            if window and window[1] > today:
                return (*window, f"v. {week} {year}")
        return None

    if match := re.fullmatch(rf"({_MONTH})[a-z]*\.?\s+(\d{{4}})", text, re.I):
        month, year = MONTHS[match[1].lower()], int(match[2])
        start = date(year, month, 1)
        end = date(year + month // 12, month % 12 + 1, 1)
        return start, end, None
    return None


def _container_type(service: dict[str, Any]) -> str:
    """Return the container in words, like "Kärl 140 l"."""
    bin_type = service.get("BinType") or {}
    name = _text(bin_type.get("ContainerType"))
    code = _text(bin_type.get("Code"))
    size = _number(bin_type.get("Size"))
    unit = _text(bin_type.get("Unit"))
    volume = ""
    if size > 0:
        unit = "l" if unit.casefold() in ("", "l", "liter") else unit
        volume = f"{size:g} {unit}"
    elif match := re.fullmatch(r"[A-Za-zÅÄÖåäö]+\s?(\d{2,4})\s?[Ll]?", code):
        # Some services leave the size out, but have it in a code like K140.
        volume = f"{match.group(1)} l"
    text = " ".join(part for part in (name, volume) if part) or code
    count = _number(service.get("NumberOfBins"))
    return f"{count:g} st {text}" if count > 1 and text else text


def _pickup(start: date, end: date, weeks: str | None) -> Pickup:
    return Pickup(uid=start.isoformat(), start=start, end=end, job="", weeks=weeks)


def parse_schedule(body: Any, today: date) -> list[Container]:
    """Return the containers in the answer, each with its next pickup."""
    services = body.get("RhServices") if isinstance(body, dict) else None
    containers: list[Container] = []
    for number, service in enumerate(services or []):
        if not isinstance(service, dict) or _stopped(service, today):
            continue
        waste_type = _text(service.get("WasteType"))
        frequency = _text(service.get("WastePickupFrequency"))
        when = parse_when(service.get("NextWastePickup") or "", today)
        if when is None:
            # Sludge can have its week as the frequency instead of a date.
            when = parse_when(frequency, today)
        per_year = int(_number(service.get("WastePickupsPerYear")))
        containers.append(
            Container(
                id=str(service.get("ID") or f"container_{number}"),
                content_type=CONTENT_NAMES.get(waste_type.casefold(), waste_type),
                container_type=_container_type(service),
                description=_text(service.get("Description")),
                frequency=frequency or None,
                per_year=per_year or None,
                pickups=(_pickup(*when),) if when else (),
            )
        )
    return containers


def parse_pdf_text(pages: Iterable[str]) -> dict[str, list[date]]:
    """Return the dates of every service in the text of the schedule PDF.

    The PDF lists the services one after the other, on the same page or not:
    the number of the service, and then its dates.
    """
    schedule: dict[str, set[date]] = {}
    current: str | None = None
    for match in _PDF_PART.finditer("\n".join(pages)):
        if match["service"]:
            current = match["service"]
        elif current is not None:
            try:
                found = date(
                    int(match["year"]),
                    MONTHS[match["month"].lower()],
                    int(match["day"]),
                )
            except ValueError:
                continue
            schedule.setdefault(current, set()).add(found)
    return {service: sorted(days) for service, days in schedule.items()}


def merge_schedule(
    containers: list[Container], schedule: dict[str, list[date]], today: date
) -> list[Container]:
    """Return the containers with the coming dates from the PDF added.

    The next pickup from the portal is always kept. Dates from the PDF are
    only trusted for a container when they agree with that one.
    """
    merged: list[Container] = []
    for container in containers:
        days = [day for day in schedule.get(container.id, []) if day >= today]
        upcoming = next(iter(container.pickups), None)
        if (
            upcoming is None
            or upcoming.is_window
            or not any(abs(day - upcoming.start) <= HOLIDAY_SHIFT for day in days)
        ):
            merged.append(container)
            continue
        extra = [day for day in days if abs(day - upcoming.start) > HOLIDAY_SHIFT]
        pickups = [upcoming] + [
            _pickup(day, day + timedelta(days=1), None) for day in extra
        ]
        pickups.sort(key=lambda pickup: pickup.start)
        merged.append(replace(container, pickups=tuple(pickups)))
    return merged


def add_preliminary(containers: list[Container], today: date) -> list[Container]:
    """Return the containers with the pickups Vivab has not published yet.

    They follow from the frequency, like "Fredag jämn vecka", and start after
    the last date from Vivab. Only bins that are emptied all year get them. A
    holiday can still move them, so they are marked as preliminary.
    """
    result: list[Container] = []
    for container in containers:
        match = _FREQUENCY.fullmatch(container.frequency or "")
        weekly = match is not None and match["weeks"].lower() == "varje"
        if (
            match is None
            or not container.pickups
            or container.pickups[-1].is_window
            or container.per_year != (52 if weekly else 26)
        ):
            result.append(container)
            continue
        last = container.pickups[-1].start
        weekday = WEEKDAYS.index(match["weekday"].lower())
        day = last + timedelta(days=(weekday - last.weekday()) % 7)
        extra: list[Pickup] = []
        while day <= today + PROJECTION:
            even = day.isocalendar().week % 2 == 0
            if day - last > HOLIDAY_SHIFT and (
                weekly or even == (match["weeks"].lower() == "jämn")
            ):
                extra.append(
                    replace(
                        _pickup(day, day + timedelta(days=1), None), preliminary=True
                    )
                )
            day += timedelta(days=7)
        result.append(replace(container, pickups=(*container.pickups, *extra)))
    return result


def keep_todays_pickups(
    old: dict[str, Container], new: dict[str, Container], today: date
) -> dict[str, Container]:
    """Return the new schedule, with the pickups of today still in it.

    The portal can move on to the next date during the day. The pickup of today
    should stay on the card and in the sensors until midnight.
    """
    result = dict(new)
    for container_id, container in new.items():
        before = old.get(container_id)
        if before is None or any(p.start <= today for p in container.pickups):
            continue
        kept = tuple(
            p for p in before.pickups if p.start == today and not p.preliminary
        )
        if kept:
            result[container_id] = replace(
                container, pickups=(*kept, *container.pickups)
            )
    return result
