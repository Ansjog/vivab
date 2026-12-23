"""Async client for the pickup schedule in the customer portal of Vivab.

The address search on vivab.se is a page of the portal, which needs no sign-in.
It is described in docs/API.md.
"""

from __future__ import annotations

import asyncio
from datetime import date
import io
from typing import Any

import aiohttp

from .const import LOGGER, PORTALS
from .models import Address, Container
from .parser import (
    parse_buildings,
    parse_pdf_text,
    parse_schedule,
    spellings,
    street_key,
)

TIMEOUT = aiohttp.ClientTimeout(total=30)


class VivabError(Exception):
    """Base error of the Vivab client."""


class VivabConnectionError(VivabError):
    """The portal could not be reached, or answered with an error."""


def _pdf_schedule(content: bytes) -> dict[str, list[date]]:
    """Read the PDF. This is slow, so it runs outside the event loop."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    return parse_pdf_text(page.extract_text() or "" for page in reader.pages)


class VivabClient:
    """Read the pickup schedule of a building."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the client with the session of Home Assistant."""
        self._session = session

    async def _json(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            async with self._session.request(
                method, url, timeout=TIMEOUT, **kwargs
            ) as resp:
                if resp.status >= 400:
                    raise VivabConnectionError(f"HTTP {resp.status}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise VivabConnectionError(f"Could not reach the portal: {err}") from err
        except ValueError as err:
            raise VivabConnectionError("Unexpected answer from the portal") from err

    async def _search_portal(self, municipality: str, street: str) -> list[Address]:
        """Search one municipality, with the house letter written both ways."""
        found: dict[str, Address] = {}
        for text in spellings(street):
            body = await self._json(
                "POST",
                f"{PORTALS[municipality]}/SearchAdress",
                data={"searchText": text},
            )
            for address in parse_buildings(body, municipality):
                found.setdefault(address.unique_id, address)
            if any(
                street_key(address.street) == street_key(street)
                for address in found.values()
            ):
                break
        return list(found.values())

    async def async_search(self, street: str) -> list[Address]:
        """Return the addresses in both municipalities that start with the text."""
        results = await asyncio.gather(
            *(self._search_portal(name, street) for name in PORTALS),
            return_exceptions=True,
        )
        addresses: list[Address] = []
        errors: list[VivabError] = []
        for result in results:
            if isinstance(result, VivabError):
                errors.append(result)
            elif isinstance(result, BaseException):
                raise result
            else:
                addresses.extend(result)
        # One portal may be down while the other one has the address.
        if errors and not addresses:
            raise errors[0]
        return addresses

    async def async_containers(self, address: Address, today: date) -> list[Container]:
        """Return the containers of an address, each with its next pickup."""
        body = await self._json(
            "GET",
            f"{PORTALS[address.municipality]}/GetWastePickupSchedule",
            # The portal reads the number between the brackets.
            params={"address": f"({address.building_id})"},
        )
        if not isinstance(body, dict) or "RhServices" not in body:
            raise VivabConnectionError("Unexpected answer from the portal")
        return parse_schedule(body, today)

    async def async_full_schedule(self, address: Address) -> dict[str, list[date]]:
        """Return the coming dates of every service, from the PDF of the portal.

        The portal only has them there. Returns nothing when it can't be read,
        and then the next pickup is still known.
        """
        try:
            async with self._session.request(
                "POST",
                f"{PORTALS[address.municipality]}/DownloadWastePickup",
                data={"searchAdress": f"({address.building_id})"},
                timeout=TIMEOUT,
            ) as resp:
                content = await resp.read()
                if resp.status >= 400 or not content.startswith(b"%PDF"):
                    LOGGER.debug("No PDF from the portal: HTTP %s", resp.status)
                    return {}
            schedule = await asyncio.to_thread(_pdf_schedule, content)
        except Exception as err:
            LOGGER.debug("Could not read the PDF with the schedule: %r", err)
            return {}
        if not schedule:
            LOGGER.debug("Found no dates in the PDF with the schedule")
        return schedule
