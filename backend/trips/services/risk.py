LOW = 0
MODERATE = 1
HIGH = 2
SEVERE = 3
NO_TRAVEL = 4

RISK_LEBELS = {
    LOW:"Low",
    MODERATE:"Moderate",
    HIGH:"High",
    SEVERE:"Severe",
    NO_TRAVEL:"No Travel",
}

def calculate_wind_risk(wind_mph, load_lbs):

    # No Travel conditions
    if wind_mph >= 55:
        return NO_TRAVEL

    elif wind_mph >= 45 and load_lbs > 30000:
        return NO_TRAVEL

    # Severe conditions
    elif wind_mph >= 45:
        return SEVERE

    elif wind_mph >= 35 and load_lbs > 40000:
        return SEVERE

    # High condition
    elif wind_mph >= 35:
        return HIGH

    # Moderate condition
    elif wind_mph >= 25:
        return MODERATE

    # Low condition
    else:
        return LOW

def calculate_rain_risk(rain_in_hr):
    if rain_in_hr > 1:
        return NO_TRAVEL
    elif rain_in_hr >= 0.5:
        return SEVERE
    elif rain_in_hr >= 0.25:
        return HIGH 
    elif rain_in_hr >= 0.10:
        return MODERATE
    else:
        return LOW

def calculate_snow_risk(snow_in_hr):
    if snow_in_hr > 3.0:
        return NO_TRAVEL
    elif snow_in_hr >= 2.0:
        return SEVERE
    elif snow_in_hr >= 1.0:
        return HIGH
    elif snow_in_hr >= 0.5:
        return MODERATE
    else:
        return LOW

def calculate_weather_risk(weather,load_lbs):
    wind_mph = weather["wind_mph"]
    rain_in_hr = weather["rain_in_hr"]
    snow_in_hr = weather["snow_in_hr"]


    wind_risk = calculate_wind_risk(wind_mph,load_lbs)
    rain_risk = calculate_rain_risk(rain_in_hr)
    snow_risk = calculate_snow_risk(snow_in_hr)

    max_risk = max(wind_risk,max(rain_risk,snow_risk))

    result_risk = {
        "wind_risk":wind_risk,
        "rain_risk":rain_risk,
        "snow_risk":snow_risk,
        "risk_score":max_risk,
        "risk_level":RISK_LEBELS[max_risk]
    }
    return result_risk
weather = {
    "wind_mph": 38,
    "rain_in_hr": 0.65,
    "snow_in_hr": 0.2
}

print(calculate_weather_risk(weather, 25000))

def assess_checkpoint_risks(checkpoints, load_lbs):
    assessed_checkpoints = []

    for checkpoint in checkpoints:

        risk = calculate_weather_risk(
            checkpoint["weather"],
            load_lbs
        )

        assessed = checkpoint.copy()

        assessed["risk"] = risk

        assessed_checkpoints.append(assessed)

    return assessed_checkpoints


def assess_route_risk(checkpoints):

    if len(checkpoints) < 2:
        raise ValueError("At least two checkpoints are required")

    risk_miles = {
        LOW: 0,
        MODERATE: 0,
        HIGH: 0,
        SEVERE: 0,
        NO_TRAVEL: 0,
    }

    total_distance = 0
    weighted_risk = 0

    for i in range(1, len(checkpoints)):

        previous = checkpoints[i - 1]
        current = checkpoints[i]

        segment_distance = (
            current["distance_miles"]
            - previous["distance_miles"]
        )

        if segment_distance <= 0:
            raise ValueError("Invalid checkpoint distances")

        segment_risk = max(
            previous["risk"]["risk_score"],
            current["risk"]["risk_score"]
        )

        risk_miles[segment_risk] += segment_distance

        weighted_risk += segment_distance * segment_risk

        total_distance += segment_distance

    average_risk = weighted_risk / total_distance

    return {
        "low_miles": risk_miles[LOW],
        "moderate_miles": risk_miles[MODERATE],
        "high_miles": risk_miles[HIGH],
        "severe_miles": risk_miles[SEVERE],
        "no_travel_miles": risk_miles[NO_TRAVEL],
        "average_risk": average_risk,
        "max_risk": max(
            checkpoint["risk"]["risk_score"]
            for checkpoint in checkpoints
        ),
        "has_no_travel": risk_miles[NO_TRAVEL] > 0,
    }