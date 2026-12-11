import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { RISK_COLORS, ROUTE_COLORS, formatTime } from '../risk.js';

/**
 * Leaflet map: heatmap cells (bottom), route polylines, then checkpoint
 * markers coloured by risk for the selected route.
 */
export default function MapView({ routes, selectedId, heatmap, onSelectRoute }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layersRef = useRef(null);

  useEffect(() => {
    if (!mapRef.current) {
      mapRef.current = L.map(containerRef.current).setView([39.5, -98.35], 4);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 18,
      }).addTo(mapRef.current);
      layersRef.current = L.layerGroup().addTo(mapRef.current);
    }
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layers = layersRef.current;
    if (!map || !layers) return;
    layers.clearLayers();

    // Weather heatmap: soft radial-gradient-like circles over the corridor.
    if (heatmap?.cells) {
      for (const cell of heatmap.cells) {
        L.circle([cell.lat, cell.lon], {
          radius: 45000,
          color: RISK_COLORS[cell.risk_level],
          weight: 0,
          fillColor: RISK_COLORS[cell.risk_level],
          fillOpacity: 0.28,
        })
          .bindTooltip(
            `${cell.risk_label} risk · wind ${cell.wind_mph} mph · rain ${cell.rain_in_hr} in/hr · snow ${cell.snow_in_hr} in/hr`,
          )
          .addTo(layers);
      }
    }

    const bounds = [];
    for (const route of routes) {
      const latLngs = route.geometry.map(([lon, lat]) => [lat, lon]);
      bounds.push(...latLngs);
      const selected = route.id === selectedId;
      L.polyline(latLngs, {
        color: ROUTE_COLORS[route.id % ROUTE_COLORS.length],
        weight: selected ? 6 : 3,
        opacity: selected ? 0.95 : 0.45,
      })
        .on('click', () => onSelectRoute(route.id))
        .bindTooltip(`${route.name}${route.recommended ? ' (recommended)' : ''}`)
        .addTo(layers);

      if (selected) {
        for (const cp of route.checkpoints) {
          L.circleMarker([cp.lat, cp.lon], {
            radius: 7,
            color: '#111',
            weight: 1,
            fillColor: RISK_COLORS[cp.risk_level],
            fillOpacity: 0.95,
          })
            .bindPopup(
              `<strong>${cp.miles.toFixed(0)} mi · ${cp.risk_label} risk</strong><br/>` +
                `ETA ${formatTime(cp.eta)}<br/>Wind ${cp.wind_mph} mph<br/>` +
                `Rain ${cp.rain_in_hr} in/hr · Snow ${cp.snow_in_hr} in/hr`,
            )
            .addTo(layers);
        }
      }
    }

    if (bounds.length) {
      map.fitBounds(bounds, { padding: [30, 30] });
    }
  }, [routes, selectedId, heatmap, onSelectRoute]);

  return <div ref={containerRef} className="map" aria-label="Route map" />;
}
