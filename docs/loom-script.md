# Loom walkthrough script (5–10 min) — say in your own words

**Setup before recording:** open the live app, let it wake up (free tier),
run Chicago → Denver once so it's cached. Keep GitHub repo open in a tab.

## 0:00–0:40 — What it is
"Hi, I'm Hakeem. This is HaulSafe, my weather-aware truck routing app.
A driver enters origin, destination, departure time and load weight.
The app gets three route options, checks the weather at every checkpoint
for the hour the truck will actually arrive there, applies the risk and
load rules from the brief, and recommends the safest route — safety
first, travel time only as the last tie-breaker."

## 0:40–2:00 — Live demo, main flow
- Show the form: autocomplete origin/destination, departure, load slider.
  Point at the load-rule hints lighting up above 30k / 40k lb.
- Checkpoint interval 10/25/50 — switch to 10 mi and re-plan, show the
  denser checkpoints; back to 25.
- Recommendation banner: read the reason sentence. "It doesn't just pick
  a route, it explains which criterion decided it."
- Route cards: distance, drive time, arrival, average risk, miles-by-risk
  bar. Click another route — map and checkpoint table update.
- Click a checkpoint marker: ETA, wind/gust, rain, snow, risk, and *why*.

## 2:00–3:30 — Map, heatmap, slider (the 40% UI part)
- Selected route is coloured segment-by-segment by risk; other routes grey.
- Drag the 0–48 h slider: heatmap changes instantly because all 49 hours
  are precomputed server-side — no refetch while dragging. Press play.
- Truck marker moves along the route showing where you'd be at that hour.
- Toggle heatmap/checkpoints off and on.
- Try Miami → Orlando preset: here the fastest route is NOT recommended —
  weather changes the answer. (If weather is calm that day, say: "today
  all routes are Low, so it correctly falls back to fastest; the ranking
  logic is unit-tested for the severe cases.")

## 3:30–4:30 — "Should you wait?" + checkpoint table
- Departure scan card: re-scores routes at +2/4/6/8/12 h with the same
  weather data and tells the driver if waiting is safer.
- Checkpoint table: every mile mark, ETA, conditions, risk badge, reason.

## 4:30–6:30 — Code tour (GitHub tab)
- `backend/trips/services/risk.py`: threshold table exactly as briefed,
  load rules, boundary convention (1.00 in/hr rain stays Severe because
  No Travel is >1.00).
- `scoring.py`: miles-by-risk sums to route distance; lexicographic
  ranking with No-Travel gate first, then the brief's order.
- `planner.py` + `clients.py`: OSRM alternatives with forced via-point
  corridors when fewer than 3; Open-Meteo batched multi-location weather;
  units requested in mph/inches and verified from the response.
- Tests: 24 tests, every threshold boundary + load-rule edges
  (exactly 30,000 lb is not "over 30,000"). Run/show `manage.py test`.
- Frontend: React + Leaflet, custom canvas heat layer, one Django service
  serves API + built frontend via Docker.

## 6:30–7:30 — Decisions, limitations, close
- Car-profile routing (OSRM) vs truck restrictions — interface is ready
  to swap in a truck router; ETA assumes uniform speed; forecast horizon
  4 days. Honest limitations, listed in README.
- "Priorities were correctness of the risk logic and a smooth map, per
  the evaluation weights. Thanks for reviewing — happy to go deeper on
  any part."
