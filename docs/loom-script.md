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
- Checkpoint interval 10/25/50 — switch to 10 mi once (it auto-recalculates,
  no Plan click needed), show the denser checkpoints; back to 25.
- Load slider goes to 80,000 lb, matching backend validation; crossing
  30,000 / 40,000 lb lights up the load-rule hints and auto-recalculates.
- Recommendation banner: read the reason sentence. "It doesn't just pick
  a route, it explains which criterion decided it."
- Route cards: distance, drive time, arrival, average risk, miles-by-risk
  bar. Click another route — map and checkpoint table update.
- Click a checkpoint marker: ETA, wind/gust, rain, snow, risk, and *why*.

## 2:00–3:30 — Map, heatmap, slider (the 40% UI part)
- Selected route is coloured segment-by-segment by risk; the two alternates
  are blue/purple dashed lines with smaller risk-coloured checkpoint
  markers — click one to show its ETA/weather popup too.
- Drag the 0–48 h slider: heatmap changes instantly because all 49 hours
  are precomputed — no refetch while dragging. Point at the
  "corridor worst" label for that hour. Press play.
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
- `scoring.py`: miles-by-risk sums to route distance; ranking is
  No-Travel gate first (routes with No Travel sections are treated as
  unsafe and excluded from normal recommendation when a safe alternative
  exists), then the brief's order: Severe miles, High miles, average
  risk, travel time. Each tie-breaker has its own test.
- `planner.py` + `clients.py`: OSRM alternatives plus 8 forced via-point
  corridors when fewer than 3 distinct routes; if 3 genuinely cannot be
  produced the app shows an explicit warning instead of fake duplicates.
  Open-Meteo batched multi-location weather; units requested in
  mph/inches and verified from the response. Missing weather or an ETA
  outside forecast coverage errors clearly — never silently treated as
  calm or clamped to the last forecast hour.
- Tests: 25 tests, every threshold boundary + load-rule edges
  (exactly 30,000 lb is not "over 30,000"). Run/show `manage.py test`.
- Frontend: React + Leaflet, custom canvas heat layer, one Django service
  serves API + built frontend via Docker.

## 6:30–7:30 — Future scope + close
- Future features: truck-specific routing profile (bridge heights, weight
  limits, hazmat restrictions) swapped in behind the same interface;
  live traffic + rest-stop/break planning along the route; push alerts
  when forecast risk on a planned route worsens before departure;
  multi-stop trips and fleet view for dispatchers; saved trips with
  driver sharing links.
- "Priorities were correctness of the risk logic and a smooth map, per
  the evaluation weights. Thanks for reviewing — happy to go deeper on
  any part."
