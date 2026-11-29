"""Light platform for the Halo Chlor Cloud integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity, LightEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HaloCloudCoordinator
from .entity import HaloCloudEntity

POOL_LIGHT_DESCRIPTION = LightEntityDescription(
    key="pool_light",
    name="Pool Light",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Halo Chlor Cloud light entities."""
    coordinator: HaloCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HaloPoolLight(coordinator)])


class HaloPoolLight(HaloCloudEntity, LightEntity):
    """The pool light as a plain on/off light.

    The controller's light has three modes: Off, On and Auto (it follows the lighting timer).
    This entity only ever sets Off or On, so turning it on or off never hands the light back to
    the timer. Whether it is lit comes from the controller's own on/off report for the light, so
    in Auto it still shows what the light is doing, and the mode is in the `light_mode` attribute.
    The Light Mode select is the one to use to set Auto.
    """

    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the light."""
        super().__init__(coordinator, POOL_LIGHT_DESCRIPTION)

    @property
    def available(self) -> bool:
        """Only allow control while a session can be used, and once the light's state is known."""
        data = self.coordinator.data
        return super().available and self.coordinator.controls_available and data is not None and data.light_zone1_on is not None

    @property
    def is_on(self) -> bool | None:
        """Return whether the light is lit."""
        data = self.coordinator.data
        return data.light_zone1_on if data is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the controller's light mode (Off, On or Auto), which this entity never sets to Auto."""
        data = self.coordinator.data
        return {"light_mode": data.light_mode} if data is not None and data.light_mode else {}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the light's mode to On."""
        async with self.coordinator.async_session() as client:
            await client.set_light_mode("On")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Set the light's mode to Off."""
        async with self.coordinator.async_session() as client:
            await client.set_light_mode("Off")
