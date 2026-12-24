from app.profile_validation import (
    normalize_spice_preference,
    normalize_disliked_ingredients,
    get_default_profile_preferences,
    validate_complete_profile,
    merge_profile_updates,
)


def expect_value_error(function, *args):

    try:

        function(*args)

    except ValueError:

        return True

    raise AssertionError(
        f"Invalid input accepted by {function.__name__}"
    )


def run_tests():

    if not __debug__:

        raise RuntimeError(
            "Assertions must be enabled."
        )


    passed = 0


    def check(condition, description):

        nonlocal passed

        assert condition, description

        passed += 1

        print(
            f"PASS {passed}: {description}"
        )


    print("\nPROFILE INPUT SECURITY TESTS")

    print("=" * 65)


    # SECTION 1
    # Malformed numeric spice preferences

    invalid_spice_values = [

        "5-",

        "5_",

        "_3",

        "-3",

        "+3",

        "3.0",

        "03",

        "3 0",

        "6",

        "-1",

        "5\n",

        "\t3",

        "3\x00",

        "３",

        True,

        3.0,

    ]


    for value in invalid_spice_values:

        check(
            expect_value_error(
                normalize_spice_preference,
                value
            ),
            f"Invalid spice rejected: {value!r}"
        )


    # SECTION 2
    # Valid numeric spice preferences

    for level in range(6):

        check(
            normalize_spice_preference(level) == level,
            f"Integer spice accepted: {level}"
        )

        check(
            normalize_spice_preference(str(level)) == level,
            f"String spice accepted: {level}"
        )


    # SECTION 3
    # Valid descriptive spice preferences

    valid_aliases = {

        "very-hot": 5,

        "no_spice": 0,

        "very mild": 1,

        "mild": 2,

        "medium": 3,

        "hot": 4,

        "any": 5,

        "kam teekha": 1,

    }


    for value, expected in valid_aliases.items():

        check(
            normalize_spice_preference(value)
            == expected,
            f"Valid spice alias accepted: {value}"
        )


    # SECTION 4
    # Ingredient control character protection

    invalid_ingredients = [

        ["a\x00b"],

        ["onion\n"],

        ["garlic\t"],

        ["mushroom\r"],

        ["onion\x1b"],

        ["onion\x7f"],

        ["onion\u200b"],

        ["onion\u202e"],

        "onion,\x00garlic",

        "onion,\ngarlic",

        "\t",

        "\n",

    ]


    for value in invalid_ingredients:

        check(
            expect_value_error(
                normalize_disliked_ingredients,
                value
            ),
            f"Invalid ingredient rejected: {value!r}"
        )


    # SECTION 5
    # Valid ingredient preferences

    check(
        normalize_disliked_ingredients(
            ["Onion", "Garlic", "onion"]
        ) == ["garlic", "onion"],
        "Ingredient normalization and deduplication"
    )


    check(
        normalize_disliked_ingredients(
            "Onion, Garlic"
        ) == ["garlic", "onion"],
        "Comma-separated ingredients accepted"
    )


    check(
        normalize_disliked_ingredients(
            ["प्याज", "लहसुन"]
        ) == ["प्याज", "लहसुन"],
        "Hindi ingredient names accepted"
    )


    check(
        normalize_disliked_ingredients([]) == [],
        "Empty ingredient list accepted"
    )


    check(
        normalize_disliked_ingredients("") == [],
        "Empty ingredient string accepted"
    )


    # SECTION 6
    # Combined profile protection

    profile = get_default_profile_preferences()

    profile["max_spice"] = "5-"


    check(
        expect_value_error(
            validate_complete_profile,
            profile
        ),
        "Complete profile rejects malformed spice"
    )


    profile = get_default_profile_preferences()

    profile["disliked_ingredients"] = ["onion\x00"]


    check(
        expect_value_error(
            validate_complete_profile,
            profile
        ),
        "Complete profile rejects invalid ingredients"
    )


    # SECTION 7
    # Partial update protection

    baseline = get_default_profile_preferences()

    baseline["allergens"] = ["peanut"]


    check(
        expect_value_error(
            merge_profile_updates,
            baseline,
            {"max_spice": "5_"}
        ),
        "Partial update rejects malformed spice"
    )


    check(
        expect_value_error(
            merge_profile_updates,
            baseline,
            {"disliked_ingredients": ["onion\n"]}
        ),
        "Partial update rejects invalid ingredients"
    )


    check(
        baseline["allergens"] == ["peanut"],
        "Invalid updates preserve saved allergies"
    )


    check(
        baseline["max_spice"] == 5,
        "Invalid updates preserve saved spice preference"
    )


    check(
        baseline["disliked_ingredients"] == [],
        "Invalid updates preserve saved ingredients"
    )


    recovered = merge_profile_updates(
        baseline,
        {
            "max_spice": "mild",
            "disliked_ingredients": ["Onion"]
        }
    )


    check(
        recovered["max_spice"] == 2
        and recovered["disliked_ingredients"] == ["onion"]
        and recovered["allergens"] == ["peanut"],
        "Valid updates succeed after rejected inputs"
    )


    assert passed == 61, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} PROFILE INPUT SECURITY TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()