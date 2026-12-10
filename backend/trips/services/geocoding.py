import requests
from django.conf import settings


def get_coordinates(location):
    url = "https://geocode.search.hereapi.com/v1/geocode"

    params = {
        "q": location,
        "apiKey": settings.HERE_API_KEY,
    }

    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()

    data = response.json()
    items = data.get("items", [])

    if not items:
        raise ValueError(f"Location not found: {location}")

    result = items[0]

    score = result.get("scoring", {}).get("queryScore", 0)

    if score < 0.7:
        raise ValueError(f"Unable to find a reliable match: {location}")

    return result["position"]



# get_coordinates("Chicago, USA")
# get_coordinates("Detroit, USA")
# get_coordinates("Jaipur, India")
# get_coordinates("Chcago")
# get_coordinates("xyzabc123456789")