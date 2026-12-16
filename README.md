# HaulSafe — Weather-Aware Truck Routing

A **React + Django** web app that helps a truck driver choose the safest of
3 routes based on **weather at the truck's estimated arrival time at each
checkpoint**, **load weight**, and **travel time**.

- **Live app:** https://haulsafe-truck-routing.onrender.com (free tier — first load may take ~1 min to wake)
- **Walkthrough (Loom):** https://www.loom.com/share/ac5f46689aee42daa8fbaa6b05dbe392

![HaulSafe screenshot](docs/screenshot.png)

## What it does

| Requirement | Implementation |
|---|---|
| Origin, destination, departure, load weight | Sidebar form with place autocomplete, departure picker, load slider that highlights which load rules are armed |
| 3 route options from a routing API | OSRM alternatives; when OSRM returns fewer than 3, extra corridors are forced through offset via-points and deduped by distance/midpoint signature |
| Weather every 10 / 25 / 50 miles at checkpoint ETA | Checkpoints sampled along each route; ETA = departure + routed duration × distance fraction; hourly forecast read at the nearest hour to that ETA |
| Risk from the provided table + load rules | `backend/trips/services/risk.py` — the threshold table verbatim, with boundary unit tests |
| Recommend best route | Fewest No-Travel miles → fewest Severe miles → fewest High miles → lowest average risk → shortest travel time, with a plain-English explanation of which criterion decided it |
| Map with routes, checkpoints, risk, ETAs, summaries | Leaflet map: selected route coloured segment-by-segment by risk, checkpoint markers with popups, route cards with miles-by-risk bars |
| Weather heatmap + 0–48 h slider | Corridor grid (~110 points) with risk precomputed for all 49 hours server-side; slider + play button scrub locally with zero refetch; a truck marker shows where you'd be at that hour |
| Bonus: "Should you wait?" | Departure scan re-scores every route at +2/4/6/8/12 h using the same fetched weather and recommends delaying when it is safer |

## Architecture

```
frontend/   React 19 + Vite + Leaflet (custom canvas heat layer)
backend/    Django 5.2 — serves the API and the built frontend (WhiteNoise)
  trips/services/
    clients.py   OSRM routing · Nominatim geocoding · Open-Meteo weather (batched)
    geo.py       haversine, polyline interpolation, checkpoint sampling, corridor grid
    risk.py      threshold table + load rules (pure functions, boundary-tested)
    scoring.py   miles-by-risk summaries + lexicographic recommendation
    planner.py   orchestration: routes → checkpoints → weather-at-ETA → heatmap → departure scan
  trips/tests/   25 tests: every threshold boundary, load rules, ranking order
Dockerfile  multi-stage: Node builds React, Python serves everything (one service)
render.yaml one-click free-tier deploy with health check
```

**APIs (all free, no keys):** OSRM (routing), OpenStreetMap Nominatim
(geocoding/autocomplete), Open-Meteo (hourly forecast). Routes/geocoding are fetched from the reviewer's browser (public demo APIs
rate-limit shared hosting IPs) and sent to Django, which does all weather,
risk and recommendation logic server-side; Django can also fetch routes
itself for API-only use. Weather for every checkpoint and heatmap point is
fetched in chunked, parallel, multi-location requests — a Chicago→Denver plan (checkpoints + ~110 heatmap points × 49
hours) completes in ~5 s and is cached briefly server-side.

## Logic decisions worth noting

- **Units are verified, not assumed.** Weather is requested explicitly in
  mph and inches, and the response's `hourly_units` are checked before any
  threshold is applied. Rain = `rain + showers`; snow = `snowfall` (in/hr).
- **Boundary convention:** a value exactly on a threshold belongs to the
  higher category, except rain 1.00 in/hr and snow 3.0 in/hr stay Severe
  because the brief defines No Travel as `>1.00` / `>3.0`. Every boundary
  is unit-tested.
- **Load rules** escalate only the wind level: ≥55 mph → No Travel (any
  load); 45–54 mph + load >30,000 lb → No Travel; 35–44 mph + load
  >40,000 lb → Severe. Checkpoint risk is the worst of wind/rain/snow
  after load rules, and the UI states the reason (e.g. "Wind 45–54 mph
  with load over 30,000 lb is No Travel").
- **Miles by risk** attribute each segment to its starting checkpoint, so
  the miles always sum exactly to the route distance. Average risk is
  mileage-weighted (Low 0 … No Travel 4).
- **No-Travel gate:** the brief's ordering starts at Severe miles; routes
  containing No-Travel sections are treated as unsafe and excluded from
  normal recommendation whenever a safe alternative exists — a route
  containing No-Travel miles is ranked behind any route without them
  first (you must not drive it), then the brief's exact order applies.
  If every route is blocked, the app says so and suggests delaying.
- **ETA-proportional timing:** checkpoint ETA scales the router's duration
  by distance fraction. This assumes roughly uniform speed; per-segment
  speed profiles are a documented limitation below.
- **Heatmap smoothness:** all 49 hours are precomputed in the plan
  response, so dragging the slider is a local canvas redraw — no network,
  no jank.

## Run locally

```bash
# backend (terminal 1)
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py runserver        # http://127.0.0.1:8000

# frontend (terminal 2, dev with hot reload; /api proxied to Django)
cd frontend
npm install && npm run dev                  # http://127.0.0.1:5173
```

Or production-style in one service: `docker build -t haulsafe . && docker run -p 8000:8000 haulsafe`

## Tests

```bash
cd backend && python manage.py test trips
```

25 tests cover every wind/rain/snow threshold boundary, all three load
rules (including exactly-30,000/40,000 lb edge cases), the full
recommendation ordering, and miles-by-risk accounting.

## Limitations & next steps

- OSRM's public server models car routing, not truck restrictions
  (height/weight/bridge limits). A production version would use a
  truck-profile router (e.g. Valhalla `truck` costing or a commercial API)
  behind the same `clients.py` interface.
- Checkpoint ETAs assume uniform average speed along the route.
- Forecast horizon: departure within the next 4 days (Open-Meteo hourly).
- Free-tier hosting sleeps when idle; first load can take ~1 minute.

Forecast guidance only — always follow official road and weather alerts.
