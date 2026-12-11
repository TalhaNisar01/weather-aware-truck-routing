# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver choose the safest route
based on **forecast weather, load weight, and travel time**.

Enter an origin, destination, departure date/time and load weight. The app
generates **three route options**, samples forecast weather every
**10 / 25 / 50 miles** (your choice) at the truck's **estimated arrival
time** at each checkpoint, classifies risk with the rules below, recommends
the best route, and shows everything on a map with a **0–48 hour weather
heatmap** over the trip corridor.

## Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

Load rules:

- Wind ≥55 mph → **No Travel** for any load
- Wind 45–54 mph + load >30,000 lb → **No Travel**
- Wind 35–44 mph + load >40,000 lb → **Severe**

Recommendation preference: (1) fewest Severe/No-Travel miles, (2) fewest High
miles, (3) lowest distance-weighted average risk, (4) shortest travel time.

## Architecture

```
frontend/   React (Vite) + Leaflet map
backend/    Django JSON API (no database needed)
  routing/risk.py      Pure risk table, load rules, recommendation ranking
  routing/services.py  Geocoding / routing / weather clients + trip planning
  routing/views.py     /api/geocode, /api/plan, /api/heatmap, /api/health
  routing/tests.py     Unit tests for risk/load/recommendation logic
```

All third-party APIs are free and keyless:

- **Geocoding:** Nominatim (OpenStreetMap), proxied through Django so the
  browser never calls it directly.
- **Routing:** OSRM public router with `alternatives=3`. OSRM often returns
  fewer than three alternatives, so when needed the backend requests extra
  routes via offset waypoints either side of the direct corridor and
  deduplicates by geometry, so three genuine options are presented.
- **Weather:** Open-Meteo hourly forecast (`wind_speed_10m` in mph, `rain`
  in mm, `snowfall` in cm — converted to inches/hour). All checkpoints for
  all routes are fetched in **one batched multi-location request** and
  cached per ~11 km grid cell for 30 minutes, which keeps the heatmap
  slider responsive and stays inside the free rate limit.

### Assumptions

- Constant average speed along a route: checkpoint ETA scales with the
  distance share of the route.
- Each segment between checkpoints inherits the worse risk of its two
  endpoint checkpoints.
- Weather is sampled from the nearest forecast hour to each checkpoint ETA.
- US locations (geocoding is restricted to the US; distances/loads in
  miles and pounds per the brief).

## Run locally

Backend (Python 3.10+):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver        # http://localhost:8000
```

Frontend (Node 18+):

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

The frontend talks to `http://localhost:8000` by default; override with
`VITE_API_BASE` (see `frontend/src/api.js`).

## Tests

```bash
cd backend
python manage.py test routing     # risk thresholds, load rules, ranking
```

## Deploy

- **Frontend:** `npm run build` in `frontend/`, serve `dist/` from any
  static host (Netlify, Vercel, Cloudflare Pages). Set `VITE_API_BASE` to
  the deployed backend URL at build time.
- **Backend:** any Python host (Render, Railway, Fly.io). Set
  `DJANGO_DEBUG=0` and `DJANGO_SECRET_KEY`, run behind gunicorn:
  `gunicorn config.wsgi`. Add the frontend origin to
  `CORS_ALLOWED_ORIGINS` in `backend/config/settings.py`.

## Limitations

- OSRM's public server is a demo service (rate-limited, car profile — no
  truck height/weight restrictions).
- Via-waypoint alternative routes can be longer than a commercial router's
  alternatives; they are real drivable routes, just generated differently.
- Forecast horizon: Open-Meteo hourly data is fetched for 4 days, so
  departures far in the future clamp to the last forecast hour.
