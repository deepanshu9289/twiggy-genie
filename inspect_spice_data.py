from collections import Counter

from app.data_loader import load_dishes


dishes = load_dishes()


total_dishes = len(dishes)

missing_spice_fields = 0

invalid_spice_fields = 0

valid_spice_fields = 0

spice_counts = Counter()

invalid_dishes = []


# Inspect all dish spice levels

for dish in dishes:

    if "spice_level" not in dish:

        missing_spice_fields += 1

        continue


    spice_level = dish["spice_level"]


    if (
        type(spice_level) is not int
        or not 0 <= spice_level <= 5
    ):

        invalid_spice_fields += 1

        invalid_dishes.append({
            "dish_id": dish.get("id"),
            "dish_name": dish.get("name"),
            "spice_level": spice_level
        })

        continue


    valid_spice_fields += 1

    spice_counts[spice_level] += 1


# Display inspection results

print("=" * 55)

print("TWIGGY GENIE - SPICE DATA INSPECTION")

print("=" * 55)


print("Total dishes:", total_dishes)

print("Valid spice fields:", valid_spice_fields)

print("Missing spice fields:", missing_spice_fields)

print("Invalid spice fields:", invalid_spice_fields)


# Display individual spice level distribution

print("\nSpice level distribution:")


for level in range(6):

    print(
        "Spice level",
        level,
        ":",
        spice_counts[level]
    )


# Display cumulative maximum spice distribution

print("\nMaximum spice preference distribution:")


for max_spice in range(6):

    allowed_count = sum(
        count
        for level, count in spice_counts.items()
        if level <= max_spice
    )


    print(
        "Maximum spice",
        max_spice,
        "- Allowed dishes:",
        allowed_count
    )


# Display invalid dish examples

if invalid_dishes:

    print("\nInvalid spice data examples:")


    for dish in invalid_dishes[:10]:

        print(dish)


# Verify minimum and maximum spice levels

if spice_counts:

    print(
        "\nMinimum recorded spice level:",
        min(spice_counts)
    )

    print(
        "Maximum recorded spice level:",
        max(spice_counts)
    )


print("\n" + "=" * 55)

print("SPICE DATA INSPECTION COMPLETED")

print("=" * 55)