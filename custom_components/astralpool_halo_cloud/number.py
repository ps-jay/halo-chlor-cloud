"""Number platform for the AstralPool Halo Cloud integration."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_CONNECTION_PAUSE_MINUTES, CONF_TIME_DRIFT_THRESHOLD_MINUTES, DOMAIN
from .coordinator import HaloCloudCoordinator
from .entity import HaloCloudEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AstralPool Halo Cloud number entities."""
    coordinator: HaloCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            HaloCloudTimeDriftThresholdNumber(coordinator),
            HaloCloudConnectionPauseMinutesNumber(coordinator),
        ]
    )


class HaloCloudTimeDriftThresholdNumber(HaloCloudEntity, NumberEntity):
    """Editable diagnostic threshold for the time-drift binary sensor."""

    _attr_native_min_value = 1
    _attr_native_max_value = 120
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "min"
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:clock-edit-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        super().__init__(
            coordinator,
            NumberEntityDescription(
                key="time_drift_threshold",
                name="Time Drift Threshold",
            ),
        )

    @property
    def available(self) -> bool:
        """This is a local diagnostic setting, so it should remain editable offline."""
        return self.coordinator.data is not None

    @property
    def native_value(self) -> float:
        """Return the current configured threshold in minutes."""
        return float(self.coordinator._entry.options.get(CONF_TIME_DRIFT_THRESHOLD_MINUTES, 3))

    async def async_set_native_value(self, value: float) -> None:
        """Persist a new threshold in the config entry options."""
        new_value = int(value)
        self.hass.config_entries.async_update_entry(
            self.coordinator._entry,
            options={
                **self.coordinator._entry.options,
                CONF_TIME_DRIFT_THRESHOLD_MINUTES: new_value,
            },
        )
        self.coordinator.async_update_listeners()


class HaloCloudConnectionPauseMinutesNumber(HaloCloudEntity, NumberEntity):
    """Editable duration for temporarily releasing the cloud connection.

    A value of 0 pauses indefinitely until explicit resume.
    """

    _attr_native_min_value = 0
    _attr_native_max_value = 240
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "min"
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:timer-pause-outline"

    def __init__(self, coordinator: HaloCloudCoordinator) -> None:
        super().__init__(
            coordinator,
            NumberEntityDescription(
                key="connection_pause_minutes",
                name="Cloud Pause Duration",
                entity_category=EntityCategory.CONFIG,
            ),
        )

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self) -> float:
        return float(self.coordinator.default_pause_minutes)

    async def async_set_native_value(self, value: float) -> None:
        new_value = int(value)
        self.hass.config_entries.async_update_entry(
            self.coordinator._entry,
            options={
                **self.coordinator._entry.options,
                CONF_CONNECTION_PAUSE_MINUTES: new_value,
            },
        )
        self.coordinator.async_update_listeners()
