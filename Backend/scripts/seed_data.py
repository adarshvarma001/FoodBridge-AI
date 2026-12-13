"""Insert initial demonstration data for FoodBridge AI."""

from getpass import getpass

from argon2 import PasswordHasher
from geoalchemy2.elements import WKTElement
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import (
    Address,
    City,
    DonorProfile,
    NGOProfile,
    User,
    UserRole,
    VolunteerProfile,
)

password_hasher = PasswordHasher()


def create_user(full_name, email, password, role):
    """Create a user if the email does not already exist."""

    user = db.session.scalar(select(User).where(User.email == email))

    if user is not None:
        if user.role != role.value:
            raise ValueError(f"Unexpected role for {email}")

        return user

    user = User(
        full_name=full_name,
        email=email,
        password_hash=password_hasher.hash(password),
        role=role.value,
        is_active=True,
    )

    db.session.add(user)
    db.session.flush()

    return user


def create_city():
    """Create the demonstration city."""

    city = db.session.scalar(
        select(City).where(
            City.name == "Hyderabad",
            City.state == "Telangana",
            City.country == "India",
        )
    )

    if city is not None:
        return city

    city = City(
        name="Hyderabad",
        state="Telangana",
        country="India",
        location=WKTElement(
            "POINT(78.4867 17.3850)",
            srid=4326,
        ),
    )

    db.session.add(city)
    db.session.flush()

    return city


def create_address(city_id, address_line, postal_code, coordinates):
    """Create a demonstration address."""

    address = db.session.scalar(
        select(Address).where(
            Address.city_id == city_id,
            Address.address_line == address_line,
        )
    )

    if address is not None:
        return address

    address = Address(
        city_id=city_id,
        address_line=address_line,
        postal_code=postal_code,
        location=WKTElement(
            coordinates,
            srid=4326,
        ),
    )

    db.session.add(address)
    db.session.flush()

    return address


def seed_data():
    """Insert demonstration records into PostgreSQL."""

    app = create_app(environment="development")

    admin_password = getpass("Enter demo admin password: ")
    demo_password = getpass("Enter demo user password: ")

    if min(len(admin_password), len(demo_password)) < 12:
        raise ValueError("Passwords must contain at least 12 characters.")

    if admin_password == demo_password:
        raise ValueError("Use a separate password for the admin account.")

    with app.app_context():
        try:
            city = create_city()

            donor_address = create_address(
                city.id,
                "Demo Restaurant, Madhapur",
                "500081",
                "POINT(78.3915 17.4483)",
            )

            ngo_address = create_address(
                city.id,
                "Demo NGO, Kukatpally",
                "500072",
                "POINT(78.3996 17.4849)",
            )

            admin = create_user(
                "FoodBridge Administrator",
                "admin@foodbridge.example",
                admin_password,
                UserRole.ADMIN,
            )

            donor = create_user(
                "Demo Donor",
                "donor@foodbridge.example",
                demo_password,
                UserRole.DONOR,
            )

            ngo = create_user(
                "Demo NGO Coordinator",
                "ngo@foodbridge.example",
                demo_password,
                UserRole.NGO,
            )

            volunteer = create_user(
                "Demo Volunteer",
                "volunteer@foodbridge.example",
                demo_password,
                UserRole.VOLUNTEER,
            )

            if not db.session.scalar(
                select(DonorProfile).where(DonorProfile.user_id == donor.id)
            ):
                db.session.add(
                    DonorProfile(
                        user_id=donor.id,
                        donor_type="restaurant",
                        organization_name="Demo Restaurant",
                        address_id=donor_address.id,
                        is_verified=True,
                    )
                )

            if not db.session.scalar(
                select(NGOProfile).where(NGOProfile.user_id == ngo.id)
            ):
                db.session.add(
                    NGOProfile(
                        user_id=ngo.id,
                        organization_name="Demo NGO",
                        registration_number="DEMO-NGO-001",
                        ngo_type="community_kitchen",
                        beneficiary_group="general",
                        daily_capacity_meals=500,
                        current_beneficiaries=300,
                        accepted_food_categories=[
                            "vegetarian",
                            "vegan",
                            "bakery",
                            "fruit",
                        ],
                        address_id=ngo_address.id,
                        is_verified=True,
                        is_active=True,
                    )
                )

            if not db.session.scalar(
                select(VolunteerProfile).where(VolunteerProfile.user_id == volunteer.id)
            ):
                db.session.add(
                    VolunteerProfile(
                        user_id=volunteer.id,
                        vehicle_type="two_wheeler",
                        vehicle_capacity_kg=25,
                        current_location=WKTElement(
                            "POINT(78.3950 17.4600)",
                            srid=4326,
                        ),
                        is_available=True,
                        is_verified=True,
                    )
                )

            db.session.commit()

            print("=" * 50)
            print("FOODBRIDGE AI - SEED DATA")
            print("=" * 50)

            print(f"[PASS] City: {city.name}")
            print("[PASS] Demonstration addresses")
            print(f"[PASS] Admin: {admin.email}")
            print(f"[PASS] Donor: {donor.email}")
            print(f"[PASS] NGO: {ngo.email}")
            print(f"[PASS] Volunteer: {volunteer.email}")

            print("=" * 50)
            print("STATUS: SEED_DATA_COMPLETED")
            print("=" * 50)

        except Exception:
            db.session.rollback()
            raise


if __name__ == "__main__":
    seed_data()
