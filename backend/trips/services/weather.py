import requests

from datetime import datetime, timezone, timedelta
from math import isfinite

WEATHER_BATCH_SIZE = 25


class WeatherUnavailableError(Exception):
    """Forecast data could not be obtained or used for an assessment."""


def _request_weather(url, params, timeout):
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise WeatherUnavailableError("Weather provider unavailable") from exc

    try:
        return response.json()
    except ValueError as exc:
        raise WeatherUnavailableError("Invalid weather provider response") from exc


def _extract_hourly(data):
    hourly = data.get("hourly") if isinstance(data, dict) else None
    if not isinstance(hourly, dict):
        raise WeatherUnavailableError("No hourly weather data found")

    times = hourly.get("time")
    if (not isinstance(times, list) or not times
            or any(not isinstance(value, str) for value in times)):
        raise WeatherUnavailableError("Invalid hourly forecast timestamps")

    for name in ("wind_speed_10m", "rain", "showers", "snowfall"):
        values = hourly.get(name)
        if not isinstance(values, list) or len(values) != len(times):
            raise WeatherUnavailableError("Incomplete hourly weather data")
    return hourly


def _normalize_forecast(data):
    """Convert provider metadata/values to UTC, mph and inches before reuse."""
    hourly = _extract_hourly(data)
    if data.get("utc_offset_seconds") != 0:
        raise WeatherUnavailableError("Expected UTC weather forecast")
    units = data.get("hourly_units")
    if not isinstance(units, dict):
        raise WeatherUnavailableError("Weather units unavailable")

    conversions = {
        "wind_speed_10m": {"mp/h": 1, "mph": 1, "km/h": 1 / 1.609344,
                           "m/s": 3.6 / 1.609344, "kn": 1.852 / 1.609344},
        "rain": {"inch": 1, "mm": 1 / 25.4},
        "showers": {"inch": 1, "mm": 1 / 25.4},
        "snowfall": {"inch": 1, "cm": 1 / 2.54},
    }
    normalized = {"time": []}
    previous = None
    for timestamp in hourly["time"]:
        try:
            instant = datetime.fromisoformat(timestamp)
        except ValueError as exc:
            raise WeatherUnavailableError("Invalid forecast timestamp") from exc
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=timezone.utc)
        instant = instant.astimezone(timezone.utc)
        if (instant.minute or instant.second or instant.microsecond
                or (previous is not None and instant <= previous)):
            raise WeatherUnavailableError("Invalid hourly forecast timeline")
        normalized["time"].append(instant.strftime("%Y-%m-%dT%H:%M"))
        previous = instant

    for name, factors in conversions.items():
        unit = units.get(name)
        factor = factors.get(unit) if isinstance(unit, str) else None
        if factor is None:
            raise WeatherUnavailableError("Unsupported weather units")
        values = []
        for value in hourly[name]:
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not isfinite(value) or value < 0):
                values.append(None)
            else:
                converted = value * factor
                values.append(converted if isfinite(converted) else None)
        normalized[name] = values
    return normalized


def location_key(location):
    """Deduplicate requested positions at roughly one-metre precision."""
    return (round(location["lat"], 5), round(location["lng"], 5))


class ForecastCache:
    """One trip's forecasts, including failed locations so they are not retried."""

    def __init__(self, batch_size=WEATHER_BATCH_SIZE):
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
            raise ValueError("Weather batch size must be a positive integer")
        self.batch_size = batch_size
        self._forecasts = {}

    def prefetch(self, locations):
        pending = {}
        for location in locations:
            key = location_key(location)
            if key not in self._forecasts:
                pending[key] = {"lat": key[0], "lng": key[1]}

        keys = list(pending)
        for start in range(0, len(keys), self.batch_size):
            batch_keys = keys[start:start + self.batch_size]
            batch = [pending[key] for key in batch_keys]
            try:
                forecasts = fetch_weather_batch(batch, allow_partial=True)
                if len(forecasts) != len(batch):
                    raise WeatherUnavailableError("Weather response count mismatch")
            except WeatherUnavailableError:
                forecasts = [None] * len(batch)
            self._forecasts.update(zip(batch_keys, forecasts))

    def get(self, location):
        return self._forecasts.get(location_key(location))

    def get_forecasts(self, locations):
        self.prefetch(locations)
        forecasts = [self.get(location) for location in locations]
        if any(forecast is None for forecast in forecasts):
            raise WeatherUnavailableError("Weather forecast unavailable for route")
        return forecasts


def fetch_weather(lat, lng):

    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": lat,
        "longitude": lng,
        "hourly": "wind_speed_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "forecast_days": 7,
    }

    data = _request_weather(url, params, timeout=15)
    return _normalize_forecast(data)

def get_weather_at_eta(hourly, eta):

    # Step 1: Convert ETA into UTC
    eta_datetime = datetime.fromisoformat(eta)

    if eta_datetime.utcoffset() is None:
        raise ValueError("ETA must contain timezone information")

    eta_utc = eta_datetime.astimezone(timezone.utc)
    hourly = _extract_hourly({"hourly": hourly})

    # Step 2: Find previous and next hourly timestamps
    lower_hour = eta_utc.replace(
        minute=0,
        second=0,
        microsecond=0
    )

    upper_hour = lower_hour + timedelta(hours=1)

    # Step 3: Find the nearest hour for wind
    if eta_utc - lower_hour >= timedelta(minutes=30):
        wind_hour = upper_hour
    else:
        wind_hour = lower_hour

    # Step 4: Find the precipitation hour
    if eta_utc == lower_hour:
        precipitation_hour = lower_hour
    else:
        precipitation_hour = upper_hour

    # Step 5: Convert timestamps into API format
    wind_time = wind_hour.strftime("%Y-%m-%dT%H:%M")

    precipitation_time = precipitation_hour.strftime(
        "%Y-%m-%dT%H:%M"
    )

    # Step 6: Find indices
    times = hourly["time"]

    if wind_time not in times or precipitation_time not in times:
        raise WeatherUnavailableError("Weather forecast unavailable for ETA")

    wind_index = times.index(wind_time)
    precipitation_index = times.index(precipitation_time)

    # Step 7: Extract weather values
    wind = hourly["wind_speed_10m"][wind_index]
    rain = hourly["rain"][precipitation_index]
    showers = hourly["showers"][precipitation_index]
    snow = hourly["snowfall"][precipitation_index]

    for value in (wind, rain, showers, snow):
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not isfinite(value) or value < 0):
            raise WeatherUnavailableError("Invalid or missing weather forecast value")
    if not isfinite(rain + showers):
        raise WeatherUnavailableError("Invalid precipitation forecast")

    # Step 8: Return weather data
    return {
        "wind_mph": wind,
        "rain_in_hr": rain + showers,
        "snow_in_hr": snow,
    }


def fetch_weather_batch(checkpoints, *, allow_partial=False):

    if not checkpoints:
        return []

    url = "https://api.open-meteo.com/v1/forecast"

    # Step 1: Extract latitudes and longitudes
    latitudes = []
    longitudes = []

    for checkpoint in checkpoints:
        latitudes.append(str(checkpoint["lat"]))
        longitudes.append(str(checkpoint["lng"]))


    # Step 2: Convert them into comma-separated strings
    latitude_string = ",".join(latitudes)
    longitude_string = ",".join(longitudes)
    params = {
        "latitude": latitude_string,
        "longitude": longitude_string,
        "hourly": "wind_speed_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "forecast_days": 7,
    }

    # Step 3: Send GET request with timeout=30
    data = _request_weather(url, params, timeout=30)


    # Step 6: Handle single-location response

    if isinstance(data,dict):
        data = [data]

    if not isinstance(data, list) or len(data) != len(checkpoints):
        raise WeatherUnavailableError("Weather response count mismatch")
    # Step 7: Extract hourly data for each location
    hourly_forecasts = []

    for location in data:
        try:
            hourly = _normalize_forecast(location)
        except WeatherUnavailableError:
            if not allow_partial:
                raise
            hourly = None
        hourly_forecasts.append(hourly)

    return hourly_forecasts
    # Step 8: Return list of hourly forecasts


def enrich_checkpoints(checkpoints, *, weather_cache=None):
    forecasts = (fetch_weather_batch(checkpoints) if weather_cache is None
                 else weather_cache.get_forecasts(checkpoints))
    if len(forecasts) != len(checkpoints):
        raise WeatherUnavailableError("Weather response count mismatch")
    enriched_checkpoints = []

    for checkpoint,hourly in zip(checkpoints,forecasts):
        weather = get_weather_at_eta(hourly, checkpoint["eta"].isoformat())
        enriched = checkpoint.copy()
        enriched['weather'] = weather

        enriched_checkpoints.append(enriched)
    
    return enriched_checkpoints

