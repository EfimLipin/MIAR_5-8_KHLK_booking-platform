import importlib.util
import os
from datetime import date, datetime, timezone
from uuid import uuid4
import pytest

pytestmark = pytest.mark.integration

def _real_module_available(name: str) -> bool:
    import sys
    cached = sys.modules.pop(name, None)
    keep_cached = True
    try:
        spec = importlib.util.find_spec(name)
        if spec is not None and cached is not None and getattr(cached, "__file__", None) is None: keep_cached = False
        return spec is not None
    except (ImportError, ValueError): return False
    finally:
        if cached is not None and keep_cached: sys.modules[name] = cached

@pytest.mark.asyncio
async def test_trip_repository_against_mongodb():
    url = os.getenv("TEST_MONGODB_URL")
    if not url: pytest.skip("TEST_MONGODB_URL не задан")
    if not _real_module_available("pymongo"): pytest.skip("PyMongo отсутствует")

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
        trip = {"trip_id": trip_id, "booking_id": booking_id, "customer_id": customer_id, "tour_id": tour_id, "status": "completed", "start_date": date.today().isoformat(), "end_date": date.today().isoformat(), "completed_at": datetime.now(timezone.utc), "travellers_count": 1}
        await repository.upsert_confirmed_trip(trip)
        review = {"review_id": str(uuid4()), "trip_id": trip_id, "booking_id": booking_id, "customer_id": customer_id, "tour_id": tour_id, "rating": 5, "text": "MongoDB integration", "created_at": datetime.now(timezone.utc)}
        await repository.create_review(review)
        rating = await repository.recalculate_rating(tour_id)
        assert rating["rating_average"] == 5.0
    finally:
        await client.drop_database(db_name)
        await client.close()