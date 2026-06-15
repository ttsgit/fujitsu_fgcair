"""Constants for the FGCair integration."""

DOMAIN: str = "fgcair"

# self-defined constants for fan modes
FAN_MEDIUM_LOW: str = "medium low"
FAN_MEDIUM_HIGH: str = "medium high"
FAN_SILENT: str = "silent"

# Temperature limits for FGCAir devices
TEMP_MIN: float = 16.0
TEMP_MAX: float = 30.0

# Temperature step for FGCAir devices
TARGET_TEMPERATURE_STEP: float = 0.5

# Update interval in seconds
UPDATE_INTERVAL = 60

# ── Mode & FanSpeed enums ──────────────────────────────────────────
# Values are Chinese strings because the FGCAir (Gizwits) API
# expects Chinese text for mode/fan-speed fields.
# These enum values are sent directly to the device API.
# Mapping to Home Assistant's standard HVAC/fan modes is handled
# in climate.py via HVAC_MODES / FAN_MODES dicts.

from enum import StrEnum


class Mode(StrEnum):
    """HVAC mode for FGCAir climate devices (API values in Chinese)."""

    # Heating
    Heat = "制热"
    # Cooling
    Cool = "制冷"
    # Auto mode (schedule / AI-driven)
    Auto = "自动"
    # Dehumidification
    Dry = "除湿"
    # Fan only (ventilation)
    Fan_Only = "通风"


class FanSpeed(StrEnum):
    """Fan speed for FGCAir climate devices (API values in Chinese)."""

    Auto = "自动"
    Silent = "静音"
    Low = "低速"
    Medium_Low = "中低"
    Medium = "中速"
    Medium_High = "中高"
    High = "高速"
