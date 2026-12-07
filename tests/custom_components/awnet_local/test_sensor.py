"""Tests for Sensors in the Ambient Weather Local custom integration."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

from homeassistant.helpers.entity import EntityDescription

from custom_components.awnet_local.const import (
    ATTR_LAST_DATA,
    DOMAIN,
)
from custom_components.awnet_local.const_sensor import (
    SENSOR_DESCRIPTIONS,
    TYPE_DEWPOINT,
    TYPE_HUMIDITY,
    TYPE_LIGHTNING_TIME,
    TYPE_TEMPF,
)
from custom_components.awnet_local.helpers_calc import AmbientSensorCalculations
from custom_components.awnet_local.sensor import AmbientWeatherSensor, async_setup_entry

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant


def make_sensor(
    ambient_factory: Callable[..., SimpleNamespace],
    key: str,
    last_data: dict[str, int | float | str | None] | None = None,
) -> AmbientWeatherSensor:
    """Create a sensor entity backed by a station state."""
    return AmbientWeatherSensor(
        ambient_factory(last_data=last_data),  # type: ignore[arg-type]
        EntityDescription(key=key, name=key),
    )


async def test_sensor_setup_adds_only_known_descriptions(
    ambient_factory: Callable[..., SimpleNamespace],
) -> None:
    """Only add sensor entities for known station keys."""
    known_sensors = [TYPE_TEMPF, TYPE_DEWPOINT, "unsupported"]
    ambient = ambient_factory(known_sensors=known_sensors)
    hass = SimpleNamespace(data={DOMAIN: {"entry-id": ambient}})
    entry = SimpleNamespace(entry_id="entry-id")
    add_entities = Mock()

    await async_setup_entry(hass, entry, add_entities)  # type: ignore[arg-type]

    entities = add_entities.call_args.args[0]
    assert [entity.entity_description.key for entity in entities] == [
        description.key
        for description in SENSOR_DESCRIPTIONS
        if description.key in known_sensors
    ]


def test_sensor_updates_raw_and_converted_values(
    ambient_factory: Callable[..., SimpleNamespace],
) -> None:
    """Keep regular readings and convert station timestamps to UTC datetimes."""
    sensor = make_sensor(ambient_factory, TYPE_TEMPF, {TYPE_TEMPF: "72.5"})
    sensor.update_from_latest_data()
    assert sensor.native_value == "72.5"

    sensor = make_sensor(ambient_factory, TYPE_LIGHTNING_TIME, {TYPE_LIGHTNING_TIME: 0})
    sensor.update_from_latest_data()
    assert sensor.native_value == datetime(1970, 1, 1, tzinfo=UTC)


def test_calculated_sensor_requires_dependencies_and_uses_calculation(
    ambient_factory: Callable[..., SimpleNamespace],
) -> None:
    """Only calculate a derived value after all source readings are present."""
    sensor = make_sensor(ambient_factory, TYPE_DEWPOINT, {TYPE_TEMPF: 70})
    sensor.update_from_latest_data()
    assert sensor.native_value is None
    assert sensor.available

    sensor._ambient.station[ATTR_LAST_DATA][TYPE_HUMIDITY] = 50
    with patch.object(
        AmbientSensorCalculations, "calculate", return_value=42.5
    ) as calculate:
        sensor.update_from_latest_data()

    assert sensor.native_value == 42.5
    calculate.assert_called_once_with(TYPE_DEWPOINT, sensor._ambient.station)


def test_calculated_sensor_retains_last_value_when_calculation_returns_none(
    ambient_factory: Callable[..., SimpleNamespace],
) -> None:
    """Retain the previous calculated value if an update cannot calculate it."""
    sensor = make_sensor(
        ambient_factory, TYPE_DEWPOINT, {TYPE_TEMPF: 70, TYPE_HUMIDITY: 50}
    )
    sensor._attr_native_value = 40

    with patch.object(AmbientSensorCalculations, "calculate", return_value=None):
        sensor.update_from_latest_data()

    assert sensor.native_value == 40


async def test_sensor_restores_saved_value_and_sets_calculated_availability(
    hass: HomeAssistant, ambient_factory: Callable[..., SimpleNamespace]
) -> None:
    """Restore timestamp sensors and mark calculated sensors available."""
    saved_value = datetime(2026, 1, 1, tzinfo=UTC)
    restored_sensor = make_sensor(ambient_factory, TYPE_LIGHTNING_TIME)
    restored_sensor.async_get_last_sensor_data = AsyncMock(
        return_value=SimpleNamespace(native_value=saved_value)
    )
    calculated_sensor = make_sensor(ambient_factory, TYPE_DEWPOINT)

    for sensor in (restored_sensor, calculated_sensor):
        with (
            patch("custom_components.awnet_local.async_dispatcher_connect"),
            patch.object(
                type(sensor), "hass", new_callable=PropertyMock, return_value=hass
            ),
        ):
            await sensor.async_added_to_hass()

    assert restored_sensor.native_value == saved_value
    assert restored_sensor.available
    assert calculated_sensor.available


async def test_sensor_without_restored_state_remains_unavailable(
    hass: HomeAssistant, ambient_factory: Callable[..., SimpleNamespace]
) -> None:
    """Leave a restore sensor unavailable when there is no prior state."""
    sensor = make_sensor(ambient_factory, TYPE_LIGHTNING_TIME)
    sensor.async_get_last_sensor_data = AsyncMock(return_value=None)

    with (
        patch("custom_components.awnet_local.async_dispatcher_connect"),
        patch.object(
            type(sensor), "hass", new_callable=PropertyMock, return_value=hass
        ),
    ):
        await sensor.async_added_to_hass()

    assert not sensor.available
