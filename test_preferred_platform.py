from app.profile_validation import (
    normalize_preferred_platform,
    get_platform_display_name,
    SUPPORTED_ORDERING_PLATFORMS,
)


def run_tests():

    passed = 0


    print("\nPREFERRED PLATFORM VALIDATION TESTS")

    print("=" * 60)


    # Section 1: Valid platform inputs

    valid_cases = [

        ("Twiggy", "twiggy"),

        ("twiggy", "twiggy"),

        ("TWIGGY", "twiggy"),

        ("Twiggy Genie", "twiggy"),

        ("Twiggy Commerce", "twiggy"),

        ("Twiggy App", "twiggy"),

        ("Swiggy", "swiggy"),

        ("SWIGGY", "swiggy"),

        ("swiggy", "swiggy"),

        ("  Swiggy  ", "swiggy"),

        ("Swiggy App", "swiggy"),

        ("Zomato", "zomato"),

        ("ZOMATO", "zomato"),

        ("zomato", "zomato"),

        ("Zomato App", "zomato"),

        ("Magicpin", "magicpin"),

        ("MAGICPIN", "magicpin"),

        ("Magic Pin", "magicpin"),

        ("Magicpin App", "magicpin"),

        ("  Magic   Pin  ", "magicpin"),

        ("", ""),

        ("   ", ""),

        (None, ""),

        ("Any", ""),

        ("All", ""),

        ("None", ""),

        ("No preference", ""),

        ("Any platform", ""),

        ("All platforms", ""),

        ("Compare all", ""),

        ("Compare all platforms", ""),

        ("  NO   PREFERENCE  ", ""),

    ]


    for value, expected in valid_cases:

        result = normalize_preferred_platform(
            value
        )

        assert result == expected, (

            f"Input: {value!r}, "

            f"Expected: {expected!r}, "

            f"Received: {result!r}"

        )

        assert type(result) is str


        passed += 1

        print(
            f"PASS {passed}: "
            f"{value!r} -> {result!r}"
        )


    # Section 2: Invalid platform inputs

    invalid_cases = [

        "Unknown App",

        "Uber Eats",

        "Foodpanda",

        "Amazon",

        "Flipkart",

        "ONDC",

        "Swiggy,Zomato",

        "Swiggy and Zomato",

        "Twiggy/Zomato",

        "Swiggy or Magicpin",

        123,

        12.5,

        True,

        False,

        [],

        {},

        ["Swiggy"],

        ("Swiggy",),

        "123",

        "Swiggy123",

        "Swiggy!",

        "Swiggy; DROP TABLE users;",

        "<script>alert(1)</script>",

        "https://swiggy.com",

        "swiggy.com",

        "Swiggy\nZomato",

        "Swiggy\x00",

        "Swiggy\t",

        "a" * 101,

        " " * 101,

    ]


    for value in invalid_cases:

        try:

            normalize_preferred_platform(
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
                f"Invalid platform accepted: {value!r}"
            )


    # Section 3: Display name tests

    display_cases = [

        ("twiggy", "Twiggy Commerce"),

        ("swiggy", "Swiggy"),

        ("zomato", "Zomato"),

        ("magicpin", "Magicpin"),

        ("Twiggy Genie", "Twiggy Commerce"),

        ("SWIGGY", "Swiggy"),

        ("Magic Pin", "Magicpin"),

        ("", "No preference"),

        (None, "No preference"),

        ("Compare all", "No preference"),

    ]


    for value, expected in display_cases:

        result = get_platform_display_name(
            value
        )

        assert result == expected, (

            f"Input: {value!r}, "

            f"Expected: {expected!r}, "

            f"Received: {result!r}"

        )


        passed += 1

        print(
            f"PASS {passed}: "
            f"Display name {result!r}"
        )


    # Section 4: Platform configuration checks

    assert len(SUPPORTED_ORDERING_PLATFORMS) == 4

    passed += 1

    print(
        f"PASS {passed}: "
        "Supported platform count verified"
    )


    assert set(SUPPORTED_ORDERING_PLATFORMS) == {

        "twiggy",

        "swiggy",

        "zomato",

        "magicpin",

    }

    passed += 1

    print(
        f"PASS {passed}: "
        "Canonical platform identifiers verified"
    )


    for platform in SUPPORTED_ORDERING_PLATFORMS:

        assert normalize_preferred_platform(
            platform
        ) == platform

    passed += 1

    print(
        f"PASS {passed}: "
        "Platform normalization is idempotent"
    )


    try:

        get_platform_display_name("Unknown App")

    except ValueError:

        passed += 1

        print(
            f"PASS {passed}: "
            "Invalid display name request rejected"
        )

    else:

        raise AssertionError(
            "Invalid display name request accepted"
        )


    # Verify total completed tests

    assert len(valid_cases) == 32

    assert len(invalid_cases) == 30

    assert len(display_cases) == 10

    assert passed == 76


    print("\n" + "=" * 60)

    print(
        f"ALL {passed} PREFERRED PLATFORM TESTS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    run_tests()