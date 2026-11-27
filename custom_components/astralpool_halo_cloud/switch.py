"""Switch platform for the AstralPool Halo Cloud integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONNECTION_MODE_ON_DEMAND, CONNECTION_MODE_PERSISTENT, DOMAIN
from .coordinator import HaloCloudCoordinator
from .entity import HaloCloudEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AstralPool Halo Cloud switch entities."""
    coordinator: HaloCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HaloStayConnectedSwitch(coordinator)])


class HaloStayConnectedSwitch(HaloCloudEntity, SwitchEntity):
    """Switch between a permanent cloud session and connect-on-demand.

    On: keep one cloud session open and reconnect if it drops. Live state
    but locks the vendor app out.
    Off: connect only to send a command or refresh state, then release the
    chlorinator so the vendor app can use it.
    """

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        super().__init__(
            coordinator,
            SwitchEntityDescription(
                key="stay_connected_switch",
                name="Stay Connected",
            ),
        )

    @property
    def available(self) -> bool:
        """Always available, like the connection hold select."""
        return True

    @property
    def icon(self) -> str:
        return "mdi:lan-connect" if self.is_on else "mdi:lan-disconnect"

    @property
    def is_on(self) -> bool:
        return not self.coordinator.is_on_demand

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_connection_mode(CONNECTION_MODE_PERSISTENT)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_connection_mode(CONNECTION_MODE_ON_DEMAND)
