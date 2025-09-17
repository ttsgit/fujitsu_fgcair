"""Config flow for FGCair integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .const import DOMAIN
from .gizwits_api import GizwitsAPI

class FGCairConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for FGCair."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._user_input: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Prevent duplicate config entries
            await self.async_set_unique_id(user_input["device_id"])
            self._abort_if_unique_id_configured()

            # Test connection to device
            try:
                api = GizwitsAPI(
                    appid=user_input["appid"],
                    token=user_input["token"],
                    device_id=user_input["device_id"],
                )
                await api.async_test_connection()
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=user_input["device_id"],
                    data={
                        "appid": user_input["appid"],
                        "token": user_input["token"],
                        "device_id": user_input["device_id"],
                    },
                )

        data_schema = vol.Schema(
            {
                vol.Required("appid"): str,
                vol.Required("token"): str,
                vol.Required("device_id"): str,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=data_schema, errors=errors
        )
