"""Seed the database with demo accounts, geo-fences, services and a live track.

Run with:  python -m app.seed  [--reset]
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .database import Base, SessionLocal, engine, init_db
from .models import (
    GeoFence,
    SafetyService,
    ServiceType,
    TouristProfile,
    Trip,
    User,
    UserRole,
    ZoneCategory,
    ZoneShape,
)
from .security import hash_password
from .services import monitoring
from .services.geofence import CATEGORY_RISK

# Demo geography: Chennai, Tamil Nadu.
CITY = (13.0827, 80.2707)

DEMO_USERS = [
    {
        "email": "officer@safety.gov",
        "password": "authority123",
        "full_name": "Control Room Officer",
        "phone": "+91-44-2345-6789",
        "role": UserRole.AUTHORITY,
    },
    {
        "email": "vishnupriya@tourist.com",
        "password": "tourist123",
        "full_name": "Vishnu Priya S",
        "phone": "+91-98400-11223",
        "role": UserRole.TOURIST,
        "nationality": "India",
        "emergency_contact_name": "Priya's Family",
        "emergency_contact_phone": "+91-98400-99887",
        "blood_group": "O+",
    },
    {
        "email": "jyoshna@tourist.com",
        "password": "tourist123",
        "full_name": "Valluru Jyoshna",
        "phone": "+91-98400-44556",
        "role": UserRole.TOURIST,
        "nationality": "India",
        "emergency_contact_name": "Jyoshna's Family",
        "emergency_contact_phone": "+91-98400-77665",
        "blood_group": "B+",
    },
    {
        "email": "arjun@tourist.com",
        "password": "tourist123",
        "full_name": "Arjun Mehta",
        "phone": "+91-99620-33445",
        "role": UserRole.TOURIST,
        "nationality": "India",
        "emergency_contact_name": "Mehta Family",
        "emergency_contact_phone": "+91-99620-11009",
        "blood_group": "A+",
    },
    {
        "email": "sofia@tourist.com",
        "password": "tourist123",
        "full_name": "Sofia Alvarez",
        "phone": "+34-600-112-233",
        "role": UserRole.TOURIST,
        "nationality": "Spain",
        "emergency_contact_name": "Consulate of Spain",
        "emergency_contact_phone": "+91-44-2811-2222",
        "blood_group": "AB+",
    },
]

DEMO_ZONES = [
    {
        "name": "Marina Beach Tourist Precinct",
        "description": "Patrolled promenade with lifeguards and a police outpost.",
        "category": ZoneCategory.TOURIST_SPOT,
        "shape": ZoneShape.CIRCLE,
        "center_lat": 13.0500,
        "center_lng": 80.2824,
        "radius_m": 1400,
    },
    {
        "name": "Fort St. George Heritage Zone",
        "description": "Museum complex and government precinct. Well monitored.",
        "category": ZoneCategory.SAFE,
        "shape": ZoneShape.CIRCLE,
        "center_lat": 13.0797,
        "center_lng": 80.2870,
        "radius_m": 700,
    },
    {
        "name": "Kapaleeshwarar Temple Area",
        "description": "Busy heritage area — pickpocketing reported during festivals.",
        "category": ZoneCategory.CAUTION,
        "shape": ZoneShape.CIRCLE,
        "center_lat": 13.0339,
        "center_lng": 80.2698,
        "radius_m": 800,
    },
    {
        "name": "Ennore Industrial Corridor",
        "description": "Heavy industry, poor lighting and limited public transport after dark.",
        "category": ZoneCategory.HIGH_RISK,
        "shape": ZoneShape.CIRCLE,
        "center_lat": 13.2200,
        "center_lng": 80.3200,
        "radius_m": 2500,
    },
    {
        "name": "Harbour Restricted Perimeter",
        "description": "Port security zone. Civilian entry prohibited.",
        "category": ZoneCategory.RESTRICTED,
        "shape": ZoneShape.POLYGON,
        "polygon": [
            [13.0980, 80.2930],
            [13.1050, 80.3020],
            [13.0930, 80.3080],
            [13.0870, 80.2985],
        ],
    },
    {
        "name": "Pallikaranai Marsh Edge",
        "description": "Wetland with unmarked paths and no mobile coverage in places.",
        "category": ZoneCategory.HIGH_RISK,
        "shape": ZoneShape.POLYGON,
        "polygon": [
            [12.9450, 80.2050],
            [12.9530, 80.2220],
            [12.9330, 80.2280],
            [12.9270, 80.2110],
        ],
    },
    {
        "name": "T. Nagar Shopping District",
        "description": "Extremely crowded retail area; high footfall, frequent lost-tourist reports.",
        "category": ZoneCategory.CAUTION,
        "shape": ZoneShape.CIRCLE,
        "center_lat": 13.0418,
        "center_lng": 80.2341,
        "radius_m": 1100,
    },
]

DEMO_SERVICES = [
    ("Rajiv Gandhi Government General Hospital", ServiceType.HOSPITAL, 13.0800, 80.2780, "+91-44-2530-5000", "Park Town, Chennai"),
    ("Apollo Hospitals Greams Road", ServiceType.HOSPITAL, 13.0629, 80.2519, "+91-44-2829-3333", "Greams Lane, Chennai"),
    ("Kauvery Hospital Alwarpet", ServiceType.HOSPITAL, 13.0338, 80.2547, "+91-44-4000-6000", "Alwarpet, Chennai"),
    ("Government Hospital Tambaram", ServiceType.HOSPITAL, 12.9250, 80.1270, "+91-44-2226-1500", "Tambaram, Chennai"),
    ("Marina Beach Police Outpost", ServiceType.POLICE, 13.0520, 80.2830, "100", "Marina Beach Road"),
    ("Mylapore Police Station", ServiceType.POLICE, 13.0330, 80.2680, "+91-44-2464-1234", "Mylapore, Chennai"),
    ("T. Nagar Police Station", ServiceType.POLICE, 13.0410, 80.2350, "+91-44-2434-5678", "Thyagaraya Nagar"),
    ("Ennore Police Station", ServiceType.POLICE, 13.2150, 80.3250, "+91-44-2573-1100", "Ennore, Chennai"),
    ("Chennai Fire & Rescue HQ", ServiceType.FIRE, 13.0760, 80.2650, "101", "Anna Salai, Chennai"),
    ("Tamil Nadu Tourism Help Desk", ServiceType.TOURIST_HELPDESK, 13.0605, 80.2650, "1363", "Wallajah Road, Chennai"),
    ("Chennai Airport Tourist Desk", ServiceType.TOURIST_HELPDESK, 12.9941, 80.1709, "+91-44-2256-0551", "Meenambakkam"),
    ("Consulate General of Spain", ServiceType.EMBASSY, 13.0570, 80.2490, "+91-44-2811-2222", "Nungambakkam, Chennai"),
    ("Corporation Night Shelter", ServiceType.SHELTER, 13.0870, 80.2740, "+91-44-2538-3000", "Central Chennai"),
]


def _reset() -> None:
    Base.metadata.drop_all(bind=engine)


def seed(reset: bool = False) -> dict:
    if reset:
        _reset()
    init_db()

    db = SessionLocal()
    created = {"users": 0, "zones": 0, "services": 0, "trips": 0, "pings": 0}
    try:
        # -------------------------------------------------------------- users
        users_by_email: dict[str, User] = {}
        for spec in DEMO_USERS:
            existing = db.scalars(select(User).where(User.email == spec["email"])).first()
            if existing:
                users_by_email[spec["email"]] = existing
                continue

            user = User(
                email=spec["email"],
                hashed_password=hash_password(spec["password"]),
                full_name=spec["full_name"],
                phone=spec.get("phone"),
                role=spec["role"],
            )
            db.add(user)
            db.flush()

            if user.role == UserRole.TOURIST:
                db.add(
                    TouristProfile(
                        user_id=user.id,
                        nationality=spec.get("nationality"),
                        emergency_contact_name=spec.get("emergency_contact_name"),
                        emergency_contact_phone=spec.get("emergency_contact_phone"),
                        blood_group=spec.get("blood_group"),
                    )
                )
            users_by_email[spec["email"]] = user
            created["users"] += 1

        db.commit()
        officer = users_by_email["officer@safety.gov"]

        # -------------------------------------------------------------- zones
        for spec in DEMO_ZONES:
            if db.scalars(select(GeoFence).where(GeoFence.name == spec["name"])).first():
                continue
            db.add(
                GeoFence(
                    **spec,
                    risk_weight=CATEGORY_RISK[spec["category"]],
                    created_by=officer.id,
                )
            )
            created["zones"] += 1

        # ----------------------------------------------------------- services
        for name, stype, lat, lng, phone, address in DEMO_SERVICES:
            if db.scalars(select(SafetyService).where(SafetyService.name == name)).first():
                continue
            db.add(
                SafetyService(
                    name=name,
                    service_type=stype,
                    lat=lat,
                    lng=lng,
                    phone=phone,
                    address=address,
                )
            )
            created["services"] += 1
        db.commit()

        # -------------------------------------------------------------- trips
        itinerary = [
            {"name": "Marina Beach", "lat": 13.0500, "lng": 80.2824, "day": 1},
            {"name": "Fort St. George", "lat": 13.0797, "lng": 80.2870, "day": 1},
            {"name": "Kapaleeshwarar Temple", "lat": 13.0339, "lng": 80.2698, "day": 2},
            {"name": "T. Nagar Shopping", "lat": 13.0418, "lng": 80.2341, "day": 2},
        ]
        for email in ("vishnupriya@tourist.com", "jyoshna@tourist.com", "sofia@tourist.com"):
            tourist = users_by_email[email]
            if db.scalars(
                select(Trip).where(Trip.tourist_id == tourist.id, Trip.is_active.is_(True))
            ).first():
                continue
            db.add(
                Trip(
                    tourist_id=tourist.id,
                    destination="Chennai Heritage Circuit",
                    start_date=datetime.now(timezone.utc) - timedelta(days=1),
                    end_date=datetime.now(timezone.utc) + timedelta(days=3),
                    itinerary=itinerary,
                )
            )
            created["trips"] += 1
        db.commit()

        # -------------------------------------------------- demo movement data
        created["pings"] += _simulate_tracks(db, users_by_email)
        db.commit()
        return created
    finally:
        db.close()


def _simulate_tracks(db, users_by_email: dict[str, User]) -> int:
    """Replay a short history so the dashboard has something to show at boot."""
    from .models import LocationPing

    rng = random.Random(7)
    count = 0

    # (email, route waypoints) — each route ends somewhere meaningful.
    routes = {
        # Safe stroll along the patrolled beach.
        "vishnupriya@tourist.com": [(13.0480, 80.2820), (13.0500, 80.2824), (13.0524, 80.2828)],
        # Walks into the crowded shopping district.
        "jyoshna@tourist.com": [(13.0500, 80.2500), (13.0460, 80.2400), (13.0418, 80.2341)],
        # Strays towards the high-risk industrial corridor.
        "arjun@tourist.com": [(13.1500, 80.3000), (13.1900, 80.3100), (13.2200, 80.3200)],
        # Near the restricted harbour perimeter.
        "sofia@tourist.com": [(13.0850, 80.2880), (13.0920, 80.2940), (13.0975, 80.2985)],
    }

    for email, waypoints in routes.items():
        tourist = users_by_email.get(email)
        if tourist is None:
            continue
        if db.scalars(
            select(LocationPing).where(LocationPing.tourist_id == tourist.id).limit(1)
        ).first():
            continue

        start = datetime.now(timezone.utc) - timedelta(minutes=len(waypoints) * 4)
        for index, (lat, lng) in enumerate(waypoints):
            monitoring.process_ping(
                db,
                tourist,
                lat + rng.uniform(-0.0004, 0.0004),
                lng + rng.uniform(-0.0004, 0.0004),
                accuracy_m=rng.uniform(5, 20),
                speed_kmh=rng.uniform(2.5, 5.5),
                battery_pct=max(12.0, 95 - index * 7 - rng.uniform(0, 5)),
                recorded_at=start + timedelta(minutes=index * 4),
            )
            count += 1

    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the Smart Tourism database.")
    parser.add_argument(
        "--reset", action="store_true", help="Drop every table before seeding."
    )
    args = parser.parse_args()

    result = seed(reset=args.reset)
    print("Seed complete:")
    for key, value in result.items():
        print(f"  {key:>10}: {value}")
    print("\nDemo logins")
    print("  Authority : officer@safety.gov / authority123")
    print("  Tourist   : vishnupriya@tourist.com / tourist123")
    print("  Tourist   : jyoshna@tourist.com / tourist123")


if __name__ == "__main__":
    main()
