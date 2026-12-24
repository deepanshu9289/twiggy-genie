from app.address_validation import (
    validate_address_structure,
    validate_complete_address,
    validate_address_with_delivery_support
)


# Create reusable demonstration address

def create_sample_address():

    return {

        "label": "Ghar",

        "recipient_name": "  Rahul   Kumar  ",

        "phone": "98765 43210",

        "address_line1": "  Flat   203, Tower A  ",

        "address_line2": "Green Park Colony",

        "landmark": "Near City Hospital",

        "city": "New Delhi",

        "state": "DL",

        "postal_code": " 110001 ",

        "latitude": "28.6139",

        "longitude": "77.2090"

    }


# Helper function for invalid address testing

def expect_value_error(function, address):

    try:

        function(address)

    except ValueError:

        return True


    raise AssertionError(
        "Invalid address was accepted."
    )


# Run combined address validation tests

def run_tests():

    passed = 0


    # Test 1: Valid address structure

    address = create_sample_address()

    assert validate_address_structure(address) is True

    passed += 1

    print("PASS 1: Valid address structure")


    # Test 2: Complete address normalization

    result = validate_complete_address(
        create_sample_address()
    )

    assert result == {

        "label": "Home",
        "recipient_name": "Rahul Kumar",
        "phone": "+919876543210",
        "address_line1": "Flat 203, Tower A",
        "address_line2": "Green Park Colony",
        "landmark": "Near City Hospital",
        "city": "Delhi",
        "state": "Delhi",
        "postal_code": "110001",
        "latitude": 28.6139,
        "longitude": 77.209

    }

    passed += 1

    print("PASS 2: Complete address normalization")


    # Test 3: Optional address line omitted

    address = create_sample_address()

    del address["address_line2"]

    result = validate_complete_address(address)

    assert result["address_line2"] == ""

    passed += 1

    print("PASS 3: Optional address line omitted")


    # Test 4: Landmark omitted

    address = create_sample_address()

    del address["landmark"]

    result = validate_complete_address(address)

    assert result["landmark"] == ""

    passed += 1

    print("PASS 4: Landmark omitted")


    # Test 5: Both optional fields omitted

    address = create_sample_address()

    del address["address_line2"]

    del address["landmark"]

    result = validate_complete_address(address)

    assert result["address_line2"] == ""

    assert result["landmark"] == ""

    passed += 1

    print("PASS 5: Both optional fields omitted")


    # Test 6: Optional fields contain None

    address = create_sample_address()

    address["address_line2"] = None

    address["landmark"] = None

    result = validate_complete_address(address)

    assert result["address_line2"] == ""

    assert result["landmark"] == ""

    passed += 1

    print("PASS 6: Optional None values")


    # Test 7: Supported delivery city

    result = validate_address_with_delivery_support(
        create_sample_address()
    )

    assert result["valid"] is True

    assert result["city_state_verified"] is True

    assert result["delivery_support"]["supported"] is True

    passed += 1

    print("PASS 7: Supported delivery city")


    # Test 8: Unsupported delivery city

    address = create_sample_address()

    address["city"] = "Hapur"

    address["state"] = "UP"

    address["postal_code"] = "245101"

    address["latitude"] = 28.7306

    address["longitude"] = 77.7759

    result = validate_address_with_delivery_support(
        address
    )

    assert result["valid"] is True

    assert result["address"]["city"] == "Hapur"

    assert result["delivery_support"]["supported"] is False

    passed += 1

    print("PASS 8: Unsupported delivery city")


    # Test 9: Unknown city-state relationship

    address = create_sample_address()

    address["city"] = "Aligarh"

    address["state"] = "UP"

    address["postal_code"] = "202001"

    address["latitude"] = 27.8974

    address["longitude"] = 78.0880

    result = validate_address_with_delivery_support(
        address
    )

    assert result["valid"] is True

    assert result["city_state_verified"] is False

    assert result["delivery_support"]["supported"] is False

    passed += 1

    print("PASS 9: Unknown city-state relationship")


    # Test 10: Normalization consistency

    result = validate_complete_address(
        create_sample_address()
    )

    assert result == validate_complete_address(result)

    passed += 1

    print("PASS 10: Normalization consistency")


    # Test 11: Original input remains unchanged

    address = create_sample_address()

    original_address = address.copy()

    validate_complete_address(address)

    assert address == original_address

    passed += 1

    print("PASS 11: Original input unchanged")


    # Test 12: Correct output data types

    result = validate_complete_address(
        create_sample_address()
    )

    assert len(result) == 11

    assert type(result["latitude"]) is float

    assert type(result["longitude"]) is float

    assert isinstance(result["phone"], str)

    assert isinstance(result["postal_code"], str)

    passed += 1

    print("PASS 12: Correct output data types")


    # Test 13: Missing required fields

    required_fields = [

        "label",
        "recipient_name",
        "phone",
        "address_line1",
        "city",
        "state",
        "postal_code",
        "latitude",
        "longitude"

    ]

    for field in required_fields:

        address = create_sample_address()

        del address[field]

        assert expect_value_error(
            validate_complete_address,
            address
        )

    passed += 1

    print("PASS 13: All missing required fields rejected")


    # Test 14: Unauthorized database fields

    unauthorized_fields = {

        "id": "invalid-id",
        "user_id": "another-user",
        "is_default": True,
        "created_at": "2026-01-01",
        "updated_at": "2026-01-01"

    }

    for field, value in unauthorized_fields.items():

        address = create_sample_address()

        address[field] = value

        assert expect_value_error(
            validate_complete_address,
            address
        )

    passed += 1

    print("PASS 14: Unauthorized fields rejected")


    # Test 15: Unknown address field

    address = create_sample_address()

    address["unknown_field"] = "invalid"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 15: Unknown address field rejected")


    # Test 16: Invalid request data types

    invalid_addresses = [

        None,
        True,
        123,
        "Delhi",
        [],
        ()

    ]

    for address in invalid_addresses:

        assert expect_value_error(
            validate_complete_address,
            address
        )

    passed += 1

    print("PASS 16: Invalid request types rejected")


    # Test 17: Empty address dictionary

    assert expect_value_error(
        validate_complete_address,
        {}
    )

    passed += 1

    print("PASS 17: Empty address rejected")


    # Test 18: Non-string field name

    address = create_sample_address()

    address[123] = "invalid"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 18: Invalid field name rejected")


    # Test 19: Invalid address label

    address = create_sample_address()

    address["label"] = "12345"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 19: Invalid address label rejected")


    # Test 20: Invalid recipient name

    address = create_sample_address()

    address["recipient_name"] = "Rahul123"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 20: Invalid recipient name rejected")


    # Test 21: Invalid mobile number

    address = create_sample_address()

    address["phone"] = "12345"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 21: Invalid mobile number rejected")


    # Test 22: Invalid mandatory address line

    address = create_sample_address()

    address["address_line1"] = ""

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 22: Invalid primary address rejected")


    # Test 23: Invalid secondary address line

    address = create_sample_address()

    address["address_line2"] = 12345

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 23: Invalid secondary address rejected")


    # Test 24: Invalid landmark

    address = create_sample_address()

    address["landmark"] = "@@@"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 24: Invalid landmark rejected")


    # Test 25: Invalid city

    address = create_sample_address()

    address["city"] = "12345"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 25: Invalid city rejected")


    # Test 26: Invalid state

    address = create_sample_address()

    address["state"] = "Invalid State"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 26: Invalid state rejected")


    # Test 27: Incompatible city and state

    address = create_sample_address()

    address["city"] = "Mumbai"

    address["state"] = "UP"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 27: Incompatible city-state rejected")


    # Test 28: Invalid PIN code

    address = create_sample_address()

    address["postal_code"] = "012345"

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 28: Invalid PIN code rejected")


    # Test 29: Invalid latitude

    address = create_sample_address()

    address["latitude"] = 100

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 29: Invalid latitude rejected")


    # Test 30: Invalid longitude

    address = create_sample_address()

    address["longitude"] = 200

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 30: Invalid longitude rejected")


    # Test 31: Non-finite coordinates

    for value in [

        float("nan"),
        float("inf"),
        float("-inf")

    ]:

        address = create_sample_address()

        address["latitude"] = value

        assert expect_value_error(
            validate_complete_address,
            address
        )

    passed += 1

    print("PASS 31: Non-finite coordinates rejected")


    # Test 32: Boolean coordinates

    address = create_sample_address()

    address["latitude"] = True

    assert expect_value_error(
        validate_complete_address,
        address
    )

    passed += 1

    print("PASS 32: Boolean coordinates rejected")


    # Verify total test groups

    assert passed == 32


    # Display final test result

    print("\n" + "=" * 55)

    print(
        f"ALL {passed} COMPLETE ADDRESS "
        "VALIDATION TESTS PASSED"
    )

    print("=" * 55)


# Run tests directly

if __name__ == "__main__":

    run_tests()