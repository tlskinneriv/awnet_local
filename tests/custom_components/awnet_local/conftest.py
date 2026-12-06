"""Shared fixtures for Ambient Weather Local integration tests."""

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from homeassistant.const import ATTR_NAME

from custom_components.awnet_local.const import (
    ATTR_KNOWN_SENSORS,
    ATTR_LAST_DATA,
    ATTR_MAC,
    ATTR_STATIONTYPE,
)
from tests.custom_components.awnet_local.const import (
    TEST_MAC,
    TEST_NAME,
    TEST_STATION_TYPE,
)

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.fixture
def ambient_factory() -> Callable[..., SimpleNamespace]:
    """Build station-like objects with configurable known sensors and data."""

    def make_ambient(
        known_sensors: list[str] | None = None,
        last_data: dict[str, int | float | str | None] | None = None,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            station={
                ATTR_MAC: TEST_MAC,
                ATTR_NAME: TEST_NAME,
                ATTR_STATIONTYPE: TEST_STATION_TYPE,
                ATTR_KNOWN_SENSORS: known_sensors or [],
                ATTR_LAST_DATA: last_data or {},
            },
            update_event_handle="awnet_local_test_update",
        )

    return make_ambient
