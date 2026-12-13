"""Process expired pending donations."""

from app import create_app
from app.modules.donations.services import (
    expire_pending_donations,
)


def main():

    app = create_app()

    with app.app_context():

        result = expire_pending_donations()

        print("\n" + "=" * 50)
        print("DONATION EXPIRY PROCESSING")
        print("=" * 50)

        print(
            f"Checked donations: "
            f"{result['checked_count']}"
        )

        print(
            f"Expired donations: "
            f"{result['expired_count']}"
        )

        print(
            f"Checked at: "
            f"{result['checked_at']}"
        )

        if result["expired_donation_ids"]:

            print("\nExpired donation IDs:")

            for donation_id in result[
                "expired_donation_ids"
            ]:
                print(f" - {donation_id}")

        print("\nSTATUS: EXPIRY_PROCESSING_COMPLETED")


if __name__ == "__main__":
    main()