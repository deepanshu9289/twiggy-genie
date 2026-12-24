from app.profile_validation import normalize_preferred_city


def run_tests():

    passed = 0

    valid_cases = [
        ("Delhi", "Delhi"),
        ("Mumbai", "Mumbai"),
        ("Bengaluru", "Bengaluru"),
        ("Hyderabad", "Hyderabad"),
        ("Chennai", "Chennai"),
        ("Pune", "Pune"),
        ("DELHI", "Delhi"),
        ("mumbai", "Mumbai"),
        ("  Delhi  ", "Delhi"),
        ("New Delhi", "Delhi"),
        ("Bangalore", "Bengaluru"),
        ("BANGALORE", "Bengaluru"),
        ("", ""),
        ("   ", ""),
        (None, ""),
    ]

    print("\nPREFERRED CITY VALIDATION TESTS")
    print("=" * 60)

    for value, expected in valid_cases:

        result = normalize_preferred_city(value)

        assert result == expected, (
            f"Input: {value!r}, "
            f"Expected: {expected!r}, "
            f"Received: {result!r}"
        )

        passed += 1

        print(
            f"PASS {passed}: "
            f"{value!r} -> {result!r}"
        )

    invalid_cases = [
        "Hapur",
        "Meerut",
        "Jhansi",
        "London",
        "Kolkata",
        123,
        12.5,
        True,
        False,
        [],
        {},
        ["Delhi"],
        "Delhi123",
        "Delhi; DROP TABLE users;",
        "<script>alert(1)</script>",
    ]

    for value in invalid_cases:

        try:

            normalize_preferred_city(value)

        except ValueError:

            passed += 1

            print(
                f"PASS {passed}: "
                f"Rejected {value!r}"
            )

        else:

            raise AssertionError(
                f"Invalid city accepted: {value!r}"
            )

    assert passed == 30

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} PREFERRED CITY TESTS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    run_tests()