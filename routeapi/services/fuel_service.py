"""
Fuel service — dataset loading, station filtering, and fuel-plan computation.

Loads the CSV fuel-price dataset once (via ``lru_cache``), filters stations
by inferred route states, ranks them by retail price, and builds a
cost-optimized fuel plan for the trip.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ..constants import (
    DEFAULT_RECOMMENDATION_LIMIT,
    MAX_CANDIDATE_GEOCODES,
    MAX_OFF_ROUTE_MILES,
    MAX_RANGE_MILES,
    OFF_ROUTE_PENALTY_USD_PER_MILE,
    ROUTE_SAMPLE_MAX_POINTS,
    TANK_CAPACITY_GALLONS,
    TRUCK_MPG,
)
from .geocoding_service import GeocodingServiceUnavailable, get_coordinates

# ── Dataset path ──────────────────────────────────────────────────────
DATASET_PATH: Path = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "fuel-prices-for-be-assessment.csv"
)

# ── CSV schema ────────────────────────────────────────────────────────
CSV_COLUMNS: list[str] = [
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Rack ID",
    "Retail Price",
]

COLUMN_RENAME_MAP: dict[str, str] = {
    "OPIS Truckstop ID": "opis_truckstop_id",
    "Truckstop Name": "truckstop_name",
    "Address": "address",
    "City": "city",
    "State": "state",
    "Rack ID": "rack_id",
    "Retail Price": "retail_price",
}

STATION_RESPONSE_COLUMNS: list[str] = [
    "opis_truckstop_id",
    "truckstop_name",
    "address",
    "city",
    "state",
    "rack_id",
    "retail_price",
]

# ── Valid US state codes (excludes Canadian provinces) ─────────────────
US_STATE_CODES: set[str] = {
    "AL", "AR", "AZ", "CA", "CO", "CT", "DC", "DE", "FL", "GA",
    "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MA", "MD", "ME",
    "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ",
    "NM", "NV", "NY", "OH", "OK", "OR", "PA", "RI", "SC", "SD",
    "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY",
}

# Lightweight bounding boxes for route-corridor heuristic.
# Intentionally simple to avoid geocoding the station dataset.
US_STATE_BOUNDS: dict[str, dict[str, float]] = {
    "AL": {"min_lat": 30.14, "max_lat": 35.01, "min_lon": -88.47, "max_lon": -84.89},
    "AR": {"min_lat": 33.00, "max_lat": 36.50, "min_lon": -94.62, "max_lon": -89.64},
    "AZ": {"min_lat": 31.33, "max_lat": 37.00, "min_lon": -114.82, "max_lon": -109.04},
    "CA": {"min_lat": 32.53, "max_lat": 42.01, "min_lon": -124.48, "max_lon": -114.13},
    "CO": {"min_lat": 36.99, "max_lat": 41.00, "min_lon": -109.06, "max_lon": -102.04},
    "CT": {"min_lat": 40.98, "max_lat": 42.05, "min_lon": -73.73, "max_lon": -71.78},
    "DC": {"min_lat": 38.79, "max_lat": 38.99, "min_lon": -77.12, "max_lon": -76.91},
    "DE": {"min_lat": 38.45, "max_lat": 39.84, "min_lon": -75.79, "max_lon": -75.05},
    "FL": {"min_lat": 24.40, "max_lat": 31.01, "min_lon": -87.64, "max_lon": -80.03},
    "GA": {"min_lat": 30.35, "max_lat": 35.00, "min_lon": -85.61, "max_lon": -80.84},
    "IA": {"min_lat": 40.37, "max_lat": 43.50, "min_lon": -96.64, "max_lon": -90.14},
    "ID": {"min_lat": 41.99, "max_lat": 49.00, "min_lon": -117.24, "max_lon": -111.04},
    "IL": {"min_lat": 36.97, "max_lat": 42.51, "min_lon": -91.52, "max_lon": -87.49},
    "IN": {"min_lat": 37.77, "max_lat": 41.76, "min_lon": -88.10, "max_lon": -84.78},
    "KS": {"min_lat": 36.99, "max_lat": 40.00, "min_lon": -102.05, "max_lon": -94.59},
    "KY": {"min_lat": 36.50, "max_lat": 39.15, "min_lon": -89.57, "max_lon": -81.96},
    "LA": {"min_lat": 28.92, "max_lat": 33.02, "min_lon": -94.05, "max_lon": -88.82},
    "MA": {"min_lat": 41.19, "max_lat": 42.89, "min_lon": -73.51, "max_lon": -69.93},
    "MD": {"min_lat": 37.89, "max_lat": 39.72, "min_lon": -79.49, "max_lon": -75.04},
    "ME": {"min_lat": 42.98, "max_lat": 47.46, "min_lon": -71.08, "max_lon": -66.89},
    "MI": {"min_lat": 41.69, "max_lat": 48.31, "min_lon": -90.42, "max_lon": -82.12},
    "MN": {"min_lat": 43.50, "max_lat": 49.38, "min_lon": -97.24, "max_lon": -89.49},
    "MO": {"min_lat": 35.99, "max_lat": 40.61, "min_lon": -95.77, "max_lon": -89.10},
    "MS": {"min_lat": 30.17, "max_lat": 35.01, "min_lon": -91.66, "max_lon": -88.10},
    "MT": {"min_lat": 44.36, "max_lat": 49.00, "min_lon": -116.05, "max_lon": -104.04},
    "NC": {"min_lat": 33.75, "max_lat": 36.59, "min_lon": -84.32, "max_lon": -75.46},
    "ND": {"min_lat": 45.93, "max_lat": 49.00, "min_lon": -104.05, "max_lon": -96.55},
    "NE": {"min_lat": 39.99, "max_lat": 43.01, "min_lon": -104.05, "max_lon": -95.31},
    "NH": {"min_lat": 42.70, "max_lat": 45.31, "min_lon": -72.56, "max_lon": -70.61},
    "NJ": {"min_lat": 38.93, "max_lat": 41.36, "min_lon": -75.56, "max_lon": -74.00},
    "NM": {"min_lat": 31.33, "max_lat": 37.00, "min_lon": -109.05, "max_lon": -103.00},
    "NV": {"min_lat": 35.00, "max_lat": 42.00, "min_lon": -120.00, "max_lon": -114.04},
    "NY": {"min_lat": 40.49, "max_lat": 45.02, "min_lon": -79.77, "max_lon": -71.85},
    "OH": {"min_lat": 38.40, "max_lat": 41.98, "min_lon": -84.82, "max_lon": -80.52},
    "OK": {"min_lat": 33.62, "max_lat": 37.00, "min_lon": -103.00, "max_lon": -94.43},
    "OR": {"min_lat": 41.99, "max_lat": 46.26, "min_lon": -124.57, "max_lon": -116.46},
    "PA": {"min_lat": 39.72, "max_lat": 42.52, "min_lon": -80.52, "max_lon": -74.69},
    "RI": {"min_lat": 41.14, "max_lat": 42.02, "min_lon": -71.91, "max_lon": -71.12},
    "SC": {"min_lat": 32.03, "max_lat": 35.22, "min_lon": -83.36, "max_lon": -78.50},
    "SD": {"min_lat": 42.48, "max_lat": 45.95, "min_lon": -104.06, "max_lon": -96.44},
    "TN": {"min_lat": 34.98, "max_lat": 36.68, "min_lon": -90.31, "max_lon": -81.64},
    "TX": {"min_lat": 25.84, "max_lat": 36.50, "min_lon": -106.65, "max_lon": -93.51},
    "UT": {"min_lat": 36.99, "max_lat": 42.00, "min_lon": -114.05, "max_lon": -109.04},
    "VA": {"min_lat": 36.54, "max_lat": 39.47, "min_lon": -83.68, "max_lon": -75.24},
    "VT": {"min_lat": 42.73, "max_lat": 45.02, "min_lon": -73.44, "max_lon": -71.46},
    "WA": {"min_lat": 45.54, "max_lat": 49.00, "min_lon": -124.85, "max_lon": -116.91},
    "WI": {"min_lat": 42.49, "max_lat": 47.31, "min_lon": -92.89, "max_lon": -86.25},
    "WV": {"min_lat": 37.20, "max_lat": 40.64, "min_lon": -82.65, "max_lon": -77.72},
    "WY": {"min_lat": 40.99, "max_lat": 45.01, "min_lon": -111.06, "max_lon": -104.05},
}


@lru_cache(maxsize=1)
def _load_fuel_data_cached() -> pd.DataFrame:
    """Load, normalise, and clean the fuel-price CSV (cached after first call)."""
    df = pd.read_csv(DATASET_PATH, usecols=CSV_COLUMNS)
    df = df.rename(columns=COLUMN_RENAME_MAP)

    for column in ("truckstop_name", "address", "city", "state"):
        df[column] = df[column].fillna("").astype(str).str.strip()

    df["state"] = df["state"].str.upper()
    df["retail_price"] = pd.to_numeric(df["retail_price"], errors="coerce")
    df["opis_truckstop_id"] = pd.to_numeric(df["opis_truckstop_id"], errors="coerce")
    df["rack_id"] = pd.to_numeric(df["rack_id"], errors="coerce")

    # ── Data cleaning ─────────────────────────────────────────────
    # Keep only valid US states
    df = df[df["state"].isin(US_STATE_CODES)]
    # Drop rows with missing or invalid prices
    df = df.dropna(subset=["retail_price"])
    df = df[df["retail_price"] > 0]
    # Drop rows with empty station names or cities (malformed CSV rows)
    df = df[df["truckstop_name"].str.len() > 0]
    df = df[df["city"].str.len() > 0]
    # Normalize station names: title-case for clean output
    df["truckstop_name"] = df["truckstop_name"].str.title()
    df["city"] = df["city"].str.title()

    return df.reset_index(drop=True)


def load_fuel_data() -> pd.DataFrame:
    """Return a mutable copy of the cached fuel-price dataframe."""
    return _load_fuel_data_cached().copy()


def filter_stations_by_states(states: list[str]) -> pd.DataFrame:
    """Return fuel stations located in the given US states."""
    normalized = [
        s.strip().upper() for s in states
        if isinstance(s, str) and s.strip()
    ]
    if not normalized:
        return load_fuel_data().iloc[0:0]

    df = load_fuel_data()
    return df[df["state"].isin(normalized)].reset_index(drop=True)


def haversine_distance_miles(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Calculate the great circle distance in miles between two points."""
    lon1, lat1, lon2, lat2 = map(math.radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = math.sin(dlat / 2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2)**2
    c = 2 * math.asin(math.sqrt(a))
    r = 3956  # Radius of earth in miles
    return c * r


def _get_station_proximity_miles(
    station_row: pd.Series,
    sampled_route_points: PointSequence,
) -> float | None:
    """
    Geocode the station and return its minimum Haversine distance to the route.
    Returns None if geocoding fails or the station cannot be found.
    """
    query = f"{station_row['city']}, {station_row['state']}"
    try:
        coords = get_coordinates(query)
    except GeocodingServiceUnavailable:
        # If rate-limited, assume 0.0 miles to avoid dropping a cheap station.
        return 0.0

    if not coords:
        return None

    lon, lat = coords
    min_dist = float("inf")

    for pt in sampled_route_points:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            continue
        
        dist = haversine_distance_miles(lon, lat, float(pt[0]), float(pt[1]))
        if dist < min_dist:
            min_dist = dist

    return min_dist


def get_cheapest_stations(
    states: list[str],
    route_geometry: PointSequence | None = None,
    limit: int = 10,
) -> pd.DataFrame:
    """
    Return the *limit* cheapest unique stations in the given states
    that are within the route corridor.
    """
    filtered_df = filter_stations_by_states(states)

    if filtered_df.empty:
        return filtered_df.reindex(columns=STATION_RESPONSE_COLUMNS)

    # Sort first by price
    sorted_df = (
        filtered_df
        .sort_values(
            by=["retail_price", "state", "city", "truckstop_name"],
            ascending=True,
        )
        .drop_duplicates(subset=["opis_truckstop_id"], keep="first")
        .reset_index(drop=True)
    )

    if not route_geometry:
        return sorted_df.loc[:, STATION_RESPONSE_COLUMNS].head(limit)

    # Filter and rank by proximity using partial geocoding of the cheapest candidates
    sampled_points = _sample_route_points(route_geometry)
    valid_candidates = []
    geocodes_performed = 0

    for idx, row in sorted_df.iterrows():
        if geocodes_performed >= MAX_CANDIDATE_GEOCODES:
            break

        dist_miles = _get_station_proximity_miles(row, sampled_points)
        geocodes_performed += 1

        if dist_miles is not None and dist_miles <= MAX_OFF_ROUTE_MILES:
            # Rank candidates by combining retail price + off-route driving cost penalty
            effective_price = float(row["retail_price"]) + (dist_miles * OFF_ROUTE_PENALTY_USD_PER_MILE)
            valid_candidates.append({
                "idx": idx,
                "effective_price": effective_price,
            })
            
        # If we have gathered enough very cheap and close stations, we can stop early
        if len(valid_candidates) >= limit * 2:
            break

    # Sort valid candidates by their cost-effective score
    valid_candidates.sort(key=lambda x: x["effective_price"])
    best_indices = [c["idx"] for c in valid_candidates[:limit]]

    return sorted_df.loc[best_indices, STATION_RESPONSE_COLUMNS].reset_index(drop=True)


# Sequence type alias — geometry can be list-of-lists or tuple-of-tuples
# depending on whether it came from a fresh ORS call or the route cache.
PointSequence = list[list[float]] | tuple[tuple[float, ...], ...]


def _sample_route_points(
    route_geometry: PointSequence,
    max_points: int = ROUTE_SAMPLE_MAX_POINTS,
) -> PointSequence:
    """Down-sample route geometry to at most *max_points* coordinates."""
    if len(route_geometry) <= max_points:
        return route_geometry

    step = max(1, len(route_geometry) // max_points)
    sampled = list(route_geometry[::step])

    if sampled[-1] != route_geometry[-1]:
        sampled.append(route_geometry[-1])

    return sampled


def infer_state_from_point(longitude: float, latitude: float) -> str | None:
    """Return the US state code whose bounding box contains the point."""
    for code, bounds in US_STATE_BOUNDS.items():
        if (
            bounds["min_lat"] <= latitude <= bounds["max_lat"]
            and bounds["min_lon"] <= longitude <= bounds["max_lon"]
        ):
            return code
    return None


def infer_route_states(
    route_geometry: PointSequence,
    start_state: str | None = None,
    end_state: str | None = None,
) -> list[str]:
    """
    Walk the route geometry and collect the ordered set of US states
    the route passes through.
    """
    route_states: list[str] = []
    seen: set[str] = set()
    points = _sample_route_points(route_geometry)

    if start_state and start_state in US_STATE_CODES:
        route_states.append(start_state)
        seen.add(start_state)
        points = points[1:]

    if end_state and points:
        points = points[:-1]

    for pt in points:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            continue
        code = infer_state_from_point(pt[0], pt[1])
        if code and code not in seen:
            seen.add(code)
            route_states.append(code)

    if end_state and end_state in US_STATE_CODES and end_state not in seen:
        route_states.append(end_state)

    return route_states


def _build_trip_segments(
    distance_miles: float,
    max_range_miles: int,
) -> list[float]:
    """Split a trip into tank-range segments for per-stop cost allocation."""
    remaining = max(distance_miles, 0)
    segments: list[float] = []

    while remaining > 0:
        seg = min(remaining, max_range_miles)
        segments.append(seg)
        remaining -= seg

    return segments or [0.0]


def build_fuel_plan(
    route_states: list[str],
    distance_miles: float,
    route_geometry: PointSequence | None = None,
    mpg: int = TRUCK_MPG,
    tank_capacity_gallons: int = TANK_CAPACITY_GALLONS,
    max_range_miles: int = MAX_RANGE_MILES,
    recommendation_limit: int = DEFAULT_RECOMMENDATION_LIMIT,
) -> dict:
    """
    Compute fuel stops needed and recommend cheapest stations.

    Stop count: ``max(0, ceil(distance / range) - 1)`` ensures trips
    within a single tank require **zero** stops.
    """
    stop_count = max(0, math.ceil(distance_miles / max_range_miles) - 1)

    rec_count = max(stop_count, recommendation_limit)
    station_df = get_cheapest_stations(
        states=route_states,
        route_geometry=route_geometry,
        limit=rec_count,
    )
    total_gallons = round(distance_miles / mpg, 2)

    if station_df.empty:
        return {
            "truck_mpg": mpg,
            "tank_capacity_gallons": tank_capacity_gallons,
            "max_range_miles": max_range_miles,
            "required_fuel_stops": stop_count,
            "estimated_total_gallons_needed": total_gallons,
            "estimated_total_fuel_cost_usd": 0.0,
            "recommended_stations": [],
        }

    records = station_df.to_dict(orient="records")

    recommendations = [
        {
            "truckstop_name": r["truckstop_name"],
            "city": r["city"],
            "state": r["state"],
            "retail_price": round(float(r["retail_price"]), 2),
        }
        for r in records[:rec_count]
    ]

    # Cost: per-segment allocation when stops > 0,
    # cheapest-price estimate when trip fits in one tank.
    if stop_count > 0:
        segments = _build_trip_segments(distance_miles, max_range_miles)
        cost = round(
            sum(
                (seg / mpg) * float(r["retail_price"])
                for seg, r in zip(segments, records[:stop_count])
            ),
            2,
        )
    else:
        cheapest = float(records[0]["retail_price"])
        cost = round(total_gallons * cheapest, 2)

    return {
        "truck_mpg": mpg,
        "tank_capacity_gallons": tank_capacity_gallons,
        "max_range_miles": max_range_miles,
        "required_fuel_stops": stop_count,
        "estimated_total_gallons_needed": total_gallons,
        "estimated_total_fuel_cost_usd": cost,
        "recommended_stations": recommendations,
    }
