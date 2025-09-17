"""Constants for the FGCair integration."""
from enum import StrEnum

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

class Mode(StrEnum):
    """HVAC mode for FGCAir climate devices."""
    # Heating
    Heat = "制热"
    # Cooling
    Cool = "制冷"
    # The temperature is set based on a schedule, learned behavior, AI or some
    # other related mechanism. User is not able to adjust the temperature
    Auto = "自动"
    # Device is in Dry/Humidity mode
    Dry = "除湿"
    # Only the fan is on, not fan and another mode like cool
    Fan_Only = "通风"

class FanSpeed(StrEnum):
    """HVAC fan mode for FGCAir climate devices."""
    Auto = "自动"
    Silent = "静音"
    Low = "低速"
    Medium_Low = "中低"
    Medium = "中速"
    Medium_High = "中高"
    High = "高速"
