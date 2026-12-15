"""Geometry helpers: distances along a route polyline and checkpoint sampling."""
from __future__ import annotations

import math

EARTH_RADIUS_MI = 3958.8
METERS_PER_MILE = 1609.344


def haversine_mi(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance in miles between (lat, lon) pairs."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(h))


def cumulative_miles(coords: list[tuple[float, float]]) -> list[float]:
    """Cumulative distance (miles) at each vertex of a (lat, lon) polyline."""
    out = [0.0]
    for prev, cur in zip(coords, coords[1:]):
        out.append(out[-1] + haversine_mi(prev, cur))
    return out


def point_at_mile(coords, cum_miles, target_mi):
    """Interpolate the (lat, lon) at ``target_mi`` along the polyline."""
    if target_mi <= 0:
        return coords[0]
    if target_mi >= cum_miles[-1]:
        return coords[-1]
    # Binary search for the segment containing target_mi.
    lo, hi = 0, len(cum_miles) - 1
    while lo < hi - 1:
        mid = (lo + hi) // 2
        if cum_miles[mid] <= target_mi:
            lo = mid
        else:
            hi = mid
    seg = cum_miles[hi] - cum_miles[lo]
    frac = 0.0 if seg == 0 else (target_mi - cum_miles[lo]) / seg
    lat = coords[lo][0] + (coords[hi][0] - coords[lo][0]) * frac
    lon = coords[lo][1] + (coords[hi][1] - coords[lo][1]) * frac
    return (lat, lon)


def checkpoint_miles(total_mi: float, interval_mi: float) -> list[float]:
    """Mile marks for checkpoints: origin, every interval, and destination.

    The final gap may be shorter than the interval; it is kept as its own
    segment so miles-by-risk always sums to the full route distance.
    """
    if total_mi <= 0:
        return [0.0]
    marks = [0.0]
    m = interval_mi
    while m < total_mi - 1e-9:
        marks.append(round(m, 4))
        m += interval_mi
    marks.append(round(total_mi, 4))
    return marks


def offset_point(lat: float, lon: float, bearing_deg: float, dist_mi: float):
    """Move a point ``dist_mi`` miles along a bearing (for corridor grid)."""
    d = dist_mi / EARTH_RADIUS_MI
    br = math.radians(bearing_deg)
    lat1, lon1 = math.radians(lat), math.radians(lon)
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(br))
    lon2 = lon1 + math.atan2(
        math.sin(br) * math.sin(d) * math.cos(lat1),
        math.cos(d) - math.sin(lat1) * math.sin(lat2),
    )
    return (math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def bearing_deg(a, b) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def simplify(coords, max_points=900):
    """Thin a polyline for transport/rendering, always keeping endpoints."""
    if len(coords) <= max_points:
        return coords
    step = math.ceil(len(coords) / max_points)
    out = coords[::step]
    if out[-1] != coords[-1]:
        out.append(coords[-1])
    return out
