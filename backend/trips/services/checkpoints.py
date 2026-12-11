from geopy.distance import geodesic
from datetime import timedelta
from math import ceil, isfinite
METERS_PER_MILE = 1609.344
def calculate_cumulative_distances(coordinates):
    cumulative_distances = [0]
    if not coordinates:
        return []
    for i in range(1,len(coordinates)):
        distance = geodesic(
            coordinates[i-1],
            coordinates[i]
        ).meters
        cumulative_distances.append(cumulative_distances[-1] + distance)
    
    return cumulative_distances


def interpolate_coordinates(point1,point2, fraction):
    # point1 & point2 as tuple containing lat and long and fraction how much we haveto travel from starting points
    lat1,long1 = point1
    lat2,long2 = point2

    new_lat = lat1 + fraction*(lat2-lat1)
    new_long = long1 + fraction*(long2-long1)

    return (new_lat,new_long)

def generate_checkpoints(route, departure_time, interval_miles=25):

    coordinates = route["coordinates"]
    total_distance = route["distance_meters"]
    total_duration = route["duration_seconds"]

    if not isfinite(interval_miles) or interval_miles <= 0:
        raise ValueError("interval_miles must be positive and finite")
    if not isfinite(total_distance) or total_distance < 0:
        raise ValueError("distance_meters must be non-negative and finite")
    if not isfinite(total_duration) or total_duration < 0:
        raise ValueError("duration_seconds must be non-negative and finite")
    if not coordinates:
        return []

    cumulative_distances = calculate_cumulative_distances(coordinates)
    geometry_distance = cumulative_distances[-1]
    if total_distance > 0 and geometry_distance == 0:
        raise ValueError("A positive-distance route must have distinct coordinates")

    interval_meters = interval_miles * METERS_PER_MILE
    checkpoints = []
    segment = 0

    # Include the destination once, even when the last interval is shorter.
    for index in range(ceil(total_distance / interval_meters) + 1):
        
        target_distance = min(index * interval_meters, total_distance)
        progress = target_distance / total_distance if total_distance else 0
        normalized_distance = progress * geometry_distance

        if target_distance == 0:
            latitude, longitude = coordinates[0]
        elif target_distance == total_distance:
            latitude, longitude = coordinates[-1]
        else:
            # Skip repeated coordinates and advance to the surrounding segment.
            while cumulative_distances[segment + 1] <= normalized_distance:
                segment += 1
            segment_length = (
                cumulative_distances[segment + 1] - cumulative_distances[segment]
            )
            fraction = (
                normalized_distance - cumulative_distances[segment]
            ) / segment_length
            latitude, longitude = interpolate_coordinates(
                coordinates[segment], coordinates[segment + 1], fraction
            )

        checkpoints.append({
            "lat": latitude,
            "lng": longitude,
            "distance_miles": target_distance / METERS_PER_MILE,
            "eta": departure_time + timedelta(seconds=progress * total_duration),
        })

    return checkpoints
