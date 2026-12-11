import flexpolyline
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import ANY, Mock, call, patch
from django.test import SimpleTestCase
from django.utils import timezone as django_timezone
from requests.exceptions import ConnectionError, HTTPError, Timeout

from trips.services import trip_planner as planner

from trips.services.checkpoints import (
    METERS_PER_MILE,
    calculate_cumulative_distances,
    generate_checkpoints,
)
from trips.services.routing import process_route
from trips.services.recommendation import get_route_priority, recommend_route
from trips.services.trip_planner import plan_trip, prepare_route, resolve_departure_time
from trips.services.weather import (
    WeatherUnavailableError,
    enrich_checkpoints,
    fetch_weather,
    fetch_weather_batch,
    get_weather_at_eta,
)
from trips.serializers import TripPlanSerializer

class PlanTripTests(SimpleTestCase):
    def setUp(self):
        self.utc_departure = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        self.departure = self.utc_departure.astimezone(
            timezone(timedelta(hours=5, minutes=30))
        )
        self.origin = {'lat': 41.88, 'lng': -87.63}
        self.destination = {'lat': 43.04, 'lng': -87.91}
        self.raw_routes = [
            {
                'id': route_id,
                'sections': [{
                    'summary': {'length': 10 * METERS_PER_MILE, 'duration': 1800},
                    'polyline': flexpolyline.encode([(0, 0), (0, 1)]),
                }],
            }
            for route_id in ('a', 'b')
        ]
        self.prepared = [self.make_route('a', severe=10), self.make_route('b', severe=0)]
        for name in ('get_coordinates', 'get_routes', 'prepare_route'):
            patcher = patch.object(planner, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.get_coordinates.side_effect = [self.origin, self.destination]
        self.get_routes.return_value = self.raw_routes
        self.prepare_route.side_effect = self.prepared
        forecast_patcher = patch.object(planner, 'build_corridor_forecast')
        self.build_forecast = forecast_patcher.start()
        self.addCleanup(forecast_patcher.stop)
        self.forecast = {'status': 'complete', 'samples': []}
        self.build_forecast.return_value = self.forecast

    def make_route(self, route_id, severe=0, prohibited=False):
        return {
            'id': route_id, 'duration_seconds': 3600,
            'risk_summary': {
                'severe_miles': severe, 'high_miles': 0, 'average_risk': 0,
                'no_travel_miles': 1 if prohibited else 0,
                'has_no_travel': prohibited,
            },
        }

    def test_all_routes_returned_and_utc_passed_with_correct_types(self):
        for count, interval in ((1, None), (2, 10)):
            with self.subTest(count=count, interval=interval):
                self.get_coordinates.reset_mock()
                self.get_coordinates.side_effect = [self.origin, self.destination]
                self.get_routes.reset_mock()
                self.get_routes.return_value = self.raw_routes[:count]
                self.prepare_route.reset_mock()
                self.prepare_route.side_effect = self.prepared[:count]
                kwargs = {} if interval is None else {'interval_miles': interval}
                with patch.object(planner, 'resolve_departure_time',
                                  wraps=planner.resolve_departure_time) as resolve:
                    result = plan_trip('Chicago', 'Milwaukee', 25000,
                                               self.departure, **kwargs)
                resolve.assert_called_once_with(self.departure)
                self.assertEqual(self.get_coordinates.call_args_list,
                                 [call('Chicago'), call('Milwaukee')])
                self.get_routes.assert_called_once_with(
                    self.origin, self.destination, self.utc_departure.isoformat())
                self.assertEqual(self.prepare_route.call_args_list, [
                    call(raw, self.utc_departure, 25000, 25 if interval is None else interval,
                         weather_cache=ANY)
                    for raw in self.raw_routes[:count]
                ])
                departure_objects = [args.args[1] for args in self.prepare_route.call_args_list]
                self.assertTrue(all(isinstance(value, datetime) for value in departure_objects))
                self.assertTrue(all(value is departure_objects[0] for value in departure_objects))
                self.assertEqual(result, {
                    'effective_departure_time': self.utc_departure.isoformat(),
                    'routes': self.prepared[:count],
                    'recommended_route_id': 'a' if count == 1 else 'b',
                    'assessment_status': 'complete',
                    'no_recommendation_reason': None,
                    'warnings': [],
                    'forecast': self.forecast,
                })
                self.assertTrue(all(
                    route['assessment_status'] == 'complete' for route in result['routes']
                ))

    @patch('trips.services.trip_planner.timezone.now')
    def test_default_departure_uses_one_current_time(self, now):
        now.return_value = self.utc_departure
        result = plan_trip('Chicago', 'Milwaukee', 25000)
        now.assert_called_once_with()
        self.assertEqual(result['effective_departure_time'], self.utc_departure.isoformat())

    def test_all_prohibited_returns_routes_and_no_recommendation(self):
        routes = [self.make_route('a', prohibited=True), self.make_route('b', prohibited=True)]
        self.prepare_route.side_effect = routes
        result = plan_trip('Chicago', 'Milwaukee', 25000, self.departure)
        self.assertEqual(result['routes'], routes)
        self.assertIsNone(result['recommended_route_id'])
        self.assertEqual(result['assessment_status'], 'complete')
        self.assertEqual(result['no_recommendation_reason'], 'all_routes_prohibited')
        self.assertEqual(result['warnings'], [])

    def test_empty_routes_raises_without_preparing_or_recommending(self):
        self.get_routes.return_value = []
        with patch.object(planner, 'recommend_route') as recommend:
            with self.assertRaisesMessage(ValueError, 'Routes not available'):
                plan_trip('Chicago', 'Milwaukee', 25000, self.departure)
            self.prepare_route.assert_not_called()
            recommend.assert_not_called()

    def test_upstream_errors_propagate_and_stop_processing(self):
        for stage in ('origin', 'destination', 'routing'):
            with self.subTest(stage=stage):
                self.get_coordinates.reset_mock()
                self.get_routes.reset_mock(side_effect=True)
                self.prepare_route.reset_mock()
                error = Timeout('Provider unavailable')
                self.get_coordinates.side_effect = {
                    'origin': [error],
                    'destination': [self.origin, error],
                    'routing': [self.origin, self.destination],
                }[stage]
                if stage == 'routing':
                    self.get_routes.side_effect = error
                with patch.object(planner, 'recommend_route') as recommend:
                    with self.assertRaises(Timeout) as raised:
                        plan_trip('Chicago', 'Milwaukee', 25000, self.departure)
                    self.assertIs(raised.exception, error)
                    self.prepare_route.assert_not_called()
                    recommend.assert_not_called()
                if stage != 'routing':
                    self.get_routes.assert_not_called()

    def test_unexpected_preparation_failure_prevents_recommendation(self):
        error = ValueError('Invalid checkpoint distances')
        self.prepare_route.side_effect = [self.prepared[0], error]
        with patch.object(planner, 'recommend_route') as recommend:
            with self.assertRaises(ValueError) as raised:
                plan_trip('Chicago', 'Milwaukee', 25000, self.departure)
            self.assertIs(raised.exception, error)
            self.assertEqual(self.prepare_route.call_count, 2)
            recommend.assert_not_called()

    def test_weather_failure_preserves_routes_and_compares_only_complete_assessments(self):
        for failed_index in (0, 1):
            with self.subTest(failed_index=failed_index):
                self.get_coordinates.side_effect = [self.origin, self.destination]
                self.prepare_route.reset_mock()
                successful_route = self.make_route('b' if failed_index == 0 else 'a')
                outcomes = [successful_route, successful_route]
                outcomes[failed_index] = WeatherUnavailableError('Private provider details')
                self.prepare_route.side_effect = outcomes

                with patch.object(planner, 'recommend_route', wraps=recommend_route) as recommend:
                    result = plan_trip('Chicago', 'Milwaukee', 25000, self.departure)

                self.assertEqual(self.prepare_route.call_count, 2)
                recommend.assert_called_once_with([successful_route])
                self.assertEqual([route['id'] for route in result['routes']], ['a', 'b'])
                unavailable = result['routes'][failed_index]
                self.assertEqual(unavailable, {
                    **process_route(self.raw_routes[failed_index]),
                    'assessment_status': 'unavailable',
                    'checkpoints': None,
                    'risk_summary': None,
                })
                self.assertEqual(result['recommended_route_id'], successful_route['id'])
                self.assertEqual(result['assessment_status'], 'partial')
                self.assertIsNone(result['no_recommendation_reason'])
                self.assertEqual(len(result['warnings']), 1)
                self.assertEqual(result['warnings'][0]['route_id'], unavailable['id'])
                self.assertEqual(result['warnings'][0]['code'], 'weather_unavailable')
                self.assertNotIn('Private provider details', str(result))

    def test_all_weather_unavailable_returns_explicit_no_recommendation(self):
        self.prepare_route.side_effect = WeatherUnavailableError('Missing forecast')
        with patch.object(planner, 'recommend_route', wraps=recommend_route) as recommend:
            result = plan_trip('Chicago', 'Milwaukee', 25000, self.departure)
        recommend.assert_called_once_with([])
        self.assertEqual(self.prepare_route.call_count, 2)
        self.assertEqual(len(result['routes']), 2)
        self.assertTrue(all(route['risk_summary'] is None for route in result['routes']))
        self.assertTrue(all(route['assessment_status'] == 'unavailable' for route in result['routes']))
        self.assertEqual(result['assessment_status'], 'unavailable')
        self.assertEqual(result['no_recommendation_reason'], 'assessment_unavailable')
        self.assertIsNone(result['recommended_route_id'])
        self.assertEqual(len(result['warnings']), 2)

    def test_prohibited_and_unavailable_routes_are_not_reported_as_all_prohibited(self):
        self.prepare_route.side_effect = [
            self.make_route('a', prohibited=True), WeatherUnavailableError('Missing forecast'),
        ]
        result = plan_trip('Chicago', 'Milwaukee', 25000, self.departure)
        self.assertIsNone(result['recommended_route_id'])
        self.assertEqual(result['assessment_status'], 'partial')
        self.assertEqual(result['no_recommendation_reason'], 'no_assessed_eligible_route')
        self.assertEqual(len(result['warnings']), 1)

    def test_naive_departure_rejected_before_provider_calls(self):
        with self.assertRaisesMessage(ValueError, 'timezone-aware'):
            plan_trip('Chicago', 'Milwaukee', 25000, datetime(2026, 12, 10, 10))
        self.get_coordinates.assert_not_called()
        self.get_routes.assert_not_called()
        self.prepare_route.assert_not_called()


class WeatherUnavailableTests(SimpleTestCase):
    def setUp(self):
        self.hourly = {
            'time': ['2026-12-10T10:00', '2026-12-10T11:00'],
            'wind_speed_10m': [20, 30],
            'rain': [0.1, 0.2],
            'showers': [0, 0.05],
            'snowfall': [0, 0.1],
        }
        self.checkpoint = {
            'lat': 0, 'lng': 0,
            'eta': datetime(2026, 12, 10, 10, 15, tzinfo=timezone.utc),
        }
        self.provider_data = {
            'hourly': self.hourly,
            'utc_offset_seconds': 0,
            'hourly_units': {
                'wind_speed_10m': 'mp/h', 'rain': 'inch',
                'showers': 'inch', 'snowfall': 'inch',
            },
        }

    @patch('trips.services.weather.requests.get')
    def test_network_and_http_failures_become_sanitized_weather_errors(self, get):
        for fetch in (lambda: fetch_weather(0, 0), lambda: fetch_weather_batch([self.checkpoint])):
            for error in (Timeout, ConnectionError, HTTPError):
                with self.subTest(fetch=fetch, error=error):
                    get.reset_mock(side_effect=True, return_value=True)
                    cause = error('Private upstream request details')
                    if error is HTTPError:
                        get.return_value.raise_for_status.side_effect = cause
                    else:
                        get.side_effect = cause
                    with self.assertRaises(WeatherUnavailableError) as raised:
                        fetch()
                    self.assertEqual(str(raised.exception), 'Weather provider unavailable')
                    self.assertIs(raised.exception.__cause__, cause)
                    self.assertIn(get.call_args.kwargs['timeout'], (15, 30))

    @patch('trips.services.weather.requests.get')
    def test_invalid_json_is_a_weather_error(self, get):
        get.return_value.json.side_effect = ValueError('Private response body')
        for fetch in (lambda: fetch_weather(0, 0), lambda: fetch_weather_batch([self.checkpoint])):
            with self.subTest(fetch=fetch):
                with self.assertRaisesMessage(WeatherUnavailableError, 'Invalid weather provider response'):
                    fetch()

    @patch('trips.services.weather.requests.get')
    def test_malformed_responses_are_weather_errors(self, get):
        invalid = [
            None, 7, [], {}, {'hourly': None}, {'hourly': []},
            {'hourly': {'time': []}},
            {'hourly': {**self.hourly, 'time': '2026-12-10T10:00'}},
            {'hourly': {**self.hourly, 'time': [None, None]}},
            {'hourly': {**self.hourly, 'snowfall': [0]}},
            {'hourly': {key: value for key, value in self.hourly.items() if key != 'rain'}},
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                get.return_value.json.return_value = payload
                with self.assertRaises(WeatherUnavailableError):
                    fetch_weather(0, 0)
                with self.assertRaises(WeatherUnavailableError):
                    fetch_weather_batch([self.checkpoint])

    @patch('trips.services.weather.requests.get')
    def test_batch_count_mismatch_is_not_silently_truncated(self, get):
        get.return_value.json.return_value = [{'hourly': self.hourly}]
        with self.assertRaisesMessage(WeatherUnavailableError, 'count mismatch'):
            fetch_weather_batch([self.checkpoint, self.checkpoint])
        with patch('trips.services.weather.fetch_weather_batch', return_value=[]):
            with self.assertRaisesMessage(WeatherUnavailableError, 'count mismatch'):
                enrich_checkpoints([self.checkpoint])

    def test_invalid_selected_values_are_unavailable_instead_of_low_risk(self):
        for field in ('wind_speed_10m', 'rain', 'showers', 'snowfall'):
            for value in (None, float('nan'), float('inf'), -1, True, '0'):
                with self.subTest(field=field, value=value):
                    hourly = deepcopy(self.hourly)
                    hourly[field] = [value, value]
                    with self.assertRaises(WeatherUnavailableError):
                        get_weather_at_eta(hourly, self.checkpoint['eta'].isoformat())

    def test_eta_outside_forecast_is_unavailable_but_naive_eta_is_input_error(self):
        with self.assertRaises(WeatherUnavailableError):
            get_weather_at_eta(self.hourly, '2026-12-11T10:00:00+00:00')
        with self.assertRaisesMessage(ValueError, 'timezone information'):
            get_weather_at_eta(self.hourly, '2026-12-10T10:00:00')

    @patch('trips.services.weather.requests.get')
    def test_valid_single_and_batch_forecasts_keep_existing_contract(self, get):
        get.return_value.json.return_value = self.provider_data
        self.assertEqual(fetch_weather(0, 0), self.hourly)
        self.assertEqual(fetch_weather_batch([self.checkpoint]), [self.hourly])
        get.return_value.json.return_value = [self.provider_data, self.provider_data]
        self.assertEqual(fetch_weather_batch([self.checkpoint, self.checkpoint]),
                         [self.hourly, self.hourly])

    @patch('trips.services.weather.requests.get')
    def test_empty_checkpoints_do_not_call_provider(self, get):
        self.assertEqual(enrich_checkpoints([]), [])
        get.assert_not_called()

    @patch('trips.services.weather.requests.get', side_effect=TypeError('Programming error'))
    def test_unexpected_errors_are_not_converted_to_weather_unavailability(self, get):
        with self.assertRaisesMessage(TypeError, 'Programming error'):
            fetch_weather(0, 0)


class PlannerWeatherRecoveryIntegrationTests(SimpleTestCase):
    @patch('trips.services.weather.requests.get')
    @patch('trips.services.trip_planner.get_routes')
    @patch('trips.services.trip_planner.get_coordinates')
    def test_provider_failure_recovery_uses_real_preparation_and_risk_services(
        self, geocode, get_routes, get_weather,
    ):
        geocode.side_effect = [{'lat': 0, 'lng': 0}, {'lat': 0, 'lng': 1}]
        get_routes.return_value = [
            {
                'id': route_id,
                'sections': [{
                    'summary': {'length': 60 * METERS_PER_MILE, 'duration': 1800},
                    'polyline': flexpolyline.encode(
                        [(0, 0), (0, 1)] if route_id == 'a' else [(0, 0), (1, 0), (0, 1)],
                    ),
                }],
            }
            for route_id in ('a', 'b')
        ]
        reference = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        hourly = {
            'time': [(reference + timedelta(hours=hour)).strftime('%Y-%m-%dT%H:%M')
                     for hour in range(49)],
            'wind_speed_10m': [20] * 49, 'rain': [0] * 49,
            'showers': [0] * 49, 'snowfall': [0] * 49,
        }

        def weather_response(url, params, timeout):
            forecasts = []
            for lat, lng in zip(params['latitude'].split(','), params['longitude'].split(',')):
                if float(lat) == 0 and 0 < float(lng) < 1:
                    forecasts.append({'error': True, 'reason': 'Private provider details'})
                else:
                    forecasts.append({
                        'hourly': hourly, 'utc_offset_seconds': 0,
                        'hourly_units': {'wind_speed_10m': 'mp/h', 'rain': 'inch',
                                         'showers': 'inch', 'snowfall': 'inch'},
                    })
            return Mock(json=Mock(return_value=forecasts))

        get_weather.side_effect = weather_response

        with patch('trips.services.trip_planner.timezone.now', return_value=reference):
            result = plan_trip('Origin', 'Destination', 25000, reference)

        self.assertEqual(result['assessment_status'], 'partial')
        self.assertEqual(result['recommended_route_id'], 'b')
        self.assertEqual(result['routes'][0]['coordinates'], [(0, 0), (0, 1)])
        self.assertIsNone(result['routes'][0]['risk_summary'])
        assessed = result['routes'][1]
        self.assertEqual(assessed['assessment_status'], 'complete')
        self.assertAlmostEqual(assessed['risk_summary']['low_miles'], 60)
        self.assertEqual(len(assessed['checkpoints']), 4)
        self.assertTrue(all(point['risk']['risk_score'] == 0 for point in assessed['checkpoints']))
        requested = []
        for request in get_weather.call_args_list:
            params = request.kwargs['params']
            requested.extend(zip(params['latitude'].split(','), params['longitude'].split(',')))
        self.assertEqual(len(requested), len(set(requested)))
        self.assertNotIn('Private provider details', str(result))


class PrepareRouteTests(SimpleTestCase):
    def setUp(self):
        self.services = {}
        for name in (
            "process_route", "generate_checkpoints", "enrich_checkpoints",
            "assess_checkpoint_risks", "assess_route_risk",
        ):
            patcher = patch(f"trips.services.trip_planner.{name}")
            self.services[name] = patcher.start()
            self.addCleanup(patcher.stop)

        self.departure = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        self.raw_route = {"id": "route-a", "sections": []}
        self.route = {
            "id": "route-a", "distance_meters": 16093.44,
            "duration_seconds": 1800, "coordinates": [(0, 0), (0, 1)],
        }
        self.checkpoints = [{"eta": self.departure}]
        self.enriched = [{"eta": self.departure, "weather": {"wind_mph": 20}}]
        self.assessed = [{**self.enriched[0], "risk": {"risk_score": 0}}]
        self.summary = {"low_miles": 10, "has_no_travel": False}
        for name, result in zip(self.services, (
            self.route, self.checkpoints, self.enriched, self.assessed, self.summary,
        )):
            self.services[name].return_value = result

    def test_returns_processed_route_with_assessed_checkpoints_and_summary(self):
        original_route = self.route.copy()
        for interval in (None, 10):
            with self.subTest(interval=interval):
                for service in self.services.values():
                    service.reset_mock()
                kwargs = {} if interval is None else {"interval_miles": interval}

                result = prepare_route(self.raw_route, self.departure, 25000, **kwargs)

                self.services["process_route"].assert_called_once_with(self.raw_route)
                self.services["generate_checkpoints"].assert_called_once_with(
                    self.route, self.departure, 25 if interval is None else interval,
                )
                self.services["enrich_checkpoints"].assert_called_once_with(self.checkpoints)
                self.services["assess_checkpoint_risks"].assert_called_once_with(
                    self.enriched, 25000,
                )
                self.services["assess_route_risk"].assert_called_once_with(self.assessed)
                self.assertIs(result, self.route)
                self.assertEqual(result, {
                    **original_route, "checkpoints": self.assessed,
                    "risk_summary": self.summary,
                })
                self.assertIs(result["checkpoints"], self.assessed)
                self.assertIs(result["risk_summary"], self.summary)
                self.assertEqual(self.raw_route, {"id": "route-a", "sections": []})

    def test_service_errors_propagate_without_calling_later_steps(self):
        services = list(self.services.values())
        for index, name in enumerate(self.services):
            with self.subTest(service=name):
                for service in services:
                    service.reset_mock(side_effect=True)
                error = ValueError("Service failed")
                services[index].side_effect = error

                with self.assertRaises(ValueError) as raised:
                    prepare_route(self.raw_route, self.departure, 25000)

                self.assertIs(raised.exception, error)
                for service in services[index + 1:]:
                    service.assert_not_called()
                self.assertNotIn("checkpoints", self.route)
                self.assertNotIn("risk_summary", self.route)


class CheckpointWeatherIntegrationTests(SimpleTestCase):
    @patch("trips.services.weather.fetch_weather_batch")
    def test_generated_checkpoint_etas_can_be_used_for_weather(self, fetch_batch):
        hourly = {
            "time": ["2026-12-10T10:00", "2026-12-10T11:00"],
            "wind_speed_10m": [20, 30],
            "rain": [0.1, 0.2],
            "showers": [0, 0.05],
            "snowfall": [0, 0.1],
        }
        fetch_batch.return_value = [hourly, hourly]
        route = {
            "distance_meters": 10 * METERS_PER_MILE,
            "duration_seconds": 1800,
            "coordinates": [(0, 0), (0, 1)],
        }
        for tz in (timezone.utc, timezone(timedelta(hours=5, minutes=30))):
            with self.subTest(timezone=tz):
                departure = datetime(2026, 12, 10, 10, 15, tzinfo=timezone.utc).astimezone(tz)
                checkpoints = generate_checkpoints(route, departure)

                enriched = enrich_checkpoints(checkpoints)

                fetch_batch.assert_called_with(checkpoints)
                self.assertEqual(len(enriched), 2)
                self.assertEqual(enriched[0]["weather"], {
                    "wind_mph": 20, "rain_in_hr": 0.25, "snow_in_hr": 0.1,
                })
                self.assertEqual(enriched[1]["weather"], {
                    "wind_mph": 30, "rain_in_hr": 0.25, "snow_in_hr": 0.1,
                })
                for original, result in zip(checkpoints, enriched):
                    self.assertEqual(result["eta"], original["eta"])
                    self.assertIsInstance(result["eta"], datetime)
                    self.assertNotIn("weather", original)


class DepartureTimeTests(SimpleTestCase):
    def test_default_departure_time(self):
        before = django_timezone.now()
        result = resolve_departure_time()
        after = django_timezone.now()

        self.assertTrue(before <= result <= after)
        self.assertEqual(result.tzinfo, timezone.utc)

    def test_utc_departure_time(self):
        departure = datetime(2026, 12, 10, 10, 30, tzinfo=timezone.utc)
        self.assertEqual(resolve_departure_time(departure), departure)

    def test_ist_to_utc(self):
        ist = timezone(timedelta(hours=5, minutes=30))
        departure = datetime(2026, 12, 10, 15, 30, tzinfo=ist)
        expected = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

        result = resolve_departure_time(departure)

        self.assertEqual(result, expected)
        self.assertEqual(result.tzinfo, timezone.utc)

    def test_naive_departure_time(self):
        departure = datetime(2026, 12, 10, 15, 30)
        with self.assertRaises(ValueError):
            resolve_departure_time(departure)


class RecommendationTests(SimpleTestCase):
    def make_route(
        self,
        route_id,
        severe=10,
        high=20,
        average=1.5,
        duration=7200,
        no_travel=0,
    ):
        return {
            "id": route_id,
            "duration_seconds": duration,
            "risk_summary": {
                "severe_miles": severe,
                "high_miles": high,
                "average_risk": average,
                "no_travel_miles": no_travel,
                "has_no_travel": no_travel > 0,
            },
        }

    def test_get_route_priority(self):
        route = self.make_route("A")
        self.assertEqual(get_route_priority(route), (10, 20, 1.5, 7200))

    def test_fewer_severe_miles(self):
        a = self.make_route("A")
        b = self.make_route("B", severe=5, high=50, average=2.5, duration=10800)
        self.assertEqual(recommend_route([a, b]), b)

    def test_fewer_high_miles(self):
        a = self.make_route("A")
        b = self.make_route("B", high=10, average=2.0, duration=10800)
        self.assertEqual(recommend_route([a, b]), b)

    def test_lower_average_risk(self):
        a = self.make_route("A")
        b = self.make_route("B", average=1.0, duration=10800)
        self.assertEqual(recommend_route([a, b]), b)

    def test_shorter_duration(self):
        a = self.make_route("A")
        b = self.make_route("B", duration=3600)
        self.assertEqual(recommend_route([a, b]), b)

    def test_exclude_no_travel(self):
        a = self.make_route("A")
        b = self.make_route(
            "B", severe=0, high=0, average=0.8, duration=3600, no_travel=10
        )
        self.assertEqual(recommend_route([a, b]), a)

    def test_all_routes_prohibited(self):
        a = self.make_route("A", no_travel=10)
        b = self.make_route("B", no_travel=20)
        self.assertIsNone(recommend_route([a, b]))

    def test_empty_routes(self):
        self.assertIsNone(recommend_route([]))

    def test_single_route(self):
        a = self.make_route("A")
        self.assertEqual(recommend_route([a]), a)

    def test_equal_priorities(self):
        a = self.make_route("A")
        b = self.make_route("B")
        self.assertEqual(recommend_route([a, b]), a)

    def test_return_type(self):
        a = self.make_route("A")
        result = recommend_route([a])
        self.assertIsInstance(result, dict)
        self.assertEqual(result["id"], "A")


class CumulativeDistanceTests(SimpleTestCase):
    def test_empty_coordinates(self):
        self.assertEqual(calculate_cumulative_distances([]), [])

    def test_single_coordinate_starts_at_zero(self):
        self.assertEqual(calculate_cumulative_distances([(0, 0)]), [0])

    def test_known_equatorial_distances_in_meters(self):
        distances = calculate_cumulative_distances([(0, 0), (0, 1), (0, 2)])

        self.assertEqual(len(distances), 3)
        self.assertEqual(distances[0], 0)
        self.assertAlmostEqual(distances[1], 111319.490793, places=5)
        self.assertAlmostEqual(distances[2], 222638.981587, places=5)

    def test_repeated_coordinate_adds_no_distance(self):
        distances = calculate_cumulative_distances([(0, 0), (0, 1), (0, 1)])

        self.assertEqual(len(distances), 3)
        self.assertEqual(distances[1], distances[2])

    def test_processed_route_distances_match_coordinates(self):
        processed_routes = [process_route({
            "id": "equatorial-route",
            "sections": [
                {
                    "summary": {"length": 111319, "duration": 3600},
                    "polyline": flexpolyline.encode([(0, 0), (0, 1)]),
                },
                {
                    "summary": {"length": 111320, "duration": 3600},
                    "polyline": flexpolyline.encode([(0, 1), (0, 2)]),
                },
            ],
        })]
        route = processed_routes[0]
        distances = calculate_cumulative_distances(route["coordinates"])

        self.assertEqual(route["coordinates"], [(0, 0), (0, 1), (0, 2)])
        self.assertEqual(len(distances), len(route["coordinates"]))
        self.assertEqual(distances[0], 0)
        self.assertTrue(all(a <= b for a, b in zip(distances, distances[1:])))
        # This fixture's summary is rounded to whole meters. Live HERE summaries
        # can differ from distances calculated along the decoded polyline.
        self.assertAlmostEqual(distances[-1], route["distance_meters"], delta=1)


class CheckpointTests(SimpleTestCase):
    departure = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)

    def make_route(self, miles=60, coordinates=None):
        return {
            "distance_meters": miles * METERS_PER_MILE,
            "duration_seconds": 3600,
            "coordinates": coordinates if coordinates is not None else [(0, 0), (0, 1), (0, 2)],
        }

    def test_normalizes_summary_distances_and_calculates_etas(self):
        checkpoints = generate_checkpoints(self.make_route(), self.departure)

        self.assertEqual([point["distance_miles"] for point in checkpoints], [0, 25, 50, 60])
        for point, longitude, seconds in zip(
            checkpoints, [0, 5 / 6, 5 / 3, 2], [0, 1500, 3000, 3600]
        ):
            self.assertEqual(point["lat"], 0)
            self.assertAlmostEqual(point["lng"], longitude)
            self.assertEqual(point["eta"], self.departure + timedelta(seconds=seconds))

    def test_repeated_coordinates_and_uneven_segments(self):
        route = self.make_route(coordinates=[(0, 0), (0, 0), (0, 0.5), (0, 2), (0, 2)])
        checkpoints = generate_checkpoints(route, self.departure)
        for point, longitude in zip(checkpoints, [0, 5 / 6, 5 / 3, 2]):
            self.assertAlmostEqual(point["lng"], longitude)

    def test_exact_interval_includes_destination_once(self):
        checkpoints = generate_checkpoints(self.make_route(miles=50), self.departure)
        self.assertEqual([point["distance_miles"] for point in checkpoints], [0, 25, 50])
        self.assertEqual(checkpoints[-1]["lng"], 2)

    def test_short_route_has_start_and_destination(self):
        checkpoints = generate_checkpoints(self.make_route(miles=10), self.departure)
        self.assertEqual([point["distance_miles"] for point in checkpoints], [0, 10])
        self.assertEqual(checkpoints[-1]["eta"], self.departure + timedelta(hours=1))

    def test_empty_and_stationary_routes(self):
        self.assertEqual(generate_checkpoints(self.make_route(coordinates=[]), self.departure), [])
        checkpoints = generate_checkpoints(
            self.make_route(miles=0, coordinates=[(10, 20)]), self.departure
        )
        self.assertEqual(checkpoints, [{
            "lat": 10, "lng": 20, "distance_miles": 0, "eta": self.departure,
        }])

    def test_invalid_intervals(self):
        for interval in [0, -1, float("nan"), float("inf")]:
            with self.subTest(interval=interval), self.assertRaises(ValueError):
                generate_checkpoints(self.make_route(), self.departure, interval)

    def test_positive_distance_without_geometry_is_rejected(self):
        with self.assertRaises(ValueError):
            generate_checkpoints(self.make_route(coordinates=[(0, 0), (0, 0)]), self.departure)

class TripPlanSerializerTests(SimpleTestCase):
    def setUp(self):
        self.valid_data = {
            "origin": "Chicago, IL",
            "destination": "Milwaukee, WI",
            "load_lbs": 25000,
        }
        self.now = datetime(2030, 1, 1, 10, tzinfo=timezone.utc)
        clock = patch("trips.serializers.timezone.now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.enterContext(django_timezone.override("UTC"))

    def test_defaults_for_leave_now(self):
        serializer = TripPlanSerializer(
            data = {
                "origin":"Chicago, IL",
                "destination":"Milwaukee, WI",
                "load_lbs":25000,

            }
        )

        self.assertTrue(serializer.is_valid(),serializer.errors)
        self.assertEqual(serializer.validated_data["interval_miles"], 25)
        self.assertIsNone(serializer.validated_data["departure_time"])

    def test_rejects_invalid_load(self):
        for load in [
            0, -1, float("nan"), float("inf"), float("-inf"),
            None, "", "heavy", "NaN", "Infinity", "-Infinity", [], {},
        ]:
            with self.subTest(load=load):
                serializer = TripPlanSerializer(data={
                    "origin": "Chicago, IL",
                    "destination": "Milwaukee, WI",
                    "load_lbs": load,
                })

                self.assertFalse(serializer.is_valid(), serializer.validated_data)

    def test_required_fields_cannot_be_omitted(self):
        for field in ("origin", "destination", "load_lbs"):
            with self.subTest(field=field):
                data = self.valid_data.copy()
                del data[field]
                serializer = TripPlanSerializer(data=data)

                self.assertFalse(serializer.is_valid())
                self.assertEqual(set(serializer.errors), {field})

    def test_rejects_blank_null_or_structured_locations(self):
        for field in ("origin", "destination"):
            for value in ("", "   ", "\t\n", None, [], {}, True):
                with self.subTest(field=field, value=value):
                    serializer = TripPlanSerializer(data={**self.valid_data, field: value})

                    self.assertFalse(serializer.is_valid())
                    self.assertEqual(set(serializer.errors), {field})

    def test_location_whitespace_is_trimmed(self):
        serializer = TripPlanSerializer(data={
            **self.valid_data,
            "origin": "  Chicago, IL  ",
            "destination": "\tMilwaukee, WI\n",
        })

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["origin"], "Chicago, IL")
        self.assertEqual(serializer.validated_data["destination"], "Milwaukee, WI")

    def test_accepts_positive_finite_loads_and_converts_to_float(self):
        for load in (0.5, 1, 25000.75, "25000"):
            with self.subTest(load=load):
                serializer = TripPlanSerializer(data={**self.valid_data, "load_lbs": load})

                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertIsInstance(serializer.validated_data["load_lbs"], float)
                self.assertEqual(serializer.validated_data["load_lbs"], float(load))

    def test_accepts_each_interval_and_returns_integer_miles(self):
        for interval in (10, 25, 50, "10", "25", "50"):
            with self.subTest(interval=interval):
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "interval_miles": interval,
                })

                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertIsInstance(serializer.validated_data["interval_miles"], int)
                self.assertEqual(serializer.validated_data["interval_miles"], int(interval))

    def test_rejects_invalid_or_null_interval(self):
        for interval in (0, -1, 15, 10.5, None, "", "abc", [], {}, True):
            with self.subTest(interval=interval):
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "interval_miles": interval,
                })

                self.assertFalse(serializer.is_valid())
                self.assertEqual(set(serializer.errors), {"interval_miles"})

    def test_accepts_explicit_null_departure_for_leave_now(self):
        serializer = TripPlanSerializer(data={**self.valid_data, "departure_time": None})

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIsNone(serializer.validated_data["departure_time"])

    def test_accepts_future_offsets_and_preserves_the_same_instant(self):
        for departure in (
            "2030-01-01T11:00:00Z",
            "2030-01-01T11:00:00+00:00",
            "2030-01-01T16:30:00+05:30",
            "2030-01-01T06:00:00-05:00",
        ):
            with self.subTest(departure=departure):
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "departure_time": departure,
                })

                self.assertTrue(serializer.is_valid(), serializer.errors)
                value = serializer.validated_data["departure_time"]
                self.assertIsInstance(value, datetime)
                self.assertTrue(django_timezone.is_aware(value))
                self.assertEqual(value, self.now + timedelta(hours=1))
                self.assertEqual(value.utcoffset(), timedelta(0))

    def test_rejects_timezone_missing_from_departure(self):
        for departure in (
            "2030-01-01T11:00:00", "2030-01-01T11:00:00.123456",
            datetime(2030, 1, 1, 11),
        ):
            with self.subTest(departure=departure):
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "departure_time": departure,
                })

                self.assertFalse(serializer.is_valid())
                self.assertEqual(set(serializer.errors), {"departure_time"})
                self.assertEqual(
                    str(serializer.errors["departure_time"][0]),
                    "Departure time must include timezone offset.",
                )

    def test_rejects_malformed_departures(self):
        for departure in (
            "", "tomorrow", "2030-02-30T11:00:00Z",
            "2030-01-01T25:00:00Z", "2030-01-01T11:00:00+99:00",
            12345, True, [], {},
        ):
            with self.subTest(departure=departure):
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "departure_time": departure,
                })

                self.assertFalse(serializer.is_valid())
                self.assertEqual(set(serializer.errors), {"departure_time"})

    def test_rejects_past_departures_using_their_actual_instant(self):
        for departure in (
            "2030-01-01T09:00:00Z",
            "2030-01-01T12:00:00+05:30",
            "2030-01-01T04:00:00-05:00",
        ):
            with self.subTest(departure=departure):
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "departure_time": departure,
                })

                self.assertFalse(serializer.is_valid())
                self.assertEqual(set(serializer.errors), {"departure_time"})
                self.assertIn("Future", str(serializer.errors["departure_time"][0]))

    def test_departure_boundary_accepts_now_and_future_but_rejects_past(self):
        for delta, accepted in ((-1, False), (0, True), (1, True)):
            with self.subTest(microseconds_from_now=delta):
                departure = self.now + timedelta(microseconds=delta)
                serializer = TripPlanSerializer(data={
                    **self.valid_data, "departure_time": departure.isoformat(),
                })

                self.assertEqual(serializer.is_valid(), accepted, serializer.errors)
                if accepted:
                    self.assertEqual(serializer.validated_data["departure_time"], departure)
                else:
                    self.assertEqual(set(serializer.errors), {"departure_time"})
