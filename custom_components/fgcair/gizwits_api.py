"""API client for FGCair."""

import logging
import time
from typing import Any
import aiohttp

_LOGGER = logging.getLogger(__name__)

# Refresh token when less than this many seconds remain before expiry
TOKEN_REFRESH_MARGIN = 3600  # 1 hour


class GizwitsAPI:
    """Client for Gizwits FGCair device.

    Handles automatic login via username/password and token refresh.
    """

    def __init__(
        self,
        appid: str,
        username: str,
        password: str,
        device_id: str,
    ) -> None:
        self.base_url: str = "https://api.fgcawx.com"
        self.device_id: str = device_id
        self._appid: str = appid
        self._username: str = username
        self._password: str = password
        self._token: str | None = None
        self._expire_at: float = 0
        self._session: aiohttp.ClientSession | None = None

    # ── session management ──────────────────────────────────────────

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create a shared aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        """Close the aiohttp session."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    # ── authentication ──────────────────────────────────────────────

    async def async_login(self) -> None:
        """Login with username/password to obtain a UserToken."""
        url = f"{self.base_url}/app/login"
        headers = {
            "X-Gizwits-Application-Id": self._appid,
            "Content-Type": "application/json",
        }
        body = {"username": self._username, "password": self._password}

        _LOGGER.info("Logging into FGCAir API as %s", self._username)
        session = await self._get_session()
        async with session.post(
            url,
            headers=headers,
            json=body,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status != 200:
                body_text = await resp.text()
                _LOGGER.error("Login failed: HTTP %s, body=%s", resp.status, body_text[:300])
                resp.raise_for_status()
            data = await resp.json()
            self._token = data["token"]
            self._expire_at = data.get("expire_at", 0)
            _LOGGER.info(
                "Login succeeded, token expires at %s (%s)",
                self._expire_at,
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._expire_at))
                if self._expire_at
                else "unknown",
            )

    async def async_ensure_token(self) -> None:
        """Re-login if token is missing or about to expire."""
        now = time.time()
        if self._token is None or (self._expire_at > 0 and now + TOKEN_REFRESH_MARGIN > self._expire_at):
            _LOGGER.info(
                "Token refresh triggered (token=%s, expire_in=%ss)",
                "present" if self._token else "missing",
                int(self._expire_at - now) if self._expire_at else "N/A",
            )
            await self.async_login()

    # ── headers (token is dynamic) ──────────────────────────────────

    @property
    def _common_headers(self) -> dict[str, str]:
        """Headers for GET requests (no Content-Type)."""
        return {
            "User-Agent": "GizWifiSDK (v21.23030112)",
            "X-Gizwits-Application-Id": self._appid,
            "X-Gizwits-User-token": self._token or "",
        }

    @property
    def _post_headers(self) -> dict[str, str]:
        """Headers for POST requests (includes Content-Type)."""
        return {
            **self._common_headers,
            "Content-Type": "application/json",
        }

    # ── device API ──────────────────────────────────────────────────

    async def async_test_connection(self) -> None:
        """Test connection to the device (login + fetch)."""
        await self.async_ensure_token()
        data = await self._async_get_status()
        if data is None:
            raise ConnectionError("Failed to connect to FGCair device")

    async def async_get_status(self) -> dict[str, Any] | None:
        """Get device status, refreshing token if needed."""
        await self.async_ensure_token()
        return await self._async_get_status()

    async def _async_get_status(self) -> dict[str, Any] | None:
        """Get device status (internal, no token refresh)."""
        url = f"{self.base_url}/app/devdata/{self.device_id}/latest"
        try:
            session = await self._get_session()
            async with session.get(
                url,
                headers=self._common_headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    _LOGGER.error(
                        "Fetch data failed: HTTP %s, body=%s",
                        resp.status,
                        body[:500],
                    )
                    resp.raise_for_status()
                return await resp.json()
        except Exception as err:
            _LOGGER.error("Fetch data error: %s", err)
            return None

    async def async_set_attrs(self, attrs: dict[str, Any]) -> dict[str, Any] | None:
        """Send control command to device."""
        await self.async_ensure_token()
        url = f"{self.base_url}/app/control/{self.device_id}"
        data = {"attrs": attrs}
        _LOGGER.info("Setting attrs: %s", data)
        try:
            session = await self._get_session()
            async with session.post(
                url,
                headers=self._post_headers,
                json=data,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    _LOGGER.error(
                        "Control failed: HTTP %s, body=%s",
                        resp.status,
                        body[:500],
                    )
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
