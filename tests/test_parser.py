"""Tests of reading the answers of the portal."""

from datetime import date

import pytest
from vivab.models import Waste, classify_waste
from vivab.parser import (
    add_preliminary,
    keep_todays_pickups,
    merge_schedule,
    normalize_query,
    parse_buildings,
    parse_pdf_text,
    parse_schedule,
    parse_when,
    spellings,
)

TODAY = date(2026, 12, 23)


def service(**changes):
    """Return a service the way the portal writes it."""
    return {
        "NextWastePickup": "2026-12-23",
        "WastePickupsPerYear": 26,
        "WasteType": "Hushåll",
        "WastePickupFrequency": "Torsdag jämn vecka ",
        "BinType": {
            "Code": "Kärl190L",
            "Size": 190.00,
            "Unit": "L",
            "ContainerType": "Kärl",
        },
        "NumberOfBins": 1.00,
        "IsActive": True,
        "ID": 1001,
        "Description": "Villa",
        "StopDate": "/Date(-62135596800000)/",
    } | changes


def parse(*services):
    """Return the containers of an answer."""
    return parse_schedule({"RhServices": list(services)}, TODAY)


def test_buildings():
    """The street, town and number are read, also with odd ones between."""
    body = {
        "Succeeded": True,
        "Buildings": [
            "Östra Långgatan 5, VARBERG (17510101)",
            "Östra Långgatan 52 A, Varberg (90131303)",
            "Gården (12)",
            "nonsense",
        ],
    }
    found = parse_buildings(body, "varberg")
    assert [(a.street, a.city_name, a.building_id) for a in found] == [
        ("Östra Långgatan 5", "Varberg", "17510101"),
        ("Östra Långgatan 52 A", "Varberg", "90131303"),
        ("Gården", "Varberg", "12"),
    ]
    assert parse_buildings({"Succeeded": False, "Buildings": None}, "varberg") == []


def test_query():
    """The town is split off, and a house letter is tried both ways."""
    assert normalize_query(" Storgatan  1a, 432 41 Varberg") == (
        "Storgatan 1a",
        "Varberg",
    )
    assert spellings("Storgatan 1a") == ["Storgatan 1a", "Storgatan 1 a"]
    assert spellings("Storgatan 1") == ["Storgatan 1"]


def test_container():
    """A bin gets its waste, volume and next date."""
    (item,) = parse(service())
    assert item.id == "1001"
    assert item.content_type == "Hushållsavfall"
    assert item.container_type == "Kärl 190 l"
    assert item.waste is Waste.RESIDUAL
    assert item.liters == 190
    assert item.frequency == "Torsdag jämn vecka"
    assert item.next_emptying(TODAY).start == TODAY


def test_container_without_size():
    """Falkenberg can have the size only in the code."""
    (item,) = parse(
        service(
            WasteType="Mat",
            BinType={"Code": "K140", "Size": 0, "Unit": None, "ContainerType": "Kärl"},
            NumberOfBins=2.0,
        )
    )
    assert item.container_type == "2 st Kärl 140 l"
    assert item.waste is Waste.FOOD
    assert item.picture == "bin-brown"


def test_ended_services_are_left_out():
    """A service that has stopped is not a container."""
    assert parse(service(IsActive=False)) == []
    assert parse(service(StopDate="/Date(1695852000000)/")) == []


@pytest.mark.parametrize(
    ("text", "start", "days"),
    [
        ("2027-01-04", date(2027, 1, 4), 1),
        ("v18 Maj 2027", date(2027, 5, 3), 7),
        ("v53 Dec 2026", date(2026, 12, 28), 7),
        ("v53 Jan 2027", date(2026, 12, 28), 7),
        ("Vecka 27", date(2027, 7, 5), 7),
        ("Maj 2027", date(2027, 5, 1), 31),
        ("Dec 2027", date(2027, 12, 1), 31),
    ],
)
def test_when(text, start, days):
    """Dates, weeks and months are all understood."""
    first, end, _ = parse_when(text, TODAY)
    assert first == start
    assert (end - first).days == days


@pytest.mark.parametrize("text", ["", "0001-01-01", "Torsdag varje vecka", "v 14-39"])
def test_when_unknown(text):
    """Anything else is no date, rather than a wrong one."""
    assert parse_when(text, TODAY) is None


@pytest.mark.parametrize(
    ("texts", "waste"),
    [
        (("Hushåll", "Fyrfackskärl 370 l", "Närsortering kärl 1"), "1"),
        (("Kärl 2", "Kärl 370 l", ""), "2"),
        (("Fyrfack 1", "Kärl 370 l", ""), "1"),
        (("Närsortering", "Kärl 370 l", "", 26), "1"),
        (("Närsortering", "Kärl 370 l", "", 13), "2"),
    ],
)
def test_four_compartments(texts, waste):
    """The bins of Närsortering are told apart."""
    assert classify_waste(*texts).value == f"four_compartment_bin_{waste}"


@pytest.mark.parametrize("size", ["140 l", "190 l", "240 l", "1000 l"])
def test_ordinary_bin_is_not_four_compartments(size):
    """The size of a bin is not its number."""
    assert classify_waste("Hushåll", f"Kärl {size}", "Villa 1 kärl") is Waste.RESIDUAL


def test_pdf_and_merge():
    """The dates of the PDF are added, but never replace the next pickup."""
    schedule = parse_pdf_text(
        [
            "Utskriven 23 dec 2026\nHushåll\nTjänst: 1001\n"
            "tor 24 dec 2026\ntor 7 jan 2027\ntor 21 jan 2027",
            "Slam\nTjänst: 1002\nmån 3 maj 2027",
        ]
    )
    assert schedule["1001"] == [
        date(2026, 12, 24),
        date(2027, 1, 7),
        date(2027, 1, 21),
    ]
    (item,) = merge_schedule(parse(service()), schedule, TODAY)
    # The portal moved the 24th to the 23rd, and that one counts.
    assert [p.start for p in item.pickups] == [
        date(2026, 12, 23),
        date(2027, 1, 7),
        date(2027, 1, 21),
    ]


def test_pdf_that_disagrees_is_ignored():
    """Dates far from the next pickup of the portal are not trusted."""
    containers = parse(service())
    assert merge_schedule(containers, {"1001": [date(2027, 6, 1)]}, TODAY) == containers


def test_todays_pickup_stays():
    """The pickup of today is kept when the portal moves on during the day."""
    old = {"1001": parse(service())[0]}
    new = {"1001": parse(service(NextWastePickup="2027-01-07"))[0]}
    kept = keep_todays_pickups(old, new, TODAY)["1001"]
    assert [p.start for p in kept.pickups] == [TODAY, date(2027, 1, 7)]


def test_pdf_with_services_on_one_page():
    """The PDF of Vivab has all services on the same page."""
    text = (
        "Hämtschema - ordinarie hämtningsdag.\nFyrfack 1\nTjänst:  2001\n"
        "lör 26 dec 2026\nFyrfack 2\nTjänst:  2002\nlör 26 dec 2026\n"
        "Hushåll\nTjänst:\n1001\nlör 26 dec 2026\nfre 15 jan 2027"
    )
    assert parse_pdf_text([text]) == {
        "2001": [date(2026, 12, 26)],
        "2002": [date(2026, 12, 26)],
        "1001": [date(2026, 12, 26), date(2027, 1, 15)],
    }


def test_preliminary_dates():
    """Week 53 is skipped, so the next even week is three weeks later."""
    containers = parse(
        service(NextWastePickup="2026-12-26", WastePickupFrequency="Fredag jämn vecka ")
    )
    (item,) = add_preliminary(containers, TODAY)
    assert [(p.start, p.preliminary) for p in item.pickups][:4] == [
        (date(2026, 12, 26), False),
        (date(2027, 1, 15), True),
        (date(2027, 1, 29), True),
        (date(2027, 2, 12), True),
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"WastePickupsPerYear": 13},
        {"WastePickupFrequency": "Fredag var fjärde vecka"},
        {"NextWastePickup": ""},
        {"NextWastePickup": "v40 Okt 2027", "WastePickupFrequency": "Vecka 40"},
    ],
)
def test_no_preliminary_dates(changes):
    """Nothing is worked out when the schedule is not plain."""
    containers = parse(service(**changes))
    assert add_preliminary(containers, TODAY) == containers
