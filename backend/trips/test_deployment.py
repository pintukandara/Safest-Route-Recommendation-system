"""Deployment contracts without live providers or database access."""

from io import StringIO
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.contrib.staticfiles.storage import staticfiles_storage
from django.test import Client, SimpleTestCase, override_settings


BACKEND = Path(__file__).resolve().parents[1]


def production_environment():
    return {
        "DJANGO_DEBUG": "False",
        "DJANGO_SECRET_KEY": "test-only-signing-key-with-more-than-fifty-characters-1234567890",
        "HERE_API_KEY": "test-only-provider-key",
        "DJANGO_ALLOWED_HOSTS": "api.example.com,healthcheck.railway.app",
        "CORS_ALLOWED_ORIGINS": "https://frontend.example.com",
    }


class ProductionSettingsTests(SimpleTestCase):
    def load_settings(self, overrides=None):
        environment = production_environment()
        if overrides:
            environment.update(overrides)
        with patch.dict(os.environ, environment, clear=True), patch("dotenv.load_dotenv"):
            return runpy.run_path(str(BACKEND / "config" / "settings.py"))

    def test_production_requires_signing_key_provider_key_and_hosts(self):
        for name in ("DJANGO_SECRET_KEY", "HERE_API_KEY", "DJANGO_ALLOWED_HOSTS"):
            with self.subTest(name=name), self.assertRaisesMessage(ImproperlyConfigured, name):
                self.load_settings({name: ""})
        for name, value in (("HERE_API_KEY", "   "), ("DJANGO_ALLOWED_HOSTS", " , ")):
            with self.subTest(name=name, value="blank"), self.assertRaisesMessage(ImproperlyConfigured, name):
                self.load_settings({name: value})

    def test_production_enforces_https_cookies_and_explicit_hosts(self):
        settings = self.load_settings()
        self.assertFalse(settings["DEBUG"])
        self.assertEqual(settings["ALLOWED_HOSTS"], ["api.example.com", "healthcheck.railway.app"])
        self.assertEqual(settings["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))
        self.assertTrue(settings["SECURE_SSL_REDIRECT"])
        self.assertTrue(settings["SESSION_COOKIE_SECURE"])
        self.assertTrue(settings["CSRF_COOKIE_SECURE"])
        self.assertGreater(settings["SECURE_HSTS_SECONDS"], 0)

    def test_cors_is_explicit_and_defaults_closed_in_production(self):
        settings = self.load_settings()
        self.assertEqual(settings["CORS_ALLOWED_ORIGINS"], ["https://frontend.example.com"])
        environment = production_environment()
        del environment["CORS_ALLOWED_ORIGINS"]
        with patch.dict(os.environ, environment, clear=True), patch("dotenv.load_dotenv"):
            settings = runpy.run_path(str(BACKEND / "config" / "settings.py"))
        self.assertEqual(settings["CORS_ALLOWED_ORIGINS"], [])

    def test_gunicorn_uses_platform_port_and_production_debug_default(self):
        with patch.dict(os.environ, {"PORT": "9876"}, clear=True):
            config = runpy.run_path(str(BACKEND / "gunicorn.conf.py"))
            self.assertEqual(config["bind"], "0.0.0.0:9876")
            self.assertEqual(os.environ["DJANGO_DEBUG"], "False")
            self.assertEqual(config["worker_class"], "gthread")
            self.assertGreater(config["workers"], 0)
            self.assertGreater(config["threads"], 1)

@override_settings(
    DEBUG=False,
    ALLOWED_HOSTS=["api.example.com", "healthcheck.railway.app"],
    SECURE_SSL_REDIRECT=True,
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    CORS_ALLOWED_ORIGINS=["https://frontend.example.com"],
    STATIC_ROOT=None,
)
class ProductionHTTPTests(SimpleTestCase):
    def test_railway_health_probe_works_without_ssl_or_provider_calls(self):
        with patch("requests.get") as provider:
            response = self.client.get("/health/", HTTP_HOST="healthcheck.railway.app")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertIn("no-store", response["Cache-Control"])
        provider.assert_not_called()

    def test_health_allows_head_and_rejects_post(self):
        self.assertEqual(self.client.head("/health/", HTTP_HOST="healthcheck.railway.app").status_code, 200)
        self.assertEqual(self.client.post("/health/", HTTP_HOST="healthcheck.railway.app").status_code, 405)

    def test_http_redirects_to_https_and_forwarded_https_does_not_loop(self):
        response = self.client.get("/api/trips/plan/", HTTP_HOST="api.example.com")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "https://api.example.com/api/trips/plan/")
        response = self.client.get("/api/trips/plan/", HTTP_HOST="api.example.com", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 405)

    def test_unrecognized_host_is_rejected(self):
        client = Client(raise_request_exception=False)
        response = client.get("/health/", HTTP_HOST="unexpected.example.com")
        self.assertEqual(response.status_code, 400)

    def test_cors_preflight_allows_only_the_configured_frontend(self):
        for origin, expected in (("https://frontend.example.com", True), ("https://other.example.com", False)):
            with self.subTest(origin=origin):
                response = self.client.options(
                    "/api/trips/plan/", HTTP_HOST="api.example.com",
                    HTTP_X_FORWARDED_PROTO="https", HTTP_ORIGIN=origin,
                    HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                    HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual("Access-Control-Allow-Origin" in response, expected)
                if expected:
                    self.assertEqual(response["Access-Control-Allow-Origin"], origin)


@override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver"])
class ProductionStaticTests(SimpleTestCase):
    def test_collected_hashed_static_file_is_served_with_immutable_cache_headers(self):
        with TemporaryDirectory() as directory, override_settings(STATIC_ROOT=Path(directory)):
            call_command("collectstatic", interactive=False, verbosity=0, stdout=StringIO())
            url = staticfiles_storage.url("admin/css/base.css")
            self.assertNotEqual(url, "/static/admin/css/base.css")
            response = self.client.get(url, secure=True)
            try:
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/css", response["Content-Type"])
                self.assertIn("immutable", response["Cache-Control"])
                self.assertGreater(int(response["Content-Length"]), 0)
            finally:
                response.close()
