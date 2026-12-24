import math
import re
import unicodedata


# Supported predefined address labels

ADDRESS_LABEL_ALIASES = {

    "home": "Home",
    "house": "Home",
    "residence": "Home",
    "ghar": "Home",
    "my home": "Home",

    "office": "Office",
    "work": "Office",
    "workplace": "Office",
    "work place": "Office",
    "my office": "Office",

    "other": "Other",
    "others": "Other",

    "hostel": "Hostel",
    "college": "College",
    "school": "School",
    "gym": "Gym",
    "pg": "PG",
    "paying guest": "PG"
}


# Normalize customer address labels

def normalize_address_label(label):

    # Validate input data type

    if not isinstance(label, str):

        raise ValueError(
            "Address label must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in label
    ):

        raise ValueError(
            "Address label contains invalid characters."
        )


    # Remove unnecessary whitespace

    normalized_label = " ".join(
        label.strip().split()
    )


    # Validate minimum length

    if len(normalized_label) < 2:

        raise ValueError(
            "Address label must contain "
            "at least 2 characters."
        )


    # Validate maximum length

    if len(normalized_label) > 30:

        raise ValueError(
            "Address label cannot exceed "
            "30 characters."
        )


    # Validate supported characters

    if not all(
        character.isalnum()
        or character in " -_'"
        for character in normalized_label
    ):

        raise ValueError(
            "Address label contains invalid characters."
        )


    # Require at least one alphabetic character

    if not any(
        character.isalpha()
        for character in normalized_label
    ):

        raise ValueError(
            "Address label must contain letters."
        )


    # Check predefined address label aliases

    alias_key = " ".join(
        normalized_label.lower()
        .replace("-", " ")
        .replace("_", " ")
        .split()
    )


    if alias_key in ADDRESS_LABEL_ALIASES:

        return ADDRESS_LABEL_ALIASES[alias_key]


    # Preserve custom address labels

    return normalized_label


# Validate and normalize recipient names

def normalize_recipient_name(name):

    # Validate input data type

    if not isinstance(name, str):

        raise ValueError(
            "Recipient name must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in name
    ):

        raise ValueError(
            "Recipient name contains invalid characters."
        )


    # Normalize Unicode characters

    name = unicodedata.normalize("NFC", name)


    # Remove unnecessary whitespace

    normalized_name = " ".join(
        name.strip().split()
    )


    # Validate minimum name length

    if len(normalized_name) < 2:

        raise ValueError(
            "Recipient name must contain "
            "at least 2 characters."
        )


    # Validate maximum name length

    if len(normalized_name) > 100:

        raise ValueError(
            "Recipient name cannot exceed "
            "100 characters."
        )


    # Validate supported name characters

    if not all(
        character.isalpha()
        or unicodedata.category(character).startswith("M")
        or character in " -.'’"
        for character in normalized_name
    ):

        raise ValueError(
            "Recipient name contains invalid characters."
        )


    # Require at least one alphabetic character

    if not any(
        character.isalpha()
        for character in normalized_name
    ):

        raise ValueError(
            "Recipient name must contain letters."
        )


    # Preserve original capitalization

    return normalized_name

# Validate and normalize Indian mobile numbers

def normalize_phone_number(phone):

    # Validate input data type

    if not isinstance(phone, str):

        raise ValueError(
            "Mobile number must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in phone
    ):

        raise ValueError(
            "Mobile number contains invalid characters."
        )


    # Remove surrounding whitespace

    phone = phone.strip()


    # Reject empty mobile numbers

    if not phone:

        raise ValueError(
            "Mobile number cannot be empty."
        )


    # Validate supported phone number characters

    if not re.fullmatch(
        r"\+?[0-9]+(?:[ -]+[0-9]+)*",
        phone
    ):

        raise ValueError(
            "Mobile number contains invalid characters."
        )


    # Remove spaces and hyphens

    normalized_phone = phone.replace(
        " ", ""
    ).replace(
        "-", ""
    )


    # Handle international country code

    if normalized_phone.startswith("+"):

        if not normalized_phone.startswith("+91"):

            raise ValueError(
                "Only Indian mobile numbers "
                "with country code +91 are supported."
            )


        national_number = normalized_phone[3:]


    # Handle country code without plus sign

    elif (
        len(normalized_phone) == 12
        and normalized_phone.startswith("91")
    ):

        national_number = normalized_phone[2:]


    # Handle leading national prefix

    elif (
        len(normalized_phone) == 11
        and normalized_phone.startswith("0")
    ):

        national_number = normalized_phone[1:]


    # Handle standard 10-digit mobile numbers

    else:

        national_number = normalized_phone


    # Validate Indian mobile number format

    if not re.fullmatch(
        r"[6-9][0-9]{9}",
        national_number
    ):

        raise ValueError(
            "Invalid Indian mobile number. "
            "Enter a 10-digit mobile number "
            "starting with 6, 7, 8 or 9."
        )


    # Return standardized international format

    return "+91" + national_number

# Validate and normalize general address text

def normalize_address_text(
    value,
    field_name,
    required=True,
    min_length=2,
    max_length=200
):

    # Handle missing optional fields

    if value is None and not required:

        return ""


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


    # Normalize Unicode characters

    value = unicodedata.normalize("NFC", value)


    # Remove unnecessary whitespace

    normalized_value = " ".join(
        value.strip().split()
    )


    # Handle empty address fields

    if not normalized_value:

        if required:

            raise ValueError(
                f"{field_name} is required."
            )

        return ""


    # Validate minimum length

    if len(normalized_value) < min_length:

        raise ValueError(
            f"{field_name} must contain at least "
            f"{min_length} characters."
        )


    # Validate maximum length

    if len(normalized_value) > max_length:

        raise ValueError(
            f"{field_name} cannot exceed "
            f"{max_length} characters."
        )


    # Validate supported address characters

    allowed_punctuation = " ,.-/#()&'’:"

    if not all(
        character.isalnum()
        or unicodedata.category(character).startswith("M")
        or character in allowed_punctuation
        for character in normalized_value
    ):

        raise ValueError(
            f"{field_name} contains invalid characters."
        )


    # Require at least one letter or number

    if not any(
        character.isalnum()
        for character in normalized_value
    ):

        raise ValueError(
            f"{field_name} must contain letters or numbers."
        )


    # Return normalized address text

    return normalized_value


# Validate mandatory address line 1

def normalize_address_line1(address_line1):

    return normalize_address_text(
        value=address_line1,
        field_name="Address line 1",
        required=True,
        min_length=5,
        max_length=200
    )


# Validate optional address line 2

def normalize_address_line2(address_line2=""):

    return normalize_address_text(
        value=address_line2,
        field_name="Address line 2",
        required=False,
        min_length=2,
        max_length=200
    )


# Validate optional landmark

def normalize_landmark(landmark=""):

    return normalize_address_text(
        value=landmark,
        field_name="Landmark",
        required=False,
        min_length=2,
        max_length=150
    )


# Supported delivery cities and their states

SUPPORTED_DELIVERY_CITIES = {

    "Delhi": "Delhi",
    "Mumbai": "Maharashtra",
    "Bengaluru": "Karnataka",
    "Hyderabad": "Telangana",
    "Chennai": "Tamil Nadu",
    "Pune": "Maharashtra"

}


# Supported city aliases

CITY_ALIASES = {

    "delhi": "Delhi",
    "new delhi": "Delhi",
    "dilli": "Delhi",

    "mumbai": "Mumbai",
    "bombay": "Mumbai",

    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",

    "hyderabad": "Hyderabad",

    "chennai": "Chennai",
    "madras": "Chennai",

    "pune": "Pune",
    "poona": "Pune",

    "kolkata": "Kolkata",
    "calcutta": "Kolkata",

    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",

    "prayagraj": "Prayagraj",
    "allahabad": "Prayagraj",

    "varanasi": "Varanasi",
    "banaras": "Varanasi",
    "benares": "Varanasi",

    "noida": "Noida",
    "ghaziabad": "Ghaziabad",
    "hapur": "Hapur",
    "meerut": "Meerut",
    "lucknow": "Lucknow",
    "jhansi": "Jhansi",
    "agra": "Agra",
    "jaipur": "Jaipur"

}


# Known city and state relationships

KNOWN_CITY_STATES = {

    **SUPPORTED_DELIVERY_CITIES,

    "Kolkata": "West Bengal",
    "Gurugram": "Haryana",
    "Prayagraj": "Uttar Pradesh",
    "Varanasi": "Uttar Pradesh",
    "Noida": "Uttar Pradesh",
    "Ghaziabad": "Uttar Pradesh",
    "Hapur": "Uttar Pradesh",
    "Meerut": "Uttar Pradesh",
    "Lucknow": "Uttar Pradesh",
    "Jhansi": "Uttar Pradesh",
    "Agra": "Uttar Pradesh",
    "Jaipur": "Rajasthan"

}


# All 28 Indian states

INDIAN_STATES = {

    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal"

}


# All 8 Indian Union Territories

INDIAN_UNION_TERRITORIES = {

    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry"

}


# Combine states and Union Territories

INDIAN_STATES_AND_UTS = (
    INDIAN_STATES | INDIAN_UNION_TERRITORIES
)


# Create case-insensitive state aliases

STATE_ALIASES = {

    state.lower(): state

    for state in INDIAN_STATES_AND_UTS

}


# Add commonly used state abbreviations

STATE_ALIASES.update({

    "ap": "Andhra Pradesh",
    "ar": "Arunachal Pradesh",
    "as": "Assam",
    "br": "Bihar",
    "cg": "Chhattisgarh",
    "gj": "Gujarat",
    "hr": "Haryana",
    "hp": "Himachal Pradesh",
    "jh": "Jharkhand",
    "ka": "Karnataka",
    "kl": "Kerala",
    "mp": "Madhya Pradesh",
    "mh": "Maharashtra",
    "mn": "Manipur",
    "ml": "Meghalaya",
    "mz": "Mizoram",
    "nl": "Nagaland",
    "od": "Odisha",
    "or": "Odisha",
    "orissa": "Odisha",
    "pb": "Punjab",
    "rj": "Rajasthan",
    "sk": "Sikkim",
    "tn": "Tamil Nadu",
    "ts": "Telangana",
    "tg": "Telangana",
    "tr": "Tripura",
    "up": "Uttar Pradesh",
    "uk": "Uttarakhand",
    "ua": "Uttarakhand",
    "uttaranchal": "Uttarakhand",
    "wb": "West Bengal",

    "dl": "Delhi",
    "nct": "Delhi",
    "nct of delhi": "Delhi",
    "new delhi": "Delhi",

    "ch": "Chandigarh",
    "jk": "Jammu and Kashmir",
    "j&k": "Jammu and Kashmir",
    "la": "Ladakh",
    "ld": "Lakshadweep",
    "py": "Puducherry",
    "pondicherry": "Puducherry",
    "an": "Andaman and Nicobar Islands",
    "dd": "Dadra and Nagar Haveli and Daman and Diu",
    "dn": "Dadra and Nagar Haveli and Daman and Diu"

})


# Validate and normalize customer city

def normalize_city(city):

    # Validate input data type

    if not isinstance(city, str):

        raise ValueError(
            "City must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in city
    ):

        raise ValueError(
            "City contains invalid characters."
        )


    # Normalize Unicode and whitespace

    city = unicodedata.normalize("NFC", city)

    normalized_city = " ".join(
        city.strip().split()
    )


    # Validate minimum length

    if len(normalized_city) < 2:

        raise ValueError(
            "City must contain at least 2 characters."
        )


    # Validate maximum length

    if len(normalized_city) > 100:

        raise ValueError(
            "City cannot exceed 100 characters."
        )


    # Validate supported characters

    if not all(
        character.isalpha()
        or unicodedata.category(character).startswith("M")
        or character in " -.'’"
        for character in normalized_city
    ):

        raise ValueError(
            "City contains invalid characters."
        )


    # Require alphabetic characters

    if not any(
        character.isalpha()
        for character in normalized_city
    ):

        raise ValueError(
            "City must contain letters."
        )


    # Check known city aliases

    alias_key = normalized_city.lower()


    if alias_key in CITY_ALIASES:

        return CITY_ALIASES[alias_key]


    # Preserve other city names

    return normalized_city

# Validate and normalize Indian state or Union Territory

def normalize_state(state):

    # Validate input data type

    if not isinstance(state, str):

        raise ValueError(
            "State must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in state
    ):

        raise ValueError(
            "State contains invalid characters."
        )


    # Normalize Unicode and whitespace

    state = unicodedata.normalize("NFC", state)

    normalized_state = " ".join(
        state.strip().lower().split()
    )


    # Reject empty state

    if not normalized_state:

        raise ValueError(
            "State is required."
        )


    # Check supported state names and aliases

    if normalized_state not in STATE_ALIASES:

        raise ValueError(
            "Invalid Indian state or Union Territory."
        )


    # Return standardized state name

    return STATE_ALIASES[normalized_state]

# Validate city and state compatibility

def validate_city_state(city, state):

    # Normalize both fields

    normalized_city = normalize_city(city)

    normalized_state = normalize_state(state)


    # Find the expected state for known cities

    expected_state = KNOWN_CITY_STATES.get(
        normalized_city
    )


    # Reject incompatible known city-state combinations

    if (
        expected_state is not None
        and normalized_state != expected_state
    ):

        raise ValueError(
            f"{normalized_city} belongs to "
            f"{expected_state}, not {normalized_state}."
        )


    # Return validated city and state

    return {

        "city": normalized_city,

        "state": normalized_state,

        "city_state_verified": (
            expected_state is not None
        )

    }

# Check whether a city is supported for delivery

def check_delivery_city_support(city, state):

    # Validate city and state

    location = validate_city_state(
        city,
        state
    )


    normalized_city = location["city"]

    normalized_state = location["state"]


    # Check dataset-supported delivery cities

    is_supported = (
        normalized_city in SUPPORTED_DELIVERY_CITIES
    )


    # Return supported city response

    if is_supported:

        return {

            "city": normalized_city,

            "state": normalized_state,

            "supported": True,

            "status": "supported_city",

            "message": (
                "City is supported by the "
                "Twiggy Genie restaurant dataset."
            )

        }


    # Return unsupported city response

    return {

        "city": normalized_city,

        "state": normalized_state,

        "supported": False,

        "status": "unsupported_city",

        "message": (
            "Address can be saved, but food delivery "
            "is not currently supported in this city."
        )

    }

# Validate and normalize Indian PIN codes

def normalize_postal_code(postal_code):

    # Validate input data type

    if not isinstance(postal_code, str):

        raise ValueError(
            "PIN code must be a string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in postal_code
    ):

        raise ValueError(
            "PIN code contains invalid characters."
        )


    # Remove surrounding whitespace

    normalized_postal_code = postal_code.strip()


    # Reject empty PIN codes

    if not normalized_postal_code:

        raise ValueError(
            "PIN code is required."
        )


    # Validate Indian PIN code format

    if not re.fullmatch(
        r"[1-9][0-9]{5}",
        normalized_postal_code
    ):

        raise ValueError(
            "Invalid Indian PIN code. "
            "Enter exactly 6 digits "
            "without a leading zero."
        )


    # Return normalized PIN code

    return normalized_postal_code

# Validate and normalize geographical coordinates

def normalize_coordinate(
    value,
    field_name,
    minimum,
    maximum
):

    # Validate supported input data types

    if type(value) not in (int, float, str):

        raise ValueError(
            f"{field_name} must be a number "
            "or numeric string."
        )


    # Handle string coordinates

    if isinstance(value, str):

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


        # Reject empty coordinates

        if not value:

            raise ValueError(
                f"{field_name} is required."
            )


        # Validate numeric string format

        if not re.fullmatch(
            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)",
            value
        ):

            raise ValueError(
                f"{field_name} must be a valid number."
            )


    # Convert coordinate into floating-point number

    try:

        normalized_value = float(value)

    except (ValueError, TypeError, OverflowError):

        raise ValueError(
            f"{field_name} must be a valid number."
        )


    # Reject NaN and infinity

    if not math.isfinite(normalized_value):

        raise ValueError(
            f"{field_name} must be a finite number."
        )


    # Validate geographical coordinate range

    if not minimum <= normalized_value <= maximum:

        raise ValueError(
            f"{field_name} must be between "
            f"{minimum} and {maximum}."
        )


    # Return normalized coordinate

    return normalized_value

# Validate and normalize latitude

def normalize_latitude(latitude):

    return normalize_coordinate(
        value=latitude,
        field_name="Latitude",
        minimum=-90,
        maximum=90
    )

# Validate and normalize longitude

def normalize_longitude(longitude):

    return normalize_coordinate(
        value=longitude,
        field_name="Longitude",
        minimum=-180,
        maximum=180
    )

# Validate latitude and longitude together

def normalize_coordinates(latitude, longitude):

    # Validate latitude

    normalized_latitude = normalize_latitude(
        latitude
    )


    # Validate longitude

    normalized_longitude = normalize_longitude(
        longitude
    )


    # Return validated coordinates

    return {

        "latitude": normalized_latitude,

        "longitude": normalized_longitude

    }


# Required customer address fields

REQUIRED_ADDRESS_FIELDS = {

    "label",
    "recipient_name",
    "phone",
    "address_line1",
    "city",
    "state",
    "postal_code",
    "latitude",
    "longitude"

}


# Optional customer address fields

OPTIONAL_ADDRESS_FIELDS = {

    "address_line2",
    "landmark"

}


# All allowed customer address fields

ALLOWED_ADDRESS_FIELDS = (

    REQUIRED_ADDRESS_FIELDS
    | OPTIONAL_ADDRESS_FIELDS

)

# Validate customer address request structure

def validate_address_structure(address):

    # Validate input data type

    if not isinstance(address, dict):

        raise ValueError(
            "Address must be a dictionary."
        )


    # Validate field name data types

    if not all(
        isinstance(field, str)
        for field in address
    ):

        raise ValueError(
            "Address field names must be strings."
        )


    # Get submitted address fields

    submitted_fields = set(address.keys())


    # Identify unauthorized or unknown fields

    unknown_fields = (
        submitted_fields
        - ALLOWED_ADDRESS_FIELDS
    )


    # Reject unknown fields

    if unknown_fields:

        raise ValueError(
            "Unknown address fields: "
            + ", ".join(sorted(unknown_fields))
        )


    # Identify missing required fields

    missing_fields = (
        REQUIRED_ADDRESS_FIELDS
        - submitted_fields
    )


    # Reject incomplete addresses

    if missing_fields:

        raise ValueError(
            "Missing required address fields: "
            + ", ".join(sorted(missing_fields))
        )


    # Address structure is valid

    return True

# Validate and normalize complete customer address

def validate_complete_address(address):

    # Validate request structure

    validate_address_structure(address)


    # Normalize address label

    label = normalize_address_label(
        address["label"]
    )


    # Normalize recipient name

    recipient_name = normalize_recipient_name(
        address["recipient_name"]
    )


    # Normalize mobile number

    phone = normalize_phone_number(
        address["phone"]
    )


    # Normalize mandatory address line

    address_line1 = normalize_address_line1(
        address["address_line1"]
    )


    # Normalize optional address line

    address_line2 = normalize_address_line2(
        address.get("address_line2", "")
    )


    # Normalize optional landmark

    landmark = normalize_landmark(
        address.get("landmark", "")
    )


    # Validate city and state compatibility

    location = validate_city_state(

        address["city"],

        address["state"]

    )


    # Normalize PIN code

    postal_code = normalize_postal_code(
        address["postal_code"]
    )


    # Normalize geographical coordinates

    coordinates = normalize_coordinates(

        address["latitude"],

        address["longitude"]

    )


    # Create normalized address dictionary

    normalized_address = {

        "label": label,

        "recipient_name": recipient_name,

        "phone": phone,

        "address_line1": address_line1,

        "address_line2": address_line2,

        "landmark": landmark,

        "city": location["city"],

        "state": location["state"],

        "postal_code": postal_code,

        "latitude": coordinates["latitude"],

        "longitude": coordinates["longitude"]

    }


    # Return validated address

    return normalized_address

# Validate complete address and check delivery city support

def validate_address_with_delivery_support(address):

    # Validate and normalize complete address

    normalized_address = validate_complete_address(
        address
    )


    # Check supported delivery city

    delivery_support = check_delivery_city_support(

        normalized_address["city"],

        normalized_address["state"]

    )


    # Check internal city-state mapping

    location = validate_city_state(

        normalized_address["city"],

        normalized_address["state"]

    )


    # Return address and validation information

    return {

        "valid": True,

        "address": normalized_address,

        "city_state_verified": (
            location["city_state_verified"]
        ),

        "delivery_support": delivery_support

    }

# Validate partial address update structure

def validate_address_update_structure(updates):

    # Ensure updates are provided as a dictionary

    if not isinstance(updates, dict):

        raise ValueError(
            "Address updates must be a dictionary."
        )


    # Reject empty updates

    if not updates:

        raise ValueError(
            "At least one address field must be updated."
        )


    # Ensure all field names are strings

    if not all(
        isinstance(field, str)
        for field in updates
    ):

        raise ValueError(
            "Address field names must be strings."
        )


    # Identify submitted fields

    submitted_fields = set(
        updates.keys()
    )


    # Identify unknown or protected fields

    unknown_fields = (
        submitted_fields - ALLOWED_ADDRESS_FIELDS
    )


    # Reject unauthorized fields

    if unknown_fields:

        raise ValueError(
            "Unknown or protected address fields: "
            + ", ".join(sorted(unknown_fields))
        )


    # Update structure is valid

    return True


# Merge existing address with partial updates

def merge_address_updates(
    existing_address,
    updates
):

    # Validate update structure

    validate_address_update_structure(
        updates
    )


    # Extract only customer-editable fields

    merged_address = {

        field: existing_address[field]

        for field in ALLOWED_ADDRESS_FIELDS

    }


    # Apply requested changes

    merged_address.update(
        updates
    )


    # Validate complete merged address

    normalized_address = validate_complete_address(
        merged_address
    )


    # Return validated updated address

    return normalized_address