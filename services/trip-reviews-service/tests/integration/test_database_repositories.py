from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4
import asyncio
import pytest

pytestmark = pytest.mark.integration


class RecordingPublisher:
    def __init__(self):
        self.events = []

    async def publish(self, event_type, aggregate_id, payload, correlation_id=None):
        self.events.append({"event_type": event_type})


class _Cursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self._offset = 0
        self._limit = None

    def sort(self, field, direction):
        self.rows.sort(key=lambda row: row.get(field), reverse=direction < 0)
        return self

    def skip(self, offset):
        self._offset = offset
        return self

    def limit(self, count):
        self._limit = count
        return self

    async def to_list(self, length=None):
        end = None if self._limit is None else self._offset + self._limit
        rows = self.rows[self._offset:end]
        return deepcopy(rows[:length] if length is not None else rows)


class _Collection:
    def __init__(self, name):
        self.name = name
        self.documents = []

    @staticmethod
    def _matches(doc, query):
        for key, expected in query.items():
            actual = doc.get(key)
            if isinstance(expected, dict):
                if "$in" in expected and actual not in expected["$in"]: return False
                if "$lt" in expected and not (actual is not None and actual < expected["$lt"]): return False
            elif actual != expected:
                return False
        return True

    async def find_one(self, query, projection=None):
        for doc in self.documents:
            if self._matches(doc, query): return deepcopy(doc)
        return None

    async def insert_one(self, document):
        if self.name == "reviews" and any(x.get("trip_id") == document.get("trip_id") for x in self.documents):
            from pymongo.errors import DuplicateKeyError
            raise DuplicateKeyError("unique trip_id index")
        self.documents.append(deepcopy(document))
        return SimpleNamespace(inserted_id=len(self.documents))

    def find(self, query, projection=None):
        return _Cursor([doc for doc in self.documents if self._matches(doc, query)])

    async def count_documents(self, query):
        return sum(self._matches(doc, query) for doc in self.documents)

    async def find_one_and_update(self, query, update, upsert=False, return_document=None, projection=None):
        for doc in self.documents:
            if self._matches(doc, query):
                doc.update(deepcopy(update.get("$set", {})))
                return deepcopy(doc)
        if upsert:
            doc = deepcopy(update.get("$setOnInsert", {}))
            doc.update(deepcopy(update.get("$set", {})))
            self.documents.append(doc)
            return deepcopy(doc)
        return None

    async def update_one(self, query, update, upsert=False):
        for doc in self.documents:
            if self._matches(doc, query):
                doc.update(deepcopy(update.get("$set", {})))
                return SimpleNamespace(matched_count=1, modified_count=1, upserted_id=None)
        if upsert:
            doc = deepcopy(update.get("$setOnInsert", {}))
            doc.update(deepcopy(update.get("$set", {})))
            self.documents.append(doc)
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=len(self.documents))
        return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=None)

    def aggregate(self, pipeline):
        match = pipeline[0]["$match"]
        rows = [d for d in self.documents if self._matches(d, match)]
        if not rows:
            return _Cursor([])
        ratings = [row["rating"] for row in rows]
        group = {
            "_id": rows[0].get("tour_id"),
            "tour_id": rows[0].get("tour_id"),
            "rating_average": sum(ratings) / len(ratings),
            "reviews_count": len(ratings)
        }
        return _Cursor([group])


class _Database:
    def __init__(self):
        self.trips = _Collection("trips")
        self.reviews = _Collection("reviews")
        self.ratings = _Collection("ratings")
        self.customer_profiles = _Collection("customer_profiles")
        self.processed_messages = _Collection("processed_messages")
        self.outbox = _Collection("outbox")


def test_trip_service_and_mongo_repository_complete_review_rating_flow():
    from app.repositories.trip_repository import TripRepository
    from app.services.trip_service import TripService

    async def run():
        database = _Database()
        repository = TripRepository(database)
        publisher = RecordingPublisher()
        service = TripService(repository, publisher)
        booking_id, customer_id, tour_id = str(uuid4()), str(uuid4()), str(uuid4())
        today = date.today()

        await service.handle_event("booking.confirmed", {
            "booking_id": booking_id, "customer_id": customer_id, "tour_id": tour_id,
            "start_date": (today - timedelta(days=10)).isoformat(), "end_date": (today - timedelta(days=2)).isoformat(),
            "travellers_count": 2,
        })

        await service.complete_due_trips(today)

        trip = await repository.get_trip_by_booking(booking_id)

        review = await service.create_review(trip, customer_id, 4, "Хорошая поездка.", "integration-corr")
        rating = await repository.get_rating(tour_id)

        assert rating["rating_average"] == 4.0
        assert [x["event_type"] for x in publisher.events] == ["trip.completed", "review.created",
                                                               "tour.rating.updated"]

    asyncio.run(run())