"""Tests for the Ambient Weather weather entity."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from unittest.mock import PropertyMock, patch

import pytest
from homeassistant.components.weather import (
    ATTR_CONDITION_CLEAR_NIGHT,
    ATTR_CONDITION_CLOUDY,
    ATTR_CONDITION_LIGHTNING,
    ATTR_CONDITION_LIGHTNING_RAINY,
    ATTR_CONDITION_PARTLYCLOUDY,
    ATTR_CONDITION_POURING,
    ATTR_CONDITION_RAINY,
    ATTR_CONDITION_SUNNY,
    ATTR_CONDITION_WINDY,
    ATTR_CONDITION_WINDY_VARIANT,
    WeatherEntityDescription,
)
from homeassistant.const import (
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)

from custom_components.awnet_local.const_sensor import (
    TYPE_BAROMRELIN,
    TYPE_DATEUTC,
    TYPE_DEWPOINT,
    TYPE_FEELSLIKE,
    TYPE_HOURLYRAININ,
    TYPE_HUMIDITY,
    TYPE_LIGHTNING_TIME,
    TYPE_SOLARRADIATION,
    TYPE_TEMPF,
    TYPE_WINDDIR,
    TYPE_WINDGUSTMPH,
    TYPE_WINDSPEEDMPH,
)
from custom_components.awnet_local.helpers_calc import AmbientSensorCalculations
from custom_components.awnet_local.weather import AmbientWeatherWeather

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import SimpleNamespace

    from homeassistant.core import HomeAssistant


def make_weather(
    ambient_factory: Callable[..., SimpleNamespace],
    last_data: dict[str, int | float | str | None] | None = None,
) -> AmbientWeatherWeather:
    """Create a weather entity using the supplied station readings."""
    return AmbientWeatherWeather(
        ambient_factory(last_data=last_data),
        WeatherEntityDescription(key="weather", name="Weather"),
    )


def weather_data(
    **overrides: float | str | None,
) -> dict[str, int | float | str | None]:
    """Provide complete, calm daytime readings with stale lightning data."""
    values = {
        TYPE_TEMPF: "72",
        TYPE_FEELSLIKE: "72",
        TYPE_DEWPOINT: "50",
        TYPE_BAROMRELIN: "29.9",
        TYPE_HUMIDITY: "55",
        TYPE_WINDGUSTMPH: "4",
        TYPE_WINDSPEEDMPH: "3",
        TYPE_WINDDIR: "180",
        TYPE_SOLARRADIATION: 50,
        TYPE_HOURLYRAININ: 0,
        TYPE_LIGHTNING_TIME: 0,
        TYPE_DATEUTC: "2026-01-01 12:00:00",
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    ("readings", "expected_condition"),
    [
        ({}, ATTR_CONDITION_SUNNY),
        ({TYPE_SOLARRADIATION: 200}, ATTR_CONDITION_PARTLYCLOUDY),
        ({TYPE_SOLARRADIATION: 100}, ATTR_CONDITION_CLOUDY),
        ({TYPE_SOLARRADIATION: 0}, ATTR_CONDITION_CLEAR_NIGHT),
        ({TYPE_WINDSPEEDMPH: 7}, ATTR_CONDITION_WINDY),
        (
            {TYPE_SOLARRADIATION: 100, TYPE_WINDSPEEDMPH: 7},
            ATTR_CONDITION_WINDY_VARIANT,
        ),
        ({TYPE_HOURLYRAININ: 0.01}, ATTR_CONDITION_RAINY),
        ({TYPE_HOURLYRAININ: 0.15}, ATTR_CONDITION_POURING),
        (
            {
                TYPE_LIGHTNING_TIME: int(
                    datetime(2026, 1, 1, 11, 59, tzinfo=UTC).timestamp()
                )
            },
            ATTR_CONDITION_LIGHTNING,
        ),
        (
            {
                TYPE_HOURLYRAININ: 0.01,
                TYPE_LIGHTNING_TIME: int(
                    datetime(2026, 1, 1, 11, 59, tzinfo=UTC).timestamp()
                ),
            },
            ATTR_CONDITION_LIGHTNING_RAINY,
        ),
    ],
)
def test_weather_condition_precedence(
    ambient_factory: Callable,
    readings: dict[str, int | float | str | None],
    expected_condition: str,
) -> None:
    """Determine conditions from light, wind, rain, and recent lightning."""
    entity = make_weather(ambient_factory, weather_data(**readings))
    entity.update_from_latest_data()

    assert entity.condition == expected_condition
    assert entity.available


def test_weather_maps_sensor_attributes_and_calculates_derived_values(
    ambient_factory: Callable,
) -> None:
    """Convert mapped readings to floats and derive apparent temperature."""
    entity = make_weather(
        ambient_factory,
        weather_data(
            **{
                TYPE_TEMPF: "80",
                TYPE_FEELSLIKE: "80",
                TYPE_DEWPOINT: "60",
                TYPE_HUMIDITY: "65",
                TYPE_WINDDIR: "90",
            }
        ),
    )

    with patch.object(
        AmbientSensorCalculations, "calculate", return_value=75.5
    ) as calculate:
        entity.update_from_latest_data()

    assert entity.native_temperature == 80.0
    assert entity.native_apparent_temperature == 75.5
    assert entity.native_dew_point == 75.5
    assert entity.native_pressure == 29.9
    assert entity.humidity == 65.0
    assert entity.native_wind_gust_speed == 4.0
    assert entity.native_wind_speed == 3.0
    assert entity.wind_bearing == 90.0
    assert calculate.call_count == 2


async def test_weather_sets_units_when_added(
    hass: HomeAssistant, ambient_factory: Callable
) -> None:
    """Initialize weather entity availability and native units."""
    entity = make_weather(ambient_factory)

    with (
        patch("custom_components.awnet_local.async_dispatcher_connect"),
        patch.object(
            type(entity), "hass", new_callable=PropertyMock, return_value=hass
        ),
    ):
        await entity.async_added_to_hass()

    assert entity.available
    assert entity.native_temperature_unit == UnitOfTemperature.FAHRENHEIT
    assert entity.native_pressure_unit == UnitOfPressure.INHG
    assert entity.native_wind_speed_unit == UnitOfSpeed.MILES_PER_HOUR
    assert entity.condition is None
    assert entity.native_temperature is None


def test_weather_sets_none_for_missing_calculation_dependencies(
    ambient_factory: Callable,
) -> None:
    """Leave calculated weather attributes empty until dependencies are available."""
    entity = make_weather(ambient_factory, weather_data(**{TYPE_WINDSPEEDMPH: None}))

    entity.set_weather_attr(
        "_attr_native_apparent_temperature",
        float,
        TYPE_FEELSLIKE,
    )

    assert entity.native_apparent_temperature is None


def test_weather_handles_missing_date(
    ambient_factory: Callable,
) -> None:
    """Use the current time when the station omits date data."""
    readings = weather_data()
    readings.pop(TYPE_DATEUTC)
    entity = make_weather(ambient_factory, readings)

    entity.update_from_latest_data()

    assert entity.condition == ATTR_CONDITION_SUNNY
    assert entity.available
