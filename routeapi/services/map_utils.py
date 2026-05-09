"""
Lightweight map utilities for the route optimization API.

Provides Google-style encoded polyline compression and route summary
waypoint extraction — zero external dependencies.
"""

from __future__ import annotations

from ..constants import ROUTE_SUMMARY_WAYPOINTS


def encode_polyline(coordinates: list | tuple, precision: int = 5) -> str:
    """
    Encode a sequence of ``(lon, lat)`` or ``[lon, lat]`` points into a
    Google-style encoded polyline string.

    Compatible with Leaflet, Google Maps, Mapbox, and any mapping library
    that supports the `Encoded Polyline Algorithm Format`_.

    .. _Encoded Polyline Algorithm Format:
       https://developers.google.com/maps/documentation/utilities/polylinealgorithm

    Args:
        coordinates: Iterable of ``(lon, lat)`` points (ORS order).
        precision:   Decimal precision multiplier (default 5 = 1e5).

    Returns:
        A compact encoded polyline string.
    """
    multiplier = 10 ** precision
    encoded_parts: list[str] = []
    prev_lat = 0
    prev_lon = 0

    for point in coordinates:
        # ORS geometry is [lon, lat]; polyline expects lat-first encoding
        lon, lat = float(point[0]), float(point[1])
        lat_int = round(lat * multiplier)
        lon_int = round(lon * multiplier)

        encoded_parts.append(_encode_value(lat_int - prev_lat))
        encoded_parts.append(_encode_value(lon_int - prev_lon))

        prev_lat = lat_int
        prev_lon = lon_int

    return "".join(encoded_parts)


def _encode_value(value: int) -> str:
    """Encode a single signed integer as a polyline character sequence."""
    value = ~(value << 1) if value < 0 else (value << 1)
    chunks: list[str] = []

    while value >= 0x20:
        chunks.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5

    chunks.append(chr(value + 63))
    return "".join(chunks)


def extract_summary_waypoints(
    geometry: list | tuple,
    count: int = ROUTE_SUMMARY_WAYPOINTS,
) -> list[dict[str, float]]:
    """
    Extract evenly-spaced summary waypoints from route geometry.

    Returns a small list of ``{"lat": ..., "lon": ...}`` dicts suitable
    for lightweight map rendering without the full polyline.

    Args:
        geometry: Full route geometry (``[lon, lat]`` points).
        count:    Number of waypoints to extract (including start/end).

    Returns:
        A list of waypoint dicts.
    """
    if not geometry:
        return []

    total = len(geometry)
    if total <= count:
        return [
            {"lat": round(float(pt[1]), 5), "lon": round(float(pt[0]), 5)}
            for pt in geometry
        ]

    # Evenly space waypoints across the route, always including endpoints
    step = (total - 1) / (count - 1)
    waypoints: list[dict[str, float]] = []

    for i in range(count):
        idx = round(i * step)
        pt = geometry[idx]
        waypoints.append({
            "lat": round(float(pt[1]), 5),
            "lon": round(float(pt[0]), 5),
        })

    return waypoints
