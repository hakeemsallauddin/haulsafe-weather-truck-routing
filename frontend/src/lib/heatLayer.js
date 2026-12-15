import L from "leaflet";
import { RISK_COLORS } from "./format.js";

/**
 * Canvas heat layer: one radial gradient per corridor grid point, coloured
 * by risk level. Redraws on pan/zoom and when the forecast hour changes —
 * all data is precomputed server-side, so slider drags never refetch.
 */
export const HeatLayer = L.Layer.extend({
  initialize(points) {
    this._points = points; // [{lat, lon, level}]
  },
  setPoints(points) {
    this._points = points;
    this._draw();
  },
  onAdd(map) {
    this._map = map;
    this._canvas = L.DomUtil.create("canvas", "heat-canvas");
    this._canvas.style.position = "absolute";
    this._canvas.style.pointerEvents = "none";
    const pane = map.getPanes().overlayPane;
    pane.insertBefore(this._canvas, pane.firstChild); // under route lines
    map.on("moveend zoomend resize", this._draw, this);
    this._draw();
    return this;
  },
  onRemove(map) {
    map.off("moveend zoomend resize", this._draw, this);
    this._canvas.remove();
    return this;
  },
  _draw() {
    if (!this._map || !this._canvas) return;
    const map = this._map;
    const size = map.getSize();
    const topLeft = map.containerPointToLayerPoint([0, 0]);
    L.DomUtil.setPosition(this._canvas, topLeft);
    this._canvas.width = size.x;
    this._canvas.height = size.y;
    const ctx = this._canvas.getContext("2d");
    ctx.clearRect(0, 0, size.x, size.y);
    const radius = Math.max(20, Math.min(52, 10 * 2 ** (map.getZoom() - 5)));
    for (const p of this._points) {
      const pt = map.latLngToContainerPoint([p.lat, p.lon]);
      if (pt.x < -radius || pt.y < -radius || pt.x > size.x + radius || pt.y > size.y + radius) continue;
      const color = RISK_COLORS[p.level];
      const grad = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, radius);
      grad.addColorStop(0, color + "7a");
      grad.addColorStop(0.55, color + "30");
      grad.addColorStop(1, color + "00");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, radius, 0, Math.PI * 2);
      ctx.fill();
    }
  },
});
