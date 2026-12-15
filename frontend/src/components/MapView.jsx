import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { HeatLayer } from "../lib/heatLayer.js";
import { RISK_COLORS, fmtTime } from "../lib/format.js";

function haversineMi(a, b) {
  const R = 3958.8, rad = Math.PI / 180;
  const dLat = (b[0] - a[0]) * rad, dLon = (b[1] - a[1]) * rad;
  const h = Math.sin(dLat / 2) ** 2 +
    Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

function cumulative(geometry) {
  const out = [0];
  for (let i = 1; i < geometry.length; i++) out.push(out[i - 1] + haversineMi(geometry[i - 1], geometry[i]));
  return out;
}

function pointAtMile(geometry, cum, mile) {
  if (mile <= 0) return geometry[0];
  if (mile >= cum[cum.length - 1]) return geometry[geometry.length - 1];
  let lo = 0, hi = cum.length - 1;
  while (lo < hi - 1) { const mid = (lo + hi) >> 1; if (cum[mid] <= mile) lo = mid; else hi = mid; }
  const seg = cum[hi] - cum[lo] || 1;
  const f = (mile - cum[lo]) / seg;
  return [geometry[lo][0] + (geometry[hi][0] - geometry[lo][0]) * f,
          geometry[lo][1] + (geometry[hi][1] - geometry[lo][1]) * f];
}

/** Slice of the polyline between two mile marks (geometry miles, scaled). */
function sliceByMiles(geometry, cum, fromMi, toMi, scale) {
  const pts = [pointAtMile(geometry, cum, fromMi / scale)];
  for (let i = 0; i < geometry.length; i++) {
    const m = cum[i] * scale;
    if (m > fromMi && m < toMi) pts.push(geometry[i]);
  }
  pts.push(pointAtMile(geometry, cum, toMi / scale));
  return pts;
}

export default function MapView({ plan, selectedId, hour, showHeat, showCheckpoints, onSelectRoute }) {
  const mapRef = useRef(null);
  const layersRef = useRef({ routes: null, heat: null, truck: null });

  useEffect(() => {
    if (mapRef.current) return;
    const map = L.map("map", { zoomControl: true }).setView([39.5, -98.35], 4);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      attribution: 'Tiles &copy; Esri — Source: Esri, HERE, Garmin, OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(map);
    mapRef.current = map;
  }, []);

  // Routes + checkpoints (rebuilt when plan or selection changes)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !plan) return;
    if (layersRef.current.routes) layersRef.current.routes.remove();
    const group = L.layerGroup();
    const bounds = [];

    // Non-selected routes first (underneath), then the selected one.
    const ordered = [...plan.routes].sort((a, b) => (a.id === selectedId) - (b.id === selectedId));
    for (const route of ordered) {
      const selected = route.id === selectedId;
      const cum = cumulative(route.geometry);
      const scale = route.distance_mi / (cum[cum.length - 1] || 1);
      bounds.push(...route.geometry);

      if (!selected) {
        L.polyline(route.geometry, { color: ["#2563eb", "#9333ea", "#0891b2"][route.id % 3], weight: 4, opacity: 0.75, dashArray: "8 6" })
          .on("click", () => onSelectRoute(route.id))
          .bindTooltip(`${route.name} — click to inspect`)
          .addTo(group);
        if (showCheckpoints) {
          for (const cp of route.checkpoints) {
            L.circleMarker([cp.lat, cp.lon], {
              radius: 3.5, color: "#0f172a", weight: 1,
              fillColor: RISK_COLORS[cp.risk.level], fillOpacity: 0.9,
            })
              .bindPopup(
                `<strong>${route.name} · Mile ${cp.mile.toFixed(0)} — ${cp.risk.level_name}</strong><br/>` +
                `ETA ${fmtTime(cp.eta)}<br/>` +
                `Wind ${cp.weather.wind_mph.toFixed(0)} mph · Rain ${cp.weather.rain_in_hr.toFixed(2)} in/hr · Snow ${cp.weather.snow_in_hr.toFixed(2)} in/hr<br/>` +
                `<em>${cp.risk.reason}</em>`)
              .addTo(group);
          }
        }
        continue;
      }
      // Risk-coloured segments: each checkpoint colours the miles to the next.
      const cps = route.checkpoints;
      for (let i = 0; i < cps.length - 1; i++) {
        const pts = sliceByMiles(route.geometry, cum, cps[i].mile, cps[i + 1].mile, scale);
        L.polyline(pts, { color: RISK_COLORS[cps[i].risk.level], weight: 6, opacity: 0.95 })
          .addTo(group);
      }
      if (showCheckpoints) {
        for (const cp of cps) {
          L.circleMarker([cp.lat, cp.lon], {
            radius: 6, color: "#0f172a", weight: 1.5,
            fillColor: RISK_COLORS[cp.risk.level], fillOpacity: 1,
          })
            .bindPopup(
              `<strong>Mile ${cp.mile.toFixed(0)} — ${cp.risk.level_name}</strong><br/>` +
              `ETA ${fmtTime(cp.eta)}<br/>` +
              `Wind ${cp.weather.wind_mph.toFixed(0)} mph (gust ${cp.weather.gust_mph.toFixed(0)})<br/>` +
              `Rain ${cp.weather.rain_in_hr.toFixed(2)} in/hr · Snow ${cp.weather.snow_in_hr.toFixed(2)} in/hr<br/>` +
              `<em>${cp.risk.reason}</em>`
            )
            .addTo(group);
        }
      }
    }

    const pin = (place, text) =>
      L.marker([place.lat, place.lon], {
        icon: L.divIcon({ className: "pin-icon", html: `<span>${text}</span>`, iconSize: [26, 26] }),
      }).bindTooltip(place.label).addTo(group);
    pin(plan.origin, "A");
    pin(plan.destination, "B");

    group.addTo(map);
    layersRef.current.routes = group;
    map.fitBounds(L.latLngBounds(bounds).pad(0.06));
  }, [plan, selectedId, showCheckpoints, onSelectRoute]);

  // Heatmap for the slider hour (precomputed server-side: no refetch on drag)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (layersRef.current.heat) { layersRef.current.heat.remove(); layersRef.current.heat = null; }
    if (!plan || !showHeat) return;
    const points = plan.heatmap.map((p) => ({ lat: p.lat, lon: p.lon, level: p.levels[hour] }));
    layersRef.current.heat = new HeatLayer(points).addTo(map);
  }, [plan, hour, showHeat]);

  // Truck marker: where the selected route's truck is at the slider hour
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !plan) return;
    if (layersRef.current.truck) layersRef.current.truck.remove();
    const route = plan.routes.find((r) => r.id === selectedId) || plan.routes[0];
    const cum = cumulative(route.geometry);
    const scale = route.distance_mi / (cum[cum.length - 1] || 1);
    const frac = Math.min(1, (hour * 3600) / route.duration_s);
    const pos = pointAtMile(route.geometry, cum, (route.distance_mi * frac) / scale);
    layersRef.current.truck = L.marker(pos, {
      icon: L.divIcon({ className: "truck-icon", html: "🚛", iconSize: [30, 30] }),
      zIndexOffset: 1000,
    })
      .bindTooltip(
        frac >= 1 ? "Arrived" : `Mile ${(route.distance_mi * frac).toFixed(0)} at +${hour}h`,
        { permanent: false }
      )
      .addTo(map);
  }, [plan, selectedId, hour]);

  return <div id="map" role="application" aria-label="Route map" />;
}
