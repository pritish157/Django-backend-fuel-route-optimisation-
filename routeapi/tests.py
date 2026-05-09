"""Unit and integration tests for the route optimization API."""

from unittest.mock import patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .services.fuel_service import (
    build_fuel_plan,
    filter_stations_by_states,
    get_cheapest_stations,
)
from .services.routing_service import RouteResult


# Tests for the fuel service layer
class FuelServiceTests(APITestCase):
    """Tests for the fuel-data service layer."""


    # Test filtering stations by states
    def test_filter_stations_by_states_only_returns_requested_states(self):
        filtered_df = filter_stations_by_states(["NY", "CT", "MA"])

        self.assertFalse(filtered_df.empty)
        self.assertTrue(set(filtered_df["state"].unique()).issubset({"NY", "CT", "MA"}))

  
    # Test getting cheapest stations sorted
    def test_get_cheapest_stations_returns_sorted_records(self):
        cheapest_df = get_cheapest_stations(["NY", "CT", "MA"], limit=5)

        self.assertLessEqual(len(cheapest_df), 5)
        self.assertTrue(cheapest_df["retail_price"].is_monotonic_increasing)

   
    # Test station names are clean
    def test_get_cheapest_stations_has_clean_names(self):
        """Station names should be title-cased and non-empty."""
        cheapest_df = get_cheapest_stations(["NY"], limit=3)

        for name in cheapest_df["truckstop_name"]:
            self.assertTrue(len(name) > 0, "Station name should not be empty")
            self.assertEqual(name, name.strip(), "Station name should be trimmed")

    # Test fuel plan for short trip
    @patch("routeapi.services.fuel_service.get_coordinates")
    def test_build_fuel_plan_zero_stops_for_short_trip(self, mock_get_coords):
        """A 200-mile trip on a 500-mile range should require 0 stops."""
        mock_get_coords.return_value = [-74.0, 40.7]  # Mock station in corridor
        plan = build_fuel_plan(
            route_states=["NY", "CT"],
            distance_miles=200.0,
            route_geometry=[[-74.0, 40.7]],
        )
        self.assertEqual(plan["required_fuel_stops"], 0)
        self.assertGreater(plan["estimated_total_fuel_cost_usd"], 0.0)

    # Test fuel plan for long trip
    @patch("routeapi.services.fuel_service.get_coordinates")
    def test_build_fuel_plan_one_stop_for_long_trip(self, mock_get_coords):
        """A 700-mile trip on a 500-mile range should require 1 stop."""
        mock_get_coords.return_value = [-74.0, 40.7]  # Mock station in corridor
        plan = build_fuel_plan(
            route_states=["NY", "CT", "MA"],
            distance_miles=700.0,
            route_geometry=[[-74.0, 40.7]],
        )
        self.assertEqual(plan["required_fuel_stops"], 1)


# Integration tests for the optimize route endpoint
class RouteOptimizationAPIViewTests(APITestCase):
    """Integration tests for the /api/optimize-route/ endpoint."""

    # Test optimize route returns expected payload
    @patch("routeapi.views.build_fuel_plan")
    @patch("routeapi.views.infer_route_states")
    @patch("routeapi.views.get_route")
    @patch("routeapi.views.geocode_location")
    def test_optimize_route_returns_expected_payload(
        self,
        mock_geocode_location,
        mock_get_route,
        mock_infer_route_states,
        mock_build_fuel_plan,
    ):
        mock_geocode_location.side_effect = [
            {"coordinates": [-74.006, 40.7128], "state": "NY", "display_name": "New York"},
            {"coordinates": [-71.0589, 42.3601], "state": "MA", "display_name": "Boston"},
        ]
        mock_get_route.return_value = RouteResult(
            distance_meters=346000.0,
            duration_seconds=15000.0,
            geometry=(
                (-74.006, 40.7128),
                (-72.7, 41.6),
                (-71.0589, 42.3601),
            ),
        )
        mock_infer_route_states.return_value = ["NY", "CT", "MA"]
        mock_build_fuel_plan.return_value = {
            "truck_mpg": 10,
            "tank_capacity_gallons": 50,
            "max_range_miles": 500,
            "required_fuel_stops": 0,
            "estimated_total_gallons_needed": 21.5,
            "estimated_total_fuel_cost_usd": 62.33,
            "recommended_stations": [
                {
                    "truckstop_name": "Pilot Travel Center",
                    "city": "Milford",
                    "state": "CT",
                    "retail_price": 2.89,
                }
            ],
        }

        response = self.client.post(
            reverse("optimize-route"),
            {"start": "New York", "end": "Boston"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["route"]["states"], ["NY", "CT", "MA"])
        self.assertEqual(response.data["fuel_plan"]["required_fuel_stops"], 0)
        self.assertEqual(response.data["fuel_plan"]["truck_mpg"], 10)
        self.assertEqual(response.data["fuel_plan"]["currency"], "USD")
        self.assertEqual(len(response.data["recommended_stations"]), 1)
        self.assertIn("map", response.data["route"])
        self.assertIn("encoded_polyline", response.data["route"]["map"])
        self.assertIn("summary_waypoints", response.data["route"]["map"])
        self.assertEqual(
            response.data["optimization_strategy"]["approach"],
            "Corridor-aware state filtering",
        )
