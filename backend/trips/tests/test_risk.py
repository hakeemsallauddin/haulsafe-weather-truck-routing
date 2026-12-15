"""Boundary tests for the brief's risk table and load rules."""
from django.test import SimpleTestCase

from trips.services.risk import (
    HIGH,
    LOW,
    MODERATE,
    NO_TRAVEL,
    SEVERE,
    classify,
    rain_level,
    snow_level,
    wind_level,
)


class ThresholdTableTests(SimpleTestCase):
    def test_wind_boundaries(self):
        cases = [(0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE),
                 (35, HIGH), (44.9, HIGH), (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL), (80, NO_TRAVEL)]
        for value, expected in cases:
            self.assertEqual(wind_level(value), expected, f"wind {value}")

    def test_rain_boundaries(self):
        cases = [(0, LOW), (0.09, LOW), (0.10, MODERATE), (0.24, MODERATE),
                 (0.25, HIGH), (0.49, HIGH), (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL)]
        for value, expected in cases:
            self.assertEqual(rain_level(value), expected, f"rain {value}")

    def test_snow_boundaries(self):
        cases = [(0, LOW), (0.49, LOW), (0.5, MODERATE), (0.99, MODERATE),
                 (1.0, HIGH), (1.99, HIGH), (2.0, SEVERE), (3.0, SEVERE), (3.01, NO_TRAVEL)]
        for value, expected in cases:
            self.assertEqual(snow_level(value), expected, f"snow {value}")


class LoadRuleTests(SimpleTestCase):
    def test_no_travel_wind_any_load(self):
        self.assertEqual(classify(55, 0, 0, 0)["level"], NO_TRAVEL)
        self.assertEqual(classify(70, 0, 0, 45_000)["level"], NO_TRAVEL)

    def test_heavy_load_45_to_54_is_no_travel(self):
        self.assertEqual(classify(45, 0, 0, 30_001)["level"], NO_TRAVEL)
        self.assertEqual(classify(54, 0, 0, 40_000)["level"], NO_TRAVEL)
        # Exactly 30,000 lb is not "over 30,000" — stays Severe.
        self.assertEqual(classify(45, 0, 0, 30_000)["level"], SEVERE)
        self.assertEqual(classify(45, 0, 0, 10_000)["level"], SEVERE)

    def test_very_heavy_load_35_to_44_is_severe(self):
        self.assertEqual(classify(35, 0, 0, 40_001)["level"], SEVERE)
        self.assertEqual(classify(44, 0, 0, 45_000)["level"], SEVERE)
        self.assertEqual(classify(35, 0, 0, 40_000)["level"], HIGH)
        self.assertEqual(classify(35, 0, 0, 20_000)["level"], HIGH)

    def test_worst_condition_wins(self):
        result = classify(10, 0.6, 0, 0)  # calm wind, severe rain
        self.assertEqual(result["level"], SEVERE)
        self.assertIn("Rain", result["reason"])
        result = classify(10, 0, 3.5, 0)
        self.assertEqual(result["level"], NO_TRAVEL)
        self.assertIn("Snow", result["reason"])

    def test_calm_is_low(self):
        result = classify(5, 0.01, 0, 45_000)
        self.assertEqual(result["level"], LOW)


class SimultaneousHazardTests(SimpleTestCase):
    def test_lower_hazard_never_overrides_higher(self):
        # Severe wind + moderate rain + low snow -> Severe, driven by wind.
        r = classify(50, 0.15, 0.2, 0)
        self.assertEqual(r["level"], SEVERE)
        # Low wind + No-Travel rain + severe snow -> No Travel.
        r = classify(5, 1.5, 2.5, 0)
        self.assertEqual(r["level"], NO_TRAVEL)
        # Load-escalated wind beats high rain.
        r = classify(50, 0.3, 0, 35_000)
        self.assertEqual(r["level"], NO_TRAVEL)
