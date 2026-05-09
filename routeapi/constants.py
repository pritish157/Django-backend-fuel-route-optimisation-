"""
Centralized configuration constants for the route-aware fuel optimization API.

All tunable parameters live here so they can be adjusted in one place
without hunting through service modules.
"""

# ── Truck Specifications ─────────────────────────────────────────────
TRUCK_MPG: int = 10
TANK_CAPACITY_GALLONS: int = 50
MAX_RANGE_MILES: int = TRUCK_MPG * TANK_CAPACITY_GALLONS  # 500

# ── Recommendation Tuning ────────────────────────────────────────────
DEFAULT_RECOMMENDATION_LIMIT: int = 3

# ── Route Sampling ───────────────────────────────────────────────────
ROUTE_SAMPLE_MAX_POINTS: int = 250
ROUTE_SUMMARY_WAYPOINTS: int = 5

# ── Route Corridor ───────────────────────────────────────────────────
MAX_OFF_ROUTE_MILES: float = 20.0
OFF_ROUTE_PENALTY_USD_PER_MILE: float = 0.05
MAX_CANDIDATE_GEOCODES: int = 20

# ── Unit Conversions ─────────────────────────────────────────────────
METERS_PER_MILE: float = 1_609.344
SECONDS_PER_MINUTE: int = 60

# ── Currency ─────────────────────────────────────────────────────────
CURRENCY_CODE: str = "USD"

# ── Caching ──────────────────────────────────────────────────────────
GEOCODE_CACHE_MAX_SIZE: int = 128
ROUTE_CACHE_MAX_SIZE: int = 64
