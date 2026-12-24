from copy import deepcopy

from app.profile_validation import (

    PROFILE_EDITABLE_FIELDS,

    ALLOWED_PROFILE_FIELDS,

    PROTECTED_PROFILE_FIELDS,

    get_default_profile_preferences,

    validate_profile_structure,

    validate_complete_profile,

    validate_profile_update_structure,

    merge_profile_updates,

)


def expect_error(function, *args):

    try:

        function(*args)

    except ValueError:

        return True

    raise AssertionError(
        f"Expected ValueError from {function.__name__}"
    )


def run_tests():

    passed = 0


    def check(condition, description):

        nonlocal passed

        assert condition, description

        passed += 1

        print(
            f"PASS {passed}: {description}"
        )


    print("\nCOMBINED PROFILE VALIDATION TESTS")

    print("=" * 65)


    # SECTION 1: Default preferences

    defaults = get_default_profile_preferences()


    expected_defaults = {

        "preferred_city": "",

        "diet": "",

        "allergens": [],

        "disliked_ingredients": [],

        "jain_only": False,

        "max_spice": 5,

        "preferred_budget": None,

        "min_rating": 0.0,

        "preferred_platform": "",

    }


    check(
        len(defaults) == 9,
        "Default profile contains nine fields"
    )


    check(
        defaults == expected_defaults,
        "All default values are correct"
    )


    check(
        set(defaults) == ALLOWED_PROFILE_FIELDS,
        "Default fields match allowed fields"
    )


    check(
        len(PROFILE_EDITABLE_FIELDS) == 9,
        "Editable field count verified"
    )


    check(
        not (
            ALLOWED_PROFILE_FIELDS
            & PROTECTED_PROFILE_FIELDS
        ),
        "Editable and protected fields are separate"
    )


    first = get_default_profile_preferences()

    second = get_default_profile_preferences()

    first["allergens"].append("peanut")


    check(
        second["allergens"] == [],
        "Default allergen lists are independent"
    )


    first["disliked_ingredients"].append(
        "mushroom"
    )


    check(
        second["disliked_ingredients"] == [],
        "Default disliked ingredient lists are independent"
    )


    check(
        first is not second,
        "Default dictionaries are independent"
    )


    # SECTION 2: Structure validation

    check(
        validate_profile_structure(defaults),
        "Valid profile structure accepted"
    )


    check(
        validate_profile_structure(defaults, True),
        "Complete profile structure accepted"
    )


    check(
        validate_profile_structure({}),
        "Empty optional structure accepted"
    )


    check(
        expect_error(
            validate_profile_structure,
            {},
            True
        ),
        "Incomplete required structure rejected"
    )


    invalid_structures = [

        None,

        [],

        "profile",

        123,

        True,

        (),

        {123: "value"},

        {None: "value"},

        {"unknown_field": "value"},

        {"user_id": "customer-id"},

    ]


    for value in invalid_structures:

        check(
            expect_error(
                validate_profile_structure,
                value
            ),
            f"Invalid structure rejected: {value!r}"
        )


    # SECTION 3: Complete profile validation

    normalized_defaults = (
        validate_complete_profile(defaults)
    )


    check(
        normalized_defaults == expected_defaults,
        "Default profile normalized correctly"
    )


    sample = {

        "preferred_city": "New Delhi",

        "diet": "vegetarian",

        "allergens": ["peanut"],

        "disliked_ingredients": ["mushroom"],

        "jain_only": False,

        "max_spice": 2,

        "preferred_budget": "Rs. 500",

        "min_rating": "4.5 stars",

        "preferred_platform": "SWIGGY",

    }


    original_sample = deepcopy(sample)

    result = validate_complete_profile(sample)


    expected_values = {

        "preferred_city": "Delhi",

        "diet": "veg",

        "allergens": ["peanut"],

        "disliked_ingredients": ["mushroom"],

        "jain_only": False,

        "max_spice": 2,

        "preferred_budget": 500.0,

        "min_rating": 4.5,

        "preferred_platform": "swiggy",

    }


    for field, expected in expected_values.items():

        check(
            result[field] == expected,
            f"Normalized field: {field}"
        )


    check(
        sample == original_sample,
        "Complete validation preserves original input"
    )


    check(
        type(result["preferred_budget"]) is float,
        "Budget output type verified"
    )


    check(
        type(result["min_rating"]) is float,
        "Rating output type verified"
    )


    check(
        type(result["jain_only"]) is bool,
        "Jain output type verified"
    )


    check(
        type(result["max_spice"]) is int,
        "Spice output type verified"
    )


    check(
        validate_complete_profile(result) == result,
        "Complete validation is idempotent"
    )


    # SECTION 4: Invalid individual fields

    invalid_field_cases = [

        ("preferred_city", "Hapur"),

        ("preferred_city", 123),

        ("diet", "invalid-diet"),

        ("diet", True),

        ("allergens", 123),

        ("allergens", {}),

        ("disliked_ingredients", 123),

        ("disliked_ingredients", {}),

        ("jain_only", "invalid"),

        ("jain_only", []),

        ("max_spice", -1),

        ("max_spice", 6),

        ("max_spice", True),

        ("preferred_budget", -100),

        ("preferred_budget", 0),

        ("preferred_budget", float("inf")),

        ("preferred_budget", True),

        ("min_rating", -1),

        ("min_rating", 6),

        ("min_rating", float("nan")),

        ("min_rating", True),

        ("preferred_platform", "unknown-app"),

        ("preferred_platform", 123),

    ]


    for field, value in invalid_field_cases:

        invalid_profile = (
            get_default_profile_preferences()
        )

        invalid_profile[field] = value


        check(
            expect_error(
                validate_complete_profile,
                invalid_profile
            ),
            f"Invalid {field} rejected: {value!r}"
        )


    # SECTION 5: Missing fields

    for field in PROFILE_EDITABLE_FIELDS:

        incomplete = (
            get_default_profile_preferences()
        )

        del incomplete[field]


        check(
            expect_error(
                validate_complete_profile,
                incomplete
            ),
            f"Missing field rejected: {field}"
        )


    # SECTION 6: Protected fields

    for field in sorted(PROTECTED_PROFILE_FIELDS):

        check(
            expect_error(
                validate_profile_update_structure,
                {field: "unauthorized"}
            ),
            f"Protected field rejected: {field}"
        )


    # SECTION 7: Partial updates

    existing = validate_complete_profile(sample)

    original_existing = deepcopy(existing)


    updates = {

        "preferred_budget": 750,

    }


    updated = merge_profile_updates(
        existing,
        updates
    )


    check(
        updated["preferred_budget"] == 750.0,
        "Partial budget update successful"
    )


    for field in PROFILE_EDITABLE_FIELDS:

        if field == "preferred_budget":

            continue


        check(
            updated[field] == existing[field],
            f"Unchanged field preserved: {field}"
        )


    check(
        existing == original_existing,
        "Existing profile was not modified"
    )


    check(
        updates == {"preferred_budget": 750},
        "Update input was not modified"
    )


    check(
        updated is not existing,
        "Merged profile is a separate dictionary"
    )


    check(
        expect_error(
            merge_profile_updates,
            existing,
            {}
        ),
        "Empty partial update rejected"
    )


    check(
        expect_error(
            merge_profile_updates,
            existing,
            {"unknown": "value"}
        ),
        "Unknown partial update rejected"
    )


    check(
        expect_error(
            merge_profile_updates,
            existing,
            {
                "preferred_budget": 600,
                "user_id": "other-customer"
            }
        ),
        "Mixed valid and protected update rejected"
    )


    check(
        expect_error(
            merge_profile_updates,
            existing,
            {
                "preferred_budget": 600,
                "min_rating": 10
            }
        ),
        "Mixed valid and invalid update rejected"
    )


    check(
        existing == original_existing,
        "Failed updates preserve existing preferences"
    )


    # SECTION 8: Jain compatibility

    jain_profile = merge_profile_updates(
        defaults,
        {"jain_only": True}
    )


    check(
        jain_profile["diet"] == "veg",
        "Jain mode automatically selects vegetarian diet"
    )


    check(
        jain_profile["jain_only"] is True,
        "Jain preference enabled"
    )


    check(
        expect_error(
            merge_profile_updates,
            defaults,
            {
                "diet": "nonveg",
                "jain_only": True
            }
        ),
        "Nonvegetarian Jain profile rejected"
    )


    check(
        expect_error(
            merge_profile_updates,
            defaults,
            {
                "diet": "egg",
                "jain_only": True
            }
        ),
        "Egg Jain profile rejected"
    )


    check(
        expect_error(
            merge_profile_updates,
            jain_profile,
            {"diet": "nonveg"}
        ),
        "Incompatible partial diet update rejected"
    )


    disabled_jain = merge_profile_updates(
        jain_profile,
        {"jain_only": False}
    )


    check(
        disabled_jain["jain_only"] is False,
        "Jain preference disabled"
    )


    check(
        disabled_jain["diet"] == "veg",
        "Vegetarian diet preserved after disabling Jain"
    )


    nonveg_profile = merge_profile_updates(
        jain_profile,
        {
            "jain_only": False,
            "diet": "nonveg"
        }
    )


    check(
        nonveg_profile["diet"] == "nonveg",
        "Explicit compatible diet change accepted"
    )


    check(
        nonveg_profile["jain_only"] is False,
        "Jain disabled during nonvegetarian update"
    )


    # SECTION 9: Clearing preferences

    cleared = merge_profile_updates(
        existing,
        {

            "preferred_city": "",

            "allergens": [],

            "disliked_ingredients": [],

            "preferred_budget": None,

            "min_rating": None,

            "preferred_platform": None,

        }
    )


    check(
        cleared["preferred_city"] == "",
        "City preference cleared"
    )


    check(
        cleared["allergens"] == [],
        "Allergen preference explicitly cleared"
    )


    check(
        cleared["disliked_ingredients"] == [],
        "Disliked ingredients cleared"
    )


    check(
        cleared["preferred_budget"] is None,
        "Budget preference cleared"
    )


    check(
        cleared["min_rating"] == 0.0,
        "Rating preference reset"
    )


    check(
        cleared["preferred_platform"] == "",
        "Platform preference cleared"
    )


    check(
        cleared["diet"] == existing["diet"],
        "Unchanged diet preserved during clearing"
    )


    check(
        cleared["max_spice"] == existing["max_spice"],
        "Unchanged spice preference preserved"
    )


    # SECTION 10: Final consistency

    check(
        validate_profile_update_structure(
            {"preferred_budget": 500}
        ),
        "Valid partial structure accepted"
    )


    check(
        expect_error(
            validate_profile_structure,
            defaults,
            "yes"
        ),
        "Invalid validation mode rejected"
    )


    check(
        expect_error(
            merge_profile_updates,
            {},
            {"preferred_budget": 500}
        ),
        "Invalid existing profile rejected"
    )


    check(
        set(result) == ALLOWED_PROFILE_FIELDS,
        "Normalized output contains only allowed fields"
    )


    check(
        defaults == expected_defaults,
        "Original default profile remains unchanged"
    )


    assert passed == 120, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} COMBINED PROFILE VALIDATION TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()
    