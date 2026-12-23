"""Keep the schedule of one address up to date."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import VivabClient, VivabError
from .const import (
    CONF_BUILDING_ID,
    CONF_CITY,
    CONF_MUNICIPALITY,
    CONF_STREET,
    DOMAIN,
    LOGGER,
    SCHEDULE_URL,
    UPDATE_INTERVAL,
)
from .models import Address, Container
from .parser import add_preliminary, keep_todays_pickups, merge_schedule

type VivabConfigEntry = ConfigEntry[VivabCoordinator]

# A site that lists nothing once may be having a bad morning. Twice in a row
# means the address is gone, so ask the user to check it.
EMPTY_UPDATES_BEFORE_ISSUE = 2


@dataclass(frozen=True, slots=True)
class ScheduleChange:
    """A change that Vivab made to the schedule since the last update."""

    kind: str
    container: Container
    added: tuple[date, ...] = field(default=())
    removed: tuple[date, ...] = field(default=())


def address_from_entry(entry: ConfigEntry) -> Address:
    """Return the address a config entry was set up for."""
    return Address(
        municipality=entry.data[CONF_MUNICIPALITY],
        building_id=entry.data[CONF_BUILDING_ID],
        street=entry.data[CONF_STREET],
        city=entry.data[CONF_CITY],
    )


def _published(container: Container, today: date) -> set[date]:
    """Return the coming dates from Vivab, without the preliminary ones."""
    return {
        pickup.start
        for pickup in container.upcoming_emptyings(today)
        if not pickup.preliminary
    }


def schedule_changes(
    old: dict[str, Container], new: dict[str, Container], today: date
) -> list[ScheduleChange]:
    """Return what changed between two schedules.

    New dates come at the end as time goes by. Those are not changes, so only dates up to the last one that was known
    before count. Dates that have passed don't count either.
    """
    changes: list[ScheduleChange] = []
    for container_id, container in new.items():
        if (before := old.get(container_id)) is None:
            changes.append(ScheduleChange("container_added", container))
            continue
        known = _published(before, today)
        current = _published(container, today)
        horizon = max(known, default=None)
        added = tuple(
            sorted(
                day for day in current - known if horizon is not None and day <= horizon
            )
        )
        removed = tuple(sorted(day for day in known - current if day > today))
        if added or removed:
            changes.append(
                ScheduleChange(
                    "schedule_changed", container, added=added, removed=removed
                )
            )
    changes.extend(
        ScheduleChange("container_removed", container)
        for container_id, container in old.items()
        if container_id not in new
    )
    return changes


class VivabCoordinator(DataUpdateCoordinator[dict[str, Container]]):
    """Fetch the containers of an address, and their schedules."""

    config_entry: VivabConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: VivabConfigEntry, client: VivabClient
    ) -> None:
        """Initialize the coordinator for one address."""
        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
            config_entry=entry,
        )
        self.client = client
        self.address = address_from_entry(entry)
        self.changes: list[ScheduleChange] = []
        # Counts the updates that read the site, so a change is told only once.
        self.generation = 0
        self._empty_updates = 0
        # The PDF with the coming dates is read once a day, or when a next
        # pickup has changed.
        self._full_schedule: dict[str, list[date]] = {}
        self._full_schedule_key: object = None

    @property
    def issue_id(self) -> str:
        """Return the ID of the repair issue about this address."""
        return f"no_containers_{self.config_entry.entry_id}"

    async def _async_update_data(self) -> dict[str, Container]:
        """Read the schedule from vivab.se."""
        today = dt_util.now().date()
        try:
            containers = await self.client.async_containers(self.address, today)
        except VivabError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err

        if not containers:
            self._empty_updates += 1
            if self._empty_updates >= EMPTY_UPDATES_BEFORE_ISSUE:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    self.issue_id,
                    is_fixable=False,
                    learn_more_url=SCHEDULE_URL,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="no_containers",
                    translation_placeholders={"address": self.address.title},
                )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_containers",
                translation_placeholders={"address": self.address.title},
            )

        self._empty_updates = 0
        ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
        key = (today, tuple((item.id, item.pickups) for item in containers))
        if key != self._full_schedule_key:
            schedule = await self.client.async_full_schedule(self.address)
            if schedule:
                self._full_schedule = schedule
                self._full_schedule_key = key
        containers = merge_schedule(containers, self._full_schedule, today)
        containers = add_preliminary(containers, today)
        data = {container.id: container for container in containers}
        if self.data:
            data = keep_todays_pickups(self.data, data, today)
        self.changes = schedule_changes(self.data, data, today) if self.data else []
        for change in self.changes:
            LOGGER.debug("Schedule of %s: %s", self.address.title, change)
        self.generation += 1
        return data

    @callback
    def async_new_day(self, now: datetime | None = None) -> None:
        """Let the entities count the days again, without asking the site."""
        self.async_update_listeners()
