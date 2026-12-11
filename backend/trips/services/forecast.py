"""Build bounded corridor samples and reusable 0-48h combined-risk frames."""

from datetime import timedelta, timezone
from math import atan2, cos, degrees, radians, sin

from geopy.distance import geodesic

from .checkpoints import METERS_PER_MILE, generate_checkpoints
from .risk import RISK_LEBELS, calculate_weather_risk
from .weather import WeatherUnavailableError, get_weather_at_eta, location_key


FORECAST_HOURS = 48
MAX_CORRIDOR_SAMPLES = 120
CORRIDOR_INTERVAL_MILES = 25
CORRIDOR_OFFSET_MILES = 5


def forecast_timeline(planning_time):
    if planning_time.utcoffset() is None:
        raise ValueError("Forecast planning time must be timezone-aware")
    reference = planning_time.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0,
    )
    return [reference + timedelta(hours=hour) for hour in range(FORECAST_HOURS + 1)]


def _bearing(start, end):
    lat1, lat2 = radians(start["lat"]), radians(end["lat"])
    delta = radians(end["lng"] - start["lng"])
    return degrees(atan2(sin(delta) * cos(lat2),
                         cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(delta)))


def corridor_locations(routes, reference_time, max_samples=MAX_CORRIDOR_SAMPLES):
    """Sample route centre lines plus points five miles to either side."""
    if not routes:
        return [], []
    budget = max_samples // (3 * len(routes))
    if budget < 2:
        raise ValueError("Corridor sample budget must cover every route's endpoints")
    locations = {}
    spacing_by_route = []
    for route in routes:
        miles = route["distance_meters"] / METERS_PER_MILE
        spacing = max(CORRIDOR_INTERVAL_MILES, miles / (budget - 1))
        centers = generate_checkpoints(route, reference_time, spacing)
        # Floating-point interval division can generate one extra endpoint.
        if len(centers) > budget:
            centers = [centers[round(index * (len(centers) - 1) / (budget - 1))]
                       for index in range(budget)]
        spacing_by_route.append({"route_id": route["id"], "interval_miles": spacing})
        for index, center in enumerate(centers):
            before = centers[max(0, index - 1)]
            after = centers[min(len(centers) - 1, index + 1)]
            bearing = _bearing(before, after)
            points = [(center["lat"], center["lng"])]
            for side in (-90, 90):
                point = geodesic(miles=CORRIDOR_OFFSET_MILES).destination(
                    points[0], bearing + side,
                )
                points.append((point.latitude, point.longitude))
            for lat, lng in points:
                key = location_key({"lat": lat, "lng": lng})
                if key not in locations:
                    locations[key] = {"lat": key[0], "lng": key[1], "route_ids": []}
                if route["id"] not in locations[key]["route_ids"]:
                    locations[key]["route_ids"].append(route["id"])
    return list(locations.values()), spacing_by_route


def build_corridor_forecast(routes, planning_time, load_lbs, weather_cache):
    timeline = forecast_timeline(planning_time)
    locations, spacing = corridor_locations(routes, timeline[0])
    weather_cache.prefetch(locations)
    samples = []
    available_counts = [0] * len(timeline)
    for location in locations:
        hourly = weather_cache.get(location)
        scores = []
        for index, timestamp in enumerate(timeline):
            score = None
            if hourly is not None:
                try:
                    weather = get_weather_at_eta(hourly, timestamp.isoformat())
                except WeatherUnavailableError:
                    pass
                else:
                    score = calculate_weather_risk(weather, load_lbs)["risk_score"]
                    available_counts[index] += 1
            scores.append(score)
        samples.append({**location, "risk_scores": scores})

    available = sum(available_counts)
    total = len(samples) * len(timeline)
    if available == 0:
        status = "unavailable"
    elif available == total:
        status = "complete"
    else:
        status = "partial"
    return {
        "reference_time": timeline[0].isoformat(),
        "reference_basis": "planning_utc_hour",
        "timestamps": [timestamp.isoformat() for timestamp in timeline],
        "horizon_hours": FORECAST_HOURS,
        "step_hours": 1,
        "metric": "combined_weather_risk",
        "load_lbs": load_lbs,
        "status": status,
        "risk_scale": [{"score": score, "label": label} for score, label in RISK_LEBELS.items()],
        "available_sample_counts": available_counts,
        "sampling": {
            "method": "route_centers_and_lateral_offsets",
            "target_interval_miles": CORRIDOR_INTERVAL_MILES,
            "lateral_offset_miles": CORRIDOR_OFFSET_MILES,
            "max_samples": MAX_CORRIDOR_SAMPLES,
            "spacing_by_route": spacing,
        },
        "samples": samples,
    }
