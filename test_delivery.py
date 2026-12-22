from app.database import get_connection

from app.delivery_service import (
    calculate_distance,
    estimate_delivery
)


def test_delivery():

    conn = get_connection()

    try:

        dish = conn.execute("""
            SELECT
                d.id,
                r.lat,
                r.lng

            FROM dishes AS d

            JOIN restaurants AS r
                ON d.restaurant_id = r.id

            WHERE r.is_open = 1

            ORDER BY d.id

            LIMIT 1
        """).fetchone()

    finally:

        conn.close()

    if dish is None:
        raise AssertionError(
            "No open restaurants found"
        )

    print("\nTEST 1: ZERO DISTANCE")

    distance = calculate_distance(
        28.6139, 77.2090,
        28.6139, 77.2090
    )

    assert distance == 0

    print("PASSED")

    print("\nTEST 2: DELIVERY ESTIMATION")

    result = estimate_delivery(
        dish["id"],
        dish["lat"] + 0.02,
        dish["lng"] + 0.02
    )

    for key, value in result.items():
        print(key, ":", value)

    assert "error" not in result

    assert result["eta_minutes"] == (
        result["prep_minutes"]
        + result["travel_minutes"]
    )

    assert result["distance_km"] > 0

    print("PASSED")

    print("\nTEST 3: INVALID DISH")

    result = estimate_delivery(
        "INVALID",
        28.6139,
        77.2090
    )

    assert result["error"] == "Dish not found"

    print("PASSED")

    print("\nTEST 4: INVALID COORDINATES")

    try:

        calculate_distance(
            100, 77.2090,
            28.6139, 77.2090
        )

    except ValueError:

        print("PASSED")

    else:

        raise AssertionError(
            "Invalid coordinates accepted"
        )

    print("\nALL 4 DELIVERY TESTS PASSED")


if __name__ == "__main__":
    test_delivery()