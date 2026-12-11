import { useCallback, useEffect, useRef, useState } from 'react';
import MapView from './components/MapView.jsx';
import PlaceInput from './components/PlaceInput.jsx';
import { fetchHeatmap, planTrip } from './api.js';
import { RISK_COLORS, RISK_LABELS, ROUTE_COLORS, formatDuration, formatTime } from './risk.js';
import './App.css';

function defaultDeparture() {
  const date = new Date(Date.now() + 60 * 60 * 1000);
  date.setMinutes(0, 0, 0);
  // datetime-local needs local time without timezone suffix.
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

export default function App() {
  const [origin, setOrigin] = useState(null);
  const [destination, setDestination] = useState(null);
  const [departure, setDeparture] = useState(defaultDeparture);
  const [loadLb, setLoadLb] = useState(35000);
  const [intervalMiles, setIntervalMiles] = useState(25);
  const [routes, setRoutes] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [heatmap, setHeatmap] = useState(null);
  const [heatmapHours, setHeatmapHours] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const heatmapTimer = useRef(null);
  const tripRef = useRef(null);

  const selectedRoute = routes.find((route) => route.id === selectedId) ?? null;

  const loadHeatmap = useCallback(async (trip, hours) => {
    const when = new Date(new Date(trip.departure).getTime() + hours * 3600 * 1000);
    try {
      const data = await fetchHeatmap({
        origin: trip.origin,
        destination: trip.destination,
        when: when.toISOString(),
        load_lb: trip.loadLb,
      });
      setHeatmap(data);
    } catch {
      setHeatmap(null); // heatmap is supplementary; routes remain usable
    }
  }, []);

  async function handlePlan(event) {
    event.preventDefault();
    if (!origin || !destination) {
      setError('Please pick an origin and destination from the suggestions.');
      return;
    }
    setLoading(true);
    setError('');
    const departureIso = new Date(departure).toISOString();
    try {
      const data = await planTrip({
        origin: { lat: origin.lat, lon: origin.lon },
        destination: { lat: destination.lat, lon: destination.lon },
        departure: departureIso,
        load_lb: Number(loadLb),
        interval_miles: Number(intervalMiles),
      });
      setRoutes(data.routes);
      setSelectedId(data.recommended_route_id);
      setHeatmapHours(0);
      tripRef.current = {
        origin: { lat: origin.lat, lon: origin.lon },
        destination: { lat: destination.lat, lon: destination.lon },
        departure: departureIso,
        loadLb: Number(loadLb),
      };
      loadHeatmap(tripRef.current, 0);
    } catch (err) {
      setError(err.message);
      setRoutes([]);
    } finally {
      setLoading(false);
    }
  }

  function handleSlider(event) {
    const hours = Number(event.target.value);
    setHeatmapHours(hours);
    if (!tripRef.current) return;
    clearTimeout(heatmapTimer.current);
    heatmapTimer.current = setTimeout(() => loadHeatmap(tripRef.current, hours), 250);
  }

  useEffect(() => () => clearTimeout(heatmapTimer.current), []);

  return (
    <div className="layout">
      <aside className="panel">
        <h1>Weather-Aware Truck Routing</h1>
        <p className="subtitle">
          Compare three routes by forecast weather risk at your truck's estimated
          arrival time at each checkpoint, load weight, and travel time.
        </p>

        <form onSubmit={handlePlan}>
          <PlaceInput
            label="Origin"
            value={origin}
            onSelect={setOrigin}
            placeholder="e.g. Dallas, TX"
          />
          <PlaceInput
            label="Destination"
            value={destination}
            onSelect={setDestination}
            placeholder="e.g. Oklahoma City, OK"
          />
          <label className="field">
            <span>Departure date &amp; time</span>
            <input
              type="datetime-local"
              value={departure}
              onChange={(e) => setDeparture(e.target.value)}
              required
            />
          </label>
          <div className="row">
            <label className="field">
              <span>Load weight (lb)</span>
              <input
                type="number"
                min="0"
                max="100000"
                step="500"
                value={loadLb}
                onChange={(e) => setLoadLb(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>Weather checkpoints</span>
              <select value={intervalMiles} onChange={(e) => setIntervalMiles(e.target.value)}>
                <option value={10}>Every 10 miles</option>
                <option value={25}>Every 25 miles</option>
                <option value={50}>Every 50 miles</option>
              </select>
            </label>
          </div>
          <button className="primary" type="submit" disabled={loading}>
            {loading ? 'Planning routes…' : 'Plan routes'}
          </button>
          {error && <p className="error" role="alert">{error}</p>}
        </form>

        <div className="legend">
          {RISK_LABELS.map((label, level) => (
            <span key={label}>
              <i style={{ background: RISK_COLORS[level] }} /> {label}
            </span>
          ))}
        </div>

        {routes.length > 0 && (
          <>
            <h2>Route options</h2>
            <div className="route-cards">
              {routes.map((route) => (
                <button
                  key={route.id}
                  type="button"
                  className={`route-card ${route.id === selectedId ? 'selected' : ''}`}
                  onClick={() => setSelectedId(route.id)}
                >
                  <strong>
                    <i
                      className="route-dot"
                      style={{ background: ROUTE_COLORS[route.id % ROUTE_COLORS.length] }}
                    />
                    {route.name}
                    {route.recommended && <span className="badge">Recommended</span>}
                  </strong>
                  <span>
                    {route.distance_miles} mi · {formatDuration(route.duration_seconds)} ·
                    arrives {formatTime(route.arrival)}
                  </span>
                  <span>
                    Worst risk: {route.summary.worst_risk_label} · Severe+{' '}
                    {route.summary.severe_or_worse_miles} mi · High {route.summary.high_miles} mi ·
                    avg risk {route.summary.average_risk}
                  </span>
                </button>
              ))}
            </div>

            <label className="field slider-field">
              <span>
                Weather heatmap forecast: departure + {heatmapHours}h
                {heatmap && ` (${formatTime(heatmap.when)})`}
              </span>
              <input
                type="range"
                min="0"
                max="48"
                step="1"
                value={heatmapHours}
                onChange={handleSlider}
              />
            </label>
          </>
        )}

        {selectedRoute && (
          <>
            <h2>{selectedRoute.name} checkpoints</h2>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Mile</th>
                    <th>ETA</th>
                    <th>Wind</th>
                    <th>Rain</th>
                    <th>Snow</th>
                    <th>Risk</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedRoute.checkpoints.map((cp) => (
                    <tr key={cp.miles}>
                      <td>{cp.miles.toFixed(0)}</td>
                      <td>{formatTime(cp.eta)}</td>
                      <td>{cp.wind_mph} mph</td>
                      <td>{cp.rain_in_hr} in/hr</td>
                      <td>{cp.snow_in_hr} in/hr</td>
                      <td>
                        <span
                          className="risk-pill"
                          style={{ background: RISK_COLORS[cp.risk_level] }}
                        >
                          {cp.risk_label}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </aside>

      <main className="map-wrap">
        <MapView
          routes={routes}
          selectedId={selectedId}
          heatmap={heatmap}
          onSelectRoute={setSelectedId}
        />
      </main>
    </div>
  );
}
