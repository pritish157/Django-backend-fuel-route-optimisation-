import pandas as pd
from geopy.geocoders import Nominatim
from time import sleep


geolocator = Nominatim(user_agent="fuel_optimizer")


df = pd.read_csv("data/fuel-prices-for-be-assessment.csv")


# STEP 1 â€” CREATE UNIQUE LOCATION KEY

df["Location"] = df["City"] + ", " + df["State"]


# STEP 2 â€” EXTRACT UNIQUE LOCATIONS

unique_locations = df["Location"].unique()


# STEP 3 â€” CREATE LOOKUP DICTIONARY

location_coordinates = {}


# STEP 4 â€” GEOCODE ONLY UNIQUE LOCATIONS

for location_name in unique_locations:

    print(f"Processing: {location_name}")

    location = geolocator.geocode(location_name)

    if location:

        location_coordinates[location_name] = {
            "latitude": location.latitude,
            "longitude": location.longitude
        }

    else:

        location_coordinates[location_name] = {
            "latitude": None,
            "longitude": None
        }

    sleep(1)


# STEP 5 â€” MAP COORDINATES BACK TO DATAFRAME

df["Latitude"] = df["Location"].map(
    lambda x: location_coordinates[x]["latitude"]
)

df["Longitude"] = df["Location"].map(
    lambda x: location_coordinates[x]["longitude"]
)


# STEP 6 â€” SAVE PROCESSED DATASET

df.to_csv("data/processed_fuel_data.csv", index=False)


print("Processing completed successfully.")
