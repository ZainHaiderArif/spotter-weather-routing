# Spotter — Weather-aware truck routing

React + TypeScript frontend and Django API. The browser calls Django at `/api/plan`; Django geocodes the trip with Nominatim, obtains real road geometries and alternatives from OSRM, samples each route at the selected mileage interval, fetches Open-Meteo hourly forecast values for each coordinate, applies the load/weather rules, and returns risk-ranked routes. The Leaflet map draws actual route geometries, checkpoint risk markers, and a selected-route risk heat layer.

## Run locally

Use Node 20+ and Python 3.11+. Open two terminals in the project folder.

Terminal 1 — API:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
backend/.venv/Scripts/python backend/manage.py runserver 127.0.0.1:8000
```

Terminal 2 — frontend:

```powershell
npm install
npm run dev
```

Open http://127.0.0.1:5173 and press **Generate routes**. The forecast slider shifts the planned departure by 0–48 hours and refetches weather. Change the trip inputs or checkpoint interval, then press Generate to recalculate.

## Verification

Run the automated risk and route-logic checks with:

```powershell
backend/.venv/Scripts/python backend/manage.py test routing
```

The suite covers each weather boundary, both strict load thresholds, combined-condition maximum severity, checkpoint spacing, and route recommendation priority.

## Walkthrough outline (5–10 minutes)

1. Enter origin/destination, departure and payload; generate the three routed alternatives.
2. Compare checkpoint spacing at 10, 25, and 50 miles and open a route to inspect ETA and forecast fields.
3. Explain wind/rain/snow bands and the two payload overrides; point out the recommendation ordering.
4. Move the forecast slider to a later hour and show the provider weather, map heat layer, and recommendation refresh.
5. Close with provider/service limitations and the automated test result.

## API

- `GET /api/health` reports backend/provider configuration.
- `POST /api/plan` accepts `origin`, `destination`, ISO `departure`, `load_lb`, `interval_miles` (10, 25, or 50), and `forecast_hour` (0–48).
- `POST /api/risk` applies the assessment risk rules to checkpoint weather.

## Scoring

Checkpoint risk is the highest band across wind, rain, and snow. Wind bands: <25, 25–<35, 35–<45, 45–<55, and ≥55 mph. Rain bands: <0.10, 0.10–<0.25, 0.25–<0.50, 0.50–1.00, and >1.00 in/hr. Snow bands: <0.5, 0.5–<1, 1–<2, 2–3, and >3 in/hr. Wind overrides: ≥55 mph is No Travel for every load; 45–<55 mph with load >30,000 lb is No Travel; 35–<45 mph with load >40,000 lb is Severe. Routes sort by severe/no-travel exposure miles, high exposure miles, distance-weighted average risk, then duration.

## Provider notes

The app uses Nominatim, the public OSRM demo server, Open-Meteo, and OpenStreetMap standard tiles without API keys. Nominatim requests are cached and paced to respect its public service policy. Public services may rate-limit or be unavailable; the UI surfaces errors and retries transient 429/502/503/504 responses. Use hosted/commercial geocoding, routing, and tile services before public production traffic.

OSRM's public demo profile is general driving and does not enforce truck height, weight, hazmat, or road restriction rules. The assessment's supplied load-based weather risk rules are applied. Open-Meteo provides forecast model data, not road-level observations. Those limits are shown with the route results.

For deployment, host the built Vite app and Django behind one HTTPS origin, or configure a production API base URL and CORS allowlist. The Vite proxy is development-only. Django's checked-in local security settings are not a production deployment configuration.

## GitHub Pages + Render

The repository includes a GitHub Actions Pages workflow and `render.yaml` for the Django API. Push this project to a GitHub repository, set its Pages source to **GitHub Actions**, then create a Render Blueprint from the repo using `render.yaml`. The workflow defaults the frontend API URL to `https://spotter-weather-routing-api.onrender.com/api`; set repository variable `API_BASE_URL` if Render assigns a different service URL. Update `CORS_ALLOWED_ORIGINS` on Render to the exact Pages origin if the GitHub account/repository URL differs. Render's free web service may sleep when idle, so its first request can be slow.
