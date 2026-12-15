"""Weather-risk classification — the assessment's threshold table, exactly.

Risk levels are ordered integers so ``max()`` gives the worst condition:
0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel.

Boundary convention (documented in the README): a value on a threshold
belongs to the *higher* category, except the top of the Severe band for
rain/snow where the brief writes ">1.00" / ">3.0" for No Travel, so
exactly 1.00 in/hr rain and 3.0 in/hr snow are still Severe.
"""
from __future__ import annotations

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = 0, 1, 2, 3, 4
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]


def wind_level(wind_mph: float) -> int:
    if wind_mph < 25:
        return LOW
    if wind_mph < 35:
        return MODERATE
    if wind_mph < 45:
        return HIGH
    if wind_mph < 55:
        return SEVERE
    return NO_TRAVEL


def rain_level(rain_in_hr: float) -> int:
    if rain_in_hr < 0.10:
        return LOW
    if rain_in_hr < 0.25:
        return MODERATE
    if rain_in_hr < 0.50:
        return HIGH
    if rain_in_hr <= 1.00:
        return SEVERE
    return NO_TRAVEL


def snow_level(snow_in_hr: float) -> int:
    if snow_in_hr < 0.5:
        return LOW
    if snow_in_hr < 1.0:
        return MODERATE
    if snow_in_hr < 2.0:
        return HIGH
    if snow_in_hr <= 3.0:
        return SEVERE
    return NO_TRAVEL


def apply_load_rules(wind_mph: float, base_wind_level: int, load_lb: float) -> tuple[int, str | None]:
    """Escalate the wind level for a heavy load. Returns (level, reason)."""
    if wind_mph >= 55:
        return NO_TRAVEL, "Wind ≥55 mph is No Travel for any load"
    if 45 <= wind_mph < 55 and load_lb > 30_000:
        return NO_TRAVEL, "Wind 45–54 mph with load over 30,000 lb is No Travel"
    if 35 <= wind_mph < 45 and load_lb > 40_000:
        return SEVERE, "Wind 35–44 mph with load over 40,000 lb is Severe"
    return base_wind_level, None


def classify(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> dict:
    """Classify one checkpoint. Returns level, name, per-condition levels,
    the deciding condition(s) and a human-readable reason."""
    w_level, load_reason = apply_load_rules(wind_mph, wind_level(wind_mph), load_lb)
    r_level = rain_level(rain_in_hr)
    s_level = snow_level(snow_in_hr)
    level = max(w_level, r_level, s_level)

    drivers = []
    if w_level == level and level > LOW:
        drivers.append(load_reason or f"Wind {wind_mph:.0f} mph")
    if r_level == level and level > LOW:
        drivers.append(f"Rain {rain_in_hr:.2f} in/hr")
    if s_level == level and level > LOW:
        drivers.append(f"Snow {snow_in_hr:.2f} in/hr")
    reason = "; ".join(drivers) if drivers else "All conditions in the Low band"

    return {
        "level": level,
        "level_name": LEVEL_NAMES[level],
        "wind_level": w_level,
        "rain_level": r_level,
        "snow_level": s_level,
        "reason": reason,
        "load_rule_applied": load_reason is not None and w_level == level,
    }
