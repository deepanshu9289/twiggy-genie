from app.profile_validation import (
    normalize_preferred_budget
)


def run_tests():

    passed = 0


    print("\nPREFERRED BUDGET VALIDATION TESTS")

    print("=" * 60)


    # Valid budget inputs

    valid_cases = [

        (100, 100.0),

        (300, 300.0),

        (500, 500.0),

        (299.50, 299.5),

        (0.01, 0.01),

        (1, 1.0),

        (1000000, 1000000.0),

        ("300", 300.0),

        ("299.99", 299.99),

        ("  500  ", 500.0),

        ("₹500", 500.0),

        ("₹ 500", 500.0),

        ("Rs. 500", 500.0),

        ("Rs 500", 500.0),

        ("INR 500", 500.0),

        ("500 INR", 500.0),

        ("inr 500", 500.0),

        ("1,500", 1500.0),

        ("₹1,500.50", 1500.5),

        ("1,00,000", 100000.0),

        ("10,00,000", 1000000.0),

        ("1,000,000", 1000000.0),

        ("0.01", 0.01),

        (None, None),

        ("", None),

        ("   ", None)

    ]


    for value, expected in valid_cases:

        result = normalize_preferred_budget(
            value
        )

        assert result == expected, (

            f"Input: {value!r}, "

            f"Expected: {expected!r}, "

            f"Received: {result!r}"

        )


        if expected is not None:

            assert type(result) is float


        passed += 1

        print(
            f"PASS {passed}: "
            f"{value!r} -> {result!r}"
        )


    # Invalid budget inputs

    invalid_cases = [

        0,

        -1,

        -500,

        0.001,

        299.999,

        1000001,

        True,

        False,

        float("inf"),

        float("-inf"),

        float("nan"),

        "NaN",

        "Infinity",

        "-500",

        "0",

        "0.00",

        "0.001",

        "1000001",

        "abc",

        "five hundred",

        "$500",

        "€500",

        "500 USD",

        "1,00",

        "1,,500",

        "12,34",

        "500.999",

        "1e3",

        [],

        {},

        [500],

        "500; DROP TABLE users;",

        "<script>alert(1)</script>",

        "₹",

        "500-600",

        "500+100",

        "5 00",

        "500..00",

        "500 INR USD",

        "Rs. -500"

    ]


    for value in invalid_cases:

        try:

            normalize_preferred_budget(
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
                f"Invalid budget accepted: {value!r}"
            )


    # Verify completed test count

    assert len(valid_cases) == 26

    assert len(invalid_cases) == 40

    assert passed == 66


    # Display final result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} PREFERRED BUDGET TESTS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    run_tests()