from app.profile_validation import (
    normalize_min_rating
)


def run_tests():

    passed = 0


    print("\nMINIMUM RATING VALIDATION TESTS")

    print("=" * 60)


    # Valid rating inputs

    valid_cases = [

        (0, 0.0),

        (1, 1.0),

        (2, 2.0),

        (3, 3.0),

        (4, 4.0),

        (5, 5.0),

        (0.01, 0.01),

        (3.5, 3.5),

        (4.25, 4.25),

        (4.5, 4.5),

        (4.75, 4.75),

        (4.99, 4.99),

        (5.0, 5.0),

        (-0.0, 0.0),

        ("0", 0.0),

        ("5", 5.0),

        ("4.50", 4.5),

        ("  4.5  ", 4.5),

        ("4.5 stars", 4.5),

        ("4.5 STARS", 4.5),

        ("1 star", 1.0),

        ("4.5/5", 4.5),

        ("4.5+", 4.5),

        ("5 stars", 5.0),

        ("0/5", 0.0),

        ("4.99/5", 4.99),

        (None, 0.0),

        ("", 0.0),

        ("   ", 0.0),

        ("4.5 +", 4.5)

    ]


    for value, expected in valid_cases:

        result = normalize_min_rating(
            value
        )

        assert result == expected, (

            f"Input: {value!r}, "

            f"Expected: {expected!r}, "

            f"Received: {result!r}"

        )

        assert type(result) is float


        passed += 1

        print(
            f"PASS {passed}: "
            f"{value!r} -> {result!r}"
        )


    # Invalid rating inputs

    invalid_cases = [

        -1,

        -0.01,

        5.01,

        5.1,

        6,

        100,

        4.555,

        0.001,

        True,

        False,

        float("nan"),

        float("inf"),

        float("-inf"),

        "NaN",

        "Infinity",

        "-1",

        "-0.5",

        "5.01",

        "10",

        "4.555",

        "excellent",

        "good",

        "five",

        "4.5/10",

        "4.5/4",

        "4.5/0",

        "4-5",

        "4 to 5",

        "90%",

        "4.5 rating",

        "4.5 stars stars",

        "4.5++",

        "4..5",

        "4,5",

        "4e0",

        [],

        {},

        [4.5],

        "4.5; DROP TABLE users;",

        "<script>alert(1)</script>"

    ]


    for value in invalid_cases:

        try:

            normalize_min_rating(
                value
            )

        except ValueError:

            passed += 1

            print(
                f"PASS {passed}: "
                f"Rejected {value!r}"
            )

        else:

            raise AssertionError(
                f"Invalid rating accepted: {value!r}"
            )


    # Verify completed test count

    assert len(valid_cases) == 30

    assert len(invalid_cases) == 40

    assert passed == 70


    # Display final result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} MINIMUM RATING TESTS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    run_tests()