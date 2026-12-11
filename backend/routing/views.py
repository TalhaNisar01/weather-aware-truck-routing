"""JSON API views. Plain Django (no DRF) to keep dependencies minimal."""
import json
from datetime import datetime, timezone

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import services
from .services import UpstreamError


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _parse_point(data: dict, field: str) -> tuple[float, float]:
    point = data.get(field) or {}
    return float(point["lat"]), float(point["lon"])


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})


@require_GET
def geocode(request):
    query = request.GET.get("q", "").strip()
    if len(query) < 3:
        return JsonResponse({"results": []})
    try:
        return JsonResponse({"results": services.geocode(query)})
    except UpstreamError as exc:
        return _error(str(exc), 502)


# csrf_exempt: stateless JSON API with no cookies/auth; the React app is
# served from a different origin in development.
@csrf_exempt
@require_POST
def plan(request):
    try:
        data = json.loads(request.body)
        origin = _parse_point(data, "origin")
        destination = _parse_point(data, "destination")
        departure = _parse_datetime(data["departure"])
        load_lb = float(data.get("load_lb", 0))
        interval = float(data.get("interval_miles", 25))
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return _error("Expected origin/destination {lat, lon}, departure ISO time, load_lb, interval_miles.")
    if interval not in (10, 25, 50):
        return _error("interval_miles must be one of 10, 25, 50.")
    if not 0 <= load_lb <= 100_000:
        return _error("load_lb must be between 0 and 100,000.")
    try:
        return JsonResponse(services.plan_trip(origin, destination, departure, load_lb, interval))
    except UpstreamError as exc:
        return _error(str(exc), 502)


@csrf_exempt
@require_POST
def heatmap(request):
    try:
        data = json.loads(request.body)
        origin = _parse_point(data, "origin")
        destination = _parse_point(data, "destination")
        when = _parse_datetime(data["when"])
        load_lb = float(data.get("load_lb", 0))
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return _error("Expected origin/destination {lat, lon}, when ISO time, load_lb.")
    try:
        return JsonResponse(services.heatmap_at(origin, destination, when, load_lb))
    except UpstreamError as exc:
        return _error(str(exc), 502)
