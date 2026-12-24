import sqlite3

from uuid import UUID, uuid4

from app.database import get_connection
from app.transaction_manager import database_transaction

from app.address_validation import (
    validate_complete_address,
    check_delivery_city_support,
    validate_address_update_structure,
    merge_address_updates
)

# Customer address database fields

ADDRESS_DATABASE_FIELDS = (

    "id",
    "user_id",
    "label",
    "recipient_name",
    "phone",
    "address_line1",
    "address_line2",
    "landmark",
    "city",
    "state",
    "postal_code",
    "latitude",
    "longitude",
    "is_default",
    "created_at",
    "updated_at"

)


# Customer editable address fields

ADDRESS_EDITABLE_FIELDS = (

    "label",
    "recipient_name",
    "phone",
    "address_line1",
    "address_line2",
    "landmark",
    "city",
    "state",
    "postal_code",
    "latitude",
    "longitude"

)


# SQL address selection fields

ADDRESS_SELECT_COLUMNS = ", ".join(
    ADDRESS_DATABASE_FIELDS
)

# Base address service exception

class AddressServiceError(Exception):

    pass


# Customer account does not exist

class CustomerNotFoundError(AddressServiceError):

    pass


# Customer account is inactive

class InactiveCustomerError(AddressServiceError):

    pass


# Address does not exist or is not owned by customer

class AddressNotFoundError(AddressServiceError):

    pass


# Address database operation failed

class AddressDatabaseError(AddressServiceError):

    pass

# Validate and normalize UUID identifiers

def normalize_uuid(value, field_name):

    # Validate input data type

    if not isinstance(value, str):

        raise ValueError(
            f"{field_name} must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in value
    ):

        raise ValueError(
            f"{field_name} contains invalid characters."
        )


    # Remove surrounding whitespace

    value = value.strip()


    # Reject empty identifiers

    if not value:

        raise ValueError(
            f"{field_name} is required."
        )


    # Validate UUID format

    try:

        normalized_value = str(UUID(value))

    except (ValueError, TypeError, AttributeError):

        raise ValueError(
            f"{field_name} must be a valid UUID."
        )


    # Reject non-standard UUID representations

    if value.lower() != normalized_value:

        raise ValueError(
            f"{field_name} must use standard UUID format."
        )


    # Return normalized identifier

    return normalized_value

# Validate customer identifier

def normalize_user_id(user_id):

    return normalize_uuid(

        value=user_id,

        field_name="Customer ID"

    )


# Validate address identifier

def normalize_address_id(address_id):

    return normalize_uuid(

        value=address_id,

        field_name="Address ID"

    )

# Generate unique customer address identifier

def generate_address_id():

    return str(uuid4())

# Verify that a customer exists and is active

def ensure_active_customer(conn, user_id):

    # Validate customer identifier

    normalized_user_id = normalize_user_id(
        user_id
    )


    # Retrieve customer account status

    customer = conn.execute(

        """
        SELECT id, is_active
        FROM users
        WHERE id = ?
        """,

        (normalized_user_id,)

    ).fetchone()


    # Reject nonexistent customers

    if customer is None:

        raise CustomerNotFoundError(
            "Customer account not found."
        )


    # Reject inactive customers

    if customer["is_active"] != 1:

        raise InactiveCustomerError(
            "Customer account is inactive."
        )


    # Return verified customer identifier

    return normalized_user_id

# Retrieve an address belonging to a specific customer

def get_owned_address_row(
    conn,
    user_id,
    address_id
):

    # Validate customer account

    normalized_user_id = ensure_active_customer(

        conn,

        user_id

    )


    # Validate address identifier

    normalized_address_id = normalize_address_id(
        address_id
    )


    # Retrieve only the customer's own address

    address = conn.execute(

        f"""
        SELECT {ADDRESS_SELECT_COLUMNS}
        FROM customer_addresses
        WHERE id = ?
        AND user_id = ?
        """,

        (
            normalized_address_id,
            normalized_user_id
        )

    ).fetchone()


    # Reject missing or unauthorized addresses

    if address is None:

        raise AddressNotFoundError(
            "Address not found."
        )


    # Return database address row

    return address

# Convert database address row into a response dictionary

def serialize_address(row):

    # Reject missing database rows

    if row is None:

        raise AddressNotFoundError(
            "Address not found."
        )


    # Convert database row into dictionary

    address = {

        field: row[field]

        for field in ADDRESS_DATABASE_FIELDS

    }


    # Convert SQLite default flag into Boolean

    address["is_default"] = bool(
        address["is_default"]
    )


    # Ensure coordinate values are floats

    address["latitude"] = float(
        address["latitude"]
    )

    address["longitude"] = float(
        address["longitude"]
    )


    # Return serialized address

    return address

# Add delivery support information to an address

def enrich_address_with_delivery_support(address):

    # Create a copy of the address

    result = dict(address)


    # Check supported delivery city

    delivery_support = check_delivery_city_support(

        result["city"],

        result["state"]

    )


    # Attach delivery support metadata

    result["delivery_support"] = delivery_support


    # Return enriched address

    return result

# Create and save a new customer delivery address

# Create a new delivery address

def add_address(user_id, address):

    normalized_user_id = normalize_user_id(user_id)

    normalized_address = validate_complete_address(
        address
    )

    address_id = generate_address_id()

    conn = get_connection()

    try:

        conn.execute("BEGIN IMMEDIATE")


        # Verify active customer

        ensure_active_customer(
            conn,
            normalized_user_id
        )


        # Insert new delivery address

        conn.execute(
            """
            INSERT INTO customer_addresses (
                id,
                user_id,
                label,
                recipient_name,
                phone,
                address_line1,
                address_line2,
                landmark,
                city,
                state,
                postal_code,
                latitude,
                longitude,
                is_default
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                address_id,
                normalized_user_id,
                normalized_address["label"],
                normalized_address["recipient_name"],
                normalized_address["phone"],
                normalized_address["address_line1"],
                normalized_address["address_line2"],
                normalized_address["landmark"],
                normalized_address["city"],
                normalized_address["state"],
                normalized_address["postal_code"],
                normalized_address["latitude"],
                normalized_address["longitude"],
                0
            )
        )


        # Automatically ensure a default address

        ensure_default_address(
            conn,
            normalized_user_id
        )


        # Retrieve the newly created address

        row = get_owned_address_row(
            conn,
            normalized_user_id,
            address_id
        )


        # Convert database row into dictionary

        created_address = serialize_address(row)


        # Include delivery support information

        result = enrich_address_with_delivery_support(
            created_address
        )


        # Commit complete transaction

        conn.commit()

        return result


    except sqlite3.Error as error:

        conn.rollback()

        raise AddressDatabaseError(
            "Unable to create delivery address."
        ) from error


    except Exception:

        conn.rollback()

        raise


    finally:

        conn.close()


# Retrieve all saved addresses belonging to a customer

def get_addresses(user_id):

    # Validate customer identifier

    normalized_user_id = normalize_user_id(
        user_id
    )


    # Open database connection

    conn = get_connection()


    try:

        # Start consistent database read transaction

        conn.execute("BEGIN")


        # Verify customer account

        ensure_active_customer(
            conn,
            normalized_user_id
        )


        # Retrieve only customer-owned addresses

        rows = conn.execute(

            f"""
            SELECT {ADDRESS_SELECT_COLUMNS}
            FROM customer_addresses
            WHERE user_id = ?
            ORDER BY
                is_default DESC,
                created_at DESC,
                id ASC
            """,

            (normalized_user_id,)

        ).fetchall()


        # Create address response list

        addresses = []


        # Process every saved address

        for row in rows:

            # Convert database row into dictionary

            address = serialize_address(row)


            # Add delivery support information

            enriched_address = (
                enrich_address_with_delivery_support(
                    address
                )
            )


            # Add address to response list

            addresses.append(
                enriched_address
            )


        # Prepare final response

        result = {

            "user_id": normalized_user_id,

            "total_addresses": len(addresses),

            "addresses": addresses

        }


        # Complete database transaction

        conn.commit()


        # Return customer addresses

        return result


    except sqlite3.Error as error:

        # Roll back failed database operation

        conn.rollback()


        # Raise controlled database exception

        raise AddressDatabaseError(
            "Unable to retrieve delivery addresses."
        ) from error


    except Exception:

        # Roll back other failed operations

        conn.rollback()

        raise


    finally:

        # Always close database connection

        conn.close()

# Retrieve a specific customer-owned delivery address

def get_address_by_id(user_id, address_id):

    # Validate customer identifier

    normalized_user_id = normalize_user_id(
        user_id
    )


    # Validate address identifier

    normalized_address_id = normalize_address_id(
        address_id
    )


    # Open database connection

    conn = get_connection()


    try:

        # Start consistent database read transaction

        conn.execute("BEGIN")


        # Retrieve customer-owned address

        row = get_owned_address_row(

            conn,

            normalized_user_id,

            normalized_address_id

        )


        # Convert database row into dictionary

        address = serialize_address(
            row
        )


        # Add delivery support information

        result = enrich_address_with_delivery_support(
            address
        )


        # Complete database transaction

        conn.commit()


        # Return individual address

        return result


    except sqlite3.Error as error:

        # Roll back failed database operation

        conn.rollback()


        # Raise controlled database exception

        raise AddressDatabaseError(
            "Unable to retrieve delivery address."
        ) from error


    except Exception:

        # Roll back other failed operations

        conn.rollback()

        raise


    finally:

        # Always close database connection

        conn.close()


# Update an existing customer delivery address

def update_address(
    user_id,
    address_id,
    updates
):

    # Validate customer identifier

    normalized_user_id = normalize_user_id(
        user_id
    )


    # Validate address identifier

    normalized_address_id = normalize_address_id(
        address_id
    )


    # Validate update structure

    validate_address_update_structure(
        updates
    )


    # Open database connection

    conn = get_connection()


    try:

        # Start database write transaction

        conn.execute("BEGIN IMMEDIATE")


        # Retrieve existing customer-owned address

        existing_row = get_owned_address_row(

            conn,

            normalized_user_id,

            normalized_address_id

        )


        # Serialize existing address

        existing_address = serialize_address(
            existing_row
        )


        # Merge and validate requested updates

        normalized_address = merge_address_updates(

            existing_address,

            updates

        )


        # Update validated address information

        cursor = conn.execute(

            """
            UPDATE customer_addresses
            SET
                label = ?,
                recipient_name = ?,
                phone = ?,
                address_line1 = ?,
                address_line2 = ?,
                landmark = ?,
                city = ?,
                state = ?,
                postal_code = ?,
                latitude = ?,
                longitude = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            AND user_id = ?
            """,

            (
                normalized_address["label"],
                normalized_address["recipient_name"],
                normalized_address["phone"],
                normalized_address["address_line1"],
                normalized_address["address_line2"],
                normalized_address["landmark"],
                normalized_address["city"],
                normalized_address["state"],
                normalized_address["postal_code"],
                normalized_address["latitude"],
                normalized_address["longitude"],
                normalized_address_id,
                normalized_user_id
            )

        )


        # Verify that exactly one address was updated

        if cursor.rowcount != 1:

            raise AddressNotFoundError(
                "Address not found."
            )


        # Retrieve updated customer-owned address

        updated_row = get_owned_address_row(

            conn,

            normalized_user_id,

            normalized_address_id

        )


        # Serialize updated address

        updated_address = serialize_address(
            updated_row
        )


        # Add delivery support information

        result = enrich_address_with_delivery_support(
            updated_address
        )


        # Save database changes

        conn.commit()


        # Return updated address

        return result


    except sqlite3.Error as error:

        # Roll back failed database operation

        conn.rollback()


        # Raise controlled database exception

        raise AddressDatabaseError(
            "Unable to update delivery address."
        ) from error


    except Exception:

        # Roll back other failed operations

        conn.rollback()

        raise


    finally:

        # Always close database connection

        conn.close()

# Delete an existing customer delivery address

# Delete an existing delivery address

def delete_address(user_id, address_id):

    normalized_user_id = normalize_user_id(user_id)

    normalized_address_id = normalize_address_id(
        address_id
    )

    conn = get_connection()

    try:

        conn.execute("BEGIN IMMEDIATE")


        # Verify customer ownership

        existing_row = get_owned_address_row(
            conn,
            normalized_user_id,
            normalized_address_id
        )


        # Store existing address information

        existing_address = serialize_address(
            existing_row
        )


        # Delete the selected delivery address

        cursor = conn.execute(
            """
            DELETE FROM customer_addresses
            WHERE id = ?
            AND user_id = ?
            """,
            (
                normalized_address_id,
                normalized_user_id
            )
        )


        # Verify successful deletion

        if cursor.rowcount != 1:

            raise AddressNotFoundError(
                "Address not found."
            )


        # Automatically ensure a remaining default

        ensure_default_address(
            conn,
            normalized_user_id
        )


        # Count remaining customer addresses

        remaining_addresses = conn.execute(
            """
            SELECT COUNT(*)
            FROM customer_addresses
            WHERE user_id = ?
            """,
            (normalized_user_id,)
        ).fetchone()[0]


        # Prepare deletion response

        result = {
            "message": (
                "Delivery address deleted successfully."
            ),
            "deleted": True,
            "address_id": normalized_address_id,
            "user_id": normalized_user_id,
            "was_default": existing_address["is_default"],
            "remaining_addresses": remaining_addresses
        }


        # Commit complete transaction

        conn.commit()

        return result


    except sqlite3.Error as error:

        conn.rollback()

        raise AddressDatabaseError(
            "Unable to delete delivery address."
        ) from error


    except Exception:

        conn.rollback()

        raise


    finally:

        conn.close()



# Retrieve the current default address row

def get_default_address_row(conn, user_id):

    normalized_user_id = normalize_user_id(user_id)

    row = conn.execute(
        f"""
        SELECT {ADDRESS_SELECT_COLUMNS}
        FROM customer_addresses
        WHERE user_id = ?
        AND is_default = 1
        """,
        (normalized_user_id,)
    ).fetchone()

    return row


# Find the oldest available replacement address

def get_replacement_address_row(conn, user_id):

    normalized_user_id = normalize_user_id(user_id)

    row = conn.execute(
        f"""
        SELECT {ADDRESS_SELECT_COLUMNS}
        FROM customer_addresses
        WHERE user_id = ?
        ORDER BY created_at ASC, id ASC
        LIMIT 1
        """,
        (normalized_user_id,)
    ).fetchone()

    return row


# Clear the current default address flag

def clear_default_address(conn, user_id):

    normalized_user_id = normalize_user_id(user_id)

    cursor = conn.execute(
        """
        UPDATE customer_addresses
        SET is_default = 0,
            updated_at = CURRENT_TIMESTAMP
        WHERE user_id = ?
        AND is_default = 1
        """,
        (normalized_user_id,)
    )

    return cursor.rowcount


# Mark an owned address as default

def mark_address_as_default(
    conn,
    user_id,
    address_id
):

    normalized_user_id = normalize_user_id(user_id)

    normalized_address_id = normalize_address_id(
        address_id
    )

    existing_row = get_owned_address_row(
        conn,
        normalized_user_id,
        normalized_address_id
    )

    if existing_row["is_default"] == 1:

        return existing_row

    clear_default_address(
        conn,
        normalized_user_id
    )

    cursor = conn.execute(
        """
        UPDATE customer_addresses
        SET is_default = 1,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        AND user_id = ?
        """,
        (
            normalized_address_id,
            normalized_user_id
        )
    )

    if cursor.rowcount != 1:

        raise AddressNotFoundError(
            "Address not found."
        )

    return get_owned_address_row(
        conn,
        normalized_user_id,
        normalized_address_id
    )


# Ensure that a customer has a default address

def ensure_default_address(conn, user_id):

    normalized_user_id = normalize_user_id(user_id)

    ensure_active_customer(
        conn,
        normalized_user_id
    )

    existing_default = get_default_address_row(
        conn,
        normalized_user_id
    )

    if existing_default is not None:

        return existing_default

    replacement = get_replacement_address_row(
        conn,
        normalized_user_id
    )

    if replacement is None:

        return None

    return mark_address_as_default(
        conn,
        normalized_user_id,
        replacement["id"]
    )



# Retrieve the customer's default delivery address

# Retrieve the customer's default delivery address

def get_default_address(user_id):

    normalized_user_id = normalize_user_id(user_id)

    try:

        with database_transaction(write=False) as conn:

            ensure_active_customer(
                conn,
                normalized_user_id
            )


            row = get_default_address_row(
                conn,
                normalized_user_id
            )


            if row is None:

                return None


            address = serialize_address(row)


            result = enrich_address_with_delivery_support(
                address
            )


            return result


    except sqlite3.Error as error:

        raise AddressDatabaseError(
            "Unable to retrieve default delivery address."
        ) from error




# Change the customer's default delivery address

# Change the customer's default delivery address

def set_default_address(user_id, address_id):

    normalized_user_id = normalize_user_id(user_id)

    normalized_address_id = normalize_address_id(
        address_id
    )

    try:

        with database_transaction(write=True) as conn:

            ensure_active_customer(
                conn,
                normalized_user_id
            )


            row = mark_address_as_default(
                conn,
                normalized_user_id,
                normalized_address_id
            )


            address = serialize_address(row)


            result = enrich_address_with_delivery_support(
                address
            )


            return result


    except sqlite3.Error as error:

        raise AddressDatabaseError(
            "Unable to change default delivery address."
        ) from error



# Repair missing default addresses for existing customers

def repair_missing_default_addresses():

    conn = None

    try:

        conn = get_connection()

        conn.execute("BEGIN IMMEDIATE")


        # Find active customers without default addresses

        active_customers = conn.execute(
            """
            SELECT ca.user_id
            FROM customer_addresses AS ca
            INNER JOIN users AS u
                ON ca.user_id = u.id
            WHERE u.is_active = 1
            GROUP BY ca.user_id
            HAVING SUM(ca.is_default) = 0
            ORDER BY ca.user_id ASC
            """
        ).fetchall()


        # Count inactive customers with missing defaults

        skipped_inactive = conn.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT ca.user_id
                FROM customer_addresses AS ca
                INNER JOIN users AS u
                    ON ca.user_id = u.id
                WHERE u.is_active = 0
                GROUP BY ca.user_id
                HAVING SUM(ca.is_default) = 0
            )
            """
        ).fetchone()[0]


        # Initialize repair counter

        repaired_customers = 0


        # Repair each active customer

        for customer in active_customers:

            user_id = customer["user_id"]

            default_row = ensure_default_address(
                conn,
                user_id
            )

            if default_row is None:

                raise AddressDatabaseError(
                    "Unable to repair missing default address."
                )

            if default_row["is_default"] != 1:

                raise AddressDatabaseError(
                    "Default address repair verification failed."
                )

            repaired_customers += 1


        # Verify no active customers remain without defaults

        remaining_missing = conn.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT ca.user_id
                FROM customer_addresses AS ca
                INNER JOIN users AS u
                    ON ca.user_id = u.id
                WHERE u.is_active = 1
                GROUP BY ca.user_id
                HAVING SUM(ca.is_default) = 0
            )
            """
        ).fetchone()[0]


        # Reject incomplete repair

        if remaining_missing != 0:

            raise AddressDatabaseError(
                "Some active customers still have no default address."
            )


        # Prepare repair summary

        result = {
            "message": (
                "Default address repair completed successfully."
            ),
            "customers_checked": len(active_customers),
            "customers_repaired": repaired_customers,
            "inactive_customers_skipped": skipped_inactive,
            "remaining_missing_defaults": remaining_missing
        }


        # Commit complete repair transaction

        conn.commit()

        return result


    except sqlite3.Error as error:

        if conn is not None:

            conn.rollback()

        raise AddressDatabaseError(
            "Unable to repair default delivery addresses."
        ) from error


    except Exception:

        if conn is not None:

            conn.rollback()

        raise


    finally:

        if conn is not None:

            conn.close()