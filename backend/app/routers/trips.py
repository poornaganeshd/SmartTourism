"""Trip plans. The filed itinerary is what the route-deviation check measures against."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from ..deps import DbSession, TouristUser
from ..models import Trip, utcnow
from ..schemas import TripCreate, TripOut

router = APIRouter(prefix="/trips", tags=["trips"])


@router.get("", response_model=list[TripOut])
def my_trips(current_user: TouristUser, db: DbSession):
    trips = db.scalars(
        select(Trip)
        .where(Trip.tourist_id == current_user.id)
        .order_by(Trip.created_at.desc())
    ).all()
    return [TripOut.model_validate(t) for t in trips]


@router.post("", response_model=TripOut, status_code=status.HTTP_201_CREATED)
def create_trip(payload: TripCreate, current_user: TouristUser, db: DbSession):
    for stop in payload.itinerary:
        if "lat" not in stop or "lng" not in stop:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Every itinerary stop needs 'lat' and 'lng'.",
            )

    # Only one plan is active at a time, so deviation is unambiguous.
    for existing in db.scalars(
        select(Trip).where(Trip.tourist_id == current_user.id, Trip.is_active.is_(True))
    ).all():
        existing.is_active = False

    trip = Trip(
        tourist_id=current_user.id,
        destination=payload.destination,
        start_date=payload.start_date or utcnow(),
        end_date=payload.end_date,
        itinerary=payload.itinerary,
    )
    db.add(trip)
    db.commit()
    db.refresh(trip)
    return TripOut.model_validate(trip)


@router.get("/active", response_model=TripOut | None)
def active_trip(current_user: TouristUser, db: DbSession):
    trip = db.scalars(
        select(Trip)
        .where(Trip.tourist_id == current_user.id, Trip.is_active.is_(True))
        .order_by(Trip.created_at.desc())
        .limit(1)
    ).first()
    return TripOut.model_validate(trip) if trip else None


@router.delete("/{trip_id}", status_code=status.HTTP_204_NO_CONTENT)
def end_trip(trip_id: int, current_user: TouristUser, db: DbSession):
    trip = db.get(Trip, trip_id)
    if trip is None or trip.tourist_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found.")
    trip.is_active = False
    db.commit()
