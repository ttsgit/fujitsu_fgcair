"""Config flow for FGCair integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import DOMAIN
from .gizwits_api import GizwitsAPI

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required("appid", default="56f717d9c96145a3a517d96c0e35853e"): str,
        vol.Required("username"): str,
        vol.Required("password"): str,
        vol.Required("device_id"): str,
    }
)


class FGCairConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for FGCair."""

    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            # Prevent duplicate config entries
            await self.async_set_unique_id(user_input["device_id"])
            self._abort_if_unique_id_configured()

            # Login and test connection
            try:
                api = GizwitsAPI(
                    appid=user_input["appid"],
                    username=user_input["username"],
                    password=user_input["password"],
                    device_id=user_input["device_id"],
                )
                await api.async_test_connection()
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                await api.close()
                return self.async_create_entry(
                    title=user_input["device_id"],
                    data={
                        "appid": user_input["appid"],
                        "username": user_input["username"],
                        "password": user_input["password"],
                        "device_id": user_input["device_id"],
                    },
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )
