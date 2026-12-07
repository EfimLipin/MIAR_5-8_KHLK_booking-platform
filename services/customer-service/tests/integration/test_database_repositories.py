from copy import deepcopy
import asyncio
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

pytestmark = pytest.mark.integration

class RecordingPublisher:
    def __init__(self): self.events = []
    async def publish(self, event_type, aggregate_id, payload, correlation_id=None):
        self.events.append({"event_type": event_type})

def test_customer_service_repository_persists_to_relational_database():
    from app.core.database import Base
    from app.models.customer import Customer
    from app.models.schemas import CustomerCreate
    from app.repositories.customer_repository import CustomerRepository
    from app.services.customer_service import CustomerService

    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    publisher = RecordingPublisher()
    try:
        with Session() as session:
            service = CustomerService(CustomerRepository(session), publisher)
            created = asyncio.run(service.register(CustomerCreate(
                email="integration@example.com", password="strong-password-123",
                first_name="Integration", last_name="Customer")))
            customer_id = created.customer_id
            
            updated, changed = asyncio.run(service.patch_profile(customer_id, {"phone": "+79990000000"}))
            assert updated.profile_version == 2
        with Session() as verification_session:
            stored = verification_session.get(Customer, customer_id)
            assert stored.phone == "+79990000000"
        assert [event["event_type"] for event in publisher.events] == ["customer.registered", "customer.profile.updated"]
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()