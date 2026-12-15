"""Trip planning orchestration: routes → checkpoints → weather at ETA →
risk → summaries → recommendation → corridor heatmap → departure scan."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import clients
from .geo import (
    METERS_PER_MILE,
    bearing_deg,
    checkpoint_miles,
    cumulative_miles,
    offset_point,
    point_at_mile,
    simplify,
)
from .risk import classify
from .scoring import rank_key, recommend, summarise

ROUTE_NAMES = ["Route A", "Route B", "Route C"]
DEPARTURE_OFFSETS_H = [0, 2, 4, 6, 8, 12]


def _parse_hour(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def _weather_at(series: dict, when: datetime) -> dict:
    """Weather at the forecast hour nearest to ``when`` (UTC)."""
    times = series["times"]
    # Binary search nearest hour.
    lo, hi = 0, len(times) - 1
    if when <= times[0]:
        idx = 0
    elif when >= times[-1]:
        idx = hi
    else:
        while lo < hi - 1:
            mid = (lo + hi) // 2
            if times[mid] <= when:
                lo = mid
            else:
                hi = mid
        idx = lo if (when - times[lo]) <= (times[hi] - when) else hi
    h = series["hourly"]
    rain = (h["rain"][idx] or 0) + (h["showers"][idx] or 0)
    return {
        "time": times[idx],
        "wind_mph": round(h["wind_speed_10m"][idx] or 0, 1),
        "gust_mph": round(h["wind_gusts_10m"][idx] or 0, 1),
        "rain_in_hr": round(rain, 3),
        "snow_in_hr": round(h["snowfall"][idx] or 0, 3),
        "temp_f": round(h["temperature_2m"][idx], 0) if h["temperature_2m"][idx] is not None else None,
        "weather_code": h["weather_code"][idx],
    }


def _fetch_series(points, departure: datetime) -> list[dict]:
    """Batched weather for all points, chunked + parallel (Open-Meteo)."""
    start = (departure - timedelta(days=1)).date().isoformat()
    end = (departure + timedelta(days=4)).date().isoformat()
    chunks = [points[i : i + 80] for i in range(0, len(points), 80)]

    def fetch(chunk):
        return clients.get_weather(chunk, start, end)

    with ThreadPoolExecutor(max_workers=min(6, len(chunks))) as pool:
        results = list(pool.map(fetch, chunks))
    series = []
    for locations in results:
        for loc in locations:
            hourly = loc["hourly"]
            series.append(
                {"times": [_parse_hour(t) for t in hourly["time"]], "hourly": hourly}
            )
    return series


def _corridor_grid(routes_geometry) -> list[tuple[float, float]]:
    """Grid of points across the trip corridor for the heatmap.

    Samples along every route and offsets perpendicular, then dedupes on a
    coarse lat/lon grid so overlapping corridors don't double-fetch.
    """
    seen: dict[tuple, tuple[float, float]] = {}
    for geometry in routes_geometry:
        cum = cumulative_miles(geometry)
        total = cum[-1]
        step = max(18.0, total / 28)
        mile = 0.0
        while mile <= total:
            lat, lon = point_at_mile(geometry, cum, mile)
            ahead = point_at_mile(geometry, cum, min(total, mile + 5))
            heading = bearing_deg((lat, lon), ahead)
            for offset in (-32, -16, 0, 16, 32):
                p = offset_point(lat, lon, heading + 90, offset) if offset else (lat, lon)
                key = (round(p[0] / 0.22), round(p[1] / 0.22))
                seen.setdefault(key, (round(p[0], 4), round(p[1], 4)))
            mile += step
    return list(seen.values())[:240]


def plan_trip(origin, destination, departure: datetime, load_lb: float, interval_mi: float, raw_routes=None) -> dict:
    if not raw_routes:
        raw_routes = clients.get_three_routes(
            (origin["lat"], origin["lon"]), (destination["lat"], destination["lon"])
        )

    # ---- checkpoints per route -------------------------------------------
    routes = []
    all_checkpoint_points: list[tuple[float, float]] = []
    for i, raw in enumerate(raw_routes):
        geometry = [tuple(pt) for pt in raw["geometry"]]
        cum = cumulative_miles(geometry)
        total_mi = raw["distance_m"] / METERS_PER_MILE
        # Scale geometry miles to the router's distance so mile marks and
        # the reported distance agree exactly.
        scale = total_mi / cum[-1] if cum[-1] > 0 else 1.0
        marks = checkpoint_miles(total_mi, interval_mi)
        checkpoints = []
        for mile in marks:
            lat, lon = point_at_mile(geometry, cum, mile / scale)
            eta = departure + timedelta(seconds=raw["duration_s"] * (mile / total_mi if total_mi else 0))
            checkpoints.append(
                {"mile": round(mile, 1), "lat": round(lat, 5), "lon": round(lon, 5), "eta": eta}
            )
            all_checkpoint_points.append((lat, lon))
        routes.append(
            {
                "id": i,
                "name": ROUTE_NAMES[i],
                "via": raw.get("summary", ""),
                "distance_mi": round(total_mi, 1),
                "duration_s": int(raw["duration_s"]),
                "geometry": [[round(lat, 5), round(lon, 5)] for lat, lon in simplify(geometry)],
                "_full_geometry": geometry,
                "_checkpoints": checkpoints,
            }
        )

    # ---- one weather fetch for checkpoints + heatmap grid ----------------
    grid_points = _corridor_grid([r["_full_geometry"] for r in routes])
    series = _fetch_series(all_checkpoint_points + grid_points, departure)
    checkpoint_series = series[: len(all_checkpoint_points)]
    grid_series = series[len(all_checkpoint_points) :]

    # ---- risk per checkpoint (weather at the truck's ETA) -----------------
    cursor = 0
    for route in routes:
        for cp in route["_checkpoints"]:
            weather = _weather_at(checkpoint_series[cursor], cp["eta"])
            cp["_series"] = checkpoint_series[cursor]
            cursor += 1
            cp["weather"] = {k: v for k, v in weather.items() if k != "time"}
            cp["forecast_hour"] = weather["time"].isoformat()
            cp["risk"] = classify(
                weather["wind_mph"], weather["rain_in_hr"], weather["snow_in_hr"], load_lb
            )
        route["summary"] = summarise(route["_checkpoints"], route["distance_mi"])
        route["arrival"] = (departure + timedelta(seconds=route["duration_s"])).isoformat()

    recommendation = recommend(routes)

    # ---- departure scan: would waiting make it safer? ---------------------
    departure_scan = _departure_scan(routes, departure, load_lb)

    # ---- heatmap: risk level for every grid point, hours 0..48 ------------
    heatmap = []
    for (lat, lon), s in zip(grid_points, grid_series):
        levels, winds = [], []
        for hour in range(49):
            w = _weather_at(s, departure + timedelta(hours=hour))
            levels.append(classify(w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_lb)["level"])
            winds.append(w["wind_mph"])
        heatmap.append({"lat": lat, "lon": lon, "levels": levels, "wind_mph": winds})

    # ---- shape the response ------------------------------------------------
    for route in routes:
        route["checkpoints"] = [
            {
                "mile": cp["mile"],
                "lat": cp["lat"],
                "lon": cp["lon"],
                "eta": cp["eta"].isoformat(),
                "forecast_hour": cp["forecast_hour"],
                "weather": cp["weather"],
                "risk": cp["risk"],
            }
            for cp in route.pop("_checkpoints")
        ]
        route.pop("_full_geometry", None)

    return {
        "origin": origin,
        "destination": destination,
        "departure": departure.isoformat(),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "routes": routes,
        "recommendation": recommendation,
        "departure_scan": departure_scan,
        "heatmap": heatmap,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _departure_scan(routes, departure: datetime, load_lb: float) -> dict:
    """Re-score every route at later departure offsets using the weather
    already fetched — answers 'should I wait?' with the same risk rules."""
    options = []
    for route in routes:
        for offset_h in DEPARTURE_OFFSETS_H:
            scored = []
            for cp in route["_checkpoints"]:
                w = _weather_at(cp["_series"], cp["eta"] + timedelta(hours=offset_h))
                scored.append(
                    {
                        "mile": cp["mile"],
                        "risk": classify(w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_lb),
                    }
                )
            summary = summarise(scored, route["distance_mi"])
            probe = {
                "summary": summary,
                "duration_s": route["duration_s"],
                "distance_mi": route["distance_mi"],
            }
            options.append(
                {
                    "route_id": route["id"],
                    "route_name": route["name"],
                    "offset_h": offset_h,
                    "departure": (departure + timedelta(hours=offset_h)).isoformat(),
                    "summary": summary,
                    "_key": rank_key(probe),
                }
            )
    options.sort(key=lambda o: (o["_key"], o["offset_h"]))
    best = options[0]
    now_best = min((o for o in options if o["offset_h"] == 0), key=lambda o: o["_key"])
    for o in options:
        o.pop("_key", None)
    return {
        "best": best,
        "improves_by_waiting": best["offset_h"] > 0 and best["summary"] != now_best["summary"],
        "options": [o for o in options if o["offset_h"] in (0, 4, 8, 12)],
    }
