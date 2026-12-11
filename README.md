# Weather-Aware Truck Routing

A Spotter assessment application for comparing truck routes using forecast weather, cargo load and travel time.

## Features

- Accept origin, destination, departure time, cargo weight in pounds and checkpoint spacing.
- Request one primary truck route and up to two alternatives from HERE.
- Assess forecast weather at each checkpoint's estimated arrival time.
- Exclude No Travel routes and rank eligible routes by Severe miles, High miles, average risk and duration.
- Display numbered route comparisons, interactive routes/checkpoint popups, risk legends and assessment notices.
- Show a corridor weather-risk heatmap with a 0–48-hour slider, reusing cached forecast frames without another API request on slider movement.

The backend uses Django/DRF, Requests, Geopy and flexible-polyline decoding. The frontend uses React/Vite, Tailwind CSS, React Leaflet and Leaflet. HERE supplies geocoding/truck routes; Open-Meteo supplies forecasts. HERE credentials stay on the backend.

## Local setup

Local validation used Python 3.14.10, Node 22.23.1 and npm 10.9.8. Install Python, Node/npm and Git before starting. The virtual-environment commands below are for Linux/macOS.

### Backend

```bash
git clone https://github.com/pintukandara/Safest-Route-Recommendation-system.git
cd Safest-Route-Recommendation-system
python3 -m venv venv
source venv/bin/activate
python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
```

Generate a local Django secret directly into the ignored environment file:

```bash
python -c "from django.core.management.utils import get_random_secret_key; from dotenv import set_key; set_key('backend/.env', 'DJANGO_SECRET_KEY', get_random_secret_key())"
```

Configure these variables in `backend/.env`:

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Private Django signing key; generate it with the command above |
| `DJANGO_DEBUG` | `True` locally; must be `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames; required in production, localhost defaults in development |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins; empty by default in production, localhost:5173 in development |
| `HERE_API_KEY` | Server-side HERE credential for geocoding and truck routing |

Set `HERE_API_KEY` in your local environment file to plan real trips. Do not commit `.env`. Production startup requires a signing key, HERE key and explicit allowed hosts.

Start Django:

```bash
cd backend
python manage.py check
python manage.py migrate
python manage.py runserver
```

The API runs at `http://localhost:8000`. SQLite is Django's framework default; trip planning does not persist trip data or require user authentication. Admin access is separate from the trip planner.

### Frontend

In a second terminal, from the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Run npm commands from `frontend/`, not the repository root. The default API origin is `http://localhost:8000`, and Django's local CORS configuration allows `http://localhost:5173`.

To use a different backend, copy `frontend/.env.example` to `frontend/.env.local` and set `VITE_API_BASE_URL` to its origin, without `/api/trips/plan/`. Restart Vite after changing configuration. Vite variables are public; never put HERE credentials in them.

### Use the app

Enter origin, destination, positive cargo load in pounds and a 10/25/50-mile weather checkpoint interval. Leave now sends a null departure; scheduled departure uses your device's local time and is converted to UTC. Select Plan trip once, then use the map, route summaries and forecast slider.

Route checkpoint popups show weather at the truck's estimated arrival time. The slider independently shows corridor forecasts from the planning UTC hour through hour 48. Moving it preserves the recommendation and checkpoint arrival-weather assessment. Submit again to change trip inputs or refresh provider data.

## API

`POST /api/trips/plan/` accepts JSON:

```json
{
  "origin": "Chicago, IL",
  "destination": "Milwaukee, WI",
  "load_lbs": 25000,
  "interval_miles": 25,
  "departure_time": null
}
```

`interval_miles` defaults to 25; departure defaults to now. A scheduled ISO datetime must include an offset and be in the future. Load must be finite and greater than zero.

| Response field | Meaning |
|---|---|
| `effective_departure_time` | One resolved UTC departure used throughout the trip |
| `routes` | Actual route geometry, distance/duration, checkpoints and assessment status |
| `recommended_route_id` | Best eligible assessed route, or null |
| `assessment_status` | Complete, partial or unavailable route assessments |
| `no_recommendation_reason` | All routes prohibited, assessments unavailable, or no assessed eligible route |
| `warnings` | Sanitized route or corridor forecast warnings |
| `forecast` | Shared UTC timestamps and corridor sample risk scores for 49 cached frames |

Invalid input returns HTTP 400 with DRF validation errors. Sanitized service errors use `{"error":{"code":"...","message":"..."}}`: trip unavailable (400), provider failure/invalid JSON (502), connection failure (503), or timeout (504). Partial/unavailable weather assessments remain HTTP 200 with explicit status and notices.

## Risk and recommendation rules

| Risk | Wind (mph) | Rain (in/hr) | Snow (in/hr) |
|---|---|---|---|
| Low | <25 | <0.10 | <0.5 |
| Moderate | 25 to <35 | 0.10 to <0.25 | 0.5 to <1.0 |
| High | 35 to <45 | 0.25 to <0.50 | 1.0 to <2.0 |
| Severe | 45 to <55 | 0.50–1.00 inclusive | 2.0–3.0 inclusive |
| No Travel | ≥55 | >1.00 | >3.0 |

Cargo rules use strict load comparisons: wind 45 to <55 mph with load >30,000 lbs becomes No Travel; wind 35 to <45 mph with load >40,000 lbs becomes Severe. Wind ≥55 mph is No Travel for every load. Cargo load is not interpreted as gross vehicle weight.

The assessment's shared precipitation boundaries are assigned to the higher category, except the explicitly strict No Travel cutoffs. Combined checkpoint risk is the maximum wind/rain/snow score. No Travel and unassessed routes are excluded from recommendation. Eligible routes rank by Severe miles, High miles, distance-weighted average risk, then duration.

## Structure and data flow

```text
backend/
  .env.example
  requirements.txt
  manage.py
  config/          Django settings, ASGI/WSGI entry points and project URLs
  trips/           Serializer, API view, services and isolated backend tests
  railpack.json    Railway Python build/static collection and startup
  gunicorn.conf.py Production process settings and Railway PORT binding
frontend/
  .env.example
  package.json
  src/
    App.jsx        Shared trip/forecast state and responsive layout
    components/    Form, route map/summaries/notices, heatmap and slider
    services/      API request helper
    lib/           Forecast selection, categorical canvas layer and notice mapping
  tests/           Node unit tests
```

DRF validates the request, then `plan_trip()` resolves departure, geocodes locations, requests routes, samples checkpoints, selects ETA forecasts and assesses risk. It retains unavailable alternatives explicitly, recommends among assessed eligible routes and adds cached corridor frames. React owns result/slider state; Leaflet owns map layers and their lifecycle.

## Tests and validation

From the repository root:

```bash
source venv/bin/activate
cd backend
python manage.py check
python manage.py test trips -v 2
```

In `frontend/`:

```bash
npm run lint
npm test
npm run build
```

Backend tests mock providers and do not require network access, credentials or a database. Frontend tests use Node's built-in runner for timeline/coverage selection, fixed-color heatmap rendering and trip notices. Build/lint and mocked browser checks have passed for desktop/mobile layouts, route labels/popups, all 49 frames, a 120-location forecast workload, notice states and new-trip cleanup.

Live checks are separate: verify routing/forecasts, real map tiles, scheduled departure, error cases, mobile pan/zoom and forecast coverage. In browser Network tools, moving the slider must not send another planning request. A user-reported live trip returned two routes and a recommendation; broader live verification remains pending.

## Approximations and limitations

- HERE is asked for one primary truck route plus two alternatives; fewer may be available. The app displays the actual options returned.
- Checkpoint positions map provider distance to route geometry. ETAs assume proportional route progress; segment risk uses the higher adjacent checkpoint score.
- Forecast availability depends on actual provider timestamps. Missing forecasts remain unavailable rather than becoming zero/Low risk.
- Corridor sampling targets 25-mile spacing with five-mile lateral offsets, bounded to 120 locations. Long routes use coarser spacing, shown in sampling details.
- Heatmap shading uses the nearest sampled category within a 36-screen-pixel brush with three-pixel raster cells. Colors keep a fixed 0–4 scale without adding sample density. Gray hatching marks missing values; unshaded areas have no displayed coverage. This is a coarse visualization, not a complete meteorological grid.
- Route recommendations reflect modelled forecast conditions and do not guarantee road safety.

## Railway backend deployment

Backend deployment is prepared in the repository; a Railway build and public URL have not yet been verified. Use a single Railway service for the stateless Django API. The frontend will be deployed separately on Vercel.

| Railway setting | Value |
|---|---|
| Source | This GitHub repository, branch `main`, after deployment changes are pushed |
| Root Directory | `/backend` |
| Builder | Railpack |
| Build command | Leave the override empty; `railpack.json` runs `python manage.py collectstatic --noinput` |
| Start command | From `railpack.json`: `gunicorn config.wsgi:application --config gunicorn.conf.py` |
| Healthcheck Path | `/health/` |
| Pre-deploy command | None required for this stateless API |

Railpack reads `backend/.python-version` to select Python 3.14 and installs `backend/requirements.txt`. Its native configuration is documented in the [Railpack configuration guide](https://railpack.com/config/file); the backend root setting follows [Railway's monorepo guide](https://docs.railway.com/deployments/monorepo).

Set these variables privately on the Railway service before deployment:

| Variable | Railway value |
|---|---|
| `DJANGO_DEBUG` | `False` |
| `DJANGO_SECRET_KEY` | A persistent, randomly generated private signing key |
| `HERE_API_KEY` | Your private HERE credential |
| `DJANGO_ALLOWED_HOSTS` | Your backend hostname plus `healthcheck.railway.app`, comma-separated, without schemes/paths |
| `CORS_ALLOWED_ORIGINS` | Initially `http://localhost:5173` for local frontend testing; later add the exact Vercel origin |

If a public domain has not been assigned, `healthcheck.railway.app` can be the initial allowed host. After using Railway's Generate Domain action, add the generated hostname to `DJANGO_ALLOWED_HOSTS` and redeploy. Keep the healthcheck host in the list: [Railway sends probes with that hostname](https://docs.railway.com/deployments/healthchecks). Railway injects `PORT`; Gunicorn binds to `0.0.0.0` on that port.

Production settings recognize Railway's HTTPS proxy, redirect ordinary HTTP requests to HTTPS, enable secure cookies/HSTS and serve collected static assets through WhiteNoise. Only `/health/` is exempt from HTTPS redirection so internal probes can succeed. It returns `{"status":"ok"}` without a database or provider call; it checks process liveness, not provider credentials or forecast availability.

Gunicorn uses two workers with four threads each for upstream HTTP waits. `WEB_CONCURRENCY`, `GUNICORN_THREADS` and `GUNICORN_TIMEOUT` can tune the process; the default worker supervision timeout is 120 seconds, not an end-to-end trip deadline. Existing provider requests retain their own bounded timeouts.

No PostgreSQL, volume or migrations are required for the assessment API. Django's development SQLite/admin configuration remains in place, but persistent admin accounts are outside this deployment scope.

After Railway deployment:

1. Open `https://YOUR_BACKEND_DOMAIN/health/` and verify the JSON response.
2. POST a real trip to `/api/trips/plan/` with Postman, then review routes, recommendation, assessment notices and all 49 forecast timestamps. This deliberately uses provider quota; unit tests do not.
3. Set the future Vercel project's `VITE_API_BASE_URL` to the Railway HTTPS origin. Add the exact Vercel origin to backend `CORS_ALLOWED_ORIGINS` and redeploy the backend. Rebuild the frontend after changing its API-origin variable.

Railway's current [legacy config-as-code guide](https://docs.railway.com/config-as-code/reference) marks `railway.toml`/`railway.json` as deprecated; this project uses Railpack's native build/start configuration and dashboard service settings instead.

## Submission status

Public deployment and the required 5–10-minute Loom walkthrough are pending. Verify provider usage terms/quotas and the complete hosted workflow, then add verified application and recording links here.
