from app.profile_validation import (
    normalize_spice_preference,
    validate_max_spice
)

from app.food_safety import check_spice_compatibility

from app.data_loader import load_dishes


# Helper function for invalid input testing

def expect_value_error(function, *args):

    try:

        function(*args)

    except ValueError:

        return

    raise AssertionError(
        f"Invalid input accepted: {args!r}"
    )


# Section 1: Valid spice preference normalization

def test_spice_normalization():

    cases = [
        (0, 0),
        (1, 1),
        (2, 2),
        (3, 3),
        (4, 4),
        (5, 5),
        ("0", 0),
        ("1", 1),
        ("2", 2),
        ("3", 3),
        ("4", 4),
        ("5", 5),
        ("No Spice", 0),
        ("Non-Spicy", 0),
        ("Zero Spice", 0),
        ("Very Mild", 1),
        ("Low Spice", 1),
        ("Less Spicy", 1),
        ("Mild", 2),
        ("Mildly Spicy", 2),
        ("Medium", 3),
        ("Moderate", 3),
        ("Hot", 4),
        ("Spicy", 4),
        ("Very Hot", 5),
        ("Extra Spicy", 5),
        ("Any", 5),
        ("No Preference", 5),
        ("Unrestricted", 5),
        ("  VERY   MILD  ", 1),
        ("NO_SPICE", 0),
        ("Extra-Spicy", 5)
    ]


    for value, expected in cases:

        result = normalize_spice_preference(value)

        assert type(result) is int

        assert result == expected

        print(
            f"Spice preference {value!r} "
            f"normalized to {expected} - PASSED"
        )


    print(
        f"\nSection 1: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 2: Hinglish spice preferences

def test_hinglish_spice_preferences():

    cases = [
        ("Bilkul Teekha Nahi", 0),
        ("Kam Teekha", 1),
        ("Halka Teekha", 2),
        ("Teekha", 4),
        ("Bahut Teekha", 5),
        ("  KAM   TEEKHA  ", 1)
    ]


    for value, expected in cases:

        result = normalize_spice_preference(value)

        assert result == expected

        print(
            f"Hinglish preference {value!r} "
            f"normalized to {expected} - PASSED"
        )


    print(
        f"\nSection 2: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 3: Invalid spice preference inputs

def test_invalid_spice_preferences():

    cases = [
        -1,
        6,
        100,
        True,
        False,
        None,
        2.0,
        2.5,
        "",
        "   ",
        "unknown",
        "6",
        "-1",
        "2.5",
        [],
        {}
    ]


    for value in cases:

        expect_value_error(
            normalize_spice_preference,
            value
        )

        print(
            f"Invalid spice preference "
            f"{value!r} rejected - PASSED"
        )


    print(
        f"\nSection 3: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 4: Maximum spice limit validation

def test_maximum_spice_limits():

    cases = [
        (5, None, 5, False),
        (2, None, 2, False),
        (3, 1, 1, False),
        (2, 5, 2, True),
        (3, 3, 3, False),
        (0, 5, 0, True),
        (5, 0, 0, False),
        (0, 0, 0, False),
        ("Medium", "Very Mild", 1, False),
        ("Kam Teekha", "Bahut Teekha", 1, True),
        ("Any", "Mild", 2, False),
        ("Mild", "Any", 2, True),
        ("No Spice", None, 0, False),
        ("Extra Spicy", "Hot", 4, False)
    ]


    for (
        saved,
        requested,
        expected_limit,
        expected_override
    ) in cases:

        result = validate_max_spice(
            saved,
            requested
        )


        assert result["effective_max_spice"] == (
            expected_limit
        )

        assert result["override_required"] is (
            expected_override
        )

        assert result["saved_max_spice"] == (
            normalize_spice_preference(saved)
        )


        if requested is None:

            assert result["requested_max_spice"] is None


        else:

            assert result["requested_max_spice"] == (
                normalize_spice_preference(requested)
            )


        print(
            f"Saved: {saved!r}, "
            f"Requested: {requested!r}, "
            f"Effective: {expected_limit}, "
            f"Override: {expected_override} - PASSED"
        )


    print(
        f"\nSection 4: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 5: Invalid maximum spice limits

def test_invalid_maximum_spice_limits():

    cases = [
        (6, 2),
        (3, -1),
        (3, True),
        (False, 2),
        (None, 2),
        (3, "unknown"),
        ("invalid", 2),
        (2.5, 3),
        (3, 2.5),
        (3, [])
    ]


    for saved, requested in cases:

        expect_value_error(
            validate_max_spice,
            saved,
            requested
        )

        print(
            f"Invalid limits {saved!r}, "
            f"{requested!r} rejected - PASSED"
        )


    print(
        f"\nSection 5: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 6: Strict spice filtering

def test_strict_spice_filtering():

    total = 0


    for max_spice in range(6):

        for dish_spice in range(6):

            result = check_spice_compatibility(
                max_spice,
                dish_spice
            )


            expected_allowed = (
                dish_spice <= max_spice
            )


            if expected_allowed:

                expected_status = "spice_compatible"


            else:

                expected_status = "too_spicy"


            assert result["allowed"] is (
                expected_allowed
            )

            assert result["status"] == expected_status

            assert result["max_spice"] == max_spice

            assert result["dish_spice_level"] == (
                dish_spice
            )


            total += 1


            print(
                f"Maximum: {max_spice}, "
                f"Dish spice: {dish_spice}, "
                f"Allowed: {expected_allowed} - PASSED"
            )


    print(
        f"\nSection 6: {total} tests passed.\n"
    )

    return total


# Section 7: Missing or invalid dish spice information

def test_invalid_dish_spice_information():

    cases = [
        (2, None),
        (3, "2"),
        (3, 2.0),
        (3, True),
        (3, False),
        (3, -1),
        (5, 6),
        (3, ""),
        (3, []),
        (3, {}),
        (3, "Mild"),
        ("Any", None),
        (5, 100),
        (5, float("nan")),
        (5, float("inf"))
    ]


    for max_spice, dish_spice in cases:

        result = check_spice_compatibility(
            max_spice,
            dish_spice
        )


        assert result["status"] == "unverified"

        assert result["allowed"] is False


        print(
            f"Invalid dish spice {dish_spice!r} "
            f"blocked - PASSED"
        )


    print(
        f"\nSection 7: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 8: Invalid customer filtering preferences

def test_invalid_customer_spice_filters():

    cases = [
        (6, 2),
        (-1, 2),
        (None, 2),
        (True, 2),
        ("unknown", 2),
        (2.5, 2)
    ]


    for max_spice, dish_spice in cases:

        expect_value_error(
            check_spice_compatibility,
            max_spice,
            dish_spice
        )


        print(
            f"Invalid customer spice limit "
            f"{max_spice!r} rejected - PASSED"
        )


    print(
        f"\nSection 8: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 9: Combined preference and filtering tests

def test_combined_spice_preferences():

    cases = [
        (2, 5, 4, False),
        (2, 5, 2, True),
        (3, 1, 2, False),
        (3, 1, 1, True),
        (0, 5, 1, False),
        (0, 5, 0, True),
        ("Medium", "Mild", 2, True),
        ("Kam Teekha", "Bahut Teekha", 3, False)
    ]


    for (
        saved,
        requested,
        dish_spice,
        expected_allowed
    ) in cases:

        preference = validate_max_spice(
            saved,
            requested
        )


        result = check_spice_compatibility(
            preference["effective_max_spice"],
            dish_spice
        )


        assert result["allowed"] is expected_allowed


        print(
            f"Saved: {saved!r}, "
            f"Requested: {requested!r}, "
            f"Dish: {dish_spice}, "
            f"Allowed: {expected_allowed} - PASSED"
        )


    print(
        f"\nSection 9: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 10: Complete dataset verification

def test_complete_spice_dataset():

    dishes = load_dishes()


    expected_counts = {
        0: 430,
        1: 965,
        2: 1613,
        3: 2311,
        4: 2813,
        5: 3000
    }


    assert len(dishes) == 3000

    print("Total dataset dishes: 3000 - PASSED")


    total = 1


    for max_spice, expected_count in expected_counts.items():

        allowed_dishes = []

        blocked_dishes = []


        for dish in dishes:

            result = check_spice_compatibility(
                max_spice,
                dish.get("spice_level")
            )


            if result["allowed"]:

                allowed_dishes.append(dish)


            else:

                blocked_dishes.append(dish)


        assert len(allowed_dishes) == expected_count

        assert len(blocked_dishes) == (
            3000 - expected_count
        )


        assert all(
            type(dish.get("spice_level")) is int
            and 0 <= dish["spice_level"] <= max_spice
            for dish in allowed_dishes
        )


        assert all(
            not (
                type(dish.get("spice_level")) is int
                and 0 <= dish["spice_level"] <= max_spice
            )
            for dish in blocked_dishes
        )


        total += 1


        print(
            f"Maximum spice: {max_spice}, "
            f"Allowed: {len(allowed_dishes)}, "
            f"Blocked: {len(blocked_dishes)} - PASSED"
        )


    print(
        f"\nSection 10: {total} tests passed.\n"
    )

    return total


# Run all automated spice preference tests

def main():

    total = 0

    total += test_spice_normalization()

    total += test_hinglish_spice_preferences()

    total += test_invalid_spice_preferences()

    total += test_maximum_spice_limits()

    total += test_invalid_maximum_spice_limits()

    total += test_strict_spice_filtering()

    total += test_invalid_dish_spice_information()

    total += test_invalid_customer_spice_filters()

    total += test_combined_spice_preferences()

    total += test_complete_spice_dataset()


    assert total == 150


    print("=" * 55)

    print(
        f"ALL {total} SPICE PREFERENCE TESTS PASSED"
    )

    print("=" * 55)


if __name__ == "__main__":

    main()