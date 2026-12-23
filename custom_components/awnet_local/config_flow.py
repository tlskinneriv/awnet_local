"""
Configuration Flow.

Handle the UI-based configuration of the integration.

The integration requires the following:
- Name: a friendly name for the device
- MAC: the MAC address of the device (take multiple formats supported by the format_mac
  method)
"""

import logging
import re
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant import config_entries
from homeassistant.helpers.device_registry import format_mac

from .const import (
    CONF_MAC,
    CONF_MAC_REGEX_ERROR,
    CONF_NAME,
    DOMAIN,
    MAC_REGEX,
)

if TYPE_CHECKING:
    from homeassistant.components.hassio.discovery import HassioServiceInfo
    from homeassistant.config_entries import ConfigFlowResult

_LOGGER = logging.getLogger(__name__)


class AWNConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """AWNET Config Flow."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the AWNet Local config flow."""
        self.config: dict[str, Any] = {}
        self.retry_schema: dict[probatio.Marker, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle user step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            _LOGGER.info(user_input)

            self.config = {
                CONF_NAME: user_input[CONF_NAME],
                CONF_MAC: user_input[CONF_MAC],
            }

            # validation checkS
            if not re.search(MAC_REGEX, user_input[CONF_MAC]):
                errors[CONF_MAC] = CONF_MAC_REGEX_ERROR

            # format the mac address
            self.config[CONF_MAC] = format_mac(self.config[CONF_MAC])

            # create the entry if no errors
            if len(errors) == 0:
                await self.async_set_unique_id(self.config[CONF_MAC])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"{self.config[CONF_NAME]} - {self.config[CONF_MAC]}",
                    data=self.config,
                )

        data = {
            probatio.Required(CONF_NAME, default=self.config.get(CONF_NAME, "")): str,
            probatio.Required(CONF_MAC, default=self.config.get(CONF_MAC, "")): str,
        }

        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(data),
            errors=errors,
        )

    async def async_step_hassio(
        self, discovery_info: HassioServiceInfo
    ) -> ConfigFlowResult:
        """Handle discovery from an app."""
        unique_id = format_mac(discovery_info.config[CONF_MAC])
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()
        self.config = discovery_info.config

        self.context["title_placeholders"] = {
            "name": self.config.get(CONF_NAME, discovery_info.name)
        }

        return await self.async_step_user()
