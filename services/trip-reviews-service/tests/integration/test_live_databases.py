"""Optional integration checks against dedicated PostgreSQL and MongoDB test instances.

Set TEST_DATABASE_URL and TEST_MONGODB_URL to enable these tests. They are
skipped in a lightweight environment without a running database server.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest

pytestmark = pytest.mark.integration


def _real_module_available(name: str) -> bool:
    # Other isolated tests may have installed an import-only stub in sys.modules.
    import sys
    cached = sys.modules.pop(name, None)
    keep_cached = True
    try:
        spec = importlib.util.find_spec(name)
        if spec is not None and cached is not None and getattr(cached, "__file__", None) is None:
            # Discard our import-only stub so the real package can be imported.
            keep_cached = False
        return spec is not None
    except (ImportError, ValueError):
        return False
    finally:
        if cached is not None and keep_cached:
            sys.modules[name] = cached


def test_customer_repository_against_postgresql(load_app):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL не задан; PostgreSQL integration test не запускался")
    if not _real_module_available("psycopg"):
        pytest.skip("Драйвер psycopg отсутствует; PostgreSQL integration test не запускался")

    load_app("customer-service")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base
    from app.models.customer import Customer
    from app.models.schemas import CustomerCreate
    from app.repositories.customer_repository import CustomerRepository
    from app.services.customer_service import CustomerService

    class Publisher:
        async def publish(self, *args, **kwargs):
            return None

    engine = create_engine(url, pool_pre_ping=True)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    customer_id = None
    try:
        Base.metadata.create_all(engine)
        with Session() as session:
            customer = asyncio.run(CustomerService(CustomerRepository(session), Publisher()).register(
                CustomerCreate(email=f"pr8-{uuid4().hex[:12]}@example.com", password="integration-password-123",
                               first_name="PostgreSQL", last_name="Integration")))
            customer_id = customer.customer_id
        with Session() as session:
            stored = session.get(Customer, customer_id)
            assert stored is not None
            assert stored.first_name == "PostgreSQL"
    finally:
        if customer_id:
            with Session() as session:
                row = session.get(Customer, customer_id)
                if row:
                    session.delete(row)
                    session.commit()
        engine.dispose()


@pytest.mark.asyncio
async def test_trip_repository_against_mongodb(load_app):
    url = os.getenv("TEST_MONGODB_URL")
    if not url:
        pytest.skip("TEST_MONGODB_URL не задан; MongoDB integration test не запускался")
    if not _real_module_available("pymongo"):
        pytest.skip("PyMongo отсутствует; MongoDB integration test не запускался")

    load_app("trip-reviews-service")
    from pymongo import AsyncMongoClient, ASCENDING
    from app.repositories.trip_repository import TripRepository

    client = AsyncMongoClient(url, serverSelectionTimeoutMS=5000, tz_aware=True)
    db_name = f"pr8_integration_{uuid4().hex}"
    database = client[db_name]
    try:
        await client.admin.command("ping")
        await database.reviews.create_index([("trip_id", ASCENDING)], unique=True)
        repository = TripRepository(database)
        booking_id, customer_id, tour_id, trip_id = (str(uuid4()) for _ in range(4))
        trip = {"trip_id": trip_id, "booking_id": booking_id, "customer_id": customer_id,
                "tour_id": tour_id, "status": "completed", "start_date": date.today().isoformat(),
                "end_date": date.today().isoformat(), "completed_at": datetime.now(timezone.utc),
                "travellers_count": 1}
        await repository.upsert_confirmed_trip(trip)
        found = await repository.get_trip(trip_id)
        assert found["booking_id"] == booking_id
        review = {"review_id": str(uuid4()), "trip_id": trip_id, "booking_id": booking_id,
                  "customer_id": customer_id, "tour_id": tour_id, "rating": 5,
                  "text": "MongoDB integration", "created_at": datetime.now(timezone.utc)}
        await repository.create_review(review)
        rating = await repository.recalculate_rating(tour_id)
        assert rating["rating_average"] == 5.0
        assert rating["reviews_count"] == 1
        assert (await repository.get_rating(tour_id))["tour_id"] == tour_id
    finally:
        await client.drop_database(db_name)
        await client.close()
