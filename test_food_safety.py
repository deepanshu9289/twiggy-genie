from app.profile_validation import (
    normalize_allergen,
    normalize_allergens,
    normalize_disliked_ingredients
)

from app.food_safety import check_allergen_conflicts


# Helper function for invalid input testing

def expect_value_error(function, value):

    try:

        function(value)

    except ValueError:

        return

    raise AssertionError(
        f"Invalid input accepted: {value!r}"
    )


# Section 1: Individual allergen normalization

def test_allergen_normalization():

    cases = [
        ("Dairy", "dairy"),
        ("Milk", "dairy"),
        ("Paneer", "dairy"),
        ("Ghee", "dairy"),
        ("Eggs", "egg"),
        ("Egg White", "egg"),
        ("Wheat", "gluten"),
        ("Barley", "gluten"),
        ("Peanuts", "peanut"),
        ("Groundnut", "peanut"),
        ("Moongfali", "peanut"),
        ("Prawns", "shellfish"),
        ("Crab", "shellfish"),
        ("Soya", "soy"),
        ("Tofu", "soy"),
        ("Cashew", "tree_nut"),
        ("Almond", "tree_nut"),
        ("Tree_Nut", "tree_nut"),
        ("Tree-Nut", "tree_nut"),
        ("  TREE   NUT  ", "tree_nut")
    ]


    for value, expected in cases:

        result = normalize_allergen(value)

        assert result == expected, (
            f"Expected {expected!r}, "
            f"received {result!r}"
        )

        print(
            f"Allergen {value!r} "
            f"-> {result!r} - PASSED"
        )


    print(
        f"\nSection 1: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 2: Invalid individual allergens

def test_invalid_allergens():

    cases = [
        "sesame",
        "fish",
        "mustard",
        "unknown",
        "",
        "   ",
        None,
        123,
        True,
        [],
        {}
    ]


    for value in cases:

        expect_value_error(
            normalize_allergen,
            value
        )

        print(
            f"Rejected allergen {value!r} - PASSED"
        )


    print(
        f"\nSection 2: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 3: Multiple allergen normalization

def test_multiple_allergens():

    cases = [
        (
            ["Milk", "Peanuts", "Eggs"],
            ["dairy", "egg", "peanut"]
        ),
        (
            "Milk, Dairy, Paneer",
            ["dairy"]
        ),
        (
            ["Peanut", "Groundnut", "Peanuts"],
            ["peanut"]
        ),
        (
            ["Cashew", "Almond", "Tree_Nut"],
            ["tree_nut"]
        ),
        (
            "Soy, Gluten, Dairy",
            ["dairy", "gluten", "soy"]
        ),
        (
            [],
            []
        ),
        (
            "",
            []
        ),
        (
            "   ",
            []
        )
    ]


    for value, expected in cases:

        result = normalize_allergens(value)

        assert result == expected

        print(
            f"Multiple allergens {value!r} "
            f"-> {result!r} - PASSED"
        )


    print(
        f"\nSection 3: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 4: Invalid multiple allergen inputs

def test_invalid_multiple_allergens():

    cases = [
        ["peanut", "sesame"],
        ["dairy", 123],
        ["egg", ""],
        "peanut,,dairy",
        None,
        123,
        True,
        {}
    ]


    for value in cases:

        expect_value_error(
            normalize_allergens,
            value
        )

        print(
            f"Rejected allergen input "
            f"{value!r} - PASSED"
        )


    print(
        f"\nSection 4: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 5: Disliked ingredient normalization

def test_disliked_ingredients():

    cases = [
        (
            ["Mushroom", "Onion", "Garlic"],
            ["garlic", "mushroom", "onion"]
        ),
        (
            "Onion, Garlic, Tomato",
            ["garlic", "onion", "tomato"]
        ),
        (
            ["Onion", "ONION", " onion "],
            ["onion"]
        ),
        (
            ["  Green   Chilli  "],
            ["green chilli"]
        ),
        (
            [],
            []
        ),
        (
            "",
            []
        ),
        (
            "   ",
            []
        )
    ]


    for value, expected in cases:

        result = normalize_disliked_ingredients(
            value
        )

        assert result == expected

        print(
            f"Disliked ingredients {value!r} "
            f"-> {result!r} - PASSED"
        )


    print(
        f"\nSection 5: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 6: Invalid disliked ingredients

def test_invalid_disliked_ingredients():

    cases = [
        ["12345"],
        [""],
        ["   "],
        [123],
        ["!!!"],
        ["a" * 101],
        ["onion"] * 51,
        None,
        123,
        True,
        {}
    ]


    for value in cases:

        expect_value_error(
            normalize_disliked_ingredients,
            value
        )

        print(
            "Invalid disliked ingredient "
            "input rejected - PASSED"
        )


    print(
        f"\nSection 6: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 7: Strict allergen conflict detection

def test_allergen_conflicts():

    cases = [
        (
            ["peanut"],
            ["peanut", "dairy"],
            "conflict",
            False,
            ["peanut"]
        ),
        (
            ["dairy"],
            ["dairy", "gluten"],
            "conflict",
            False,
            ["dairy"]
        ),
        (
            ["egg"],
            ["egg"],
            "conflict",
            False,
            ["egg"]
        ),
        (
            ["peanut", "dairy"],
            ["gluten", "peanut", "dairy"],
            "conflict",
            False,
            ["dairy", "peanut"]
        ),
        (
            ["Groundnut"],
            ["peanut"],
            "conflict",
            False,
            ["peanut"]
        ),
        (
            ["Cashew"],
            ["tree_nut"],
            "conflict",
            False,
            ["tree_nut"]
        ),
        (
            ["peanut"],
            ["gluten", "soy"],
            "no_recorded_conflict",
            True,
            []
        ),
        (
            [],
            ["peanut", "dairy"],
            "no_restriction",
            True,
            []
        )
    ]


    for (
        customer,
        dish,
        status,
        allowed,
        conflicts
    ) in cases:

        result = check_allergen_conflicts(
            customer,
            dish
        )

        assert result["status"] == status

        assert result["allowed"] is allowed

        assert (
            result["conflicting_allergens"]
            == conflicts
        )

        print(
            f"Customer: {customer!r}, "
            f"Dish: {dish!r}, "
            f"Status: {status} - PASSED"
        )


    print(
        f"\nSection 7: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 8: Missing or invalid allergen data

def test_missing_allergen_information():

    cases = [
        [],
        None,
        "gluten",
        {"allergen": "dairy"},
        ["sesame"],
        ["gluten", 123],
        [""],
        ["   "],
        ["peanut", "unknown"]
    ]


    for dish_allergens in cases:

        result = check_allergen_conflicts(
            ["peanut"],
            dish_allergens
        )

        assert result["status"] == "unverified"

        assert result["allowed"] is False

        assert result["conflicting_allergens"] == []

        print(
            f"Unverified allergen data "
            f"{dish_allergens!r} blocked - PASSED"
        )


    print(
        f"\nSection 8: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 9: Additional safety checks

def test_additional_safety_checks():

    result = check_allergen_conflicts([], [])

    assert result["status"] == "no_restriction"

    assert result["allowed"] is True

    print(
        "No declared allergies - PASSED"
    )


    try:

        check_allergen_conflicts(
            ["sesame"],
            ["dairy"]
        )

    except ValueError:

        print(
            "Unsupported customer allergy "
            "rejected - PASSED"
        )

    else:

        raise AssertionError(
            "Unsupported customer allergy accepted."
        )


    result = check_allergen_conflicts(
        ["peanut"],
        ["gluten"]
    )

    assert result["status"] == "no_recorded_conflict"

    assert "cross-contamination" in result["message"]

    print(
        "Restaurant verification warning - PASSED"
    )


    print("\nSection 9: 3 tests passed.\n")

    return 3


# Run all automated food safety tests

def main():

    total = 0

    total += test_allergen_normalization()

    total += test_invalid_allergens()

    total += test_multiple_allergens()

    total += test_invalid_multiple_allergens()

    total += test_disliked_ingredients()

    total += test_invalid_disliked_ingredients()

    total += test_allergen_conflicts()

    total += test_missing_allergen_information()

    total += test_additional_safety_checks()


    assert total == 85


    print("=" * 55)

    print(
        f"ALL {total} FOOD SAFETY TESTS PASSED"
    )

    print("=" * 55)


if __name__ == "__main__":

    main()