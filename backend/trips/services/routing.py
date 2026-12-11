import requests
from django.conf import settings
from django.utils import timezone
import flexpolyline

def get_routes(origin, destination, departure_time=None):

    if departure_time is None:
        departure_time = timezone.now().isoformat()

    url = "https://router.hereapi.com/v8/routes"

    params = {
        "transportMode": "truck",
        "origin": f"{origin['lat']},{origin['lng']}",
        "destination": f"{destination['lat']},{destination['lng']}",
        "alternatives": 2,
        "routingMode": "fast",
        "return": "polyline,summary",
        "departureTime": departure_time,
        "apiKey": settings.HERE_API_KEY,
    }

    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()

    routes = response.json().get("routes", [])

    if not routes:
        raise ValueError("No routes found")

    return routes

def process_route(route):
    total_distance = 0
    total_duration = 0
    coordinates = []

    for section in route['sections']:
        summary = section["summary"]

        total_distance += summary['length']
        total_duration += summary['duration']
        decoded = flexpolyline.decode(section["polyline"])
        if coordinates and decoded and coordinates[-1] ==  decoded[0]:
            coordinates.extend(decoded[1:])
        else:
            coordinates.extend(decoded)

    return {
        "id": route['id'],
        "distance_meters": total_distance,
        "duration_seconds": total_duration,
        "coordinates": coordinates,
    }


