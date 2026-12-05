"""
Progressive Web App : manifeste, service worker et page hors ligne.

Le service worker est servi à la racine (/sw.js) pour contrôler toute
l'application (portée « / »), ce qu'un fichier de /static/ ne permet pas.
"""

import json

from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

# Incrémenter pour forcer la mise à jour du cache des clients installés.
CACHE_VERSION = "sis-v1"


@require_GET
@cache_control(max_age=3600)
def manifest(request):
    icon = lambda name, size, purpose: {"src": static(f"irrigation/icons/{name}"), "sizes": size,
                                        "type": "image/png", "purpose": purpose}
    data = {
        "id": "/",
        "name": "Smart Irrigation System",
        "short_name": "Irrigation",
        "description": "Supervision et pilotage IoT de l'irrigation de 5 zones agricoles.",
        "lang": "fr",
        "dir": "ltr",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#f3f6f5",
        "theme_color": "#0b3d33",
        "categories": ["productivity", "utilities"],
        "icons": [
            icon("icon-192.png", "192x192", "any"),
            icon("icon-512.png", "512x512", "any"),
            icon("maskable-192.png", "192x192", "maskable"),
            icon("maskable-512.png", "512x512", "maskable"),
        ],
        "shortcuts": [
            {"name": "Gestion des zones", "short_name": "Zones", "url": "/zones/",
             "icons": [{"src": static("irrigation/icons/icon-192.png"), "sizes": "192x192"}]},
            {"name": "Historique", "short_name": "Historique", "url": "/historique/",
             "icons": [{"src": static("irrigation/icons/icon-192.png"), "sizes": "192x192"}]},
        ],
    }
    resp = JsonResponse(data, json_dumps_params={"ensure_ascii": False})
    resp["Content-Type"] = "application/manifest+json"
    return resp


@require_GET
@cache_control(no_cache=True)
def service_worker(request):
    precache = [
        "/offline/",
        static("irrigation/css/app.css"),
        static("irrigation/js/pwa.js"),
        static("irrigation/icons/icon-192.png"),
        static("irrigation/icons/logo-128.png"),
        static("irrigation/icons/favicon-32.png"),
    ]
    return render(request, "pwa/sw.js", {"version": CACHE_VERSION, "precache": json.dumps(precache)},
                  content_type="application/javascript")


@require_GET
def offline(request):
    return render(request, "pwa/offline.html")
