from app.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token
)


password = "Twiggy@123"


# Test 1: Password hashing
hashed = hash_password(password)

assert hashed != password

print("Test 1: Password hashing - PASSED")


# Test 2: Correct password
assert verify_password(password, hashed)

print("Test 2: Correct password - PASSED")


# Test 3: Incorrect password
assert not verify_password("WrongPassword", hashed)

print("Test 3: Incorrect password - PASSED")


# Test 4: Random password salts
second_hash = hash_password(password)

assert hashed != second_hash

print("Test 4: Random password salts - PASSED")


# Test 5: JWT generation
token = create_access_token("TEST_USER_001")

assert isinstance(token, str)
assert len(token.split(".")) == 3

print("Test 5: JWT generation - PASSED")


# Test 6: JWT decoding
payload = decode_access_token(token)

assert payload is not None
assert payload["sub"] == "TEST_USER_001"
assert payload["type"] == "access"

print("Test 6: JWT decoding - PASSED")


# Test 7: Invalid JWT
assert decode_access_token("invalid.token") is None

print("Test 7: Invalid JWT rejection - PASSED")


print("\nALL 7 SECURITY TESTS PASSED")