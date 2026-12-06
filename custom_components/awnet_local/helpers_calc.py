"""
Helper Calculations.

These classes provide the calculation methods for the calculated sensors in this
integration. All of the calculated sensors call the "calculate" method, which then
determines which calculation to perform based on the sensor type.
"""

import logging
import math
from datetime import UTC, datetime, timedelta
from typing import Any

from .const import (
    ATTR_LAST_DATA,
    ATTR_LIGHTNING_DATA,
    HEAT_INDEX_MIN_TEMP_F,
    WIND_CHILL_MAX_TEMP_F,
    WIND_CHILL_MIN_WIND_SPEED_MPH,
)
from .const_sensor import (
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

_LOGGER = logging.getLogger(__name__)


class AmbientSensorCalculations:
    """
    Helper calculation class.

    Class full of static methods for calculating sensor values with data provided from
    the Ambient Weather stations.
    """

    @staticmethod
    def calculate(
        entity_key: str, station_data: dict[str, dict[str, Any]]
    ) -> str | float | int | None:
        """
        Calls the correct calculation function and returns the data for it.

        Args:
            entity_key (str): key for the entity to find in the station data
            station_data (dict): station data to lookup values in

        Returns:
            str | float | int | None: calculated value for the field

        """
        station_values = station_data[ATTR_LAST_DATA]

        args_dict = {
            TYPE_SOLARRADIATION_LX: {
                "func": AmbientSensorCalculations.solar_rad_wm2_to_lux,
                "args": [station_values.get(TYPE_SOLARRADIATION)],
            },
            TYPE_LASTRAIN: {
                "func": AmbientSensorCalculations.last_rain,
                "args": [
                    station_values.get(TYPE_DATEUTC),
                    station_values.get(TYPE_HOURLYRAININ),
                ],
            },
            TYPE_FEELSLIKE: {
                "func": AmbientSensorCalculations.feels_like,
                "args": [
                    station_values.get(TYPE_TEMPF),
                    station_values.get(TYPE_WINDSPEEDMPH),
                    station_values.get(TYPE_HUMIDITY),
                ],
            },
            TYPE_DEWPOINT: {
                "func": AmbientSensorCalculations.dew_point,
                "args": [
                    station_values.get(TYPE_TEMPF),
                    station_values.get(TYPE_HUMIDITY),
                ],
            },
            TYPE_FEELSLIKE_IN: {
                "func": AmbientSensorCalculations.heat_index,
                "args": [
                    station_values.get(TYPE_TEMPINF),
                    station_values.get(TYPE_HUMIDITYIN),
                ],
            },
            TYPE_DEWPOINT_IN: {
                "func": AmbientSensorCalculations.dew_point,
                "args": [
                    station_values.get(TYPE_TEMPINF),
                    station_values.get(TYPE_HUMIDITYIN),
                ],
            },
            TYPE_LIGHTNING_PER_HOUR: {
                "func": AmbientSensorCalculations.lightning_hour,
                "args": [
                    station_values.get(TYPE_DATEUTC),
                    station_values.get(TYPE_LIGHTNING_PER_DAY),
                    station_data.get(ATTR_LIGHTNING_DATA),
                ],
            },
            TYPE_WINDDIR_CARD: {
                "func": AmbientSensorCalculations.degree_to_cardinal,
                "args": [station_values.get(TYPE_WINDDIR)],
            },
            TYPE_WINDGUSTDIR_CARD: {
                "func": AmbientSensorCalculations.degree_to_cardinal,
                "args": [station_values.get(TYPE_WINDGUSTDIR)],
            },
        }

        args_entry = args_dict.get(entity_key)
        if args_entry:
            func = args_entry["func"]
            args = args_entry["args"]
            if all(arg is not None for arg in args):
                return func(
                    *[
                        float(arg)
                        if isinstance(arg, (int, float, str))
                        and str(arg).replace(".", "", 1).isdigit()
                        else arg
                        for arg in args
                    ]
                )
            _LOGGER.warning(
                "Calculation for %s received at least one None value, returning None: "
                "args=%s",
                entity_key,
                args,
            )
            return None

        msg = f"Calculation for {entity_key} is not implemented"
        raise NotImplementedError(msg)

    @staticmethod
    def solar_rad_wm2_to_lux(solar_rad_wm2: float) -> float:
        """
        Convert solar radiation to lux.

        Converts solar radiation measured in W/M^2 to lux; reference for this value from
        https://ambientweather.com/faqs/question/view/id/1452/.

        Args:
            solar_rad_wm2 (float): Value of solar radiation in W/M^2

        Returns:
            float: Value of solar radiation in lux

        """
        return float(round(solar_rad_wm2 * 126.7, 0))

    @staticmethod
    def last_rain(last_rain_timestamp: str, hourly_rain_in: float) -> datetime | None:
        """
        Calculate last rain time.

        Calculates the last rain timestamp from the last time that houlry rain had a
        value greater than 0 per
        https://github.com/ambient-weather/api-docs/wiki/Device-Data-Specs.

        Args:
            last_rain_timestamp (str): string timestamp provided by the station
            hourly_rain_in (float): last hourly rain value provided by the weather
            station

        Returns:
            datetime | None: timestamp if there is data to report; None if it's not
            raining

        """
        if hourly_rain_in > 0:
            return AmbientSensorConversions.mysql_timestamp_to_datetime(
                last_rain_timestamp
            )
        return None

    @staticmethod
    def feels_like(tempf: float, wind_mph: float, rel_humid_percent: float) -> float:
        """
        Calculate feels like temperature.

        Calculates the feels-like temperature based on temperature, wind speed, and
        relative humidity.
        Formulas used come from weather.gov calculators.

        Args:
            tempf (float): temperature in Fahrenheit
            wind_mph (float): wind speed in MPH
            rel_humid_percent (float): relative humidity in percentage (0-100)

        Returns:
            float: feel like temperature in Fahrenheit

        """
        if tempf > HEAT_INDEX_MIN_TEMP_F:
            return AmbientSensorCalculations.heat_index(tempf, rel_humid_percent)
        return AmbientSensorCalculations.wind_chill(tempf, wind_mph)

    @staticmethod
    def wind_chill(tempf: float, wind_mph: float) -> float:
        """
        Calculate wind chill.

        Calculates the wind chill. Below WIND_CHILL_MAX_TEMP_F and
        WIND_CHILL_MIN_WIND_SPEED_MPH wind calls for wind chill calc, otherwise return
        the temperature passed.

        Args:
            tempf (float): temperature in Fahrenheit
            wind_mph (float): wind speed in MPH

        Returns:
            float: wind chill in Fahrenheit

        """
        if tempf < WIND_CHILL_MAX_TEMP_F and wind_mph >= WIND_CHILL_MIN_WIND_SPEED_MPH:
            # calculate the wind chill
            return float(
                round(
                    (
                        35.74
                        + (0.6215 * tempf)
                        - (35.75 * math.pow(wind_mph, 0.16))
                        + (0.4275 * tempf * math.pow(wind_mph, 0.16))
                    ),
                    1,
                )
            )
        # outside the range, return the temp
        return tempf

    @staticmethod
    def lightning_hour(
        lightning_time: str,
        lightning_current_count: int,
        lightning_data: dict[str, int],
    ) -> int:
        """
        Calculate lightning strikes in the last hour.

        Calculates lighting strikes in the last hour based on lightning_data collected
        in the last hour.

        Args:
            lightning_time (str): timestamp of the data coming in
            lightning_current_count (int): number of lightning strikes
            lightning_data (dict[float, int]): dictionary of timestamps with strike
            counts

        Returns:
            int: number of lightning strikes that have happened in the last hour

        """
        lightning_datetime = AmbientSensorConversions.mysql_timestamp_to_datetime(
            lightning_time
        )
        lightning_data[str(lightning_datetime.timestamp())] = lightning_current_count

        # find the time closest to an hour ago to get the count of lightning strikes
        # from
        lightning_data_times = list(lightning_data.keys())
        search_datetime = lightning_datetime - timedelta(hours=1)
        lightning_data_closest_times = {
            abs(
                search_datetime.timestamp() - float(test_datetime)
            ): datetime.fromtimestamp(float(test_datetime), UTC)
            for test_datetime in lightning_data_times
        }
        lightning_data_closest_time = lightning_data_closest_times[
            min(lightning_data_closest_times.keys())
        ]
        _LOGGER.debug(
            "Closest time to %s determined to be %s",
            search_datetime,
            lightning_data_closest_time,
        )

        # calculate the value of the number of strikes that happened in the last hour
        lightning_previous_count = lightning_data[
            str(lightning_data_closest_time.timestamp())
        ]
        if lightning_previous_count > lightning_current_count:
            _LOGGER.debug(
                "Previous lightning value is greater than current value, \
                we must have rolled in the last hour."
            )
            lightning_current_count = lightning_current_count + max(
                lightning_data.values()
            )
        lightning_past_hour = lightning_current_count - lightning_previous_count

        # cleanup the old entries in the lightning_data dict
        for date in [
            timestamp
            for timestamp in lightning_data
            if float(timestamp) < search_datetime.timestamp()
        ]:
            _LOGGER.debug("Removing old entry for %s", date)
            del lightning_data[date]

        return lightning_past_hour

    @staticmethod
    def heat_index(tempf: float, rel_humid_percent: float) -> float:
        """
        Calculate heat index.

        Calculates the heat index. Above HEAT_INDEX_MIN_TEMP_F calls for heat index
        calc, otherwise return the temperature passed.

        Args:
            tempf (float): temperature in Fahrenheit
            rel_humid_percent (float): relative humidity in percentage

        Returns:
            float: heat index in Fahrenheit

        """
        if tempf > HEAT_INDEX_MIN_TEMP_F:
            # calculate the heat index
            rel_humid_dec = rel_humid_percent
            return float(
                round(
                    (
                        -42.379
                        + (2.04901523 * tempf)
                        + (10.14333127 * rel_humid_dec)
                        - (0.22475541 * tempf * rel_humid_dec)
                        - (0.00683783 * math.pow(tempf, 2))
                        - (0.05481717 * math.pow(rel_humid_dec, 2))
                        + (0.00122874 * math.pow(tempf, 2) * rel_humid_dec)
                        + (0.00085282 * tempf * math.pow(rel_humid_dec, 2))
                        - (0.00000199 * math.pow(tempf, 2) * math.pow(rel_humid_dec, 2))
                    ),
                    1,
                )
            )
        # outside the range, return the temp
        return tempf

    @staticmethod
    def dew_point(tempf: float, rel_humid_percent: float) -> float:
        """
        Calculate dew point.

        Calculates the dew point from the temperature in Fahrenheit and relative
        humidity using the Arden Buck equation mentioned here:
        https://ambientweather.com/faqs/question/view/id/1869/.

        Args:
            tempf (float): temperature in Fahrenheit
            rel_humid_percent (float): relative humidity percentage

        Returns:
            float: dew point in Fahrenheit

        """
        tempc = (tempf - 32) * 5 / 9
        const_b = 18.678
        const_c = 257.14
        const_d = 234.5
        gamma_t_rh = math.log(
            (rel_humid_percent / 100)
            * math.pow(
                math.e, (const_b - (tempc / const_d)) * (tempc / (const_c + tempc))
            )
        )
        dew_pt_c = (const_c * gamma_t_rh) / (const_b - gamma_t_rh)
        return float(round(dew_pt_c * 9 / 5 + 32, 1))

    @staticmethod
    def degree_to_cardinal(direction_degree: float) -> str:
        """
        Converts a direction in degrees to its cardinal equivalent.

        Args:
            direction_degree (float): Direction in degrees

        Returns:
            str: Cardinal direction

        """
        direction = [
            "N",
            "NNE",
            "NE",
            "ENE",
            "E",
            "ESE",
            "SE",
            "SSE",
            "S",
            "SSW",
            "SW",
            "WSW",
            "W",
            "WNW",
            "NW",
            "NNW",
            "N",
        ]
        return direction[int((direction_degree + 11.25) / 22.5)]


class AmbientSensorConversions:
    """
    Helper conversion class.

    Class full of static methods for performing conversions from native units to HA
    units where the raw unit is not supported by HA.
    """

    @staticmethod
    def convert(entity_key: str, value: object) -> datetime:
        """
        Calls the correct calculation function and returns the data for it.

        Args:
            entity_key (str): key for the entity to find in the station data
            value (object): data value to convert

        Returns:
            datetime: converted value for the field

        """
        func_dict = {
            TYPE_LIGHTNING_TIME: AmbientSensorConversions.epoch_to_datetime,
            TYPE_DATEUTC: AmbientSensorConversions.mysql_timestamp_to_datetime,
        }

        func = func_dict.get(entity_key)
        args = [value]
        if func:
            if all(arg is not None for arg in args):
                return func(
                    *[
                        float(arg)
                        if isinstance(arg, (int, float, str))
                        and str(arg).replace(".", "", 1).isdigit()
                        else arg
                        for arg in args
                    ]
                )
            _LOGGER.warning(
                "Conversion for %s received None value, returning None", entity_key
            )
            return None

        msg = f"Conversion for {entity_key} is not implemented"
        raise NotImplementedError(msg)

    @staticmethod
    def epoch_to_datetime(epoch: int) -> datetime:
        """
        Converts epoch time to a datetime object in UTC.

        Args:
            epoch (int): epoch time

        Returns:
            datetime: datetime object representing the epoch time in UTC

        """
        return datetime.fromtimestamp(epoch, UTC)

    @staticmethod
    def mysql_timestamp_to_datetime(mysql_timestamp: str) -> datetime:
        """
        Converts a MySQL timestamp string into a datetime object in UTC.

        Args:
            mysql_timestamp (str): MySQL timestamp string

        Returns:
            datetime: datetime object representing the MySQL timestamp string in UTC

        """
        try:
            return datetime.strptime(mysql_timestamp, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=UTC
            )
        except ValueError as error:
            _LOGGER.warning(
                'Failed to convert timestamp "%s" to datetime: %s',
                mysql_timestamp,
                error,
            )
            return datetime.fromtimestamp(0, UTC)
