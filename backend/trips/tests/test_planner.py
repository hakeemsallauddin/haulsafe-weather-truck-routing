"""End-to-end planner tests with mocked upstreams.

These prove the assessment-critical behaviours without network:
weather is read at each checkpoint's ETA hour (not departure hour),
load rules change the outcome, the recommendation follows the brief's
ordering, and the heatmap carries all 49 hours.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from trips.services.planner import plan_trip

DEPARTURE = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
ORIGIN = {"label": "A", "lat": 40.0, "lon": -90.0}
DEST = {"label": "B", "lat": 40.0, "lon": -88.0}  # ~106 mi east


def fake_route(distance_mi, duration_h, lat_offset=0.0):
    # Straight line of vertices from origin to destination.
    geometry = [
        (40.0 + lat_offset * i / 10, -90.0 + 0.2 * i) for i in range(11)
    ]
    return {
        "geometry": geometry,
        "distance_m": distance_mi * 1609.344,
        "duration_s": duration_h * 3600,
        "summary": "Test Hwy",
    }


def weather_series(wind_by_hour):
    """Open-Meteo-shaped payload; wind varies by hour offset from departure-24h."""
    start = DEPARTURE - timedelta(days=1)
    times, winds = [], []
    for h in range(24 * 6):
        times.append((start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M"))
        winds.append(wind_by_hour(h - 24))  # hours relative to departure
    zeros = [0.0] * len(times)
    return {
        "hourly_units": {"wind_speed_10m": "mp/h", "rain": "inch"},
        "hourly": {
            "time": times,
            "wind_speed_10m": winds,
            "wind_gusts_10m": winds,
            "rain": zeros,
            "showers": zeros,
            "snowfall": zeros,
            "temperature_2m": [50.0] * len(times),
            "weather_code": [0] * len(times),
        },
    }


def run_plan(routes, wind_by_hour, load_lb=0, interval=25):
    with patch("trips.services.planner.clients.get_three_routes", return_value=routes), patch(
        "trips.services.planner.clients.get_weather",
        side_effect=lambda points, s, e: [weather_series(wind_by_hour) for _ in points],
    ):
        return plan_trip(ORIGIN, DEST, DEPARTURE, load_lb, interval)


class PlannerTests(SimpleTestCase):
    def test_weather_sampled_at_eta_not_departure(self):
        # Calm at departure, 50 mph wind from +2h onwards. A 4-hour route's
        # later checkpoints must see Severe; the origin checkpoint Low.
        plan = run_plan([fake_route(100, 4)], lambda h: 50 if h >= 2 else 5)
        cps = plan["routes"][0]["checkpoints"]
        self.assertEqual(cps[0]["risk"]["level_name"], "Low")
        self.assertEqual(cps[-1]["risk"]["level_name"], "Severe")
        # ETA of final checkpoint is departure + duration.
        self.assertTrue(cps[-1]["eta"].startswith("2026-12-16T16:00"))

    def test_load_rule_changes_outcome(self):
        routes = [fake_route(100, 2)]
        light = run_plan(routes, lambda h: 40, load_lb=20_000)   # 35-44 mph
        heavy = run_plan(routes, lambda h: 40, load_lb=45_000)   # >40k -> Severe
        self.assertEqual(light["routes"][0]["summary"]["worst_level_name"], "High")
        self.assertEqual(heavy["routes"][0]["summary"]["worst_level_name"], "Severe")

        routes = [fake_route(100, 2)]
        light = run_plan(routes, lambda h: 50, load_lb=20_000)   # 45-54 mph
        heavy = run_plan(routes, lambda h: 50, load_lb=35_000)   # >30k -> No Travel
        self.assertEqual(light["routes"][0]["summary"]["worst_level_name"], "Severe")
        self.assertEqual(heavy["routes"][0]["summary"]["worst_level_name"], "No Travel")
        self.assertFalse(heavy["recommendation"]["safe"])

    def test_recommendation_prefers_safety_over_speed(self):
        # Both routes same weather; make the fast route longer through the
        # storm window by giving it more Severe miles via duration/ETA shift.
        storm = lambda h: 50 if 1 <= h < 3 else 5
        fast = fake_route(100, 2)          # checkpoints hit storm hours
        slow = fake_route(100, 6, lat_offset=0.5)
        plan = run_plan([fast, slow], storm)
        rec = plan["recommendation"]
        chosen = plan["routes"][rec["route_id"]]
        self.assertEqual(
            chosen["summary"]["severe_miles"],
            min(r["summary"]["severe_miles"] for r in plan["routes"]),
        )

    def test_heatmap_has_49_hours_and_checkpoints_cover_distance(self):
        plan = run_plan([fake_route(100, 2)], lambda h: 10, interval=10)
        self.assertTrue(plan["heatmap"])
        for point in plan["heatmap"]:
            self.assertEqual(len(point["levels"]), 49)
        route = plan["routes"][0]
        self.assertEqual(route["checkpoints"][0]["mile"], 0)
        self.assertEqual(route["checkpoints"][-1]["mile"], 100)
        self.assertAlmostEqual(
            sum(route["summary"]["miles_by_level"].values()), 100, places=1
        )

    def test_departure_scan_finds_safer_later_departure(self):
        # Storm for first 6 hours, then calm: waiting must win.
        plan = run_plan([fake_route(100, 2)], lambda h: 50 if h < 6 else 5)
        scan = plan["departure_scan"]
        self.assertTrue(scan["improves_by_waiting"])
        self.assertGreater(scan["best"]["offset_h"], 0)


class ForecastCoverageTests(SimpleTestCase):
    def test_eta_outside_forecast_coverage_errors_not_clamps(self):
        from datetime import datetime, timedelta, timezone
        from trips.services import clients
        from trips.services.planner import _weather_at

        start = datetime(2026, 12, 15, tzinfo=timezone.utc)
        series = {
            "times": [start + timedelta(hours=i) for i in range(24)],
            "hourly": {
                k: [0.0] * 24
                for k in ("wind_speed_10m", "wind_gusts_10m", "rain", "showers",
                          "snowfall", "temperature_2m", "weather_code")
            },
        }
        with self.assertRaises(clients.UpstreamError):
            _weather_at(series, start + timedelta(days=3))
