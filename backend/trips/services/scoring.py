"""Per-route risk summaries and the lexicographic recommendation."""
from __future__ import annotations

from .risk import LEVEL_NAMES, NO_TRAVEL, SEVERE, HIGH


def summarise(checkpoints: list[dict], total_mi: float) -> dict:
    """Miles per risk level + mileage-weighted average risk.

    Each checkpoint represents the segment from its mile mark to the next
    checkpoint (the destination checkpoint covers 0 extra miles), so the
    miles-by-level always sum to the route distance.
    """
    miles = [0.0] * 5
    weighted = 0.0
    for i, cp in enumerate(checkpoints):
        seg = (checkpoints[i + 1]["mile"] - cp["mile"]) if i + 1 < len(checkpoints) else 0.0
        seg = max(seg, 0.0)
        miles[cp["risk"]["level"]] += seg
        weighted += seg * cp["risk"]["level"]
    avg = weighted / total_mi if total_mi > 0 else 0.0
    worst = max((cp["risk"]["level"] for cp in checkpoints), default=0)
    return {
        "miles_by_level": {LEVEL_NAMES[i]: round(miles[i], 1) for i in range(5)},
        "severe_miles": round(miles[SEVERE], 1),
        "high_miles": round(miles[HIGH], 1),
        "no_travel_miles": round(miles[NO_TRAVEL], 1),
        "average_risk": round(avg, 3),
        "worst_level": worst,
        "worst_level_name": LEVEL_NAMES[worst],
    }


def rank_key(route: dict) -> tuple:
    """Recommendation ordering from the brief, with one safety gate first:

    fewest No-Travel miles (a route you must not drive can never win on
    Severe miles alone), then fewest Severe miles, fewest High miles,
    lowest average risk, shortest travel time. Distance breaks final ties
    deterministically.
    """
    s = route["summary"]
    return (
        s["no_travel_miles"],
        s["severe_miles"],
        s["high_miles"],
        s["average_risk"],
        route["duration_s"],
        route["distance_mi"],
    )


def recommend(routes: list[dict]) -> dict:
    """Pick the recommended route and explain *which criterion decided it*."""
    ordered = sorted(routes, key=rank_key)
    best = ordered[0]
    safe = best["summary"]["no_travel_miles"] == 0 and best["summary"]["worst_level"] < NO_TRAVEL

    if len(ordered) == 1:
        reason = "Only route returned by the routing engine."
    else:
        runner = ordered[1]
        b, r = best["summary"], runner["summary"]
        if b["no_travel_miles"] != r["no_travel_miles"]:
            reason = (
                f"Fewest No-Travel miles ({b['no_travel_miles']:.0f} mi vs "
                f"{r['no_travel_miles']:.0f} mi on the next-best route)."
            )
        elif b["severe_miles"] != r["severe_miles"]:
            reason = (
                f"Fewest Severe miles ({b['severe_miles']:.0f} mi vs "
                f"{r['severe_miles']:.0f} mi on the next-best route)."
            )
        elif b["high_miles"] != r["high_miles"]:
            reason = (
                f"Tied on Severe miles; fewest High miles ({b['high_miles']:.0f} mi vs "
                f"{r['high_miles']:.0f} mi)."
            )
        elif abs(b["average_risk"] - r["average_risk"]) > 1e-9:
            reason = (
                f"Tied on Severe and High miles; lowest average risk "
                f"({b['average_risk']:.2f} vs {r['average_risk']:.2f})."
            )
        else:
            reason = "Tied on weather risk; shortest travel time wins."

    fastest = min(routes, key=lambda x: x["duration_s"])
    extra_min = round((best["duration_s"] - fastest["duration_s"]) / 60)
    if extra_min > 0 and fastest["id"] != best["id"]:
        reason += f" It costs {extra_min} min more than the fastest route."
    elif fastest["id"] == best["id"] and len(routes) > 1:
        reason += " It is also the fastest route."

    if not safe:
        reason += (
            " Warning: every route crosses a No-Travel checkpoint at this "
            "departure time and load — delay departure or reduce load."
        )
    return {"route_id": best["id"], "reason": reason, "safe": safe}
