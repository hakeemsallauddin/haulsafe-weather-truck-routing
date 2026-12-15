/**
 * Browser-side route fetching (OSRM). Hosted-server IPs are rate-limited by
 * public routing/geocoding demos, while the reviewer's own browser is not —
 * so routes are fetched here and sent to Django, which does all weather,
 * risk and recommendation logic server-side. Django can also fetch routes
 * itself when no routes are supplied (API-only use).
 */
const OSRM = "https://router.project-osrm.org/route/v1/driving";

function haversineMi(a, b) {
  const R = 3958.8, rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad, dLon = (b.lon - a.lon) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

function bearingDeg(a, b) {
  const rad = Math.PI / 180;
  const dLon = (b.lon - a.lon) * rad;
  const x = Math.sin(dLon) * Math.cos(b.lat * rad);
  const y = Math.cos(a.lat * rad) * Math.sin(b.lat * rad) -
    Math.sin(a.lat * rad) * Math.cos(b.lat * rad) * Math.cos(dLon);
  return (Math.atan2(x, y) / rad + 360) % 360;
}

function offsetPoint(p, bearing, distMi) {
  const R = 3958.8, rad = Math.PI / 180, d = distMi / R, br = bearing * rad;
  const lat1 = p.lat * rad, lon1 = p.lon * rad;
  const lat2 = Math.asin(Math.sin(lat1) * Math.cos(d) + Math.cos(lat1) * Math.sin(d) * Math.cos(br));
  const lon2 = lon1 + Math.atan2(Math.sin(br) * Math.sin(d) * Math.cos(lat1),
    Math.cos(d) - Math.sin(lat1) * Math.sin(lat2));
  return { lat: lat2 / rad, lon: ((lon2 / rad + 540) % 360) - 180 };
}

async function osrm(points, alternatives = 0) {
  const coords = points.map((p) => `${p.lon},${p.lat}`).join(";");
  const url = `${OSRM}/${coords}?alternatives=${alternatives}&overview=full&geometries=geojson&steps=false`;
  let res;
  for (let attempt = 0; attempt < 4; attempt++) {
    res = await fetch(url);
    if (res.ok || ![429, 500, 502, 503].includes(res.status)) break;
    await new Promise((r) => setTimeout(r, 1200 * (attempt + 1)));
  }
  if (!res.ok) throw new Error(`Routing service error (${res.status}). Please try again.`);
  const data = await res.json();
  if (data.code !== "Ok" || !data.routes?.length) throw new Error("No route found between those places.");
  return data.routes.map((r) => ({
    geometry: r.geometry.coordinates.map(([lon, lat]) => [lat, lon]),
    distance_m: r.distance,
    duration_s: r.duration,
    summary: r.legs?.[0]?.summary || "",
  }));
}

function signature(route) {
  const mid = route.geometry[Math.floor(route.geometry.length / 2)];
  return `${Math.round(route.distance_m / 1609.344 / 5)}:${mid[0].toFixed(1)}:${mid[1].toFixed(1)}`;
}

function thin(geometry, max = 1600) {
  if (geometry.length <= max) return geometry;
  const step = Math.ceil(geometry.length / max);
  const out = geometry.filter((_, i) => i % step === 0);
  if (out[out.length - 1] !== geometry[geometry.length - 1]) out.push(geometry[geometry.length - 1]);
  return out;
}

/** Up to 3 genuinely different routes; forces via-point corridors if needed. */
export async function getThreeRoutes(origin, destination) {
  const routes = await osrm([origin, destination], 3);
  const seen = new Set(routes.map(signature));
  if (routes.length < 3) {
    const direct = haversineMi(origin, destination);
    const mid = { lat: (origin.lat + destination.lat) / 2, lon: (origin.lon + destination.lon) / 2 };
    const heading = bearingDeg(origin, destination);
    for (const [side, frac] of [[90, 0.14], [-90, 0.14], [90, 0.24], [-90, 0.24], [90, 0.38], [-90, 0.38], [90, 0.55], [-90, 0.55]]) {
      if (routes.length >= 3) break;
      const via = offsetPoint(mid, heading + side, Math.max(8, direct * frac));
      try {
        for (const candidate of await osrm([origin, via, destination])) {
          if (!seen.has(signature(candidate))) {
            routes.push(candidate);
            seen.add(signature(candidate));
            break;
          }
        }
      } catch { /* try next corridor */ }
    }
  }
  return routes.slice(0, 3).map((r) => ({ ...r, geometry: thin(r.geometry) }));
}
