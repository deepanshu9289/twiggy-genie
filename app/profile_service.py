from app.address_service import (
    get_default_address_row,
    serialize_address,
    enrich_address_with_delivery_support,
)

from app.address_validation import (
    SUPPORTED_DELIVERY_CITIES,
)

import json

import sqlite3

from uuid import UUID

from app.transaction_manager import (
    database_transaction,
)

from app.profile_validation import (
    PROFILE_EDITABLE_FIELDS,
    get_default_profile_preferences,
    validate_complete_profile,
    validate_profile_update_structure,
    merge_profile_updates,
)

PROFILE_DATABASE_FIELDS = (

    "user_id",

    "preferred_city",

    "diet",

    "allergens",

    "disliked_ingredients",

    "jain_only",

    "max_spice",

    "preferred_budget",

    "min_rating",

    "preferred_platform",

    "created_at",

    "updated_at",

)


PROFILE_SELECT_COLUMNS = ", ".join(
    PROFILE_DATABASE_FIELDS
)

class ProfileServiceError(Exception):

    pass


class InvalidProfileCustomerError(ProfileServiceError):

    pass


class ProfileCustomerNotFoundError(ProfileServiceError):

    pass


class InactiveProfileCustomerError(ProfileServiceError):

    pass


class CustomerProfileNotFoundError(ProfileServiceError):

    pass


class ProfileDatabaseError(ProfileServiceError):

    pass


class ProfileDataIntegrityError(ProfileServiceError):

    pass

def normalize_profile_user_id(user_id):
    """
    Validate and normalize a customer UUID.
    """

    if not isinstance(user_id, str):

        raise InvalidProfileCustomerError(
            "Customer ID must be a string."
        )


    if not user_id.isprintable():

        raise InvalidProfileCustomerError(
            "Customer ID contains invalid characters."
        )


    normalized_user_id = user_id.strip().lower()


    if not normalized_user_id:

        raise InvalidProfileCustomerError(
            "Customer ID cannot be empty."
        )


    try:

        parsed_uuid = UUID(
            normalized_user_id
        )

    except ValueError as error:

        raise InvalidProfileCustomerError(
            "Invalid customer ID."
        ) from error


    if str(parsed_uuid) != normalized_user_id:

        raise InvalidProfileCustomerError(
            "Invalid customer ID format."
        )


    return normalized_user_id

def ensure_active_profile_customer(conn, user_id):
    """
    Verify that the customer exists and is active.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )


    customer = conn.execute(

        """
        SELECT id, is_active

        FROM users

        WHERE id = ?
        """,

        (normalized_user_id,)

    ).fetchone()


    if customer is None:

        raise ProfileCustomerNotFoundError(
            "Customer account not found."
        )


    if customer["is_active"] != 1:

        raise InactiveProfileCustomerError(
            "Customer account is inactive."
        )


    return normalized_user_id

def get_customer_profile_row(conn, user_id):
    """
    Retrieve the profile database row belonging
    to an active customer.

    Return None if the profile does not exist.
    """

    normalized_user_id = ensure_active_profile_customer(
        conn,
        user_id
    )


    row = conn.execute(

        f"""
        SELECT {PROFILE_SELECT_COLUMNS}

        FROM customer_profiles

        WHERE user_id = ?
        """,

        (normalized_user_id,)

    ).fetchone()


    return row

def deserialize_profile_list(value, field_name):
    """
    Safely decode a stored JSON list.

    Invalid stored values must not silently become
    empty lists, especially for customer allergies.
    """

    if not isinstance(value, str):

        raise ProfileDataIntegrityError(
            f"Invalid stored value for {field_name}."
        )


    try:

        decoded_value = json.loads(
            value
        )

    except (ValueError, RecursionError) as error:

        raise ProfileDataIntegrityError(
            f"Invalid stored JSON for {field_name}."
        ) from error


    if not isinstance(decoded_value, list):

        raise ProfileDataIntegrityError(
            f"Stored {field_name} must be a list."
        )


    if any(
        not isinstance(item, str)
        for item in decoded_value
    ):

        raise ProfileDataIntegrityError(
            f"Stored {field_name} contains invalid items."
        )


    return decoded_value

def serialize_customer_profile(row):
    """
    Convert a SQLite profile row into a validated
    customer profile dictionary.
    """

    if row is None:

        raise CustomerProfileNotFoundError(
            "Customer profile not found."
        )


    try:

        profile = {

            field: row[field]

            for field in PROFILE_DATABASE_FIELDS

        }

    except (KeyError, IndexError, TypeError) as error:

        raise ProfileDataIntegrityError(
            "Customer profile record is incomplete."
        ) from error


    # Validate the stored customer identifier

    try:

        normalized_user_id = normalize_profile_user_id(
            profile["user_id"]
        )

    except InvalidProfileCustomerError as error:

        raise ProfileDataIntegrityError(
            "Invalid stored customer ID."
        ) from error


    if normalized_user_id != profile["user_id"]:

        raise ProfileDataIntegrityError(
            "Stored customer ID is not canonical."
        )


    # Decode JSON preference fields

    profile["allergens"] = deserialize_profile_list(

        profile["allergens"],

        "allergens"

    )


    profile["disliked_ingredients"] = (
        deserialize_profile_list(

            profile["disliked_ingredients"],

            "disliked_ingredients"

        )
    )


    # Validate stored Jain preference

    if (

        type(profile["jain_only"]) is not int

        or profile["jain_only"] not in (0, 1)

    ):

        raise ProfileDataIntegrityError(
            "Invalid stored Jain preference."
        )


    profile["jain_only"] = bool(
        profile["jain_only"]
    )


    # Validate stored spice preference

    if (

        type(profile["max_spice"]) is not int

        or not 0 <= profile["max_spice"] <= 5

    ):

        raise ProfileDataIntegrityError(
            "Invalid stored spice preference."
        )


    # Validate stored budget type

    if (

        profile["preferred_budget"] is not None

        and type(profile["preferred_budget"])
        not in (int, float)

    ):

        raise ProfileDataIntegrityError(
            "Invalid stored budget type."
        )


    # Validate stored rating type

    if type(profile["min_rating"]) not in (int, float):

        raise ProfileDataIntegrityError(
            "Invalid stored rating type."
        )


    # Extract editable preferences

    preferences = {

        field: profile[field]

        for field in PROFILE_EDITABLE_FIELDS

    }


    # Validate stored preferences

    try:

        normalized_preferences = (
            validate_complete_profile(
                preferences
            )
        )

    except ValueError as error:

        raise ProfileDataIntegrityError(
            "Stored customer preferences are invalid."
        ) from error


    # Reject inconsistent or noncanonical stored data

    if normalized_preferences != preferences:

        raise ProfileDataIntegrityError(
            "Stored customer preferences are inconsistent."
        )


    # Validate timestamp fields

    for field in ("created_at", "updated_at"):

        if (

            not isinstance(profile[field], str)

            or not profile[field].strip()

        ):

            raise ProfileDataIntegrityError(
                f"Invalid stored {field}."
            )


    # Apply normalized preference values

    profile.update(
        normalized_preferences
    )


    return profile

def extract_profile_preferences(profile):
    """
    Extract and validate the nine editable fields
    from a serialized customer profile.
    """

    if not isinstance(profile, dict):

        raise ProfileDataIntegrityError(
            "Customer profile must be a dictionary."
        )


    try:

        preferences = {

            field: profile[field]

            for field in PROFILE_EDITABLE_FIELDS

        }

    except KeyError as error:

        raise ProfileDataIntegrityError(
            "Customer profile preferences are incomplete."
        ) from error


    try:

        return validate_complete_profile(
            preferences
        )

    except ValueError as error:

        raise ProfileDataIntegrityError(
            "Customer profile preferences are invalid."
        ) from error

def ensure_customer_profile_row(conn, user_id):
    """
    Retrieve an existing customer profile or create
    a default profile if one does not exist.

    The caller must manage the database transaction.
    """

    normalized_user_id = ensure_active_profile_customer(
        conn,
        user_id
    )


    # Check whether a profile already exists

    existing_row = get_customer_profile_row(
        conn,
        normalized_user_id
    )


    if existing_row is not None:

        return existing_row


    # Generate and validate default preferences

    defaults = validate_complete_profile(
        get_default_profile_preferences()
    )


    # Insert a new default customer profile

    conn.execute(

        """
        INSERT INTO customer_profiles (

            user_id,

            preferred_city,

            diet,

            allergens,

            disliked_ingredients,

            jain_only,

            max_spice,

            preferred_budget,

            min_rating,

            preferred_platform

        )

        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(user_id) DO NOTHING
        """,

        (

            normalized_user_id,

            defaults["preferred_city"],

            defaults["diet"],

            json.dumps(defaults["allergens"]),

            json.dumps(
                defaults["disliked_ingredients"]
            ),

            int(defaults["jain_only"]),

            defaults["max_spice"],

            defaults["preferred_budget"],

            defaults["min_rating"],

            defaults["preferred_platform"],

        )

    )


    # Retrieve the initialized profile

    row = get_customer_profile_row(
        conn,
        normalized_user_id
    )


    if row is None:

        raise ProfileDatabaseError(
            "Unable to initialize customer profile."
        )


    return row

def ensure_customer_profile(user_id):
    """
    Safely initialize and return a customer profile.

    Existing customer preferences are preserved.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )


    try:

        with database_transaction(write=True) as conn:

            row = ensure_customer_profile_row(
                conn,
                normalized_user_id
            )


            profile = serialize_customer_profile(
                row
            )


            return profile


    except sqlite3.Error as error:

        raise ProfileDatabaseError(
            "Unable to initialize customer profile."
        ) from error

def get_customer_profile(user_id):
    """
    Retrieve an active customer's saved profile.

    Automatically initialize a default profile
    if one does not exist.

    Existing profiles are retrieved using a
    read transaction.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )


    try:

        with database_transaction(write=False) as conn:

            row = get_customer_profile_row(
                conn,
                normalized_user_id
            )


            if row is not None:

                return serialize_customer_profile(
                    row
                )


        # The read transaction has finished.
        # Initialize the missing profile separately.

        return ensure_customer_profile(
            normalized_user_id
        )


    except sqlite3.Error as error:

        raise ProfileDatabaseError(
            "Unable to retrieve customer profile."
        ) from error

def write_customer_profile_preferences(
    conn,
    user_id,
    preferences
):
    """
    Write a complete set of validated preferences.

    The caller must manage the write transaction.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )

    normalized_preferences = validate_complete_profile(
        preferences
    )

    existing_row = ensure_customer_profile_row(
        conn,
        normalized_user_id
    )

    existing_profile = serialize_customer_profile(
        existing_row
    )

    existing_preferences = extract_profile_preferences(
        existing_profile
    )

    # Avoid unnecessary database updates

    if existing_preferences == normalized_preferences:

        return existing_profile

    # Update all nine editable preference fields

    cursor = conn.execute(

        """
        UPDATE customer_profiles

        SET preferred_city = ?,
            diet = ?,
            allergens = ?,
            disliked_ingredients = ?,
            jain_only = ?,
            max_spice = ?,
            preferred_budget = ?,
            min_rating = ?,
            preferred_platform = ?,
            updated_at = CURRENT_TIMESTAMP

        WHERE user_id = ?
        """,

        (
            normalized_preferences["preferred_city"],

            normalized_preferences["diet"],

            json.dumps(
                normalized_preferences["allergens"]
            ),

            json.dumps(
                normalized_preferences[
                    "disliked_ingredients"
                ]
            ),

            int(
                normalized_preferences["jain_only"]
            ),

            normalized_preferences["max_spice"],

            normalized_preferences["preferred_budget"],

            normalized_preferences["min_rating"],

            normalized_preferences["preferred_platform"],

            normalized_user_id,
        )

    )

    if cursor.rowcount != 1:

        raise ProfileDatabaseError(
            "Unable to update customer profile."
        )

    # Retrieve the updated database record

    updated_row = get_customer_profile_row(
        conn,
        normalized_user_id
    )

    updated_profile = serialize_customer_profile(
        updated_row
    )

    # Verify that the saved preferences are correct

    if (
        extract_profile_preferences(updated_profile)
        != normalized_preferences
    ):

        raise ProfileDataIntegrityError(
            "Updated customer preferences do not match."
        )

    return updated_profile

def update_customer_profile(user_id, preferences):
    """
    Completely replace an active customer's
    nine editable profile preferences.

    Missing or protected fields are rejected.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )

    normalized_preferences = validate_complete_profile(
        preferences
    )

    try:

        with database_transaction(write=True) as conn:

            return write_customer_profile_preferences(
                conn,
                normalized_user_id,
                normalized_preferences
            )

    except sqlite3.Error as error:

        raise ProfileDatabaseError(
            "Unable to update customer profile."
        ) from error

def update_customer_profile_partial(user_id, updates):
    """
    Update selected customer preferences while
    preserving all unsubmitted preferences.

    Reading, merging and writing occur inside
    the same database write transaction.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )


    validate_profile_update_structure(
        updates
    )


    try:

        with database_transaction(write=True) as conn:

            # Retrieve or initialize customer profile

            existing_row = ensure_customer_profile_row(
                conn,
                normalized_user_id
            )


            # Validate existing database record

            existing_profile = serialize_customer_profile(
                existing_row
            )


            # Extract editable preferences

            existing_preferences = extract_profile_preferences(
                existing_profile
            )


            # Merge and validate preferences

            merged_preferences = merge_profile_updates(
                existing_preferences,
                updates
            )


            # Save the merged preferences

            return write_customer_profile_preferences(
                conn,
                normalized_user_id,
                merged_preferences
            )


    except sqlite3.Error as error:

        raise ProfileDatabaseError(
            "Unable to partially update customer profile."
        ) from error


class ProfileResetConfirmationError(ProfileServiceError):
    """
    Raised when a customer profile reset
    has not been explicitly confirmed.
    """

    pass


def reset_customer_profile(user_id, confirm=False):
    """
    Restore all nine customer preferences
    to their original default values.

    Explicit confirmation is required.

    Customer identity, account information,
    delivery addresses and creation timestamp
    are preserved.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )


    # Require explicit Boolean confirmation

    if confirm is not True:

        raise ProfileResetConfirmationError(
            "Explicit confirmation is required "
            "to reset customer preferences."
        )


    # Generate fresh default preferences

    default_preferences = get_default_profile_preferences()


    # Reuse the transaction-safe complete update service

    return update_customer_profile(
        normalized_user_id,
        default_preferences
    )


def resolve_customer_context_city(profile, default_address):
    """
    Resolve the effective city for customer context.

    Default delivery address takes priority over
    the customer's preferred city.
    """

    if default_address is not None:

        effective_city = default_address["city"]

        city_source = "default_address"

    elif profile["preferred_city"]:

        effective_city = profile["preferred_city"]

        city_source = "preferred_city"

    else:

        effective_city = ""

        city_source = "none"


    delivery_city_supported = (
        effective_city in SUPPORTED_DELIVERY_CITIES
    )


    return {

        "effective_city": effective_city,

        "city_source": city_source,

        "delivery_city_supported": delivery_city_supported,

        "requires_city": not bool(effective_city),

    }

def build_customer_context(profile, default_address):
    """
    Combine customer preferences and the default
    delivery address into a unified context.
    """

    user_id = profile["user_id"]


    # Prevent accidental cross-customer data combination

    if default_address is not None:

        if default_address["user_id"] != user_id:

            raise ProfileDataIntegrityError(
                "Default address belongs to another customer."
            )


    city_context = resolve_customer_context_city(
        profile,
        default_address
    )


    has_default_address = (
        default_address is not None
    )


    eta_available = (

        has_default_address

        and city_context["delivery_city_supported"]

        and default_address.get("latitude") is not None

        and default_address.get("longitude") is not None

    )


    return {

        "user_id": user_id,

        "profile": profile,

        "default_address": default_address,

        "has_default_address": has_default_address,

        "effective_city": city_context["effective_city"],

        "city_source": city_context["city_source"],

        "delivery_city_supported": (
            city_context["delivery_city_supported"]
        ),

        "requires_city": city_context["requires_city"],

        "requires_address": not has_default_address,

        "eta_available": eta_available,

    }

def read_customer_context(conn, user_id, profile_row):
    """
    Read profile and default address using
    the same database transaction.
    """

    normalized_user_id = ensure_active_profile_customer(
        conn,
        user_id
    )


    profile = serialize_customer_profile(
        profile_row
    )


    if profile["user_id"] != normalized_user_id:

        raise ProfileDataIntegrityError(
            "Profile belongs to another customer."
        )


    address_row = get_default_address_row(
        conn,
        normalized_user_id
    )


    default_address = None


    if address_row is not None:

        default_address = serialize_address(
            address_row
        )

        default_address = enrich_address_with_delivery_support(
            default_address
        )


    return build_customer_context(
        profile,
        default_address
    )

def get_customer_profile_with_address(user_id):
    """
    Retrieve the customer's profile and default
    delivery address as a unified context.

    Automatically initialize a missing profile.

    Existing profiles use a read transaction.
    Missing profiles use a write transaction.
    """

    normalized_user_id = normalize_profile_user_id(
        user_id
    )


    try:

        # Read existing customer context

        with database_transaction(write=False) as conn:

            profile_row = get_customer_profile_row(
                conn,
                normalized_user_id
            )


            if profile_row is not None:

                return read_customer_context(
                    conn,
                    normalized_user_id,
                    profile_row
                )


        # Initialize missing profile after
        # the read transaction has closed

        with database_transaction(write=True) as conn:

            profile_row = ensure_customer_profile_row(
                conn,
                normalized_user_id
            )


            return read_customer_context(
                conn,
                normalized_user_id,
                profile_row
            )


    except sqlite3.Error as error:

        raise ProfileDatabaseError(
            "Unable to retrieve customer context."
        ) from error

