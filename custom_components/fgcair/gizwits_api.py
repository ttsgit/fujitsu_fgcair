"""API client for FGCair."""

import logging
from typing import Any
import aiohttp

_LOGGER = logging.getLogger(__name__)


class GizwitsAPI:
    """Client for Gizwits FGCair device."""

    def __init__(self, appid: str, token: str, device_id: str) -> None:
        self.base_url: str = "https://api.fgcawx.com"
        self.device_id: str = device_id
        self.headers: dict[str, str] = {
            "User-Agent": "GizWifiSDK (v21.23030112)",
            "X-Gizwits-Application-Id": appid,
            "X-Gizwits-User-token": token,
            "Content-Type": "application/json",
        }

    async def async_test_connection(self) -> None:
        """Test connection to the device."""
        url = f"{self.base_url}/app/devdata/{self.device_id}/latest"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url, headers=self.headers, timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    if resp.status != 200:
                        raise ConnectionError(f"HTTP {resp.status}")
        except Exception as err:
            _LOGGER.error("Connection test failed: %s", err)
            raise ConnectionError("Failed to connect to FGCair device") from err

    async def async_get_status(self) -> dict[str, Any] | None:
        """Get device status."""
        url = f"{self.base_url}/app/devdata/{self.device_id}/latest"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url, headers=self.headers, timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    resp.raise_for_status()
                    return await resp.json()
        except Exception as err:
            _LOGGER.error("Fetch data error: %s", err)
            return None

    async def async_set_attrs(self, attrs: dict[str, Any]) -> dict[str, Any] | None:
        """Send control command to device."""
        url = f"{self.base_url}/app/control/{self.device_id}"
        data = {"attrs": attrs}
        _LOGGER.info("Setting attrs: %s", data)
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    headers=self.headers,
                    json=data,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    resp.raise_for_status()
                    text = await resp.text()
                    if text.strip() == "{}":
                        _LOGGER.info("Control command accepted, empty response: %s", text)
                        return {}
                    if resp.content_type == "application/json":
                        try:
                            return await resp.json()
                        except Exception as err:
                            _LOGGER.error("JSON decode error: %s", err)
                            return {"error": "JSON decode error", "raw": text}
                    else:
                        _LOGGER.warning(
                            "Unexpected response type: %s\nContent: %s",
                            resp.content_type,
                            text,
                        )
                        return {"warning": "Unexpected response type", "raw": text}
        except Exception as err:
            _LOGGER.error("Set attrs error: %s", err)
            raise ConnectionError("Failed to set attrs") from err

    async def async_set_temperature(self, temperature: float) -> dict[str, Any] | None:
        """Set device target temperature."""
        return await self.async_set_attrs({"Temp_indoor_PK4": temperature})

    async def async_set_mode(self, mode: str) -> dict[str, Any] | None:
        """Set device mode."""
        return await self.async_set_attrs({"Mode_indoor_PK4": mode})

    async def async_set_fan_mode(self, mode: str) -> dict[str, Any] | None:
        """Set device fan mode."""
        return await self.async_set_attrs({"Speed_indoor_PK4": mode})

    async def async_set_power(self, power: int) -> dict[str, Any] | None:
        """Set device power."""
        return await self.async_set_attrs({"Power_indoor_PK4": power})

