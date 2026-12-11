"""HTTP contract tests; providers and the planner never access the network."""

from datetime import datetime, timezone
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from requests.exceptions import (
    ConnectionError,
    ConnectTimeout,
    HTTPError,
    JSONDecodeError,
    ReadTimeout,
    RequestException,
    Timeout,
)
from rest_framework.test import APIClient


@override_settings(ALLOWED_HOSTS=["testserver"])
class TripPlanAPITests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse("trips:plan")
        self.payload = {
            "origin": "Chicago, IL",
            "destination": "Milwaukee, WI",
            "load_lbs": 25000,
        }
        patcher = patch("trips.views.plan_trip")
        self.planner = patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, payload=None):
        return self.client.post(
            self.url, self.payload if payload is None else payload, format="json",
        )

    def assert_sanitized_error(self, response, expected_status, expected_code):
        self.assertEqual(response.status_code, expected_status)
        body = response.json()
        self.assertEqual(set(body), {"error"})
        self.assertEqual(set(body["error"]), {"code", "message"})
        self.assertEqual(body["error"]["code"], expected_code)
        self.assertTrue(body["error"]["message"])
        self.assertNotIn("private-provider-details", response.content.decode())

    def test_success_forwards_validated_inputs_and_serializes_nested_datetimes(self):
        self.planner.return_value = {
            "routes": [{"checkpoints": [{
                "eta": datetime(2030, 1, 1, 10, tzinfo=timezone.utc),
            }]}],
            "recommended_route_id": "route-a",
        }

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.planner.assert_called_once_with(
            **self.payload, departure_time=None, interval_miles=25,
        )
        self.assertEqual(response.json(), {
            "routes": [{"checkpoints": [{"eta": "2030-01-01T10:00:00Z"}]}],
            "recommended_route_id": "route-a",
        })

    def test_invalid_inputs_keep_serializer_errors_without_calling_planner(self):
        response = self.post({**self.payload, "origin": "", "interval_miles": 15})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()), {"origin", "interval_miles"})
        self.planner.assert_not_called()

    def test_get_is_not_allowed_and_does_not_call_planner(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)
        self.planner.assert_not_called()

    def test_timeouts_return_504_including_connection_timeouts(self):
        for error_type in (Timeout, ConnectTimeout, ReadTimeout):
            with self.subTest(error_type=error_type):
                self.planner.side_effect = error_type("private-provider-details")
                self.assert_sanitized_error(self.post(), 504, "provider_timeout")

    def test_connection_failure_returns_503(self):
        self.planner.side_effect = ConnectionError("private-provider-details")

        self.assert_sanitized_error(self.post(), 503, "provider_unavailable")

    def test_provider_http_errors_return_sanitized_502_instead_of_client_auth_errors(self):
        for upstream_status in (401, 403, 429, 500, 503):
            with self.subTest(upstream_status=upstream_status):
                self.planner.side_effect = HTTPError(
                    "private-provider-details",
                    response=Mock(status_code=upstream_status),
                )
                self.assert_sanitized_error(self.post(), 502, "provider_error")

    def test_other_request_failures_return_502(self):
        self.planner.side_effect = RequestException("private-provider-details")

        self.assert_sanitized_error(self.post(), 502, "provider_error")

    def test_invalid_provider_json_returns_502_before_value_error_handler(self):
        # requests' JSONDecodeError inherits from both RequestException and ValueError.
        self.planner.side_effect = JSONDecodeError(
            "private-provider-details", "private-provider-details", 0,
        )

        self.assert_sanitized_error(self.post(), 502, "invalid_provider_response")

    def test_unmatched_locations_and_missing_routes_return_sanitized_400(self):
        for message in (
            "Location not found: private-provider-details",
            "Unable to find a reliable match: private-provider-details",
            "No routes found",
            "Routes not available",
        ):
            with self.subTest(message=message):
                self.planner.side_effect = ValueError(message)
                self.assert_sanitized_error(self.post(), 400, "trip_unavailable")

    def test_partial_and_unavailable_assessments_remain_successful_responses(self):
        for assessment_status in ("partial", "unavailable"):
            with self.subTest(assessment_status=assessment_status):
                result = {
                    "assessment_status": assessment_status,
                    "routes": [{"id": "route-a", "assessment_status": "unavailable"}],
                    "recommended_route_id": None,
                    "no_recommendation_reason": "assessment_unavailable",
                    "warnings": [{"code": "weather_unavailable"}],
                    "forecast": {"status": "unavailable"},
                }
                self.planner.return_value = result

                response = self.post()

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), result)

    def test_unexpected_programming_errors_are_not_mislabeled_as_provider_failures(self):
        self.planner.side_effect = RuntimeError("Unexpected planner bug")

        with self.assertRaisesMessage(RuntimeError, "Unexpected planner bug"):
            self.post()
