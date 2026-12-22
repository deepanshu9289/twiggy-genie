
def calculate_score(food, budget):
    rating_score = food["rating"] / 5

    restaurant_score = food["restaurant_rating"] / 5

    price_score = max(
        0, 1 - food["price"] / budget
    )

    speed_score = max(
        0, 1 - food["prep_minutes"] / 60
    )

    final_score = (
        rating_score * 0.45
        + price_score * 0.30
        + restaurant_score * 0.15
        + speed_score * 0.10
    )

    return round(final_score * 100, 2)


def recommend_food(results, budget, limit=5):

    ranked_results = []

    for food in results:

        item = food.copy()

        item["recommendation_score"] = calculate_score(
            item, budget
        )

        ranked_results.append(item)

    ranked_results.sort(
        key=lambda x: x["recommendation_score"],
        reverse=True
    )

    return ranked_results[:limit]
