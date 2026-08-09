"""Data update coordinator for FGCair."""

from datetime import timedelta
import logging
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.config_entries import ConfigEntry
from .const import DOMAIN, UPDATE_INTERVAL
from .gizwits_api import GizwitsAPI

_LOGGER = logging.getLogger(__name__)

class FGCairCoordinator(DataUpdateCoordinator[dict]):
    """Coordinator for FGCair device data.

    状态数据来自 MQTT 监听（api.async_get_status 返回 MQTT 缓存）。
    定时刷新仅做 token 保活与状态兜底。
    """

    def __init__(self, hass: HomeAssistant, api: GizwitsAPI, config_entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            logger=_LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
            config_entry=config_entry,
        )
        self.api = api

    async def _async_update_data(self) -> dict:
        """Fetch data from the MQTT state cache."""
        try:
            data = await self.api.async_get_status()
        except Exception as err:
            raise UpdateFailed(f"Error fetching data: {err}") from err
        return data or {}
