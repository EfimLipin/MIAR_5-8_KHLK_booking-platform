from types import SimpleNamespace
from uuid import uuid4
import pytest
import asyncio
from fastapi import HTTPException

pytestmark = pytest.mark.unit

def test_customer_registration_normalizes_email_and_publishes_event():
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
    asyncio.run(run())

def test_customer_duplicate_email_returns_409():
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
    asyncio.run(run())

def test_customer_authentication_checks_password_and_account_status():
    from app.core.security import hash_password
    from app.services.customer_service import CustomerService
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

def test_customer_patch_updates_version_and_publishes_changed_fields():
    from app.services.customer_service import CustomerService
    customer = SimpleNamespace(customer_id=str(uuid4()), first_name="Old", last_name="Person", phone=None, profile_version=1, updated_at=None, account_status="active")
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
    asyncio.run(run())