import asyncio
import importlib.util
import os
from uuid import uuid4
import pytest

pytestmark = pytest.mark.integration

def _real_module_available(name: str) -> bool:
    import sys
    cached = sys.modules.pop(name, None)
    keep_cached = True
    try:
        spec = importlib.util.find_spec(name)
        if spec is not None and cached is not None and getattr(cached, "__file__", None) is None:
            keep_cached = False
        return spec is not None
    except (ImportError, ValueError):
        return False
    finally:
        if cached is not None and keep_cached: sys.modules[name] = cached

def test_customer_repository_against_postgresql():
    url = os.getenv("TEST_DATABASE_URL")
    if not url: pytest.skip("TEST_DATABASE_URL не задан")
    if not _real_module_available("psycopg"): pytest.skip("Драйвер psycopg отсутствует")

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base
    from app.models.customer import Customer
    from app.models.schemas import CustomerCreate
    from app.repositories.customer_repository import CustomerRepository
    from app.services.customer_service import CustomerService

    class Publisher:
        async def publish(self, *args, **kwargs): return None

    engine = create_engine(url, pool_pre_ping=True)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    customer_id = None
    try:
        Base.metadata.create_all(engine)
        with Session() as session:
            customer = asyncio.run(CustomerService(CustomerRepository(session), Publisher()).register(
                CustomerCreate(email=f"pr8-{uuid4().hex[:12]}@example.com", password="integration-password-123", first_name="PostgreSQL", last_name="Integration")))
            customer_id = customer.customer_id
        with Session() as session:
            stored = session.get(Customer, customer_id)
            assert stored is not None
    finally:
        if customer_id:
            with Session() as session:
                row = session.get(Customer, customer_id)
                if row: session.delete(row); session.commit()
        engine.dispose()