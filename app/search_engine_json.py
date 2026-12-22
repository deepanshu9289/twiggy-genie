
from app.data_loader import load_restaurants, load_dishes

restaurants = load_restaurants()
dishes = load_dishes()

restaurant_map = {
    r["id"]: r for r in restaurants
}


def search_food(
    query="",
    city="",
    max_price=None,
    diet="",
    allergens=None,
    min_rating=0,
    jain_only=False,
    max_spice=5,
    sort_by="rating"
):
    results = []
    allergens = allergens or []

    for dish in dishes:

        restaurant = restaurant_map.get(
            dish["restaurant_id"]
        )

        if restaurant is None:
            continue

        # Exclude closed restaurants
        if not restaurant["is_open"]:
            continue

        # Search by food name
        if query.lower() not in dish["name"].lower():
            continue

        # Filter by city
        if city and restaurant["city"].lower() != city.lower():
            continue

        # Filter by budget
        if max_price is not None:
            if dish["price"] > max_price:
                continue

        # Filter by dietary preference
        if diet and dish["veg_type"] != diet:
            continue

        # Filter Jain food
        if jain_only:
            if not dish["jain_friendly"]:
                continue
            if dish["veg_type"] != "veg":
                continue

        # Exclude declared allergens
        if set(allergens).intersection(dish["allergens"]):
            continue

        # Filter by rating
        if dish["rating"] < min_rating:
            continue

        # Filter by spice level
        if dish["spice_level"] > max_spice:
            continue

        results.append({
            "dish_id": dish["id"],
            "dish_name": dish["name"],
            "restaurant_id": restaurant["id"],
            "restaurant": restaurant["name"],
            "city": restaurant["city"],
            "price": dish["price"],
            "rating": dish["rating"],
            "restaurant_rating": restaurant["rating"],
            "diet": dish["veg_type"],
            "allergens": dish["allergens"],
            "jain_friendly": dish["jain_friendly"],
            "spice_level": dish["spice_level"],
            "prep_minutes": dish["prep_minutes"]
        })

    if sort_by == "price":
        results.sort(
            key=lambda x: (x["price"], -x["rating"])
        )

    elif sort_by == "fastest":
        results.sort(
            key=lambda x: x["prep_minutes"]
        )

    else:
        results.sort(
            key=lambda x: (-x["rating"], x["price"])
        )

    return results
