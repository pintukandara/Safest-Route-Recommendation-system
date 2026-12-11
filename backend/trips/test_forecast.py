"""Forecast frame, reuse and API tests; no real provider requests or database."""

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import flexpolyline
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from geopy.distance import geodesic
from requests.exceptions import Timeout
from rest_framework.test import APIClient

from .services.checkpoints import METERS_PER_MILE
from .services.forecast import (
    MAX_CORRIDOR_SAMPLES,
    build_corridor_forecast,
    corridor_locations,
    forecast_timeline,
)
from .services.weather import (
    ForecastCache,
    WeatherUnavailableError,
    enrich_checkpoints,
    fetch_weather,
    fetch_weather_batch,
    get_weather_at_eta,
    location_key,
)


REFERENCE = datetime(2030, 1, 1, 10, tzinfo=timezone.utc)


def hourly_fixture(hours=49, wind=20):
    return {
        "time": [(REFERENCE + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M")
                 for hour in range(hours)],
        "wind_speed_10m": [wind] * hours,
        "rain": [0] * hours,
        "showers": [0] * hours,
        "snowfall": [0] * hours,
    }


def provider_fixture(hourly=None):
    return {
        "hourly": hourly if hourly is not None else hourly_fixture(),
        "utc_offset_seconds": 0,
        "hourly_units": {
            "wind_speed_10m": "mp/h", "rain": "inch",
            "showers": "inch", "snowfall": "inch",
        },
    }


def route_fixture(route_id="a", miles=50, coordinates=None, duration=3600):
    return {
        "id": route_id, "distance_meters": miles * METERS_PER_MILE,
        "duration_seconds": duration,
        "coordinates": coordinates or [(0, 0), (1, 0), (1, 1)],
    }


class ForecastProviderTests(SimpleTestCase):
    @patch("trips.services.weather.requests.get")
    def test_metadata_converts_metric_values_to_mph_and_inches(self, get):
        payload = provider_fixture()
        payload["hourly_units"] = {
            "wind_speed_10m": "km/h", "rain": "mm",
            "showers": "mm", "snowfall": "cm",
        }
        payload["hourly"].update({
            "wind_speed_10m": [16.09344] * 49,
            "rain": [2.54] * 49, "showers": [3.81] * 49,
            "snowfall": [2.54] * 49,
        })
        original = deepcopy(payload)
        get.return_value.json.return_value = payload

        hourly = fetch_weather(0, 0)
        weather = get_weather_at_eta(hourly, REFERENCE.isoformat())

        self.assertAlmostEqual(weather["wind_mph"], 10)
        self.assertAlmostEqual(weather["rain_in_hr"], 0.25)
        self.assertAlmostEqual(weather["snow_in_hr"], 1)
        self.assertEqual(payload, original)
        self.assertEqual(get.call_args.kwargs["params"]["timezone"], "GMT")
        self.assertEqual(get.call_args.kwargs["params"]["precipitation_unit"], "inch")

    @patch("trips.services.weather.requests.get")
    def test_missing_or_unsupported_units_and_non_utc_responses_are_rejected(self, get):
        for field, value in (("hourly_units", None), ("utc_offset_seconds", 3600)):
            with self.subTest(field=field):
                payload = provider_fixture()
                payload[field] = value
                get.return_value.json.return_value = payload
                with self.assertRaises(WeatherUnavailableError):
                    fetch_weather(0, 0)
        for unit in (None, "unknown", [], {}):
            with self.subTest(unit=unit):
                payload = provider_fixture()
                payload["hourly_units"]["snowfall"] = unit
                get.return_value.json.return_value = payload
                with self.assertRaises(WeatherUnavailableError):
                    fetch_weather(0, 0)

    @patch("trips.services.weather.requests.get")
    def test_malformed_duplicate_or_non_hourly_timestamps_are_rejected(self, get):
        for times in (("bad", "2030-01-01T11:00"),
                      ("2030-01-01T10:00", "2030-01-01T10:00"),
                      ("2030-01-01T11:00", "2030-01-01T10:00"),
                      ("2030-01-01T10:15", "2030-01-01T11:00")):
            with self.subTest(times=times):
                payload = provider_fixture(hourly_fixture(hours=2))
                payload["hourly"]["time"] = list(times)
                get.return_value.json.return_value = payload
                with self.assertRaises(WeatherUnavailableError):
                    fetch_weather(0, 0)

    @patch("trips.services.weather.requests.get")
    def test_bad_location_does_not_discard_other_batch_locations(self, get):
        good = provider_fixture()
        get.return_value.json.return_value = [good, {"error": True}]
        points = [{"lat": 0, "lng": 0}, {"lat": 1, "lng": 1}]
        with self.assertRaises(WeatherUnavailableError):
            fetch_weather_batch(points)
        self.assertEqual(fetch_weather_batch(points, allow_partial=True), [good["hourly"], None])

    @patch("trips.services.weather.requests.get")
    def test_invalid_values_stay_missing_after_normalization(self, get):
        for value in (None, -1, float("nan"), float("inf"), "0", True):
            with self.subTest(value=value):
                payload = provider_fixture()
                payload["hourly"]["snowfall"][0] = value
                get.return_value.json.return_value = payload
                hourly = fetch_weather(0, 0)
                self.assertIsNone(hourly["snowfall"][0])
                with self.assertRaises(WeatherUnavailableError):
                    get_weather_at_eta(hourly, REFERENCE.isoformat())

    def test_precipitation_uses_interval_end_and_wind_uses_nearest_hour(self):
        hourly = hourly_fixture(hours=2)
        hourly.update({"wind_speed_10m": [20, 30], "rain": [0.1, 0.2],
                       "showers": [0.1, 0.1], "snowfall": [0.5, 1]})
        for minute, wind, rain, snow in ((0, 20, 0.2, 0.5), (15, 20, 0.3, 1), (30, 30, 0.3, 1)):
            with self.subTest(minute=minute):
                eta = REFERENCE + timedelta(minutes=minute)
                result = get_weather_at_eta(hourly, eta.isoformat())
                self.assertEqual(result["wind_mph"], wind)
                self.assertAlmostEqual(result["rain_in_hr"], rain)
                self.assertEqual(result["snow_in_hr"], snow)


class ForecastCacheTests(SimpleTestCase):
    @patch("trips.services.weather.fetch_weather_batch")
    def test_deduplicates_batches_and_preserves_requested_order(self, fetch):
        def forecasts(points, *, allow_partial):
            self.assertTrue(allow_partial)
            return [hourly_fixture(wind=point["lat"]) for point in points]
        fetch.side_effect = forecasts
        points = [{"lat": index, "lng": 0} for index in range(5)]
        cache = ForecastCache(batch_size=2)
        cache.prefetch(points + [points[0], {"lat": 0.000001, "lng": 0}])
        result = cache.get_forecasts([points[4], points[0], points[2]])

        self.assertEqual(fetch.call_count, 3)
        self.assertEqual([len(call.args[0]) for call in fetch.call_args_list], [2, 2, 1])
        self.assertEqual([hourly["wind_speed_10m"][0] for hourly in result], [4, 0, 2])

    @patch("trips.services.weather.fetch_weather_batch")
    def test_failed_chunk_does_not_lose_successful_chunks_or_get_retried(self, fetch):
        fetch.side_effect = [WeatherUnavailableError("Private details"), [hourly_fixture()]]
        points = [{"lat": index, "lng": 0} for index in range(3)]
        cache = ForecastCache(batch_size=2)
        cache.prefetch(points)
        cache.prefetch(points)
        self.assertEqual(fetch.call_count, 2)
        self.assertIsNone(cache.get(points[0]))
        self.assertIsNotNone(cache.get(points[2]))
        with self.assertRaises(WeatherUnavailableError):
            cache.get_forecasts(points)
        self.assertEqual(fetch.call_count, 2)

    @patch("trips.services.weather.fetch_weather_batch")
    def test_different_etas_reuse_hourly_data_instead_of_reusing_one_weather_value(self, fetch):
        hourly = hourly_fixture()
        hourly["wind_speed_10m"][1] = 40
        fetch.return_value = [hourly]
        cache = ForecastCache()
        first = {"lat": 0, "lng": 0, "eta": REFERENCE}
        second = {**first, "eta": REFERENCE + timedelta(hours=1)}
        self.assertEqual(enrich_checkpoints([first], weather_cache=cache)[0]["weather"]["wind_mph"], 20)
        self.assertEqual(enrich_checkpoints([second], weather_cache=cache)[0]["weather"]["wind_mph"], 40)
        fetch.assert_called_once()
        self.assertNotIn("weather", first)

    @patch("trips.services.weather.fetch_weather_batch", return_value=[hourly_fixture()])
    def test_cache_is_scoped_to_one_trip_not_shared_globally(self, fetch):
        point = {"lat": 0, "lng": 0}
        ForecastCache().prefetch([point])
        ForecastCache().prefetch([point])
        self.assertEqual(fetch.call_count, 2)

    @patch("trips.services.weather.fetch_weather_batch", return_value=[])
    def test_count_mismatch_cannot_silently_drop_cache_entries(self, fetch):
        cache = ForecastCache()
        with self.assertRaises(WeatherUnavailableError):
            cache.get_forecasts([{"lat": 0, "lng": 0}])
        cache.prefetch([{"lat": 0, "lng": 0}])
        fetch.assert_called_once()

    def test_invalid_batch_sizes_are_rejected(self):
        for size in (0, -1, True, 1.5):
            with self.subTest(size=size), self.assertRaises(ValueError):
                ForecastCache(batch_size=size)


class CorridorForecastTests(SimpleTestCase):
    def setUp(self):
        self.route = route_fixture()
        self.cache = ForecastCache()
        patcher = patch("trips.services.weather.fetch_weather_batch")
        self.fetch = patcher.start()
        self.addCleanup(patcher.stop)
        self.fetch.side_effect = lambda points, **kwargs: [hourly_fixture() for _ in points]

    def test_timeline_has_49_utc_positions_from_current_hour_through_48_hours(self):
        ist = timezone(timedelta(hours=5, minutes=30))
        timeline = forecast_timeline((REFERENCE + timedelta(minutes=37)).astimezone(ist))
        self.assertEqual(len(timeline), 49)
        self.assertEqual(timeline[0], REFERENCE)
        self.assertEqual(timeline[-1], REFERENCE + timedelta(hours=48))
        self.assertTrue(all(value.tzinfo is timezone.utc for value in timeline))
        with self.assertRaises(ValueError):
            forecast_timeline(REFERENCE.replace(tzinfo=None))

    def test_samples_follow_route_bend_and_include_lateral_band(self):
        points, spacing = corridor_locations([self.route], REFERENCE)
        centers = {(point["lat"], point["lng"]) for point in points}
        self.assertTrue({(0, 0), (1, 1)}.issubset(centers))
        # Half the geometry distance lies just after the bend: the two
        # one-degree legs have different geodesic lengths.
        self.assertEqual(points[3]["lat"], 1)
        self.assertGreater(points[3]["lng"], 0)
        self.assertLess(points[3]["lng"], 0.01)
        self.assertEqual(len(points), 9)
        for start in range(0, len(points), 3):
            center = points[start]
            for side in points[start + 1:start + 3]:
                distance = geodesic((center["lat"], center["lng"]), (side["lat"], side["lng"])).miles
                self.assertAlmostEqual(distance, 5, delta=0.002)
        self.assertEqual(spacing[0]["interval_miles"], 25)

    def test_long_alternatives_stay_bounded_and_preserve_all_endpoints(self):
        routes = [route_fixture(str(index), miles=10000,
                                coordinates=[(index, 0), (index + 1, 1)]) for index in range(3)]
        points, spacing = corridor_locations(routes, REFERENCE)
        self.assertLessEqual(len(points), MAX_CORRIDOR_SAMPLES)
        positions = {(point["lat"], point["lng"]) for point in points}
        for route in routes:
            self.assertTrue(set(route["coordinates"]).issubset(positions))
        self.assertTrue(all(item["interval_miles"] > 25 for item in spacing))

    def test_shared_samples_are_deduplicated_with_route_membership(self):
        points, _ = corridor_locations([self.route, {**self.route, "id": "b"}], REFERENCE)
        self.assertEqual(len(points), 9)
        self.assertTrue(all(point["route_ids"] == ["a", "b"] for point in points))
        with self.assertRaises(ValueError):
            corridor_locations([self.route], REFERENCE, max_samples=5)

    def test_complete_payload_is_json_safe_and_repeated_slider_reads_make_no_requests(self):
        result = build_corridor_forecast([self.route], REFERENCE, 25000, self.cache)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["timestamps"]), 49)
        self.assertTrue(all(len(point["risk_scores"]) == 49 for point in result["samples"]))
        self.assertTrue(all(point["risk_scores"] == [0] * 49 for point in result["samples"]))
        self.assertEqual(result["available_sample_counts"], [len(result["samples"])] * 49)
        before = self.fetch.call_count
        for index in (0, 12, 48, 0):
            scores = [sample["risk_scores"][index] for sample in result["samples"]]
            self.assertEqual(scores, [0] * len(scores))
        self.assertEqual(self.fetch.call_count, before)
        self.assertNotIn("hourly", json.dumps(result, allow_nan=False))

    def test_long_corridor_frame_payload_and_provider_batches_stay_bounded(self):
        routes = [route_fixture(str(index), miles=10000,
                                coordinates=[(index, 0), (index + 1, 1)]) for index in range(3)]
        result = build_corridor_forecast(routes, REFERENCE, 25000, self.cache)
        self.assertEqual(result["status"], "complete")
        self.assertLessEqual(len(result["samples"]), 120)
        self.assertLessEqual(sum(len(sample["risk_scores"]) for sample in result["samples"]), 5880)
        self.assertTrue(all(len(request.args[0]) <= 25 for request in self.fetch.call_args_list))
        self.assertLessEqual(self.fetch.call_count, 5)
        self.assertLess(len(json.dumps(result, allow_nan=False).encode()), 100000)

    def test_missing_horizon_or_null_hour_is_not_filled_with_low_risk(self):
        hourly = hourly_fixture(hours=24)
        hourly["wind_speed_10m"][12] = None
        self.fetch.side_effect = lambda points, **kwargs: [hourly for _ in points]
        result = build_corridor_forecast([self.route], REFERENCE, 25000, self.cache)
        self.assertEqual(result["status"], "partial")
        for sample in result["samples"]:
            self.assertEqual(sample["risk_scores"][0], 0)
            self.assertIsNone(sample["risk_scores"][12])
            self.assertEqual(sample["risk_scores"][24:], [None] * 25)
        self.assertEqual(result["available_sample_counts"][12], 0)
        self.assertEqual(result["available_sample_counts"][48], 0)

    def test_one_unavailable_location_keeps_other_locations_and_timeline(self):
        self.fetch.side_effect = lambda points, **kwargs: [None] + [hourly_fixture()] * (len(points) - 1)
        result = build_corridor_forecast([self.route], REFERENCE, 25000, self.cache)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["samples"][0]["risk_scores"], [None] * 49)
        self.assertEqual(result["samples"][1]["risk_scores"], [0] * 49)

    def test_total_failure_and_empty_corridor_are_explicitly_unavailable(self):
        self.fetch.side_effect = WeatherUnavailableError("Private upstream details")
        result = build_corridor_forecast([self.route], REFERENCE, 25000, self.cache)
        self.assertEqual(result["status"], "unavailable")
        self.assertTrue(all(sample["risk_scores"] == [None] * 49 for sample in result["samples"]))
        self.assertNotIn("Private upstream details", json.dumps(result))
        self.fetch.reset_mock()
        result = build_corridor_forecast([], REFERENCE, 25000, ForecastCache())
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["samples"], [])
        self.assertEqual(len(result["timestamps"]), 49)
        self.fetch.assert_not_called()

    def test_risk_frames_use_cargo_load_threshold_without_refetching(self):
        self.fetch.side_effect = lambda points, **kwargs: [hourly_fixture(wind=46) for _ in points]
        light = build_corridor_forecast([self.route], REFERENCE, 30000, self.cache)
        count = self.fetch.call_count
        heavy = build_corridor_forecast([self.route], REFERENCE, 30001, self.cache)
        self.assertTrue(all(sample["risk_scores"] == [3] * 49 for sample in light["samples"]))
        self.assertTrue(all(sample["risk_scores"] == [4] * 49 for sample in heavy["samples"]))
        self.assertEqual(self.fetch.call_count, count)


@override_settings(ALLOWED_HOSTS=["testserver"])
class ForecastAPIIntegrationTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.payload = {"origin": "Origin", "destination": "Destination", "load_lbs": 25000}
        self.hourly = hourly_fixture(hours=96)
        self.requested = []
        for name in ("get_coordinates", "get_routes"):
            patcher = patch(f"trips.services.trip_planner.{name}")
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.get_coordinates.side_effect = [{"lat": 0, "lng": 0}, {"lat": 0, "lng": 1}]
        self.get_routes.return_value = [{
            "id": route_id,
            "sections": [{"summary": {"length": 10 * METERS_PER_MILE, "duration": duration},
                          "polyline": flexpolyline.encode([(0, 0), (0, 1)])}],
        } for route_id, duration in (("fast", 1800), ("slow", 3600))]
        clock = patch("trips.services.trip_planner.timezone.now", return_value=REFERENCE)
        clock.start()
        self.addCleanup(clock.stop)
        provider = patch("trips.services.weather.requests.get", side_effect=self.provider_response)
        self.http = provider.start()
        self.addCleanup(provider.stop)

    def provider_response(self, url, params, timeout):
        points = list(zip(params["latitude"].split(","), params["longitude"].split(",")))
        self.requested.extend(points)
        self.assertLessEqual(len(points), 25)
        return Mock(json=Mock(return_value=[provider_fixture(self.hourly) for _ in points]))

    def post(self, **overrides):
        response = self.client.post(reverse("trips:plan"), {**self.payload, **overrides}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_route_and_slider_share_forecasts_without_duplicate_location_requests(self):
        result = self.post()
        self.assertEqual(result["recommended_route_id"], "fast")
        self.assertEqual(result["assessment_status"], "complete")
        self.assertEqual(result["forecast"]["status"], "complete")
        self.assertEqual(len(result["forecast"]["timestamps"]), 49)
        self.assertEqual(result["forecast"]["timestamps"][-1], (REFERENCE + timedelta(hours=48)).isoformat())
        self.assertEqual(self.http.call_count, 2)  # Shared endpoints, then four lateral points.
        self.assertEqual(len(self.requested), len(set(self.requested)))
        self.assertEqual(result["warnings"], [])
        json.dumps(result, allow_nan=False)

    def test_scheduled_departure_uses_etas_while_slider_stays_on_planning_timeline(self):
        self.hourly["wind_speed_10m"][24:] = [40] * (96 - 24)
        departure = REFERENCE + timedelta(hours=24)
        result = self.post(departure_time=departure.isoformat())
        self.assertEqual(result["effective_departure_time"], departure.isoformat())
        self.assertEqual(result["forecast"]["reference_time"], REFERENCE.isoformat())
        self.assertEqual(result["routes"][0]["checkpoints"][0]["risk"]["risk_score"], 2)
        for sample in result["forecast"]["samples"]:
            self.assertEqual(sample["risk_scores"][0], 0)
            self.assertEqual(sample["risk_scores"][24], 2)

    def test_lateral_forecast_failure_does_not_change_route_recommendation_or_status(self):
        def only_center_forecasts(url, params, timeout):
            if all(float(lat) == 0 for lat in params["latitude"].split(",")):
                return self.provider_response(url, params, timeout)
            raise Timeout("Private corridor provider details")
        self.http.side_effect = only_center_forecasts
        result = self.post()
        self.assertEqual(result["recommended_route_id"], "fast")
        self.assertEqual(result["assessment_status"], "complete")
        self.assertIsNone(result["no_recommendation_reason"])
        self.assertEqual(result["forecast"]["status"], "partial")
        self.assertEqual([item["code"] for item in result["warnings"]], ["corridor_forecast_incomplete"])
        self.assertNotIn("Private corridor provider details", json.dumps(result))

    def test_eta_outside_coverage_can_still_produce_complete_current_slider(self):
        self.hourly = hourly_fixture(hours=49)
        result = self.post(departure_time=(REFERENCE + timedelta(hours=72)).isoformat())
        self.assertIsNone(result["recommended_route_id"])
        self.assertEqual(result["assessment_status"], "unavailable")
        self.assertEqual(result["no_recommendation_reason"], "assessment_unavailable")
        self.assertEqual(result["forecast"]["status"], "complete")
        self.assertEqual(self.http.call_count, 2)

    def test_total_provider_failure_is_explicit_and_shared_failures_are_not_retried(self):
        self.http.side_effect = Timeout("Private request details")
        result = self.post()
        self.assertEqual(result["assessment_status"], "unavailable")
        self.assertEqual(result["forecast"]["status"], "unavailable")
        self.assertIsNone(result["recommended_route_id"])
        self.assertEqual(self.http.call_count, 2)
        self.assertTrue(all(sample["risk_scores"] == [None] * 49
                            for sample in result["forecast"]["samples"]))
        self.assertNotIn("Private request details", json.dumps(result))
