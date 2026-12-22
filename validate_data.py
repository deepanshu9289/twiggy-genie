
import json
from pathlib import Path

# Locate the dataset folder
DATA_DIR = Path(__file__).resolve().parent / "data"

# Function to load JSON files
def load_json(filename):
    file_path = DATA_DIR / filename

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


# Load original datasets
restaurants = load_json("restaurants.json")
dishes = load_json("dishes.json")
intents = load_json("intents.json")

# Display dataset information
print("=" * 45)
print("TWIGGY GENIE - DATASET VALIDATION")
print("=" * 45)

print("Total Restaurants:", len(restaurants))
print("Total Dishes:", len(dishes))
print("Total Evaluation Intents:", len(intents))

# Find unique cities
cities = sorted(set(r["city"] for r in restaurants))

print("Total Cities:", len(cities))
print("Cities:", ", ".join(cities))

# Validate record counts
if (
    len(restaurants) == 120
    and len(dishes) == 3000
    and len(intents) == 40
    and len(cities) == 6
):
    print("Dataset count validation: PASSED")
else:
    print("Dataset count validation: FAILED")

# Check restaurant and dish IDs
restaurant_ids = {r["id"] for r in restaurants}
dish_ids = {d["id"] for d in dishes}

print("Unique Restaurant IDs:", len(restaurant_ids))
print("Unique Dish IDs:", len(dish_ids))

# Check restaurant-dish relationships
invalid_dishes = [
    d for d in dishes
    if d["restaurant_id"] not in restaurant_ids
]

print("Invalid Dish References:", len(invalid_dishes))

print("=" * 45)
