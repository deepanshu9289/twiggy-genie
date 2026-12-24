from collections import Counter

from app.data_loader import load_dishes


dishes = load_dishes()


total_dishes = len(dishes)

jain_friendly = 0

not_jain_friendly = 0

missing_jain_field = 0

invalid_jain_field = 0

incompatible_dishes = []

diet_counts = Counter()

jain_diet_counts = Counter()


for dish in dishes:

    diet = dish.get("veg_type")

    diet_counts[diet] += 1


    if "jain_friendly" not in dish:

        missing_jain_field += 1

        continue


    jain_value = dish["jain_friendly"]


    if not isinstance(jain_value, bool):

        invalid_jain_field += 1

        continue


    if jain_value is True:

        jain_friendly += 1

        jain_diet_counts[diet] += 1


        if diet != "veg":

            incompatible_dishes.append({
                "dish_id": dish.get("id"),
                "dish_name": dish.get("name"),
                "diet": diet,
                "jain_friendly": jain_value
            })


    else:

        not_jain_friendly += 1


print("=" * 55)

print("TWIGGY GENIE - JAIN DATA INSPECTION")

print("=" * 55)


print("Total dishes:", total_dishes)

print("Jain-friendly dishes:", jain_friendly)

print("Non-Jain-friendly dishes:", not_jain_friendly)

print("Missing Jain fields:", missing_jain_field)

print("Invalid Jain fields:", invalid_jain_field)

print("Incompatible Jain dishes:", len(incompatible_dishes))


print("\nDiet distribution:")

for diet, count in diet_counts.items():

    print(diet, ":", count)


print("\nJain-friendly diet distribution:")

for diet, count in jain_diet_counts.items():

    print(diet, ":", count)


if incompatible_dishes:

    print("\nIncompatible dish examples:")

    for dish in incompatible_dishes[:10]:

        print(dish)


print("\n" + "=" * 55)

print("JAIN DATA INSPECTION COMPLETED")

print("=" * 55)