from datetime import date, datetime, timedelta, timezone
from uuid import uuid4, uuid5, NAMESPACE_URL
import asyncio
import pytest

pytestmark = pytest.mark.unit

def test_booking_to_review_to_rating_chain():
    from app.services.trip_service import TripService
    class FakeRepo:
        def __init__(self): self.trip = None; self.review = None; self.rating = None
        async def upsert_confirmed_trip(self, trip): self.trip = trip; return trip
        async def due_trips(self, on_date):
            if self.trip and self.trip["status"] in {"planned", "active"} and self.trip["end_date"] < on_date.isoformat(): return [self.trip]
            return []
        async def mark_completed(self, trip_id, completed_at):
            if not self.trip or self.trip["trip_id"] != trip_id: return None
            self.trip["status"] = "completed"; self.trip["completed_at"] = completed_at; return self.trip
        async def create_review(self, review): self.review = review; return review
        async def recalculate_rating(self, tour_id):
            self.rating = {"tour_id": tour_id, "rating_average": float(self.review["rating"]), "reviews_count": 1, "calculated_at": datetime.now(timezone.utc)}
            return self.rating
    class FakePublisher:
        def __init__(self): self.events = []
        async def publish(self, event_type, aggregate_id, payload, correlation_id=None): self.events.append({"event_type": event_type, "payload": payload})

    async def run():
        repo, publisher = FakeRepo(), FakePublisher()
        service = TripService(repo, publisher)
        booking_id, customer_id, tour_id = str(uuid4()), str(uuid4()), str(uuid4())
        today = date.today()
        await service.handle_event("booking.confirmed", {
            "booking_id": booking_id, "customer_id": customer_id, "tour_id": tour_id,
            "start_date": (today - timedelta(days=14)).isoformat(), "end_date": (today - timedelta(days=7)).isoformat(), "travellers_count": 1,
        })
        await service.complete_due_trips(today)
        review = await service.create_review(repo.trip, customer_id, 5, "Тур понравился.", "corr-1")
        assert review["trip_id"] == repo.trip["trip_id"]
        assert publisher.events[-1]["payload"]["rating_average"] == 5.0
    asyncio.run(run())