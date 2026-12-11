"""External API clients (all free, keyless) and route/weather computation.

- Geocoding: Nominatim (OpenStreetMap)
- Routing:   OSRM public demo server, alternatives=true
- Weather:   Open-Meteo hourly forecast (wind mph, rain mm, snowfall cm)

OSRM often returns fewer than 3 alternatives, so when needed we request
additional routes via offset waypoints perpendicular to the direct line and
deduplicate by geometry. This is documented in the README.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import requests
from django.core.cache import cache

from .risk import LEVEL_NAMES, WeatherSample, classify_weather, recommend, summarise_segments

USER_AGENT = "spotter-truck-routing-assessment/1.0 (educational assessment)"
TIMEOUT = 20
MILES_PER_METER = 1 / 1609.344
MM_PER_INCH = 25.4
CM_PER_INCH = 2.54


class UpstreamError(Exception):
    """An external API failed; message is safe to show to the user."""


def _get(url: str, params: dict | None = None) -> dict:
    try:
        resp = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise UpstreamError(f"External service request failed: {exc}") from exc


# ---------------------------------------------------------------- geocoding
def geocode(query: str) -> list[dict]:
    key = f"geocode:{query.lower().strip()}"
    if cached := cache.get(key):
        return cached
    data = _get(
        "https://nominatim.openstreetmap.org/search",
        {"q": query, "format": "jsonv2", "limit": 5, "countrycodes": "us"},
    )
    results = [
        {"label": item["display_name"], "lat": float(item["lat"]), "lon": float(item["lon"])}
        for item in data
    ]
    cache.set(key, results, 3600)
    return results


# ------------------------------------------------------------------ routing
def _osrm_route(coords: list[tuple[float, float]]) -> list[dict]:
    path = ";".join(f"{lon},{lat}" for lat, lon in coords)
    data = _get(
        f"https://router.project-osrm.org/route/v1/driving/{path}",
        {"alternatives": 3, "overview": "full", "geometries": "geojson"},
    )
    if data.get("code") != "Ok" or not data.get("routes"):
        raise UpstreamError("Routing service could not find a driving route between these points.")
    return data["routes"]


def _offset_point(a: tuple[float, float], b: tuple[float, float], fraction: float, offset_deg: float):
    """Point `fraction` along a->b, shifted perpendicular by offset_deg degrees."""
    lat = a[0] + (b[0] - a[0]) * fraction
    lon = a[1] + (b[1] - a[1]) * fraction
    dlat, dlon = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dlat, dlon) or 1.0
    # Perpendicular unit vector in (lat, lon) space.
    plat, plon = -dlon / length, dlat / length
    return (lat + plat * offset_deg, lon + plon * offset_deg)


def fetch_three_routes(origin, destination) -> list[dict]:
    """Return up to 3 distinct routes, supplementing OSRM alternatives."""
    routes = _osrm_route([origin, destination])
    seen = {_route_signature(r) for r in routes}

    # Via-waypoint variants: bulge the corridor left/right at growing offsets.
    attempts = [
        _offset_point(origin, destination, 0.5, 0.35),
        _offset_point(origin, destination, 0.5, -0.35),
        _offset_point(origin, destination, 0.35, 0.7),
        _offset_point(origin, destination, 0.65, -0.7),
    ]
    for via in attempts:
        if len(routes) >= 3:
            break
        try:
            candidate = _osrm_route([origin, via, destination])[0]
        except UpstreamError:
            continue
        sig = _route_signature(candidate)
        if sig not in seen:
            seen.add(sig)
            routes.append(candidate)

    routes.sort(key=lambda r: r["duration"])
    return routes[:3]


def _route_signature(route: dict) -> tuple:
    coords = route["geometry"]["coordinates"]
    step = max(1, len(coords) // 25)
    return tuple((round(c[0], 2), round(c[1], 2)) for c in coords[::step])


# ------------------------------------------------------------------ weather
def _parse_hourly(hourly: dict) -> dict:
    return {
        "times": [datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in hourly.get("time", [])],
        "wind_mph": hourly.get("wind_speed_10m", []),
        "rain_in_hr": [(v or 0) / MM_PER_INCH for v in hourly.get("rain", [])],
        "snow_in_hr": [(v or 0) / CM_PER_INCH for v in hourly.get("snowfall", [])],
    }


def fetch_weather_batch(points: list[tuple[float, float]]) -> list[dict]:
    """Hourly forecasts for many points in ONE Open-Meteo request.

    Open-Meteo accepts comma-separated latitude/longitude lists and returns
    a list of per-location results. Results are cached per ~11km grid cell,
    so repeat plans and heatmap slider moves mostly hit the cache and we
    stay well inside the free rate limit.
    """
    results: list[dict | None] = [None] * len(points)
    missing: list[int] = []
    for i, (lat, lon) in enumerate(points):
        cached = cache.get(f"wx:{round(lat, 1)}:{round(lon, 1)}")
        if cached:
            results[i] = cached
        else:
            missing.append(i)

    if missing:
        data = _get(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": ",".join(str(points[i][0]) for i in missing),
                "longitude": ",".join(str(points[i][1]) for i in missing),
                "hourly": "wind_speed_10m,rain,snowfall",
                "wind_speed_unit": "mph",
                "timezone": "UTC",
                "forecast_days": 4,
            },
        )
        # Single location returns an object; multiple return a list.
        locations = data if isinstance(data, list) else [data]
        if len(locations) != len(missing):
            raise UpstreamError("Weather service returned unexpected data.")
        for i, location in zip(missing, locations):
            parsed = _parse_hourly(location.get("hourly") or {})
            lat, lon = points[i]
            cache.set(f"wx:{round(lat, 1)}:{round(lon, 1)}", parsed, 1800)
            results[i] = parsed
    return results  # type: ignore[return-value]


def sample_at(hourly: dict, when: datetime) -> WeatherSample:
    """Forecast sample nearest to `when` (clamped to the forecast window)."""
    times = hourly["times"]
    if not times:
        raise UpstreamError("Weather service returned no forecast data.")
    idx = min(range(len(times)), key=lambda i: abs(times[i] - when))
    return WeatherSample(
        wind_mph=hourly["wind_mph"][idx] or 0.0,
        rain_in_hr=hourly["rain_in_hr"][idx],
        snow_in_hr=hourly["snow_in_hr"][idx],
    )


# --------------------------------------------------------------- checkpoints
def _haversine_miles(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def build_checkpoints(coords_lonlat, total_miles, interval_miles):
    """Points every `interval_miles` along the polyline, plus origin/destination.

    Returns list of dicts with lat/lon and cumulative miles from origin.
    """
    points = [(c[1], c[0]) for c in coords_lonlat]  # to (lat, lon)
    checkpoints = [{"lat": points[0][0], "lon": points[0][1], "miles": 0.0}]
    next_mark = interval_miles
    travelled = 0.0
    for prev, cur in zip(points, points[1:]):
        seg = _haversine_miles(prev, cur)
        while seg > 0 and travelled + seg >= next_mark:
            frac = (next_mark - travelled) / seg
            checkpoints.append(
                {
                    "lat": prev[0] + (cur[0] - prev[0]) * frac,
                    "lon": prev[1] + (cur[1] - prev[1]) * frac,
                    "miles": float(next_mark),
                }
            )
            next_mark += interval_miles
        travelled += seg
    if checkpoints[-1]["miles"] < total_miles - 0.1:
        checkpoints.append({"lat": points[-1][0], "lon": points[-1][1], "miles": total_miles})
    return checkpoints


# -------------------------------------------------------------- plan a trip
def plan_trip(origin, destination, departure: datetime, load_lb: float, interval_miles: float) -> dict:
    routes = fetch_three_routes(origin, destination)

    # Build every route's checkpoints first so all weather comes from a
    # single batched Open-Meteo request.
    prepared = []
    all_points: list[tuple[float, float]] = []
    for route in routes:
        distance_miles = route["distance"] * MILES_PER_METER
        checkpoints = build_checkpoints(route["geometry"]["coordinates"], distance_miles, interval_miles)
        prepared.append((route, distance_miles, checkpoints, len(all_points)))
        all_points.extend((cp["lat"], cp["lon"]) for cp in checkpoints)
    forecasts = fetch_weather_batch(all_points)

    analysed = []

    for index, (route, distance_miles, checkpoints, offset) in enumerate(prepared):
        duration_s = route["duration"]

        enriched = []
        for j, cp in enumerate(checkpoints):
            # Constant average speed assumption: ETA scales with distance share.
            eta = departure + timedelta(seconds=duration_s * (cp["miles"] / distance_miles if distance_miles else 0))
            sample = sample_at(forecasts[offset + j], eta)
            level = classify_weather(sample, load_lb)
            enriched.append(
                {
                    **cp,
                    "eta": eta.isoformat(),
                    "wind_mph": round(sample.wind_mph, 1),
                    "rain_in_hr": round(sample.rain_in_hr, 3),
                    "snow_in_hr": round(sample.snow_in_hr, 3),
                    "risk_level": level,
                    "risk_label": LEVEL_NAMES[level],
                }
            )

        # Each segment inherits the worse risk of its two endpoint checkpoints.
        segments = []
        for start, end in zip(enriched, enriched[1:]):
            segments.append((end["miles"] - start["miles"], max(start["risk_level"], end["risk_level"])))
        summary = summarise_segments(segments, duration_s)

        analysed.append(
            {
                "id": index,
                "name": f"Route {chr(65 + index)}",
                "geometry": route["geometry"]["coordinates"],  # [lon, lat] pairs
                "distance_miles": round(distance_miles, 1),
                "duration_seconds": int(duration_s),
                "arrival": (departure + timedelta(seconds=duration_s)).isoformat(),
                "checkpoints": enriched,
                "summary": {
                    "severe_or_worse_miles": round(summary.severe_or_worse_miles, 1),
                    "high_miles": round(summary.high_miles, 1),
                    "average_risk": round(summary.average_risk, 2),
                    "worst_risk_label": LEVEL_NAMES[max(c["risk_level"] for c in enriched)],
                },
                "_summary_obj": summary,
            }
        )

    best = recommend([r["_summary_obj"] for r in analysed])
    for route in analysed:
        route["recommended"] = route["id"] == best
        del route["_summary_obj"]
    return {"routes": analysed, "recommended_route_id": best}


# ------------------------------------------------------------------ heatmap
def heatmap_at(origin, destination, when: datetime, load_lb: float, grid: int = 7) -> dict:
    lat_min, lat_max = sorted((origin[0], destination[0]))
    lon_min, lon_max = sorted((origin[1], destination[1]))
    pad_lat = max(0.4, (lat_max - lat_min) * 0.15)
    pad_lon = max(0.4, (lon_max - lon_min) * 0.15)
    lat_min, lat_max = lat_min - pad_lat, lat_max + pad_lat
    lon_min, lon_max = lon_min - pad_lon, lon_max + pad_lon

    points = [
        (
            lat_min + (lat_max - lat_min) * (i / (grid - 1)),
            lon_min + (lon_max - lon_min) * (j / (grid - 1)),
        )
        for i in range(grid)
        for j in range(grid)
    ]
    forecasts = fetch_weather_batch(points)
    cells = []
    for (lat, lon), hourly in zip(points, forecasts):
        sample = sample_at(hourly, when)
        level = classify_weather(sample, load_lb)
        cells.append(
            {
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "risk_level": level,
                "risk_label": LEVEL_NAMES[level],
                "wind_mph": round(sample.wind_mph, 1),
                "rain_in_hr": round(sample.rain_in_hr, 3),
                "snow_in_hr": round(sample.snow_in_hr, 3),
            }
        )
    return {
        "when": when.isoformat(),
        "bounds": [[lat_min, lon_min], [lat_max, lon_max]],
        "cells": cells,
    }
