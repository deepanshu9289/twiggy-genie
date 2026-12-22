
from app.search_engine_json import (
    search_food as json_search
)

from app.search_engine import (
    search_food as database_search
)


test_cases = [
    {
        "city": "Delhi",
        "query": "Paneer",
        "max_price": 300,
        "diet": "veg"
    },
    {
        "city": "Mumbai",
        "max_price": 200,
        "sort_by": "price"
    },
    {
        "city": "Delhi",
        "allergens": ["peanut", "dairy"],
        "max_price": 500
    },
    {
        "city": "Delhi",
        "jain_only": True
    },
    {
        "city": "Bengaluru",
        "sort_by": "fastest"
    },
    {
        "city": "Delhi",
        "max_price": 1
    }
]


passed = 0

for index, case in enumerate(
    test_cases, start=1
):

    old_results = json_search(**case)

    new_results = database_search(**case)

    old_records = {
        item["dish_id"]: item
        for item in old_results
    }

    new_records = {
        item["dish_id"]: item
        for item in new_results
    }

    print("\nTest", index)

    print("JSON results:", len(old_results))

    print("SQLite results:", len(new_results))

    if old_records == new_records:

        print("Status: PASSED")

        passed += 1

    else:

        print("Status: FAILED")


print("\nFINAL RESULT")

print(
    passed,
    "/",
    len(test_cases),
    "tests passed"
)
