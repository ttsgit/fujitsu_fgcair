"""FGCair integration for Home Assistant."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.const import Platform
from .const import DOMAIN, UPDATE_INTERVAL
from .gizwits_api import GizwitsAPI


PLATFORMS = [Platform.CLIMATE]

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up FGCair from a config entry."""
    api = GizwitsAPI(
        appid=entry.data["appid"],
        username=entry.data["username"],
        password=entry.data["password"],
        device_id=entry.data["device_id"],
    )
    # Initial login to obtain gizwits token (REST + MQTT 共用)
    await api.async_login()
    # Start MQTT state listener (设备状态通过 MQTT 读取)
    await api.async_start_mqtt(query_interval=UPDATE_INTERVAL)

    entry.runtime_data = api
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    api = entry.runtime_data
    if api is not None:
        await api.close()
    entry.runtime_data = None
    return unload_ok
