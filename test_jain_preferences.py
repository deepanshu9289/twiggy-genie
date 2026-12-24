from app.profile_validation import (
    normalize_jain_preference,
    validate_dietary_compatibility
)

from app.food_safety import check_jain_compatibility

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


# Section 1: Enabled Jain preference normalization

def test_enabled_jain_preferences():

    cases = [
        True,
        "true",
        "yes",
        "y",
        "1",
        "jain",
        "jain only",
        "jain food",
        "enabled",
        "on",
        "YES",
        "  JAIN-ONLY  ",
        "JAIN_ONLY",
        "  Jain   Food  "
    ]


    for value in cases:

        result = normalize_jain_preference(value)

        assert result is True

        print(
            f"Enabled Jain preference "
            f"{value!r} - PASSED"
        )


    print(
        f"\nSection 1: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 2: Disabled Jain preference normalization

def test_disabled_jain_preferences():

    cases = [
        False,
        "false",
        "no",
        "n",
        "0",
        "non jain",
        "any",
        "no preference",
        "disabled",
        "off",
        "NO",
        "Non-Jain",
        "  NO   PREFERENCE  "
    ]


    for value in cases:

        result = normalize_jain_preference(value)

        assert result is False

        print(
            f"Disabled Jain preference "
            f"{value!r} - PASSED"
        )


    print(
        f"\nSection 2: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 3: Invalid Jain preference inputs

def test_invalid_jain_preferences():

    cases = [
        "maybe",
        "unknown",
        "",
        "   ",
        None,
        123,
        1,
        0,
        1.5,
        [],
        {}
    ]


    for value in cases:

        expect_value_error(
            normalize_jain_preference,
            value
        )

        print(
            f"Invalid Jain preference "
            f"{value!r} rejected - PASSED"
        )


    print(
        f"\nSection 3: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 4: Valid dietary compatibility

def test_valid_dietary_compatibility():

    cases = [
        ("veg", True, "veg", True),
        ("any", True, "veg", True),
        ("", True, "veg", True),
        ("veg", False, "veg", False),
        ("nonveg", False, "nonveg", False),
        ("egg", False, "egg", False),
        ("any", False, "", False),
        ("", False, "", False),
        (
            "Pure Vegetarian",
            "Jain Only",
            "veg",
            True
        ),
        (
            "Non-Veg",
            "No",
            "nonveg",
            False
        )
    ]


    for diet, jain, expected_diet, expected_jain in cases:

        result = validate_dietary_compatibility(
            diet,
            jain
        )

        assert result["diet"] == expected_diet

        assert result["jain_only"] is expected_jain

        print(
            f"Diet: {diet!r}, Jain: {jain!r} "
            f"- PASSED"
        )


    print(
        f"\nSection 4: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 5: Invalid dietary compatibility

def test_invalid_dietary_compatibility():

    cases = [
        ("nonveg", True),
        ("egg", True),
        ("Non-Veg", "Jain Only"),
        ("Eggetarian", "Yes"),
        ("invalid", True),
        ("vegan", False),
        (None, True),
        ("veg", "maybe"),
        ("veg", None),
        ("veg", 123)
    ]


    for diet, jain in cases:

        expect_value_error(
            validate_dietary_compatibility,
            diet,
            jain
        )

        print(
            f"Incompatible preferences "
            f"{diet!r}, {jain!r} rejected - PASSED"
        )


    print(
        f"\nSection 5: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 6: Strict Jain food filtering

def test_strict_jain_filtering():

    cases = [
        (
            True, "veg", True,
            "jain_compatible", True
        ),
        (
            True, "veg", False,
            "not_jain_friendly", False
        ),
        (
            True, "nonveg", True,
            "incompatible_diet", False
        ),
        (
            True, "nonveg", False,
            "incompatible_diet", False
        ),
        (
            True, "egg", True,
            "incompatible_diet", False
        ),
        (
            True, "egg", False,
            "incompatible_diet", False
        ),
        (
            False, "veg", True,
            "no_restriction", True
        ),
        (
            False, "veg", False,
            "no_restriction", True
        ),
        (
            False, "nonveg", False,
            "no_restriction", True
        ),
        (
            False, "egg", False,
            "no_restriction", True
        ),
        (
            "Jain Only", "veg", True,
            "jain_compatible", True
        ),
        (
            "No", "nonveg", False,
            "no_restriction", True
        )
    ]


    for (
        jain,
        diet,
        flag,
        expected_status,
        expected_allowed
    ) in cases:

        result = check_jain_compatibility(
            jain,
            diet,
            flag
        )

        assert result["status"] == expected_status

        assert result["allowed"] is expected_allowed

        print(
            f"Diet: {diet!r}, Flag: {flag!r}, "
            f"Status: {expected_status} - PASSED"
        )


    print(
        f"\nSection 6: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 7: Missing or invalid Jain information

def test_missing_jain_information():

    cases = [
        ("veg", None),
        ("veg", "true"),
        ("veg", "false"),
        ("veg", 1),
        ("veg", 0),
        ("veg", 1.0),
        ("veg", []),
        ("veg", {}),
        (None, True),
        ("unknown", True),
        ("", True),
        (123, True),
        ("VEG", True),
        ("vegetarian", True)
    ]


    for diet, flag in cases:

        result = check_jain_compatibility(
            True,
            diet,
            flag
        )

        assert result["status"] == "unverified"

        assert result["allowed"] is False

        print(
            f"Invalid dish information "
            f"{diet!r}, {flag!r} blocked - PASSED"
        )


    print(
        f"\nSection 7: {len(cases)} tests passed.\n"
    )

    return len(cases)


# Section 8: Additional Jain safety checks

def test_additional_jain_checks():

    result = check_jain_compatibility(
        False,
        None,
        None
    )

    assert result["status"] == "no_restriction"

    assert result["allowed"] is True

    print(
        "Disabled Jain restriction - PASSED"
    )


    expect_value_error(
        check_jain_compatibility,
        "maybe",
        "veg",
        True
    )

    print(
        "Invalid customer preference - PASSED"
    )


    result = check_jain_compatibility(
        True,
        "veg",
        True
    )

    assert "restaurant" in result["message"]

    print(
        "Restaurant verification message - PASSED"
    )


    print("\nSection 8: 3 tests passed.\n")

    return 3


# Section 9: Complete dataset verification

def test_complete_jain_dataset():

    dishes = load_dishes()


    assert len(dishes) == 3000

    print("Total dataset dishes: 3000 - PASSED")


    allowed_dishes = []

    blocked_dishes = []


    for dish in dishes:

        result = check_jain_compatibility(
            True,
            dish.get("veg_type"),
            dish.get("jain_friendly")
        )


        if result["allowed"]:

            allowed_dishes.append(dish)


        else:

            blocked_dishes.append(dish)


    assert len(allowed_dishes) == 768

    print("Allowed Jain dishes: 768 - PASSED")


    assert len(blocked_dishes) == 2232

    print("Blocked dishes: 2232 - PASSED")


    assert all(
        dish.get("veg_type") == "veg"
        for dish in allowed_dishes
    )

    print(
        "All allowed dishes are vegetarian - PASSED"
    )


    assert all(
        dish.get("jain_friendly") is True
        for dish in allowed_dishes
    )

    print(
        "All allowed dishes have valid Jain flags "
        "- PASSED"
    )


    assert all(
        not (
            dish.get("veg_type") == "veg"
            and dish.get("jain_friendly") is True
        )
        for dish in blocked_dishes
    )

    print(
        "No eligible Jain dishes incorrectly "
        "blocked - PASSED"
    )


    print("\nSection 9: 6 tests passed.\n")

    return 6


# Run all automated Jain preference tests

def main():

    total = 0

    total += test_enabled_jain_preferences()

    total += test_disabled_jain_preferences()

    total += test_invalid_jain_preferences()

    total += test_valid_dietary_compatibility()

    total += test_invalid_dietary_compatibility()

    total += test_strict_jain_filtering()

    total += test_missing_jain_information()

    total += test_additional_jain_checks()

    total += test_complete_jain_dataset()


    assert total == 93


    print("=" * 55)

    print(
        f"ALL {total} JAIN PREFERENCE TESTS PASSED"
    )

    print("=" * 55)


if __name__ == "__main__":

    main()