"""Test the sensor calculations and conversions."""

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from custom_components.awnet_local.const import ATTR_LAST_DATA, ATTR_LIGHTNING_DATA
from custom_components.awnet_local.const_sensor import (
    TYPE_DATEUTC,
    TYPE_DEWPOINT,
    TYPE_DEWPOINT_IN,
    TYPE_FEELSLIKE,
    TYPE_FEELSLIKE_IN,
    TYPE_HOURLYRAININ,
    TYPE_HUMIDITY,
    TYPE_HUMIDITYIN,
    TYPE_LASTRAIN,
    TYPE_LIGHTNING_PER_DAY,
    TYPE_LIGHTNING_PER_HOUR,
    TYPE_LIGHTNING_TIME,
    TYPE_SOLARRADIATION,
    TYPE_SOLARRADIATION_LX,
    TYPE_TEMPF,
    TYPE_TEMPINF,
    TYPE_WINDDIR,
    TYPE_WINDDIR_CARD,
    TYPE_WINDGUSTDIR,
    TYPE_WINDGUSTDIR_CARD,
    TYPE_WINDSPEEDMPH,
)
from custom_components.awnet_local.helpers_calc import (
    AmbientSensorCalculations,
    AmbientSensorConversions,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def test_calculate_dispatches_supported_sensor_types() -> None:
    """Dispatch each calculated sensor to its corresponding calculation."""
    data = {
        ATTR_LAST_DATA: {
            TYPE_DATEUTC: "2026-01-01 12:00:00",
            TYPE_HOURLYRAININ: 0.1,
            TYPE_SOLARRADIATION: 2,
            TYPE_TEMPF: 90,
            TYPE_WINDSPEEDMPH: 5,
            TYPE_HUMIDITY: 70,
            TYPE_TEMPINF: 75,
            TYPE_HUMIDITYIN: 50,
            TYPE_LIGHTNING_PER_DAY: 8,
            TYPE_WINDDIR: 90,
            TYPE_WINDGUSTDIR: 180,
        },
        ATTR_LIGHTNING_DATA: {},
    }

    assert AmbientSensorCalculations.calculate(TYPE_SOLARRADIATION_LX, data) == 253.0
    assert AmbientSensorCalculations.calculate(TYPE_LASTRAIN, data) == datetime(
        2026, 1, 1, 12, 0, tzinfo=UTC
    )
    assert AmbientSensorCalculations.calculate(TYPE_FEELSLIKE, data) == 105.9
    assert AmbientSensorCalculations.calculate(TYPE_DEWPOINT, data) == 78.6
    assert AmbientSensorCalculations.calculate(TYPE_FEELSLIKE_IN, data) == 77.6
    assert AmbientSensorCalculations.calculate(TYPE_DEWPOINT_IN, data) == 55.0
    assert AmbientSensorCalculations.calculate(TYPE_LIGHTNING_PER_HOUR, data) == 0
    assert AmbientSensorCalculations.calculate(TYPE_WINDDIR_CARD, data) == "E"
    assert AmbientSensorCalculations.calculate(TYPE_WINDGUSTDIR_CARD, data) == "S"

    data[ATTR_LAST_DATA][TYPE_HOURLYRAININ] = 0
    assert AmbientSensorCalculations.calculate(TYPE_LASTRAIN, data) is None


def test_calculate_rejects_unknown_sensor() -> None:
    """Reject calculated sensor keys without a registered calculation."""
    with pytest.raises(NotImplementedError, match="unknown"):
        AmbientSensorCalculations.calculate("unknown", {ATTR_LAST_DATA: {}})


@pytest.mark.parametrize(
    ("entity_key", "sensor_values"),
    [
        (TYPE_LASTRAIN, {TYPE_DATEUTC: None, TYPE_HOURLYRAININ: 0.1}),
        (TYPE_LIGHTNING_PER_HOUR, {TYPE_DATEUTC: None, TYPE_LIGHTNING_PER_DAY: 3}),
    ],
)
def test_calculate_warns_when_timestamp_dependency_is_missing(
    entity_key: str,
    sensor_values: dict[str, int | float | None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Warn and skip calculations that require a missing timestamp."""
    data = {ATTR_LAST_DATA: sensor_values, ATTR_LIGHTNING_DATA: {}}

    with caplog.at_level(logging.WARNING):
        assert AmbientSensorCalculations.calculate(entity_key, data) is None

    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert (
        caplog.records[0]
        .getMessage()
        .startswith(
            f"Calculation for {entity_key} received at least one None value, "
            "returning None"
        )
    )


def test_temperature_calculation_thresholds() -> None:
    """Use heat index for warm readings and wind chill for colder readings."""
    assert AmbientSensorCalculations.feels_like(80, 2, 50) == (
        AmbientSensorCalculations.heat_index(80, 50)
    )
    assert AmbientSensorCalculations.feels_like(50, 2, 50) == 50
    assert AmbientSensorCalculations.feels_like(40, 10, 50) == (
        AmbientSensorCalculations.wind_chill(40, 10)
    )
    assert AmbientSensorCalculations.heat_index(68, 80) == 68
    assert AmbientSensorCalculations.heat_index(90, 70) == 105.9
    assert AmbientSensorCalculations.wind_chill(50, 10) == 50
    assert AmbientSensorCalculations.wind_chill(40, 2) == 40
    assert AmbientSensorCalculations.wind_chill(40, 10) == 33.6


def test_dew_point_and_solar_radiation_calculations() -> None:
    """Calculate dew point and convert solar radiation to lux."""
    assert AmbientSensorCalculations.dew_point(50, 50) == pytest.approx(32.1)
    assert AmbientSensorCalculations.solar_rad_wm2_to_lux(2) == 253.0


@pytest.mark.parametrize(
    ("degrees", "cardinal"),
    [
        (0, "N"),
        (11.25, "NNE"),
        (22.5, "NNE"),
        (45, "NE"),
        (67.5, "ENE"),
        (90, "E"),
        (112.5, "ESE"),
        (135, "SE"),
        (157.5, "SSE"),
        (180, "S"),
        (202.5, "SSW"),
        (225, "SW"),
        (247.5, "WSW"),
        (270, "W"),
        (292.5, "WNW"),
        (315, "NW"),
        (337.5, "NNW"),
        (348.75, "N"),
        (360, "N"),
    ],
)
def test_degree_to_cardinal(degrees: float, cardinal: str) -> None:
    """Map every compass point and wraparound boundary to its cardinal direction."""
    assert AmbientSensorCalculations.degree_to_cardinal(degrees) == cardinal


def test_lightning_hour_difference_and_old_data_cleanup() -> None:
    """Count strikes in the prior hour and remove timestamps older than that window."""
    current_time = datetime(2026, 1, 1, 12, tzinfo=UTC)
    previous_time = current_time.replace(hour=11)
    old_time = current_time.replace(hour=10, minute=59)
    history = {
        str(previous_time.timestamp()): 3,
        str(old_time.timestamp()): 20,
    }

    result = AmbientSensorCalculations.lightning_hour("2026-01-01 12:00:00", 8, history)

    assert result == 5
    assert str(old_time.timestamp()) not in history
    assert str(previous_time.timestamp()) in history


def test_lightning_hour_handles_counter_rollover() -> None:
    """Account for the station strike counter resetting within the hour."""
    previous_time = datetime(2026, 1, 1, 11, tzinfo=UTC)
    history = {str(previous_time.timestamp()): 10}

    assert (
        AmbientSensorCalculations.lightning_hour("2026-01-01 12:00:00", 2, history) == 2
    )


def test_conversions_support_timestamps_and_reject_unknown_keys(
    caplog: Callable,
) -> None:
    """Convert both timestamp formats and fall back safely for malformed input."""
    assert AmbientSensorConversions.convert(TYPE_LIGHTNING_TIME, 0) == datetime(
        1970, 1, 1, tzinfo=UTC
    )
    assert AmbientSensorConversions.convert(
        TYPE_DATEUTC, "2026-01-01 12:00:00"
    ) == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert AmbientSensorConversions.mysql_timestamp_to_datetime("bad") == datetime(
        1970, 1, 1, tzinfo=UTC
    )
    assert "Failed to convert timestamp" in caplog.text

    with pytest.raises(NotImplementedError, match="unknown"):
        AmbientSensorConversions.convert("unknown", 1)


@pytest.mark.parametrize("entity_key", [TYPE_DATEUTC, TYPE_LIGHTNING_TIME])
def test_convert_warns_and_skips_none_values(
    entity_key: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Warn and return None instead of passing missing values to converters."""
    with caplog.at_level(logging.WARNING):
        assert AmbientSensorConversions.convert(entity_key, None) is None

    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert caplog.records[0].getMessage() == (
        f"Conversion for {entity_key} received None value, returning None"
    )
