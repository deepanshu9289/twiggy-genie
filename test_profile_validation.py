from app.profile_validation import normalize_diet


def test_diet_validation():

    valid_cases = [
        ("veg", "veg"),
        ("Vegetarian", "veg"),
        ("VEGETARIAN", "veg"),
        ("Pure Veg", "veg"),
        ("  pure   vegetarian  ", "veg"),
        ("nonveg", "nonveg"),
        ("Non-Veg", "nonveg"),
        ("Non Vegetarian", "nonveg"),
        ("egg", "egg"),
        ("Eggetarian", "egg"),
        ("Any", ""),
        ("All", ""),
        ("No Preference", ""),
        ("Unrestricted", ""),
        ("", "")
    ]


    invalid_cases = [
        "invalid",
        "vegan",
        "jain",
        "keto",
        None,
        123,
        True,
        [],
        {}
    ]


    passed = 0


    # Test valid dietary preferences

    for value, expected in valid_cases:

        result = normalize_diet(value)

        assert result == expected, (
            f"Input: {value!r}, "
            f"Expected: {expected!r}, "
            f"Received: {result!r}"
        )

        passed += 1

        print(
            f"Test {passed}: "
            f"{value!r} -> {result!r} - PASSED"
        )


    # Test invalid dietary preferences

    for value in invalid_cases:

        try:

            normalize_diet(value)

        except ValueError:

            passed += 1

            print(
                f"Test {passed}: "
                f"Rejected {value!r} - PASSED"
            )

        else:

            raise AssertionError(
                f"Invalid input accepted: {value!r}"
            )


    print(
        f"\nALL {passed} DIETARY VALIDATION TESTS PASSED"
    )


if __name__ == "__main__":

    test_diet_validation()