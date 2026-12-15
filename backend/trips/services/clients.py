"""Thin clients for the three free, no-key upstream APIs.

- Geocoding/autocomplete: OpenStreetMap Nominatim
- Routing: OSRM public server (alternatives + forced via-point corridors)
- Weather: Open-Meteo hourly forecast, batched multi-location

All calls use the standard library only, with explicit timeouts and a
descriptive User-Agent (required by Nominatim's usage policy).
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

USER_AGENT = "spotter-truck-routing/1.0 (assessment project; contact via GitHub repo)"
TIMEOUT_S = 20


class UpstreamError(Exception):
    """An upstream API failed or returned something unusable."""


def _get_json(url: str):
    """GET JSON with retry/backoff on rate-limit (429) and transient 5xx.

    Public demo APIs rate-limit shared hosting IPs; a short backoff turns
    most of those into successes instead of user-facing errors.
    """
    import time
    import urllib.error

    last_exc = None
    for attempt in range(4):
        req = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                break
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            delay = min(float(retry_after), 8.0) if retry_after and retry_after.isdigit() else 1.5 * (attempt + 1)
            time.sleep(delay)
        except Exception as exc:  # network / JSON — one retry, then clear error
            last_exc = exc
            if attempt >= 1:
                break
            time.sleep(1.0)
    detail = f" (HTTP {last_exc.code})" if hasattr(last_exc, "code") else ""
    raise UpstreamError(
        f"A map/weather service is busy right now{detail}. Please try again in a few seconds."
    ) from last_exc


# ---------------------------------------------------------------- geocoding
def geocode(query: str, limit: int = 5) -> list[dict]:
    params = urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "limit": limit, "addressdetails": 1}
    )
    data = _get_json(f"https://nominatim.openstreetmap.org/search?{params}")
    results = []
    for item in data:
        addr = item.get("address", {})
        label_parts = [
            item.get("name") or addr.get("city") or addr.get("town") or addr.get("village"),
            addr.get("state"),
            addr.get("country"),
        ]
        label = ", ".join(p for p in label_parts if p) or item.get("display_name", query)
        results.append(
            {
                "label": label,
                "display_name": item.get("display_name", label),
                "lat": float(item["lat"]),
                "lon": float(item["lon"]),
            }
        )
    return results


# ------------------------------------------------------------------ routing
def _osrm_route(points: list[tuple[float, float]], alternatives: int = 0) -> list[dict]:
    coords = ";".join(f"{lon},{lat}" for lat, lon in points)
    params = urllib.parse.urlencode(
        {
            "alternatives": alternatives,
            "overview": "full",
            "geometries": "geojson",
            "steps": "false",
        }
    )
    data = _get_json(f"https://router.project-osrm.org/route/v1/driving/{coords}?{params}")
    if data.get("code") != "Ok" or not data.get("routes"):
        raise UpstreamError("Routing engine found no route between those places.")
    routes = []
    for r in data["routes"]:
        geometry = [(lat, lon) for lon, lat in r["geometry"]["coordinates"]]
        routes.append(
            {
                "geometry": geometry,
                "distance_m": r["distance"],
                "duration_s": r["duration"],
                "summary": (r.get("legs") or [{}])[0].get("summary", ""),
            }
        )
    return routes


def _route_signature(route: dict) -> tuple:
    """Coarse fingerprint to drop near-duplicate corridors."""
    geom = route["geometry"]
    mid = geom[len(geom) // 2]
    return (round(route["distance_m"] / 1609.344 / 5), round(mid[0], 1), round(mid[1], 1))


def get_three_routes(origin, destination) -> list[dict]:
    """Return up to 3 genuinely different route options.

    OSRM alternatives usually gives 2–3. When it gives fewer, we force
    extra corridors through offset via-points perpendicular to the direct
    line (the classic trick), then dedupe by distance/midpoint signature.
    """
    from .geo import bearing_deg, haversine_mi, offset_point

    routes = _osrm_route([origin, destination], alternatives=3)
    seen = {_route_signature(r) for r in routes}

    if len(routes) < 3:
        direct_mi = haversine_mi(origin, destination)
        mid = ((origin[0] + destination[0]) / 2, (origin[1] + destination[1]) / 2)
        heading = bearing_deg(origin, destination)
        # Offset grows with trip length so short trips stay sensible.
        for side, frac in ((90, 0.14), (-90, 0.14), (90, 0.24), (-90, 0.24), (90, 0.38), (-90, 0.38), (90, 0.55), (-90, 0.55)):
            if len(routes) >= 3:
                break
            via = offset_point(mid[0], mid[1], heading + side, max(8.0, direct_mi * frac))
            try:
                forced = _osrm_route([origin, via, destination])
            except UpstreamError:
                continue
            for candidate in forced:
                sig = _route_signature(candidate)
                if sig not in seen:
                    candidate["forced_via"] = True
                    routes.append(candidate)
                    seen.add(sig)
                    break
    return routes[:3]


# ------------------------------------------------------------------ weather
def get_weather(points: list[tuple[float, float]], start_date: str, end_date: str) -> list[dict]:
    """Hourly weather for many points in ONE batched Open-Meteo request.

    Units are requested explicitly in the brief's units (mph, inches) and
    verified from ``hourly_units`` in the response — the thresholds are
    meaningless if the units silently change.
    """
    if not points:
        return []
    params = urllib.parse.urlencode(
        {
            "latitude": ",".join(f"{lat:.4f}" for lat, _ in points),
            "longitude": ",".join(f"{lon:.4f}" for _, lon in points),
            "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m,weather_code",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timezone": "UTC",
            "start_date": start_date,
            "end_date": end_date,
        }
    )
    data = _get_json(f"https://api.open-meteo.com/v1/forecast?{params}")
    locations = data if isinstance(data, list) else [data]
    if len(locations) != len(points):
        raise UpstreamError("Weather service returned an unexpected number of locations.")
    for loc in locations:
        units = loc.get("hourly_units", {})
        if units.get("wind_speed_10m") not in ("mp/h", "mph") or units.get("rain") != "inch":
            raise UpstreamError(f"Unexpected weather units from provider: {units}")
    return locations
