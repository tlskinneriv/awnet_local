"""Test the config flow."""

from typing import TYPE_CHECKING

from homeassistant.components.hassio.discovery import HassioServiceInfo
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.awnet_local.const import (
    CONF_MAC,
    CONF_MAC_REGEX_ERROR,
    CONF_NAME,
    DOMAIN,
)
from tests.custom_components.awnet_local.const import TEST_MAC, TEST_NAME

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

TEST_CONFIG_TITLE = f"{TEST_NAME} - {TEST_MAC}"


async def test_config_flow_user_step(hass: HomeAssistant) -> None:
    """Test the user initialization step of the config flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "user"

    # Submit the form
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC},
    )
    await hass.async_block_till_done()

    assert result2.get("type") is FlowResultType.CREATE_ENTRY
    assert result2.get("title") == TEST_CONFIG_TITLE
    assert result2.get("data") == {
        CONF_NAME: TEST_NAME,
        CONF_MAC: TEST_MAC,
    }


async def test_config_flow_rejects_invalid_mac(hass: HomeAssistant) -> None:
    """Keep the form open and show a MAC validation error."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: TEST_NAME, CONF_MAC: "not-a-mac"},
    )

    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "user"
    assert result.get("errors") == {CONF_MAC: CONF_MAC_REGEX_ERROR}


async def test_config_flow_aborts_for_existing_mac(hass: HomeAssistant) -> None:
    """Prevent creating a second config entry for the same station."""
    existing_entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC},
        unique_id=TEST_MAC,
    )
    existing_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC},
    )

    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "already_configured"


async def test_config_flow_hassio_discovery(hass: HomeAssistant) -> None:
    """Create a station from Supervisor app discovery."""
    discovery_info = HassioServiceInfo(
        config={CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC},
        name="Ambient Weather",
        slug="ambient_weather",
        uuid="test-addon-uuid",
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "hassio"},
        data=discovery_info,
    )
    await hass.async_block_till_done()

    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC},
    )

    assert result.get("type") is FlowResultType.CREATE_ENTRY
    assert result.get("title") == TEST_CONFIG_TITLE
    assert result.get("data") == {
        CONF_NAME: TEST_NAME,
        CONF_MAC: TEST_MAC,
    }


async def test_setup_entry(hass: HomeAssistant) -> None:
    """Test setting up and unloading a config entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
