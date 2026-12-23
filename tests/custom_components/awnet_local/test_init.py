"""Tests for initializing the Ambient Weather Local custom integration."""

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import pytest
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.storage import Store
from pytest_homeassistant.common import MockConfigEntry

from custom_components.awnet_local import (
    PLATFORMS,
    STORAGE_KEY,
    STORAGE_VERSION,
    AmbientStation,
    AmbientWeatherEntity,
    async_setup,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.awnet_local.const import (
    ATTR_KNOWN_SENSORS,
    ATTR_LAST_DATA,
    ATTR_LIGHTNING_DATA,
    ATTR_MAC,
    ATTR_PASSKEY,
    ATTR_STATIONTYPE,
    CONF_MAC,
    CONF_NAME,
    DOMAIN,
    ISSUE_INVALID_PASSKEY,
)
from custom_components.awnet_local.const_sensor import (
    TYPE_DATEUTC,
    TYPE_HOURLYRAININ,
    TYPE_LASTRAIN,
)
from tests.custom_components.awnet_local.const import TEST_MAC, TEST_NAME

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import HomeAssistant


def make_entry(unique_id: str | None = TEST_MAC) -> MockConfigEntry:
    """Create a config entry for a test station."""
    return MockConfigEntry(
        domain=DOMAIN,
        data={CONF_MAC: TEST_MAC, CONF_NAME: TEST_NAME},
        unique_id=unique_id,
    )


async def make_station(hass: HomeAssistant) -> AmbientStation:
    """Create a station without setting up its platforms."""
    entry = make_entry()
    entry.add_to_hass(hass)
    station = AmbientStation(hass, entry)
    station._store.async_save = AsyncMock()
    return station


@pytest.mark.parametrize(
    ("old_data", "expected_sensors", "expected_lightning"),
    [
        (["tempf"], ["tempf"], {}),
        (
            {
                ATTR_KNOWN_SENSORS: ["tempf"],
                ATTR_LIGHTNING_DATA: {"count": 2},
            },
            ["tempf"],
            {"count": 2},
        ),
        ("unexpected", {}, {}),
    ],
)
async def test_station_load_migrates_old_store_key(
    hass: HomeAssistant,
    tmp_path: Path,
    old_data: list | dict | str,
    expected_sensors: list[str] | dict,
    expected_lightning: dict[str, int],
) -> None:
    """Migrate legacy storage formats to the current store."""
    hass.config.config_dir = str(tmp_path)

    old_store = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{TEST_MAC}")
    await old_store.async_save(old_data)

    station = AmbientStation(hass, make_entry())
    await station.async_load()

    assert station.station[ATTR_KNOWN_SENSORS] == expected_sensors
    assert station.station[ATTR_LIGHTNING_DATA] == expected_lightning

    new_store = Store(
        hass,
        STORAGE_VERSION,
        f"{STORAGE_KEY}_{TEST_MAC.replace(':', '')}",
    )
    assert await new_store.async_load() == {
        ATTR_KNOWN_SENSORS: expected_sensors,
        ATTR_LIGHTNING_DATA: expected_lightning,
    }
    assert await old_store.async_load() is None


@pytest.mark.parametrize(
    ("stored_data", "expected_sensors", "expected_lightning"),
    [
        (["tempf"], ["tempf"], {}),
        (
            {ATTR_KNOWN_SENSORS: ["tempf"], ATTR_LIGHTNING_DATA: {"count": 2}},
            ["tempf"],
            {"count": 2},
        ),
        ("unexpected", {}, {}),
    ],
)
async def test_station_load_restores_current_store_key(
    hass: HomeAssistant,
    tmp_path: Path,
    stored_data: list | dict | str,
    expected_sensors: list[str] | dict,
    expected_lightning: dict[str, int],
) -> None:
    """Restore both legacy-list and current dictionary storage formats."""
    hass.config.config_dir = str(tmp_path)

    new_store = Store(
        hass,
        STORAGE_VERSION,
        f"{STORAGE_KEY}_{TEST_MAC.replace(':', '')}",
    )
    await new_store.async_save(stored_data)

    station = AmbientStation(hass, make_entry())
    await station.async_load()

    assert station.station[ATTR_KNOWN_SENSORS] == expected_sensors
    assert station.station[ATTR_LIGHTNING_DATA] == expected_lightning


async def test_station_unload_removes_current_store(
    hass: HomeAssistant,
    tmp_path: Path,
) -> None:
    """Remove the current storage entry when the station unloads."""
    hass.config.config_dir = str(tmp_path)

    station = AmbientStation(hass, make_entry())
    await station._store.async_save({ATTR_KNOWN_SENSORS: ["tempf"]})

    await station.async_unload()

    assert await station._store.async_load() is None


async def test_station_on_data_adds_new_and_calculated_sensors(
    hass: HomeAssistant,
) -> None:
    """Add newly observed sensors and reload all platforms."""
    station = await make_station(hass)
    unload_platforms = AsyncMock()
    forward_platforms = AsyncMock()
    with (
        patch.object(hass.config_entries, "async_unload_platforms", unload_platforms),
        patch.object(
            hass.config_entries, "async_forward_entry_setups", forward_platforms
        ),
        patch("custom_components.awnet_local.async_dispatcher_send") as send,
    ):
        await station.async_on_data(
            TEST_MAC,
            {ATTR_STATIONTYPE: "WS-2902", TYPE_DATEUTC: "today", TYPE_HOURLYRAININ: 1},
        )

    assert station.station[ATTR_STATIONTYPE] == "WS-2902"
    assert station.station[ATTR_LAST_DATA] == {
        TYPE_DATEUTC: "today",
        TYPE_HOURLYRAININ: 1,
    }
    assert {TYPE_DATEUTC, TYPE_HOURLYRAININ, TYPE_LASTRAIN}.issubset(
        station.station[ATTR_KNOWN_SENSORS]
    )
    unload_platforms.assert_awaited_once_with(station._entry, PLATFORMS)
    forward_platforms.assert_awaited_once_with(station._entry, PLATFORMS)
    station._store.async_save.assert_awaited_once()  # type: ignore[method-type]
    send.assert_called_once_with(hass, station.update_event_handle)


async def test_station_on_data_ignores_duplicate(
    hass: HomeAssistant,
) -> None:
    """Skip identical data."""
    station = await make_station(hass)
    incoming_data = {"tempf": 70}
    station.station[ATTR_LAST_DATA] = incoming_data.copy()
    station.station[ATTR_KNOWN_SENSORS] = ["tempf"]

    with patch("custom_components.awnet_local.async_dispatcher_send") as send:
        await station.async_on_data(TEST_MAC, incoming_data)

    station._store.async_save.assert_not_awaited()  # type: ignore[method-type]
    send.assert_not_called()


async def test_station_on_data_saves_changed_values_without_reloading(
    hass: HomeAssistant,
) -> None:
    """Persist value changes without reloading when sensor types are known."""
    station = await make_station(hass)
    station.station[ATTR_KNOWN_SENSORS] = ["tempf"]
    station.station[ATTR_LAST_DATA] = {"tempf": 70}
    unload_platforms = AsyncMock()
    forward_platforms = AsyncMock()

    with (
        patch.object(hass.config_entries, "async_unload_platforms", unload_platforms),
        patch.object(
            hass.config_entries, "async_forward_entry_setups", forward_platforms
        ),
        patch("custom_components.awnet_local.async_dispatcher_send") as send,
    ):
        await station.async_on_data(TEST_MAC, {"tempf": 71, "not_a_sensor": 1})

    assert station.station[ATTR_LAST_DATA] == {"tempf": 71}
    unload_platforms.assert_not_awaited()
    forward_platforms.assert_not_awaited()
    station._store.async_save.assert_awaited_once()  # type: ignore[method-type]
    send.assert_called_once_with(hass, station.update_event_handle)


async def test_setup_entry_update_service_routes_and_validates(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Route updates by MAC/passkey and ignore invalid or unknown stations."""
    assert await async_setup(hass, {})

    entry = make_entry(unique_id=None)
    entry.add_to_hass(hass)
    first_station = Mock(station={"current": True})
    first_station.async_load = AsyncMock()
    first_station.async_on_data = AsyncMock()
    other_entry = make_entry(unique_id="aa:bb:cc:dd:ee:ff")
    other_entry.add_to_hass(hass)
    other_station = Mock(station={"other": True})
    other_station.async_on_data = AsyncMock()

    with (
        patch(
            "custom_components.awnet_local.AmbientStation",
            return_value=first_station,
        ),
        patch.object(hass.config_entries, "async_forward_entry_setups", AsyncMock()),
    ):
        await async_setup_entry(hass, entry)

    hass.data[DOMAIN][other_entry.entry_id] = other_station
    response = await hass.services.async_call(
        DOMAIN, "update", {ATTR_MAC: TEST_MAC, "tempf": 70}, blocking=True
    )
    assert response is None
    first_station.async_on_data.assert_awaited_once_with(
        TEST_MAC, {ATTR_MAC: TEST_MAC, "tempf": 70}
    )

    first_station.async_on_data.reset_mock()
    response = await hass.services.async_call(
        DOMAIN, "update", {ATTR_PASSKEY: "aabbccddeeff", "tempf": 71}, blocking=True
    )
    assert response is None
    other_station.async_on_data.assert_awaited_once_with(
        "aa:bb:cc:dd:ee:ff",
        {ATTR_PASSKEY: "aabbccddeeff", "tempf": 71},
    )

    other_station.async_on_data.reset_mock()
    response = await hass.services.async_call(
        DOMAIN, "update", {"tempf": 72}, blocking=True
    )
    assert response is None
    assert "PASSKEY/MAC not found in data" in caplog.text

    for passkey in (None, 123):
        response = await hass.services.async_call(
            DOMAIN, "update", {ATTR_PASSKEY: passkey, "tempf": 72}, blocking=True
        )
        assert response is None
        assert "PASSKEY/MAC not found in data" in caplog.text
        assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_INVALID_PASSKEY) is None

    response = await hass.services.async_call(
        DOMAIN, "update", {ATTR_PASSKEY: "not-a-mac", "tempf": 72}, blocking=True
    )
    assert response is None
    assert "Incoming PASSKEY/MAC is not in a supported format" in caplog.text
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_INVALID_PASSKEY)
    assert issue is not None
    assert issue.is_persistent
    assert not issue.is_fixable

    response = await hass.services.async_call(
        DOMAIN,
        "update",
        {ATTR_PASSKEY: "11:22:33:44:55:66", "tempf": 72},
        blocking=True,
        return_response=False,
    )
    assert response is None

    response = await hass.services.async_call(
        DOMAIN,
        "update",
        {ATTR_PASSKEY: "11:22:33:44:55:66", "tempf": 72},
        blocking=True,
        return_response=True,
    )
    assert "does not belong to any config entries" in caplog.text
    assert response == {
        "discovery_needed": True,
        "discovery_mac": "11:22:33:44:55:66",
    }
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_INVALID_PASSKEY) is None

    other_station.async_on_data.assert_not_awaited()


async def test_unload_entry_removes_station_storage_only_when_platforms_unload(
    hass: HomeAssistant,
) -> None:
    """Preserve station data when platform unloading fails."""
    entry = make_entry()
    entry.add_to_hass(hass)
    station = Mock()
    station.async_unload = AsyncMock()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = station

    with patch.object(
        hass.config_entries, "async_unload_platforms", AsyncMock(return_value=False)
    ):
        assert not await async_unload_entry(hass, entry)
    station.async_unload.assert_not_awaited()

    with patch.object(
        hass.config_entries, "async_unload_platforms", AsyncMock(return_value=True)
    ):
        assert await async_unload_entry(hass, entry)
    station.async_unload.assert_awaited_once()


async def test_weather_entity_registers_dispatcher_and_updates_state(
    hass: HomeAssistant,
) -> None:
    """Update entity availability and value from station data."""
    station = await make_station(hass)

    class TestWeatherEntity(AmbientWeatherEntity):
        """Entity implementation used to verify base entity callbacks."""

        def update_from_latest_data(self) -> None:
            self.value = self._ambient.station[ATTR_LAST_DATA].get(
                self.entity_description.key
            )

    entity = TestWeatherEntity(
        station, EntityDescription(key="tempf", name="Temperature")
    )

    with (
        patch("custom_components.awnet_local.async_dispatcher_connect") as connect,
        patch.object(
            type(entity), "hass", new_callable=PropertyMock, return_value=hass
        ),
    ):
        await entity.async_added_to_hass()
    connect.assert_called_once_with(hass, station.update_event_handle, entity.update)

    with patch.object(entity, "async_write_ha_state") as write_state:
        station.station[ATTR_LAST_DATA] = {"tempf": 73}
        entity.update()
        assert entity.available
        assert entity.value == 73
        write_state.assert_called_once()

        station.station[ATTR_LAST_DATA] = {"tempf": None}
        entity.update()
        assert not entity.available
        assert entity.value is None
        assert write_state.call_count == 2


def test_weather_entity_update_from_latest_data_is_abstract(
    hass: HomeAssistant,
) -> None:
    """Require subclasses to implement the latest-data update."""
    station = AmbientStation(hass, make_entry())
    entity = AmbientWeatherEntity(
        station, EntityDescription(key="tempf", name="Temperature")
    )

    with pytest.raises(NotImplementedError):
        entity.update_from_latest_data()
