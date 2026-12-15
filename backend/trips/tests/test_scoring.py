"""Recommendation ordering and miles-by-risk accounting."""
from django.test import SimpleTestCase

from trips.services.geo import checkpoint_miles
from trips.services.scoring import recommend, summarise


def route(route_id, severe, high, avg, duration_s, no_travel=0, distance=500):
    return {
        "id": route_id,
        "duration_s": duration_s,
        "distance_mi": distance,
        "summary": {
            "severe_miles": severe,
            "high_miles": high,
            "no_travel_miles": no_travel,
            "average_risk": avg,
            "worst_level": 4 if no_travel else (3 if severe else 2),
            "worst_level_name": "No Travel" if no_travel else "Severe",
            "miles_by_level": {},
        },
    }


class RecommendationTests(SimpleTestCase):
    def test_fewest_severe_miles_wins_over_speed(self):
        fast_dangerous = route(0, severe=50, high=0, avg=1.0, duration_s=3600)
        slow_safe = route(1, severe=0, high=80, avg=1.2, duration_s=7200)
        result = recommend([fast_dangerous, slow_safe])
        self.assertEqual(result["route_id"], 1)
        self.assertIn("Severe", result["reason"])

    def test_high_miles_break_severe_tie(self):
        a = route(0, severe=10, high=90, avg=1.0, duration_s=3600)
        b = route(1, severe=10, high=20, avg=1.5, duration_s=7200)
        self.assertEqual(recommend([a, b])["route_id"], 1)

    def test_average_risk_breaks_high_tie(self):
        a = route(0, severe=0, high=0, avg=0.8, duration_s=3600)
        b = route(1, severe=0, high=0, avg=0.3, duration_s=7200)
        self.assertEqual(recommend([a, b])["route_id"], 1)

    def test_time_breaks_full_weather_tie(self):
        a = route(0, severe=0, high=0, avg=0.3, duration_s=7200)
        b = route(1, severe=0, high=0, avg=0.3, duration_s=3600)
        result = recommend([a, b])
        self.assertEqual(result["route_id"], 1)
        self.assertIn("fastest", result["reason"])

    def test_no_travel_route_never_wins_on_severe_alone(self):
        blocked = route(0, severe=0, high=0, avg=0.2, duration_s=3600, no_travel=25)
        open_route = route(1, severe=40, high=0, avg=1.0, duration_s=7200)
        result = recommend([blocked, open_route])
        self.assertEqual(result["route_id"], 1)
        self.assertTrue(result["safe"])

    def test_all_blocked_warns(self):
        a = route(0, severe=0, high=0, avg=1.0, duration_s=3600, no_travel=25)
        b = route(1, severe=0, high=0, avg=1.0, duration_s=7200, no_travel=50)
        result = recommend([a, b])
        self.assertFalse(result["safe"])
        self.assertIn("No-Travel", result["reason"])


class SummaryTests(SimpleTestCase):
    def test_miles_by_level_sum_to_distance(self):
        checkpoints = [
            {"mile": 0, "risk": {"level": 0}},
            {"mile": 25, "risk": {"level": 3}},
            {"mile": 50, "risk": {"level": 1}},
            {"mile": 80, "risk": {"level": 0}},
        ]
        summary = summarise(checkpoints, 80)
        self.assertEqual(sum(summary["miles_by_level"].values()), 80)
        self.assertEqual(summary["severe_miles"], 25)
        self.assertAlmostEqual(summary["average_risk"], (25 * 3 + 30 * 1) / 80, places=3)

    def test_checkpoint_miles_include_endpoints(self):
        self.assertEqual(checkpoint_miles(103, 25), [0.0, 25, 50, 75, 100, 103])
        self.assertEqual(checkpoint_miles(50, 50), [0.0, 50])
        self.assertEqual(checkpoint_miles(8, 10), [0.0, 8])


class AuditCaseTests(SimpleTestCase):
    def test_shortest_route_highest_risk_loses_longest_lowest_wins(self):
        short_dangerous = route(0, severe=80, high=50, avg=2.0, duration_s=3600, distance=300)
        long_safe = route(1, severe=0, high=0, avg=0.1, duration_s=14400, distance=600)
        self.assertEqual(recommend([short_dangerous, long_safe])["route_id"], 1)

    def test_weighted_score_trap_lexicographic_wins(self):
        # A weighted-score implementation could pick route 0 (lower average);
        # the brief's ordering must pick route 1 (fewest Severe miles).
        a = route(0, severe=10, high=0, avg=0.1, duration_s=3600)
        b = route(1, severe=0, high=200, avg=1.9, duration_s=7200)
        self.assertEqual(recommend([a, b])["route_id"], 1)
