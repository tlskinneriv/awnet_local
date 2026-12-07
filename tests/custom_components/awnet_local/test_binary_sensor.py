"""Tests for Binary Sensors in the Ambient Weather Local custom integration."""

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

from custom_components.awnet_local.binary_sensor import (
    AmbientWeatherBinarySensor,
    async_setup_entry,
)
from custom_components.awnet_local.const import (
    ATTR_LAST_DATA,
    DOMAIN,
)
from custom_components.awnet_local.const_binary_sensor import (
    BINARY_SENSOR_DESCRIPTIONS,
    TYPE_BATTOUT,
    TYPE_LEAK1,
)

if TYPE_CHECKING:
    from collections.abc import Callable


async def test_binary_sensor_setup_adds_only_known_descriptions(
    ambient_factory: Callable,
) -> None:
    """Only add binary sensor entities for station sensor keys."""
    ambient = ambient_factory([TYPE_BATTOUT, TYPE_LEAK1, "unsupported"])
    hass = SimpleNamespace(data={DOMAIN: {"entry-id": ambient}})
    entry = SimpleNamespace(entry_id="entry-id")
    add_entities = Mock()

    await async_setup_entry(hass, entry, add_entities)  # type: ignore[arg-type]

    entities = add_entities.call_args.args[0]
    assert [entity.entity_description.key for entity in entities] == [
        description.key
        for description in BINARY_SENSOR_DESCRIPTIONS
        if description.key in [TYPE_BATTOUT, TYPE_LEAK1]
    ]


def test_binary_sensor_reports_on_state_and_retains_state_when_missing(
    ambient_factory: Callable,
) -> None:
    """Translate the station's raw state and ignore missing values."""
    ambient = ambient_factory([TYPE_BATTOUT], {TYPE_BATTOUT: 0})
    description = next(
        item for item in BINARY_SENSOR_DESCRIPTIONS if item.key == TYPE_BATTOUT
    )
    entity = AmbientWeatherBinarySensor(ambient, description)  # type: ignore[arg-type]

    entity.update_from_latest_data()
    assert entity.is_on

    ambient.station[ATTR_LAST_DATA][TYPE_BATTOUT] = 1
    entity.update_from_latest_data()
    assert not entity.is_on

    ambient.station[ATTR_LAST_DATA][TYPE_BATTOUT] = None
    entity.update_from_latest_data()
    assert not entity.is_on


def test_binary_sensor_leak_uses_active_state_one(ambient_factory: Callable) -> None:
    """A leak sensor is active when the station reports one."""
    ambient = ambient_factory(last_data={TYPE_LEAK1: 1})
    description = next(
        item for item in BINARY_SENSOR_DESCRIPTIONS if item.key == TYPE_LEAK1
    )
    entity = AmbientWeatherBinarySensor(ambient, description)  # type: ignore[arg-type]

    entity.update_from_latest_data()

    assert entity.is_on
