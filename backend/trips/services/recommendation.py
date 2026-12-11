
def get_route_priority(route):
    risk_summary = route["risk_summary"]
    return (
        risk_summary["severe_miles"],
        risk_summary["high_miles"],
        risk_summary["average_risk"],
        route["duration_seconds"]
    )

def recommend_route(routes):
    eligible_routes = []

    # Step 1:
    
    # Iterate through all routes.
    for route in routes:
        
        if route["risk_summary"]["no_travel_miles"] > 0:
            continue
        else:
            eligible_routes.append(route)

    # Add only eligible routes to eligible_routes.

    # Step 2:
    # If eligible_routes is empty, return None.
    if len(eligible_routes) == 0:
        return None
    

    # Step 3:
    # Compare eligible routes using a tuple
    best_route = min(eligible_routes, key=get_route_priority)


    # containing our four priority parameters.

    # Step 4:
    # Return the best route.
    return best_route
    