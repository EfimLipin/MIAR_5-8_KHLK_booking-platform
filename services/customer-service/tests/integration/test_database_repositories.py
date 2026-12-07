"""Integration tests for application/service/repository/persistence adapters.

The customer repository uses a real SQLAlchemy SQLite test database.  The trip
repository is exercised against an async Mongo-compatible in-memory adapter so
that its query/update/aggregation contract can run without a MongoDB daemon.
The adapter is test-only and is not shipped as production code.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest

pytestmark = pytest.mark.integration


class RecordingPublisher:
    def __init__(self):
        self.events = []

    async def publish(self, event_type, aggregate_id, payload, correlation_id=None):
        self.events.append({"event_type": event_type, "aggregate_id": aggregate_id,
                            "payload": deepcopy(payload), "correlation_id": correlation_id})


def test_customer_service_repository_persists_to_relational_database(load_app):
    load_app("customer-service")
    from app.core.database import Base
    from app.models.customer import Customer
    from app.models.schemas import CustomerCreate
    from app.repositories.customer_repository import CustomerRepository
    from app.services.customer_service import CustomerService

    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    publisher = RecordingPublisher()
    try:
        with Session() as session:
            service = CustomerService(CustomerRepository(session), publisher)
            created = __import__("asyncio").run(service.register(CustomerCreate(
                email="integration@example.com", password="strong-password-123",
                first_name="Integration", last_name="Customer")))
            customer_id = created.customer_id
            assert CustomerRepository(session).get_by_email("integration@example.com").customer_id == customer_id

            updated, changed = __import__("asyncio").run(service.patch_profile(
                customer_id, {"phone": "+79990000000"}))
            assert updated.profile_version == 2
            assert changed == ["phone"]

        # A new session proves that changes were committed, not just held in an ORM object.
        with Session() as verification_session:
            stored = verification_session.get(Customer, customer_id)
            assert stored is not None
            assert stored.phone == "+79990000000"
            assert stored.profile_version == 2

        assert [event["event_type"] for event in publisher.events] == [
            "customer.registered", "customer.profile.updated"]
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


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
                if "$in" in expected and actual not in expected["$in"]:
                    return False
                if "$lt" in expected and not (actual is not None and actual < expected["$lt"]):
                    return False
            elif actual != expected:
                return False
        return True
    async def find_one(self, query, projection=None):
        for doc in self.documents:
            if self._matches(doc, query):
                return deepcopy(doc)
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
    async def aggregate(self, pipeline):
        # Match PyMongo AsyncCollection.aggregate(): await the command first,
        # then consume the returned async cursor with to_list().
        match = pipeline[0]["$match"]
        rows = [d for d in self.documents if self._matches(d, match)]
        if not rows:
            return _Cursor([])
        ratings = [row["rating"] for row in rows]
        group = {"_id": rows[0].get("tour_id"), "rating_average": sum(ratings) / len(ratings),
                 "reviews_count": len(ratings)}
        return _Cursor([group])


class _Database:
    def __init__(self):
        self.trips = _Collection("trips")
        self.reviews = _Collection("reviews")
        self.ratings = _Collection("ratings")
        self.customer_profiles = _Collection("customer_profiles")
        self.processed_messages = _Collection("processed_messages")
        self.outbox = _Collection("outbox")


def test_trip_service_and_mongo_repository_complete_review_rating_flow(load_app):
    load_app("trip-reviews-service")
    from app.repositories.trip_repository import TripRepository
    from app.services.trip_service import TripService
    import asyncio

    async def run():
        database = _Database()
        repository = TripRepository(database)
        publisher = RecordingPublisher()
        service = TripService(repository, publisher)
        booking_id, customer_id, tour_id = str(uuid4()), str(uuid4()), str(uuid4())
        today = date.today()
        await service.handle_event("booking.confirmed", {
            "booking_id": booking_id, "customer_id": customer_id, "tour_id": tour_id,
            "start_date": (today - timedelta(days=10)).isoformat(),
            "end_date": (today - timedelta(days=2)).isoformat(), "travellers_count": 2,
        })
        trip = await repository.get_trip_by_booking(booking_id)
        assert trip is not None
        assert trip["customer_id"] == customer_id

        completed = await service.complete_due_trips(today)
        assert completed == [trip["trip_id"]]
        trip = await repository.get_trip(trip["trip_id"])
        assert trip["status"] == "completed"

        review = await service.create_review(trip, customer_id, 4, "Хорошая поездка.", "integration-corr")
        stored_review = await repository.get_review(review["review_id"])
        rating = await repository.get_rating(tour_id)
        assert stored_review["rating"] == 4
        assert rating["rating_average"] == 4.0
        assert rating["reviews_count"] == 1
        assert [x["event_type"] for x in publisher.events] == [
            "trip.completed", "review.created", "tour.rating.updated"]

    asyncio.run(run())


# `SimpleNamespace` is intentionally imported after the helper classes above so
# the test adapter remains small and easy to read.
from types import SimpleNamespace
