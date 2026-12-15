/**
 * Browser-side raw weather fetching (Open-Meteo). Public weather demos
 * rate-limit shared hosting IPs; the reviewer's browser is not limited.
 * Django still does every calculation: checkpoint ETAs, risk rules,
 * ranking, heatmap levels and the departure scan.
 */
const API = "https://api.open-meteo.com/v1/forecast";
const cellCache = new Map();

function nearestIndex(times, when) {
  // Outside forecast coverage: error, never silently reuse an endpoint hour.
  if (when < times[0] - 1800000 || when > times[times.length - 1] + 1800000) {
    throw new Error("Forecast does not cover part of this trip — choose a departure within the next 3 days.");
  }
  let lo = 0, hi = times.length - 1;
  if (when <= times[0]) return 0;
  if (when >= times[hi]) return hi;
  while (lo < hi - 1) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= when) lo = mid; else hi = mid;
  }
  return when - times[lo] <= times[hi] - when ? lo : hi;
}

function valuesAt(hourly, idx, full) {
  // Missing data must surface as an error, never silently become "calm".
  if (hourly.wind_speed_10m[idx] == null || hourly.rain[idx] == null ||
      hourly.showers[idx] == null || hourly.snowfall[idx] == null) {
    throw new Error("Weather data missing for part of this trip — please try again.");
  }
  const rain = hourly.rain[idx] + hourly.showers[idx];
  const base = [hourly.wind_speed_10m[idx], rain, hourly.snowfall[idx]];
  return full
    ? [...base, hourly.wind_gusts_10m[idx] || 0, hourly.temperature_2m[idx], hourly.weather_code[idx]]
    : base;
}

async function fetchChunk(points, start, end, light = false) {
  const params = new URLSearchParams({
    latitude: points.map((p) => p.lat.toFixed(4)).join(","),
    longitude: points.map((p) => p.lon.toFixed(4)).join(","),
    hourly: light ? "wind_speed_10m,rain,showers,snowfall" : "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m,weather_code",
    wind_speed_unit: "mph",
    precipitation_unit: "inch",
    temperature_unit: "fahrenheit",
    timezone: "UTC",
    start_date: start,
    end_date: end,
  });
  let res;
  for (let attempt = 0; attempt < 4; attempt++) {
    res = await fetch(`${API}?${params}`);
    if (res.ok || ![429, 500, 502, 503].includes(res.status)) break;
    await new Promise((r) => setTimeout(r, 1200 * (attempt + 1)));
  }
  if (!res.ok) throw new Error(`Weather service error (${res.status})`);
  const data = await res.json();
  const locations = Array.isArray(data) ? data : [data];
  for (const loc of locations) {
    const units = loc.hourly_units || {};
    if (!["mp/h", "mph"].includes(units.wind_speed_10m) || units.rain !== "inch") {
      throw new Error("Unexpected weather units from provider");
    }
  }
  return locations;
}

/** prepared: /api/prepare response. Returns compact weather payload. */
export async function fetchWeather(prepared) {
  const departure = new Date(prepared.departure);
  const start = departure.toISOString().slice(0, 10);
  const end = new Date(departure.getTime() + 3 * 86400000).toISOString().slice(0, 10);
  const points = [...prepared.checkpoints, ...prepared.grid];
  // Dedupe points that fall in the same forecast-model cell (~0.05°):
  // at 10-mile sampling this cuts weather requests by more than half.
  const unique = new Map();
  const indexOf = points.map((p) => {
    const key = `${(Math.round(p.lat/0.08)*0.08).toFixed(2)},${(Math.round(p.lon/0.08)*0.08).toFixed(2)}`;
    if (!unique.has(key)) unique.set(key, unique.size);
    return unique.get(key);
  });
  const uniquePoints = [...unique.keys()].map((key) => {
    const [lat, lon] = key.split(",").map(Number);
    return { lat, lon };
  });
  // Per-cell cache: switching interval/load reuses weather already fetched
  // for the same forecast cells instead of re-hitting the free API.
  const cacheKey = (p) => `${p.lat},${p.lon}|${start}|${end}`;
  const missing = uniquePoints.filter((p) => !cellCache.has(cacheKey(p)));
  const chunks = [];
  for (let i = 0; i < missing.length; i += 100) chunks.push(missing.slice(i, i + 100));
  // Two at a time: parallel bursts trip the free API's rate limit (429).
  for (let i = 0; i < chunks.length; i += 2) {
    const batch = await Promise.all(chunks.slice(i, i + 2).map((c) => fetchChunk(c, start, end)));
    const flat = batch.flat();
    const chunkPoints = chunks.slice(i, i + 2).flat();
    if (flat.length !== chunkPoints.length) throw new Error("Weather service returned unexpected data");
    flat.forEach((loc, j) => cellCache.set(cacheKey(chunkPoints[j]), {
      times: loc.hourly.time.map((t) => new Date(`${t}Z`).getTime()),
      hourly: loc.hourly,
    }));
  }
  const uniqueSeries = uniquePoints.map((p) => cellCache.get(cacheKey(p)));
  const series = indexOf.map((i) => uniqueSeries[i]);

  const checkpoints = prepared.checkpoints.map((cp, i) => {
    const eta = new Date(cp.eta).getTime();
    return prepared.offsets_h.map((offset) =>
      valuesAt(series[i].hourly, nearestIndex(series[i].times, eta + offset * 3600000), true)
    );
  });
  const grid = prepared.grid.map((_, j) => {
    const s = series[prepared.checkpoints.length + j];
    return Array.from({ length: 49 }, (_, hour) =>
      valuesAt(s.hourly, nearestIndex(s.times, departure.getTime() + hour * 3600000), false)
    );
  });
  return { checkpoints, grid };
}
