"""Unit tests for individual business rules; no external systems are contacted."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from pydantic import ValidationError


pytestmark = pytest.mark.unit

def test_customer_registration_normalizes_email_and_publishes_event(load_app):
    load_app("customer-service")
    from app.models.schemas import CustomerCreate
    from app.services.customer_service import CustomerService

    class Repo:
        def __init__(self): self.items = {}
        def get_by_email(self, email): return next((x for x in self.items.values() if x.email == email), None)
        def create(self, customer): self.items[customer.customer_id] = customer; return customer
    class Publisher:
        def __init__(self): self.events = []
        async def publish(self, *args, **kwargs): self.events.append((args, kwargs))
    async def run():
        repo, publisher = Repo(), Publisher()
        service = CustomerService(repo, publisher)
        data = CustomerCreate(email="ALICE@example.com", password="strong-password-123", first_name=" Alice ", last_name=" Example ")
        customer = await service.register(data)
        assert customer.email == "alice@example.com"
        assert customer.first_name == "Alice"
        assert customer.password_hash != data.password
        assert publisher.events[0][0][0] == "customer.registered"
    import asyncio
    asyncio.run(run())


def test_customer_duplicate_email_returns_409(load_app):
    load_app("customer-service")
    from app.models.schemas import CustomerCreate
    from app.services.customer_service import CustomerService
    class Repo:
        def get_by_email(self, email): return object()
    class Publisher: pass
    async def run():
        service = CustomerService(Repo(), Publisher())
        with pytest.raises(HTTPException) as error:
            await service.register(CustomerCreate(email="a@example.com", password="strong-password-123", first_name="A", last_name="B"))
        assert error.value.status_code == 409
    import asyncio
    asyncio.run(run())


def test_customer_authentication_checks_password_and_account_status(load_app):
    load_app("customer-service")
    from app.models.schemas import CustomerCreate
    from app.services.customer_service import CustomerService
    from app.core.security import hash_password
    customer = SimpleNamespace(customer_id=str(uuid4()), email="a@example.com", password_hash=hash_password("strong-password-123"), account_status="active")
    class Repo:
        def get_by_email(self, email): return customer
    service = CustomerService(Repo(), object())
    token = service.authenticate("A@example.com", "strong-password-123")
    assert token["customer_id"] == customer.customer_id
    with pytest.raises(HTTPException) as error:
        service.authenticate("a@example.com", "incorrect-password")
    assert error.value.status_code == 401
    customer.account_status = "blocked"
    with pytest.raises(HTTPException) as error:
        service.authenticate("a@example.com", "strong-password-123")
    assert error.value.status_code == 403


def test_customer_patch_updates_version_and_publishes_changed_fields(load_app):
    load_app("customer-service")
    from app.services.customer_service import CustomerService
    customer = SimpleNamespace(customer_id=str(uuid4()), first_name="Old", last_name="Person", phone=None,
                               profile_version=1, updated_at=None, account_status="active")
    class Repo:
        def get_by_id(self, customer_id): return customer
        def update(self, obj): return obj
    class Publisher:
        def __init__(self): self.events=[]
        async def publish(self, *args, **kwargs): self.events.append(args)
    async def run():
        publisher = Publisher()
        service = CustomerService(Repo(), publisher)
        updated, changed = await service.patch_profile(customer.customer_id, {"first_name": "New"})
        assert updated.first_name == "New"
        assert updated.profile_version == 2
        assert changed == ["first_name"]
        assert publisher.events[0][0] == "customer.profile.updated"
    import asyncio
    asyncio.run(run())


def test_review_schema_rejects_invalid_rating_and_empty_text(load_app):
    load_app("trip-reviews-service")
    from app.models.schemas import ReviewCreate
    with pytest.raises(ValidationError):
        ReviewCreate(rating=6, text="too high")
    with pytest.raises(ValidationError):
        ReviewCreate(rating=5, text="   ")


def test_trip_service_rejects_review_before_trip_completion(load_app):
    load_app("trip-reviews-service")
    from app.services.trip_service import TripService
    trip = {"trip_id": str(uuid4()), "booking_id": str(uuid4()), "customer_id": str(uuid4()),
            "tour_id": str(uuid4()), "status": "active"}
    class Repo:
        async def create_review(self, review): raise AssertionError("review must not be persisted")
    async def run():
        with pytest.raises(HTTPException) as error:
            await TripService(Repo(), object()).create_review(trip, trip["customer_id"], 5, "Review", "corr")
        assert error.value.status_code == 409
    import asyncio
    asyncio.run(run())


def test_trip_service_enforces_trip_owner(load_app):
    load_app("trip-reviews-service")
    from app.services.trip_service import TripService
    trip_id, owner_id = str(uuid4()), str(uuid4())
    class Repo:
        async def get_trip(self, value): return {"trip_id": value, "customer_id": owner_id}
    async def run():
        with pytest.raises(HTTPException) as error:
            await TripService(Repo(), object()).get_trip(trip_id, str(uuid4()))
        assert error.value.status_code == 403
    import asyncio
    asyncio.run(run())
