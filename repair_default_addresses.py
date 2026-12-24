import json
import sys

from app.address_service import (
    repair_missing_default_addresses,
    AddressServiceError
)


# Execute default address maintenance

def main():

    print("=" * 60)

    print("TWIGGY GENIE - DEFAULT ADDRESS REPAIR")

    print("=" * 60)


    # Require explicit confirmation

    confirmation = input(
        "Type REPAIR to continue: "
    ).strip()


    if confirmation != "REPAIR":

        print("Repair cancelled. No changes made.")

        return 0


    try:

        result = repair_missing_default_addresses()

        print("\nRepair summary:\n")

        print(
            json.dumps(
                result,
                indent=4
            )
        )

        print("\nDEFAULT ADDRESS REPAIR COMPLETED")

        return 0


    except AddressServiceError as error:

        print(f"\nRepair failed: {error}")

        return 1


    except Exception:

        print("\nUnexpected repair failure.")

        return 1


# Execute script directly

if __name__ == "__main__":

    sys.exit(main())