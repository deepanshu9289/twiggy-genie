
from app.search_engine import search_food
from app.recommendation import recommend_food


def main():

    print("=" * 50)
    print("WELCOME TO TWIGGY GENIE AI")
    print("Your Intelligent Food Ordering Assistant")
    print("=" * 50)

    cities = [
        "Delhi", "Mumbai", "Bengaluru",
        "Hyderabad", "Chennai", "Pune"
    ]

    print("\nAvailable cities:")

    for index, city in enumerate(cities, start=1):
        print(index, "-", city)

    while True:
        try:
            choice = int(input("\nSelect city number: "))

            if 1 <= choice <= len(cities):
                city = cities[choice - 1]
                break

        except ValueError:
            pass

        print("Please enter a valid city number.")

    query = input(
        "\nWhat would you like to eat? "
    ).strip()

    while True:
        try:
            budget = float(input(
                "Enter your maximum budget: Rs. "
            ))

            if 0 < budget < float("inf"):
                break

        except ValueError:
            pass

        print("Please enter a valid positive budget.")

    print("\nDietary Preferences")
    print("1. Vegetarian")
    print("2. Non-Vegetarian")
    print("3. Egg")
    print("4. Any")

    diet_map = {
        "1": "veg",
        "2": "nonveg",
        "3": "egg",
        "4": ""
    }

    while True:
        diet_choice = input("Select preference: ")

        if diet_choice in diet_map:
            diet = diet_map[diet_choice]
            break

        print("Invalid preference.")

    jain_only = input(
        "Jain food required? (yes/no): "
    ).strip().lower() in ["yes", "y"]

    allergy_input = input(
        "Enter allergens separated by commas "
        "(or press Enter): "
    )

    allergens = [
        item.strip().lower()
        for item in allergy_input.split(",")
        if item.strip()
    ]

    while True:
        try:
            min_rating = float(input(
                "Minimum rating (0-5): "
            ))

            if 0 <= min_rating <= 5:
                break

        except ValueError:
            pass

        print("Enter a rating between 0 and 5.")

    print("\nSort Preferences")
    print("1. Best overall recommendation")
    print("2. Lowest price")
    print("3. Highest rating")
    print("4. Fastest preparation")

    sort_map = {
        "1": "rating",
        "2": "price",
        "3": "rating",
        "4": "fastest"
    }

    while True:
        sort_choice = input("Select sorting: ")

        if sort_choice in sort_map:
            break

        print("Invalid sorting option.")

    results = search_food(
        query=query,
        city=city,
        max_price=budget,
        diet=diet,
        allergens=allergens,
        jain_only=jain_only,
        min_rating=min_rating,
        sort_by=sort_map[sort_choice]
    )

    if not results:
        print("\nNo suitable dishes found.")
        return

    if sort_choice == "1":
        recommendations = recommend_food(
            results, budget
        )
    else:
        recommendations = results[:5]

    print("\nTotal matching dishes:", len(results))
    print("\nYOUR TOP FOOD RECOMMENDATIONS")

    for index, food in enumerate(
        recommendations, start=1
    ):
        print("\nOption", index)
        print("Dish:", food["dish_name"])
        print("Restaurant:", food["restaurant"])
        print("Price: Rs.", food["price"])
        print("Rating:", food["rating"], "/ 5")
        print("Diet:", food["diet"])
        print("Allergens:", food["allergens"])
        print("Preparation:", food["prep_minutes"],
              "minutes")

        if "recommendation_score" in food:
            print("Recommendation Score:",
                  food["recommendation_score"],
                  "/ 100")

        print("-" * 40)

    while True:
        try:
            selected = int(input(
                "\nSelect a dish number (0 to exit): "
            ))

            if selected == 0:
                return

            if 1 <= selected <= len(recommendations):
                food = recommendations[selected - 1]
                break

        except ValueError:
            pass

        print("Invalid dish number.")

    print("\nYOUR SELECTED DISH")
    print("Dish:", food["dish_name"])
    print("Restaurant:", food["restaurant"])
    print("Price: Rs.", food["price"])
    print("Dish ID:", food["dish_id"])
    print("\nSelection successful!")
    print("No actual order has been placed.")


if __name__ == "__main__":
    main()
