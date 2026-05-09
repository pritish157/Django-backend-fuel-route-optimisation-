"""
Routing service — OpenRouteService integration.

Provides route generation between two coordinate pairs and returns a
validated, typed result so downstream consumers never touch raw GeoJSON.

Route results are cached in-memory so repeated identical requests
(same origin/destination) return instantly without hitting the ORS API.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from functools import lru_cache

import requests

from ..constants import ROUTE_CACHE_MAX_SIZE


# Exception for routing service unavailability
class RoutingServiceUnavailable(Exception):
    """Raised when the ORS API is unreachable or returns unusable data."""


# Dataclass for validated route data
@dataclass(frozen=True)
class RouteResult:
    """Validated route data extracted from the ORS GeoJSON response."""

    distance_meters: float
    duration_seconds: float
    geometry: tuple[tuple[float, ...], ...]  # hashable for caching


ORS_DIRECTIONS_URL = (
    "https://api.openrouteservice.org/v2/directions/driving-car/geojson"
)


# Create a stable cache key from coordinates
def _make_cache_key(
    start_coords: list[float],
    end_coords: list[float],
) -> str:
    """Create a stable, hashable cache key from coordinate pairs."""
    payload = json.dumps(
        {"s": [round(c, 6) for c in start_coords],
         "e": [round(c, 6) for c in end_coords]},
        sort_keys=True,
    )
    return hashlib.md5(payload.encode()).hexdigest()


# Internal cached route fetch from ORS API
@lru_cache(maxsize=ROUTE_CACHE_MAX_SIZE)
def _get_route_cached(cache_key: str, start_lon: float, start_lat: float,
                      end_lon: float, end_lat: float) -> RouteResult:
    """
    Internal cached route fetch.

    The ``cache_key`` is derived from the coordinates so ``lru_cache``
    can deduplicate requests.  The raw coordinates are passed separately
    because they are needed for the actual API call.
    """
    api_key = os.getenv("ORS_API_KEY")
    if not api_key:
        raise RoutingServiceUnavailable("ORS_API_KEY is not configured.")

    headers = {
        "Authorization": api_key,
        "Content-Type": "application/json",
    }

    body = {
        "coordinates": [[start_lon, start_lat], [end_lon, end_lat]],
        "instructions": False,
        "geometry_simplify": True,
    }

    try:
        response = requests.post(
            ORS_DIRECTIONS_URL,
            json=body,
            headers=headers,
            timeout=20,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RoutingServiceUnavailable(
            "The routing provider could not generate a route."
        ) from exc

    route_data = response.json()

    # ── Defensive feature extraction ──────────────────────────────
    features = route_data.get("features")
    if not features:
        raise RoutingServiceUnavailable(
            "The routing provider returned no route features."
        )

    feature = features[0]

    geometry = feature.get("geometry", {}).get("coordinates")
    if not geometry:
        raise RoutingServiceUnavailable(
            "The routing provider returned a route with no geometry."
        )

    summary = feature.get("properties", {}).get("summary")
    if not summary:
        raise RoutingServiceUnavailable(
            "The routing provider returned a route with no summary."
        )

    # Convert geometry to a hashable tuple-of-tuples for frozen dataclass
    hashable_geometry = tuple(tuple(pt) for pt in geometry)

    return RouteResult(
        distance_meters=float(summary.get("distance", 0)),
        duration_seconds=float(summary.get("duration", 0)),
        geometry=hashable_geometry,
    )


# Generate a driving route between two coordinate pairs
def get_route(
    start_coords: list[float],
    end_coords: list[float],
) -> RouteResult:
    """
    Generate a driving route between two coordinate pairs via ORS.

    Results are cached in-memory so repeated requests for the same
    origin/destination pair skip the ORS API call entirely.

    Args:
        start_coords: ``[longitude, latitude]`` of the origin.
        end_coords:   ``[longitude, latitude]`` of the destination.

    Returns:
        A ``RouteResult`` with distance, duration, and simplified geometry.

    Raises:
        RoutingServiceUnavailable: If the API key is missing, the request
            fails, or the response lacks the expected structure.
    """
    cache_key = _make_cache_key(start_coords, end_coords)

    return _get_route_cached(
        cache_key,
        start_coords[0], start_coords[1],
        end_coords[0], end_coords[1],
    )
