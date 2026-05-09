"""
Geocoding service — Nominatim integration.

Converts human-readable location names into coordinate pairs and
US state codes using the free OpenStreetMap Nominatim geocoder.

Results are cached in-memory via ``lru_cache`` to eliminate redundant
network calls for repeated locations.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TypedDict

from geopy.exc import GeocoderServiceError
from geopy.geocoders import Nominatim

from ..constants import GEOCODE_CACHE_MAX_SIZE


class GeocodingServiceUnavailable(Exception):
    """Raised when the geocoding provider is unreachable."""


class LocationResult(TypedDict):
    """Structured result from a successful geocode lookup."""

    coordinates: list[float]
    state: str | None
    display_name: str


# ── State name → two-letter code mapping ─────────────────────────────
STATE_NAME_TO_CODE: dict[str, str] = {
    "Alabama": "AL",
    "Arizona": "AZ",
    "Arkansas": "AR",
    "California": "CA",
    "Colorado": "CO",
    "Connecticut": "CT",
    "Delaware": "DE",
    "District of Columbia": "DC",
    "Florida": "FL",
    "Georgia": "GA",
    "Idaho": "ID",
    "Illinois": "IL",
    "Indiana": "IN",
    "Iowa": "IA",
    "Kansas": "KS",
    "Kentucky": "KY",
    "Louisiana": "LA",
    "Maine": "ME",
    "Maryland": "MD",
    "Massachusetts": "MA",
    "Michigan": "MI",
    "Minnesota": "MN",
    "Mississippi": "MS",
    "Missouri": "MO",
    "Montana": "MT",
    "Nebraska": "NE",
    "Nevada": "NV",
    "New Hampshire": "NH",
    "New Jersey": "NJ",
    "New Mexico": "NM",
    "New York": "NY",
    "North Carolina": "NC",
    "North Dakota": "ND",
    "Ohio": "OH",
    "Oklahoma": "OK",
    "Oregon": "OR",
    "Pennsylvania": "PA",
    "Rhode Island": "RI",
    "South Carolina": "SC",
    "South Dakota": "SD",
    "Tennessee": "TN",
    "Texas": "TX",
    "Utah": "UT",
    "Vermont": "VT",
    "Virginia": "VA",
    "Washington": "WA",
    "West Virginia": "WV",
    "Wisconsin": "WI",
    "Wyoming": "WY",
}

import uuid
_geolocator = Nominatim(user_agent=f"fuel_optimizer_assessment_{uuid.uuid4().hex[:8]}", timeout=10)


@lru_cache(maxsize=GEOCODE_CACHE_MAX_SIZE)
def _geocode_cached(
    location_name: str,
    country_code: str,
) -> tuple[float, float, str | None, str] | None:
    """
    Internal cached geocode call.

    Returns a hashable tuple ``(lon, lat, state_code, display_name)``
    so the result can be stored by ``lru_cache``.  Returns ``None``
    when the location cannot be resolved.
    """
    try:
        location = _geolocator.geocode(
            query=location_name,
            country_codes=country_code,
            exactly_one=True,
        )
    except GeocoderServiceError as exc:
        raise GeocodingServiceUnavailable(
            "The geocoding provider is currently unavailable."
        ) from exc

    if not location:
        return None

    address = location.raw.get("address", {})
    state_name = address.get("state")

    return (
        location.longitude,
        location.latitude,
        STATE_NAME_TO_CODE.get(state_name),
        location.address,
    )


def geocode_location(
    location_name: str,
    country_code: str = "us",
) -> LocationResult | None:
    """
    Geocode a location name into coordinates and an optional US state code.

    Results are cached so repeated lookups for the same location name
    skip the network call entirely.

    Args:
        location_name: Free-text location (e.g. ``"New York"``).
        country_code:  ISO country code to bias results toward.

    Returns:
        A ``LocationResult`` dict, or ``None`` if the location could not
        be resolved.

    Raises:
        GeocodingServiceUnavailable: If the geocoding provider is down.
    """
    result = _geocode_cached(location_name.strip().lower(), country_code)

    if result is None:
        return None

    lon, lat, state_code, display_name = result

    return LocationResult(
        coordinates=[lon, lat],
        state=state_code,
        display_name=display_name,
    )


def get_coordinates(
    location_name: str,
    country_code: str = "us",
) -> list[float] | None:
    """
    Convenience wrapper that returns only ``[longitude, latitude]``.

    Returns ``None`` if the location cannot be geocoded.
    """
    location_data = geocode_location(location_name, country_code=country_code)

    if not location_data:
        return None

    return location_data["coordinates"]
