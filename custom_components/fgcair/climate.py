"""Climate platform for FGCair."""

from __future__ import annotations
from typing import Any
import logging

from homeassistant.components.climate import (
    ClimateEntity,
    UnitOfTemperature,
)
from homeassistant.components.climate.const import (
    HVACMode,
    ClimateEntityFeature,
    FAN_AUTO,
    FAN_LOW,
    FAN_MEDIUM,
    FAN_HIGH,
)
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    Mode,
    FanSpeed,
    FAN_SILENT,
    FAN_MEDIUM_LOW,
    FAN_MEDIUM_HIGH,
    TEMP_MIN,
    TEMP_MAX,
    TARGET_TEMPERATURE_STEP,
)

from .coordinator import FGCairCoordinator

_LOGGER = logging.getLogger(__name__)

HVAC_MODES = {
    Mode.Auto: HVACMode.AUTO,
    Mode.Cool: HVACMode.COOL,
    Mode.Dry: HVACMode.DRY,
    Mode.Fan_Only: HVACMode.FAN_ONLY,
    Mode.Heat: HVACMode.HEAT,
}
HVAC_MODES_REVERSE = {v: k for k, v in HVAC_MODES.items()}


FAN_MODES = {
    FanSpeed.Auto: FAN_AUTO,
    FanSpeed.Silent: FAN_SILENT,
    FanSpeed.Low: FAN_LOW,
    FanSpeed.Medium_Low: FAN_MEDIUM_LOW,
    FanSpeed.Medium: FAN_MEDIUM,
    FanSpeed.Medium_High: FAN_MEDIUM_HIGH,
    FanSpeed.High: FAN_HIGH,
}
FAN_MODES_REVERSE = {v: k for k, v in FAN_MODES.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities,
) -> None:
    """Set up FGCair climate entity."""
    coordinator = FGCairCoordinator(hass, entry.runtime_data, entry)
    await coordinator.async_config_entry_first_refresh()
    async_add_entities([FGCairClimate(coordinator, entry.data["device_id"], entry)])


class FGCairClimate(CoordinatorEntity[FGCairCoordinator], ClimateEntity):
    """Representation of a FGCair climate device."""

    _attr_has_entity_name = True
    _attr_target_temperature_step = TARGET_TEMPERATURE_STEP
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.FAN_MODE
    _attr_hvac_modes = [*HVAC_MODES_REVERSE, HVACMode.OFF]
    _attr_fan_modes = [*FAN_MODES_REVERSE]
    _attr_min_temp = TEMP_MIN
    _attr_max_temp = TEMP_MAX
    _attr_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: FGCairCoordinator, device_id: str, entry: ConfigEntry) -> None:
        """Initialize the climate entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{device_id}_climate"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=f"FGCair {device_id}",
            manufacturer="FGCair",
            model="Air Conditioner",
        )
        self._attr_name = None
        self._last_known_state: dict[str, Any] = {}

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return super().available and self.coordinator.data is not None

    @property
    def target_temperature(self) -> float | None:
        """Return the target temperature."""
        attr = self.coordinator.data.get("attr") or {}
        target_temperature = attr.get("Temp_indoor_PK4")
        if target_temperature is not None:
            self._last_known_state["Temp_indoor_PK4"] = target_temperature
        return self._last_known_state.get("Temp_indoor_PK4")

    @property
    def current_temperature(self) -> float | None:
        """Return the current temperature."""
        attr = self.coordinator.data.get("attr") or {}
        temperature = attr.get("Roomtemp_indoor_PK4")
        if temperature is not None:
            self._last_known_state["Roomtemp_indoor_PK4"] = temperature
        return self._last_known_state.get("Roomtemp_indoor_PK4")

    @property
    def hvac_mode(self) -> str:
        """Return current HVAC mode."""
        attr = self.coordinator.data.get("attr") or {}
        mode = attr.get("Mode_indoor_PK4")
        power = attr.get("Power_indoor_PK4")

        # Only cache mode if it maps to a known HA mode
        if mode is not None:
            if mode in HVAC_MODES:
                self._last_known_state["Mode_indoor_PK4"] = mode
            else:
                _LOGGER.warning("Unknown HVAC mode from device: %s", mode)
        if power is not None:
            self._last_known_state["Power_indoor_PK4"] = power

        # Use cached values if API returns None
        cached_power = self._last_known_state.get("Power_indoor_PK4", 0)
        cached_mode = self._last_known_state.get("Mode_indoor_PK4")

        if cached_power == 0:
            return HVACMode.OFF
        return HVAC_MODES.get(cached_mode, HVACMode.OFF)

    @property
    def fan_mode(self) -> str | None:
        """Return current fan mode."""
        attr = self.coordinator.data.get("attr") or {}
        fan_mode = attr.get("Speed_indoor_PK4")
        if fan_mode is not None:
            mapped = FAN_MODES.get(fan_mode)
            if mapped is not None:
                self._last_known_state["Speed_indoor_PK4"] = mapped
            else:
                _LOGGER.warning("Unknown fan speed from device: %s", fan_mode)
        return self._last_known_state.get("Speed_indoor_PK4")

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        if ATTR_TEMPERATURE not in kwargs:
            raise ValueError(f"Missing parameter {ATTR_TEMPERATURE}")
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is not None:
            await self.coordinator.api.async_set_temperature(float(temperature))
            await self.coordinator.async_request_refresh()

    async def async_set_hvac_mode(self, hvac_mode: str) -> None:
        """Set HVAC mode."""
        if hvac_mode == HVACMode.OFF:
            await self.coordinator.api.async_set_power(0)
        else:
            mode = HVAC_MODES_REVERSE.get(hvac_mode)
            if mode is None:
                _LOGGER.error("Cannot map HA mode %s to device mode", hvac_mode)
                return
            try:
                await self.coordinator.api.async_set_mode(mode.value)
                await self.coordinator.api.async_set_power(1)
            except Exception:
                _LOGGER.exception("Failed to set HVAC mode to %s", hvac_mode)
                raise
        await self.coordinator.async_request_refresh()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Set fan mode."""
        mode = FAN_MODES_REVERSE.get(fan_mode)
        if mode is None:
            _LOGGER.error("Cannot map HA fan mode %s to device fan speed", fan_mode)
            return
        await self.coordinator.api.async_set_fan_mode(mode.value)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self):
        """Turn the entity off."""
        await self.coordinator.api.async_set_power(0)
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self):
        """Turn the entity on."""
        await self.coordinator.api.async_set_power(1)
        await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra attributes."""
        return {
            "raw": self.coordinator.data,
        }
