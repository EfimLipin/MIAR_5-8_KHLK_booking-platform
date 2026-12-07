from uuid import uuid4
import asyncio
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

pytestmark = pytest.mark.unit

def test_review_schema_rejects_invalid_rating_and_empty_text():
    from app.models.schemas import ReviewCreate
    with pytest.raises(ValidationError):
        ReviewCreate(rating=6, text="too high")
    with pytest.raises(ValidationError):
        ReviewCreate(rating=5, text="   ")

def test_trip_service_rejects_review_before_trip_completion():
    from app.services.trip_service import TripService
    trip = {"trip_id": str(uuid4()), "booking_id": str(uuid4()), "customer_id": str(uuid4()), "tour_id": str(uuid4()), "status": "active"}
    class Repo:
        async def create_review(self, review): raise AssertionError("review must not be persisted")
    async def run():
        with pytest.raises(HTTPException) as error:
            await TripService(Repo(), object()).create_review(trip, trip["customer_id"], 5, "Review", "corr")
        assert error.value.status_code == 409
    asyncio.run(run())

def test_trip_service_enforces_trip_owner():
    from app.services.trip_service import TripService
    trip_id, owner_id = str(uuid4()), str(uuid4())
    class Repo:
        async def get_trip(self, value): return {"trip_id": value, "customer_id": owner_id}
    async def run():
        with pytest.raises(HTTPException) as error:
            await TripService(Repo(), object()).get_trip(trip_id, str(uuid4()))
        assert error.value.status_code == 403
    asyncio.run(run())