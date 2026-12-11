from django.utils import timezone
from datetime import timezone as dt_timezone

from .routing import process_route
from .checkpoints import generate_checkpoints
from .weather import ForecastCache, WeatherUnavailableError, enrich_checkpoints
from .forecast import build_corridor_forecast
from .risk import assess_checkpoint_risks, assess_route_risk
from .geocoding import get_coordinates
from .routing import get_routes
from .recommendation import recommend_route

def resolve_departure_time(departure_time=None):

    if departure_time is None:
        return timezone.now().astimezone(dt_timezone.utc)

    if timezone.is_naive(departure_time):
        raise ValueError("Departure time must be timezone-aware.")

    return departure_time.astimezone(dt_timezone.utc)


def prepare_route(raw_route, departure_time, load_lbs, interval_miles=25, *, weather_cache=None):
    """Prepare one raw route with checkpoint weather, risks and a risk summary."""
    route = process_route(raw_route)
    checkpoints = generate_checkpoints(route, departure_time, interval_miles)
    if weather_cache is None:
        checkpoints = enrich_checkpoints(checkpoints)
    else:
        checkpoints = enrich_checkpoints(checkpoints, weather_cache=weather_cache)
    checkpoints = assess_checkpoint_risks(checkpoints, load_lbs)
    risk_summary = assess_route_risk(checkpoints)

    route["checkpoints"] = checkpoints
    route["risk_summary"] = risk_summary
    return route

def plan_trip(origin, destination, load_lbs, departure_time=None, interval_miles=25):
    """Assess each route, retaining alternatives whose forecasts are unavailable."""
    planning_time = timezone.now()
    effective_departure = resolve_departure_time(
        planning_time if departure_time is None else departure_time,
    )
    weather_cache = ForecastCache()
    origin_coordinates = get_coordinates(origin)
    destination_coordinates = get_coordinates(destination)


    raw_routes = get_routes(origin_coordinates,destination_coordinates,effective_departure.isoformat())

    if not raw_routes:
        raise ValueError("Routes not available")

    routes = []
    assessed_routes = []
    warnings = []

    for raw_route in raw_routes:
        try:
            route = prepare_route(
                raw_route, effective_departure, load_lbs, interval_miles,
                weather_cache=weather_cache,
            )
        except WeatherUnavailableError:
            # Preserve geometry without retrying the failed weather request.
            route = process_route(raw_route)
            route.update({
                "assessment_status": "unavailable",
                "checkpoints": None,
                "risk_summary": None,
            })
            warnings.append({
                "route_id": route["id"],
                "code": "weather_unavailable",
                "message": (
                    "Weather assessment unavailable for this route; "
                    "alternatives could not be fully compared."
                ),
            })
        else:
            route["assessment_status"] = "complete"
            assessed_routes.append(route)
        routes.append(route)

    best_route = recommend_route(assessed_routes)
    recommended_route_id = (
        best_route["id"] if best_route is not None else None
    )

    if not assessed_routes:
        assessment_status = "unavailable"
    elif warnings:
        assessment_status = "partial"
    else:
        assessment_status = "complete"

    no_recommendation_reason = None
    if best_route is None:
        if not assessed_routes:
            no_recommendation_reason = "assessment_unavailable"
        elif warnings:
            no_recommendation_reason = "no_assessed_eligible_route"
        else:
            no_recommendation_reason = "all_routes_prohibited"

    forecast = build_corridor_forecast(routes, planning_time, load_lbs, weather_cache)
    if forecast["status"] != "complete":
        warnings.append({
            "code": "corridor_forecast_incomplete",
            "message": "Some corridor forecast frames are unavailable; missing values are not Low risk.",
        })

    return {
        "effective_departure_time": effective_departure.isoformat(),
        "routes": routes,
        "recommended_route_id": recommended_route_id,
        "assessment_status": assessment_status,
        "no_recommendation_reason": no_recommendation_reason,
        "warnings": warnings,
        "forecast": forecast,
    }



    
