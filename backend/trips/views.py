from requests.exceptions import ConnectionError, JSONDecodeError, RequestException, Timeout
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .serializers import TripPlanSerializer
from .services.trip_planner import plan_trip


@api_view(["POST"])
def plan_trip_view(request):
    serializer = TripPlanSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        result = plan_trip(**serializer.validated_data)
    except JSONDecodeError:
        error_status = status.HTTP_502_BAD_GATEWAY
        code = "invalid_provider_response"
        message = "A routing or location provider returned an invalid response. Please try again."
    except Timeout:
        error_status = status.HTTP_504_GATEWAY_TIMEOUT
        code = "provider_timeout"
        message = "A routing or location provider took too long to respond. Please try again."
    except ConnectionError:
        error_status = status.HTTP_503_SERVICE_UNAVAILABLE
        code = "provider_unavailable"
        message = "A routing or location provider could not be reached. Please try again."
    except RequestException:
        error_status = status.HTTP_502_BAD_GATEWAY
        code = "provider_error"
        message = "A routing or location provider request failed. Please try again later."
    except ValueError:
        # Existing services use ValueError for unmatched locations and missing routes.
        error_status = status.HTTP_400_BAD_REQUEST
        code = "trip_unavailable"
        message = "Unable to plan this trip. Check the locations and departure time."
    else:
        return Response(result)

    return Response(
        {"error": {"code": code, "message": message}},
        status=error_status,
    )


