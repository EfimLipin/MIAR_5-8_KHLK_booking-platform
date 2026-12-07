import sys
import types
import pytest

def _install_optional_dependency_stubs():
    if "pymongo" not in sys.modules:
        try:
            import pymongo
        except ModuleNotFoundError:
            mongo = types.ModuleType("pymongo")
            mongo.ASCENDING = 1
            sys.modules["pymongo"] = mongo

@pytest.fixture(autouse=True)
def setup_environment(monkeypatch):
    _install_optional_dependency_stubs()
    monkeypatch.setenv("JWT_SECRET_KEY", "pr8-test-secret-key-at-least-32-characters-long")
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")