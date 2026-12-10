# Weather-Aware Truck Routing

A Spotter assessment application for comparing truck routes using forecast weather, cargo load and travel time.

This initial setup contains the Django backend scaffold, dependency manifest and environment configuration. The routing, weather, risk, API and frontend modules are grouped into separate feature commits.

## Planned application

- Accept origin, destination, departure time, cargo weight in pounds and checkpoint spacing.
- Request one primary truck route and up to two alternatives from HERE.
- Assess forecast weather at each checkpoint's estimated arrival time.
- Exclude No Travel routes and rank eligible routes by Severe miles, High miles, average risk and duration.
- Display route comparisons, checkpoints and a corridor weather heatmap with a 0-48 hour forecast slider.

The backend uses Django and Django REST Framework. HERE supplies geocoding/routing and Open-Meteo supplies forecasts. The planned frontend uses React/Vite and Leaflet. Cargo load is not treated as gross vehicle weight; weather risk is a modelled estimate, not a guarantee of safe road conditions.

## Local setup

Run these commands from a terminal with Python and Git installed:

```bash
git clone https://github.com/pintukandara/Safest-Route-Recommendation-system.git
cd Safest-Route-Recommendation-system
python3 -m venv venv
source venv/bin/activate
python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
```

Use the Python version recorded in the validation section below with the pinned dependencies. The virtual-environment activation command above is for Linux/macOS shells.

Generate a local Django secret directly into the ignored environment file:

```bash
python -c "from django.core.management.utils import get_random_secret_key; from dotenv import set_key; set_key('backend/.env', 'DJANGO_SECRET_KEY', get_random_secret_key())"
```

Configure these variables in `backend/.env`:

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Private Django signing key; generate it with the command above |
| `DJANGO_DEBUG` | `True` locally; must be `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames; defaults to `localhost,127.0.0.1` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins; defaults to `http://localhost:5173` |
| `HERE_API_KEY` | Server-side HERE credential for the routing/geocoding feature commits |

Do not commit `.env`. With development debug enabled, an unset Django signing key falls back to a generated key that changes on restart. Set a persistent local key to keep sessions stable. With debug disabled, an absent key prevents startup. The initial scaffold can run without a HERE credential.

Start Django:

```bash
cd backend
python manage.py check
python manage.py migrate
python manage.py runserver
```

The initial scaffold exposes the Django admin at `http://127.0.0.1:8000/admin/`. An admin account is required to sign in. The trip-planning endpoint and frontend are added in subsequent feature commits. SQLite is Django's local default; trip persistence is not required for this assessment.

## Initial structure

```text
backend/
  .env.example
  requirements.txt
  manage.py
  config/          Django settings, ASGI/WSGI entry points and project URLs
  trips/           Application scaffold and services package
```

## Validation

Local validation uses Python 3.14.10 with the dependencies pinned in `backend/requirements.txt`.

The initial scaffold is checked with `python manage.py check`; service and API tests belong to the later feature commits.

Deployment URLs and a walkthrough recording will be documented after they are available and verified.
