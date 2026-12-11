"""Unit tests for the risk table, load rules and recommendation order."""
from django.test import SimpleTestCase

from .risk import (
    HIGH,
    LOW,
    MODERATE,
    NO_TRAVEL,
    SEVERE,
    RouteSummary,
    WeatherSample,
    classify_weather,
    rain_level,
    recommend,
    snow_level,
    summarise_segments,
    wind_level,
)


class ThresholdTests(SimpleTestCase):
    def test_wind_bands(self):
        self.assertEqual(wind_level(24.9), LOW)
        self.assertEqual(wind_level(25), MODERATE)
        self.assertEqual(wind_level(34.9), MODERATE)
        self.assertEqual(wind_level(35), HIGH)
        self.assertEqual(wind_level(45), SEVERE)
        self.assertEqual(wind_level(54.9), SEVERE)
        self.assertEqual(wind_level(55), NO_TRAVEL)

    def test_rain_bands(self):
        self.assertEqual(rain_level(0.09), LOW)
        self.assertEqual(rain_level(0.10), MODERATE)
        self.assertEqual(rain_level(0.25), HIGH)
        self.assertEqual(rain_level(0.50), SEVERE)
        self.assertEqual(rain_level(1.00), SEVERE)  # No Travel only above 1.00
        self.assertEqual(rain_level(1.01), NO_TRAVEL)

    def test_snow_bands(self):
        self.assertEqual(snow_level(0.4), LOW)
        self.assertEqual(snow_level(0.5), MODERATE)
        self.assertEqual(snow_level(1.0), HIGH)
        self.assertEqual(snow_level(2.0), SEVERE)
        self.assertEqual(snow_level(3.0), SEVERE)  # No Travel only above 3.0
        self.assertEqual(snow_level(3.1), NO_TRAVEL)

    def test_worst_factor_wins(self):
        sample = WeatherSample(wind_mph=10, rain_in_hr=0.6, snow_in_hr=0)
        self.assertEqual(classify_weather(sample, load_lb=0), SEVERE)


class LoadRuleTests(SimpleTestCase):
    def test_no_travel_any_load_at_55mph(self):
        sample = WeatherSample(wind_mph=60, rain_in_hr=0, snow_in_hr=0)
        self.assertEqual(classify_weather(sample, load_lb=0), NO_TRAVEL)

    def test_heavy_load_no_travel_45_to_54(self):
        sample = WeatherSample(wind_mph=50, rain_in_hr=0, snow_in_hr=0)
        self.assertEqual(classify_weather(sample, load_lb=30_000), SEVERE)
        self.assertEqual(classify_weather(sample, load_lb=30_001), NO_TRAVEL)

    def test_very_heavy_load_severe_35_to_44(self):
        sample = WeatherSample(wind_mph=40, rain_in_hr=0, snow_in_hr=0)
        self.assertEqual(classify_weather(sample, load_lb=40_000), HIGH)
        self.assertEqual(classify_weather(sample, load_lb=40_001), SEVERE)

    def test_load_rules_do_not_lower_risk(self):
        sample = WeatherSample(wind_mph=40, rain_in_hr=2.0, snow_in_hr=0)
        self.assertEqual(classify_weather(sample, load_lb=45_000), NO_TRAVEL)


class RecommendationTests(SimpleTestCase):
    def test_severe_miles_beat_speed(self):
        fast_risky = RouteSummary(severe_or_worse_miles=20, high_miles=0, average_risk=1.0, duration_seconds=3600)
        slow_safe = RouteSummary(severe_or_worse_miles=0, high_miles=50, average_risk=2.0, duration_seconds=7200)
        self.assertEqual(recommend([fast_risky, slow_safe]), 1)

    def test_high_miles_break_severe_tie(self):
        a = RouteSummary(0, high_miles=30, average_risk=0.5, duration_seconds=3600)
        b = RouteSummary(0, high_miles=10, average_risk=1.5, duration_seconds=7200)
        self.assertEqual(recommend([a, b]), 1)

    def test_average_risk_then_duration(self):
        a = RouteSummary(0, 0, average_risk=0.8, duration_seconds=3600)
        b = RouteSummary(0, 0, average_risk=0.4, duration_seconds=7200)
        c = RouteSummary(0, 0, average_risk=0.4, duration_seconds=5400)
        self.assertEqual(recommend([a, b, c]), 2)

    def test_summarise_segments(self):
        summary = summarise_segments([(10, LOW), (10, HIGH), (10, SEVERE), (10, NO_TRAVEL)], 3600)
        self.assertEqual(summary.severe_or_worse_miles, 20)
        self.assertEqual(summary.high_miles, 10)
        self.assertAlmostEqual(summary.average_risk, (0 + 2 + 3 + 4) / 4)
