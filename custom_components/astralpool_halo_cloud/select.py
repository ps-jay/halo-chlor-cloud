"""Select platform for the Halo Chlor Cloud integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HaloCloudCoordinator
from .entity import HaloCloudEntity
from .pychlorinator_cloud.light_colours import available_light_colours
from .pychlorinator_cloud.websocket_client import STATE_CMD_ID


@dataclass(frozen=True, kw_only=True)
class HaloSelectEntityDescription(SelectEntityDescription):
    """Describes a Halo Cloud select entity."""

    entity_category: EntityCategory | None = None
    value_fn: Callable[[Any], str | None] | None = None
    command_fn: Callable[[Any, str], Awaitable[None]] | None = None
    is_supported_fn: Callable[[Any], bool] | None = None


MODE_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="mode_select",
    name="System Mode",
)

PUMP_SPEED_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="pump_speed_select",
    name="Manual Pump Speed",
)

POOL_SPA_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="pool_spa_select",
    name="Pool/Spa",
)

LIGHT_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="light_mode_select",
    name="Light Mode",
    options=["Off", "On", "Auto"],
    value_fn=lambda data: data.light_mode,
    command_fn=lambda client, option: client.set_light_mode(option),
)


LIGHT_COLOUR_SELECT_DESCRIPTION = HaloSelectEntityDescription(
    key="light_colour_select",
    name="Light Colour",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Halo Chlor Cloud select entities."""
    coordinator: HaloCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            HaloModeSelect(coordinator),
            HaloPumpSpeedSelect(coordinator),
            HaloPoolSpaSelect(coordinator),
            HaloActionSelect(coordinator, LIGHT_SELECT_DESCRIPTION),
            HaloLightColourSelect(coordinator),
            HaloConnectionPauseSelect(coordinator),
        ]
    )


class HaloModeSelect(HaloCloudEntity, SelectEntity):
    """Representation of the Halo system mode selector."""

    _attr_options = ["Off", "Auto", "On"]

    @property
    def available(self) -> bool:
        """Only allow control while the cloud session is actively connected."""
        data = self.coordinator.data
        return super().available and self.coordinator.controls_available and data is not None and data.mode in self._attr_options

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the mode selector."""
        super().__init__(coordinator, MODE_SELECT_DESCRIPTION)

    @property
    def current_option(self) -> str | None:
        """Return the current selected mode."""
        data = self.coordinator.data
        if data is None or data.mode is None:
            return None

        if data.mode in self._attr_options:
            return data.mode

        # Fallback for any unexpected mode value
        return None

    async def async_select_option(self, option: str) -> None:
        """Set the selected system mode."""
        if option not in self._attr_options:
            raise ValueError(f"Invalid option: {option}")
        async with self.coordinator.async_session() as client:
            if option == "Off":
                await client.set_mode_off()
            elif option == "Auto":
                await client.set_mode_auto()
            else:
                await client.set_mode_manual()


class HaloPoolSpaSelect(HaloCloudEntity, SelectEntity):
    """Switch between pool and spa.

    The controller does this itself, and moves whatever valves it is wired to. The state comes
    back in the controller's main state packet, which is the same flag the Spa Selected sensor
    reads, so this shows what the controller reports rather than what was last asked for.

    In the vendor app pool/spa is only the user's to change while the system mode is On; in
    Auto the controller chooses. So changes are refused in any other mode, while the current
    value stays visible.
    """

    _attr_options = ["Pool", "Spa"]

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the pool/spa selector."""
        super().__init__(coordinator, POOL_SPA_SELECT_DESCRIPTION)

    def _state_seen(self) -> bool:
        """Whether the controller has reported its state at all.

        The spa flag defaults to False, so without this the select would claim "Pool" before the
        controller had said anything.
        """
        data = self.coordinator.data
        return data is not None and STATE_CMD_ID in data.cmd_last_seen

    @property
    def available(self) -> bool:
        """Only allow control while a session can be used, and once the state is known."""
        return super().available and self.coordinator.controls_available and self._state_seen()

    @property
    def current_option(self) -> str | None:
        """Return what the controller reports: Spa or Pool."""
        if not self._state_seen():
            return None
        return "Spa" if self.coordinator.data.spa_selection else "Pool"

    async def async_select_option(self, option: str) -> None:
        """Ask the controller to switch to the pool or the spa."""
        if option not in self._attr_options:
            raise ValueError(f"Invalid option: {option}")
        mode = self.coordinator.data.mode if self.coordinator.data is not None else None
        if mode != "On":
            raise HomeAssistantError(
                f"Pool/Spa can only be changed while the system mode is On (it is {mode}); in Auto the controller chooses."
            )
        async with self.coordinator.async_session() as client:
            if option == "Pool":
                await client.select_pool()
            else:
                await client.select_spa()


class HaloPumpSpeedSelect(HaloCloudEntity, SelectEntity):
    """Representation of the Halo manual pump speed selector.

    "Off" is the system mode Off, as on the touchscreen, which shows no pump speed while the system
    is off. Choosing it does what the System Mode select's Off does. Choosing a speed puts the
    system in On at that speed, as before.
    """

    _SPEEDS = ("Low", "Medium", "High")
    _attr_options = ["Off", *_SPEEDS]

    @property
    def available(self) -> bool:
        """Only allow control while a command can be sent.

        Whether the speed is known is a question for the state, not for availability. The one
        reliable way the client learns the manual speed is a speed written through it (the
        controller's own reports of it, 0x0324, did not follow writes in testing), so after a
        restart it is unknown until one is written, and with no timer profile running the live
        speed is unknown too. The select then reads "unknown" and still takes a choice, which is
        when someone most wants to set a speed.
        """
        return super().available and self.coordinator.controls_available

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the pump-speed selector."""
        super().__init__(coordinator, PUMP_SPEED_SELECT_DESCRIPTION)

    @property
    def current_option(self) -> str | None:
        """Return Off, or the manual pump speed, or None when neither applies.

        With the system Off, it is Off. In Auto the pump runs at whatever AI mode or the timer
        picks, which none of the options describe, so it is unknown.

        In On mode the pump runs at the manual speed, and the controller reports the speed it is
        running (0x00CA) straight after every write and mode change. The recorded speed (the last one
        written through the client) does not always follow: it stayed Low for minutes while the pump
        ran on High. So while the pump is running in On, show the live speed, and otherwise the
        recorded speed, which is the best we have.
        """
        data = self.coordinator.data
        if data is None:
            return None
        if data.mode == "Off":
            return "Off"
        if data.mode != "On":
            return None
        if data.pump_is_operating and data.current_operating_speed in self._SPEEDS:
            return data.current_operating_speed
        if data.pump_speed in self._SPEEDS:
            return data.pump_speed
        return None

    async def async_select_option(self, option: str) -> None:
        """Turn the system off, or set the manual pump speed."""
        if option not in self._attr_options:
            raise ValueError(f"Invalid option: {option}")
        async with self.coordinator.async_session() as client:
            if option == "Off":
                await client.set_mode_off()
            elif option == "Low":
                await client.set_pump_speed_low()
            elif option == "Medium":
                await client.set_pump_speed_medium()
            else:
                await client.set_pump_speed_high()


class HaloActionSelect(HaloCloudEntity, SelectEntity):
    """Generic app-style action select for controls with discrete states."""

    entity_description: HaloSelectEntityDescription

    @property
    def available(self) -> bool:
        """Only allow control while the cloud session is actively connected."""
        data = self.coordinator.data
        supported = data is not None and (self.entity_description.is_supported_fn is None or self.entity_description.is_supported_fn(data))
        return super().available and self.coordinator.controls_available and supported

    def __init__(self, coordinator: HaloCloudCoordinator, description: HaloSelectEntityDescription) -> None:
        super().__init__(coordinator, description)
        self._attr_options = list(description.options or [])

    @property
    def current_option(self) -> str | None:
        data = self.coordinator.data
        if data is None or self.entity_description.value_fn is None:
            return None
        value = self.entity_description.value_fn(data)
        if value in self._attr_options:
            return value
        return None

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise ValueError(f"Invalid option: {option}")
        if self.entity_description.command_fn is None:
            raise HomeAssistantError("This control is not configured")
        async with self.coordinator.async_session() as client:
            await self.entity_description.command_fn(client, option)


class HaloLightColourSelect(HaloCloudEntity, SelectEntity):
    """Choose the pool light's colour or effect.

    The names on offer depend on the light model the controller reports, so there are none until
    it has. An SLX/FLX reports a colour with the number it is set with, so the current colour is
    read straight from that, including after a restart or a change in the vendor app. For any
    other model the numbering is unchecked, so the current colour is shown only once it matches a
    colour set from here, and otherwise reads unknown. `controller_colour_code` carries the
    controller's own number either way.
    """

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        """Initialise the colour selector."""
        super().__init__(coordinator, LIGHT_COLOUR_SELECT_DESCRIPTION)

    @property
    def options(self) -> list[str]:
        """The colours and effects this controller's light model has."""
        data = self.coordinator.data
        return available_light_colours(data.lighting_model) if data is not None else []

    @property
    def available(self) -> bool:
        """Only offer colours once the light model is known, and for a light that has them."""
        data = self.coordinator.data
        return (
            super().available
            and self.coordinator.controls_available
            and bool(self.options)
            and data is not None
            and data.zone1_is_multicolour is not False
        )

    @property
    def current_option(self) -> str | None:
        """Return the colour, if it is one that was set from here."""
        data = self.coordinator.data
        if data is None or data.light_zone1_colour not in self.options:
            return None
        return data.light_zone1_colour

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the controller's own colour byte, which is not the byte used to set a colour."""
        data = self.coordinator.data
        raw = data.light_zone_colours_raw if data is not None else None
        return {"controller_colour_code": raw[0]} if raw else {}

    async def async_select_option(self, option: str) -> None:
        """Set the light's colour or effect."""
        if option not in self.options:
            raise ValueError(f"Invalid option: {option}")
        async with self.coordinator.async_session() as client:
            await client.set_light_colour(option)


_PAUSE_MINUTES = {
    "5 minutes": 5,
    "10 minutes": 10,
    "30 minutes": 30,
    "1 hour": 60,
    "2 hours": 120,
}

# Idle indicator option for the Connection Hold select. Shown as the
# `current_option` when no pause is active so HA renders a stable label
# instead of `unknown`. Selecting this option is a no-op (treated like
# "Resume connection" — a safe idempotent action).
_PAUSE_IDLE_OPTION = "Connected"

_PAUSE_OPTIONS = [_PAUSE_IDLE_OPTION, "Resume connection", *_PAUSE_MINUTES]


class HaloConnectionPauseSelect(HaloCloudEntity, SelectEntity):
    """Select to pause the cloud connection so the vendor app can connect."""

    _attr_options = _PAUSE_OPTIONS

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        super().__init__(
            coordinator,
            HaloSelectEntityDescription(
                key="connection_pause_select",
                name="Connection Hold",
                entity_category=EntityCategory.CONFIG,
            ),
        )

    @property
    def available(self) -> bool:
        """Always available — works whether connected or paused."""
        return True

    @property
    def current_option(self) -> str | None:
        """Return a stable label so HA never renders ``unknown`` for this select.

        While paused: ``Resume connection`` (so the user's next click resumes).
        While idle:   ``Connected`` (cosmetic; selecting it is a no-op).
        """
        if self.coordinator.is_connection_paused:
            return "Resume connection"
        return _PAUSE_IDLE_OPTION

    async def async_select_option(self, option: str) -> None:
        """Pause or resume the cloud connection."""
        if option in (_PAUSE_IDLE_OPTION, "Resume connection"):
            # Idempotent resume — if not paused this is a no-op; if paused it
            # cancels the hold cleanly.
            if self.coordinator.is_connection_paused:
                await self.coordinator.async_resume_connection()
            return
        minutes = _PAUSE_MINUTES.get(option)
        if minutes is None:
            raise ValueError(f"Invalid option: {option}")
        await self.coordinator.async_pause_connection(minutes)
