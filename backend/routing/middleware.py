"""Tiny CORS middleware for local development (avoids django-cors-headers)."""
from django.conf import settings


class CorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.headers.get('Origin', '')
        if request.method == 'OPTIONS' and origin in settings.CORS_ALLOWED_ORIGINS:
            from django.http import HttpResponse
            response = HttpResponse()
        else:
            response = self.get_response(request)
        if origin in settings.CORS_ALLOWED_ORIGINS:
            response['Access-Control-Allow-Origin'] = origin
            response['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
            response['Access-Control-Allow-Headers'] = 'Content-Type'
        return response
