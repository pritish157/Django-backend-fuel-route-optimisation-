"""
Route optimization API view.

Keeps the view thin — all business logic lives in the service layer.
The view orchestrates services, converts units, and formats the response.
"""

from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .constants import CURRENCY_CODE, METERS_PER_MILE, SECONDS_PER_MINUTE
from .services.fuel_service import (
    build_fuel_plan,
    infer_route_states,
    infer_state_from_point,
)
from .services.geocoding_service import (
    GeocodingServiceUnavailable,
    geocode_location,
)
from .services.map_utils import encode_polyline, extract_summary_waypoints
from .services.routing_service import RoutingServiceUnavailable, get_route


# Serializer for validating route optimization requests
class RouteOptimizationRequestSerializer(serializers.Serializer):
    """Validates and sanitises the incoming route optimization request."""

    start = serializers.CharField(max_length=120)
    end = serializers.CharField(max_length=120)

  
    # Validate and strip start location
    def validate_start(self, value: str) -> str:
        return value.strip()

    
    # Validate and strip end location
    def validate_end(self, value: str) -> str:
        return value.strip()

    # Overall validation to ensure start and end are different
    def validate(self, attrs: dict) -> dict:
        if attrs["start"].lower() == attrs["end"].lower():
            raise serializers.ValidationError(
                "Start and end locations must be different."
            )
        return attrs


# API view for handling route optimization requests
class RouteOptimizationAPIView(APIView):
    """
    POST /api/optimize-route/

    Accepts ``start`` and ``end`` location names, generates an optimised
    route, infers the states traversed, and returns the cheapest fuel
    stations along the corridor.
    """

    # Handle POST request to optimize route
    def post(self, request: Request) -> Response:
        serializer = RouteOptimizationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        start = serializer.validated_data["start"]
        end = serializer.validated_data["end"]

        # ── Geocode ───────────────────────────────────────────────
        try:
            start_location = geocode_location(start)
            end_location = geocode_location(end)
        except GeocodingServiceUnavailable as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not start_location or not end_location:
            return Response(
                {"detail": "Unable to geocode one or both requested locations."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        start_coords = start_location["coordinates"]
        end_coords = end_location["coordinates"]

        # ── Route generation ──────────────────────────────────────
        try:
            route_result = get_route(start_coords, end_coords)
        except RoutingServiceUnavailable as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        distance_miles = round(route_result.distance_meters / METERS_PER_MILE, 2)
        duration_minutes = round(route_result.duration_seconds / SECONDS_PER_MINUTE, 2)

        # ── State inference ───────────────────────────────────────
        start_state = start_location.get("state") or infer_state_from_point(
            start_coords[0], start_coords[1],
        )
        end_state = end_location.get("state") or infer_state_from_point(
            end_coords[0], end_coords[1],
        )
        route_states = infer_route_states(
            route_result.geometry,
            start_state=start_state,
            end_state=end_state,
        )

        if not route_states:
            return Response(
                {"detail": "Unable to infer likely route states from the route geometry."},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # ── Fuel plan ─────────────────────────────────────────────
        fuel_plan = build_fuel_plan(
            route_states=route_states,
            distance_miles=distance_miles,
            route_geometry=route_result.geometry,
        )

        if not fuel_plan["recommended_stations"]:
            return Response(
                {
                    "detail": "No fuel stations were found in the inferred route states.",
                    "route_states": route_states,
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # ── Response ──────────────────────────────────────────────
        return Response(
            {
                "start": start,
                "end": end,
                "route": {
                    "distance_miles": distance_miles,
                    "duration_minutes": duration_minutes,
                    "states": route_states,
                    "map": {
                        "encoded_polyline": encode_polyline(route_result.geometry),
                        "summary_waypoints": extract_summary_waypoints(route_result.geometry),
                    },
                },
                "fuel_plan": {
                    "truck_mpg": fuel_plan["truck_mpg"],
                    "tank_capacity_gallons": fuel_plan["tank_capacity_gallons"],
                    "max_range_miles": fuel_plan["max_range_miles"],
                    "required_fuel_stops": fuel_plan["required_fuel_stops"],
                    "estimated_total_gallons_needed": fuel_plan["estimated_total_gallons_needed"],
                    "estimated_total_fuel_cost_usd": fuel_plan["estimated_total_fuel_cost_usd"],
                    "currency": CURRENCY_CODE,
                },
                "recommended_stations": fuel_plan["recommended_stations"],
                "optimization_strategy": {
                    "approach": "True-value proximity routing",
                    "description": (
                        "Stations are state-filtered and sorted by price. The top candidates are "
                        "partially geocoded and evaluated using strict Haversine distance to the route. "
                        "They are then ranked by an 'effective price' that combines the retail price "
                        "with an estimated cost-penalty for off-route driving. This yields high precision "
                        "without expensive GIS infrastructure or excessive API calls."
                    ),
                },
            },
            status=status.HTTP_200_OK,
        )
