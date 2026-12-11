"""Weather-risk classification, load rules and route recommendation.

Pure functions with no I/O so the rules from the assessment brief can be
unit-tested in isolation.

Risk levels are ordered integers so they can be compared and averaged:
    0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel
"""
from __future__ import annotations

from dataclasses import dataclass

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = 0, 1, 2, 3, 4
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]


def _band(value: float, thresholds: tuple[float, float, float, float]) -> int:
    """Map a measurement to a level using ascending lower bounds.

    thresholds = (moderate_at, high_at, severe_at, no_travel_at) where each
    band is inclusive of its lower bound, matching the brief's table
    (e.g. wind 25-34 mph is Moderate, >=55 is No Travel). For rain/snow the
    brief says No Travel is strictly greater than the top value, so callers
    pass a top threshold a hair above it; see classify_weather.
    """
    for level, bound in zip((MODERATE, HIGH, SEVERE, NO_TRAVEL), thresholds):
        if value < bound:
            return level - 1
    return NO_TRAVEL


def wind_level(wind_mph: float) -> int:
    return _band(wind_mph, (25, 35, 45, 55))


def rain_level(rain_in_hr: float) -> int:
    # No Travel only when > 1.00 in/hr, so 1.00 itself is Severe.
    return _band(rain_in_hr, (0.10, 0.25, 0.50, 1.00 + 1e-9))


def snow_level(snow_in_hr: float) -> int:
    # No Travel only when > 3.0 in/hr, so 3.0 itself is Severe.
    return _band(snow_in_hr, (0.5, 1.0, 2.0, 3.0 + 1e-9))


def load_adjusted_level(base_level: int, wind_mph: float, load_lb: float) -> int:
    """Apply the load-weight rules on top of the weather-only level.

    - wind >= 55 mph            -> No Travel for any load (already in table)
    - wind 45-54 + load >30,000 -> No Travel
    - wind 35-44 + load >40,000 -> Severe
    """
    if wind_mph >= 55:
        return NO_TRAVEL
    if 45 <= wind_mph < 55 and load_lb > 30_000:
        return NO_TRAVEL
    if 35 <= wind_mph < 45 and load_lb > 40_000:
        return max(base_level, SEVERE)
    return base_level


@dataclass(frozen=True)
class WeatherSample:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


def classify_weather(sample: WeatherSample, load_lb: float) -> int:
    """Overall risk = worst of wind/rain/snow, then load rules."""
    base = max(
        wind_level(sample.wind_mph),
        rain_level(sample.rain_in_hr),
        snow_level(sample.snow_in_hr),
    )
    return load_adjusted_level(base, sample.wind_mph, load_lb)


@dataclass
class RouteSummary:
    """Aggregates used for the recommendation ranking."""

    severe_or_worse_miles: float  # Severe + No Travel miles
    high_miles: float
    average_risk: float  # distance-weighted mean level
    duration_seconds: float


def summarise_segments(segments: list[tuple[float, int]], duration_seconds: float) -> RouteSummary:
    """segments: list of (segment_miles, risk_level) covering the route."""
    total = sum(miles for miles, _ in segments) or 1.0
    severe = sum(m for m, lvl in segments if lvl >= SEVERE)
    high = sum(m for m, lvl in segments if lvl == HIGH)
    avg = sum(m * lvl for m, lvl in segments) / total
    return RouteSummary(severe, high, avg, duration_seconds)


def recommendation_key(summary: RouteSummary) -> tuple:
    """Sort key implementing the brief's preference order (ascending = best)."""
    return (
        round(summary.severe_or_worse_miles, 3),
        round(summary.high_miles, 3),
        round(summary.average_risk, 4),
        summary.duration_seconds,
    )


def recommend(summaries: list[RouteSummary]) -> int:
    """Index of the recommended route."""
    return min(range(len(summaries)), key=lambda i: recommendation_key(summaries[i]))
