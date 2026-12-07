"""Shared test helpers. External brokers are deliberately not contacted by tests."""
from __future__ import annotations

import importlib
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _install_optional_dependency_stubs() -> None:
    """Provide only import-time symbols when infra packages are absent.

    Tests inject publishers/repositories and never use these stubs for network I/O.
    The production requirements.txt still installs the real packages.
    """
    if "aio_pika" not in sys.modules:
        try:
            import aio_pika  # noqa: F401
        except ModuleNotFoundError:
            aio = types.ModuleType("aio_pika")
            class ExchangeType:
                DIRECT = "direct"
            class DeliveryMode:
                PERSISTENT = 2
            class IncomingMessage:  # pragma: no cover - import-time type only
                pass
            class Message:  # pragma: no cover - publisher is replaced in tests
                def __init__(self, **kwargs):
                    self.__dict__.update(kwargs)
            async def connect_robust(*args, **kwargs):  # pragma: no cover
                raise RuntimeError("RabbitMQ connection is disabled in isolated tests")
            aio.ExchangeType = ExchangeType
            aio.DeliveryMode = DeliveryMode
            aio.IncomingMessage = IncomingMessage
            aio.Message = Message
            aio.connect_robust = connect_robust
            sys.modules["aio_pika"] = aio

    if "pymongo" not in sys.modules:
        try:
            import pymongo  # noqa: F401
        except ModuleNotFoundError:
            mongo = types.ModuleType("pymongo")
            class ReturnDocument:
                AFTER = "after"
            class AsyncMongoClient:  # pragma: no cover - not used in isolated tests
                def __init__(self, *args, **kwargs):
                    raise RuntimeError("MongoDB network connection is disabled in isolated tests")
            mongo.ReturnDocument = ReturnDocument
            mongo.ASCENDING = 1
            mongo.AsyncMongoClient = AsyncMongoClient
            errors = types.ModuleType("pymongo.errors")
            class DuplicateKeyError(Exception):
                pass
            errors.DuplicateKeyError = DuplicateKeyError
            mongo.errors = errors
            sys.modules["pymongo"] = mongo
            sys.modules["pymongo.errors"] = errors



def load_service(service_name: str):
    """Load either service in isolation despite both Docker apps being named app."""
    if service_name not in {"customer-service", "trip-reviews-service"}:
        raise ValueError(f"Unknown service: {service_name}")
    for module_name in list(sys.modules):
        if module_name == "app" or module_name.startswith("app."):
            del sys.modules[module_name]

    _install_optional_dependency_stubs()
    service_path = ROOT / service_name
    sys.path.insert(0, str(service_path))
    os.environ.setdefault("JWT_SECRET_KEY", "pr8-test-secret-key-at-least-32-characters-long")
    os.environ.setdefault("JWT_ALGORITHM", "HS256")
    os.environ.setdefault("RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/")
    os.environ.setdefault("RABBITMQ_EXCHANGE", "travel.events")
    if service_name == "customer-service":
        os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
    else:
        os.environ.setdefault("MONGODB_URL", "mongodb://127.0.0.1:27017/")
        os.environ.setdefault("MONGODB_DATABASE", "pr8_test")
    return importlib.import_module("app")


@pytest.fixture
def load_app():
    return load_service
