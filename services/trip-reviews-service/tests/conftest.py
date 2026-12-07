import sys
import types
import pytest

def _install_optional_dependency_stubs():
    if "sqlalchemy" not in sys.modules:
        try:
            import sqlalchemy
        except ModuleNotFoundError:
            pass # SQLAlchemy не нужен для тестов поездок, но если где-то импортируется, стаб можно добавить

@pytest.fixture(autouse=True)
def setup_environment(monkeypatch):
    _install_optional_dependency_stubs()
    monkeypatch.setenv("JWT_SECRET_KEY", "pr8-test-secret-key-at-least-32-characters-long")
    monkeypatch.setenv("MONGODB_URL", "mongodb://127.0.0.1:27017/")
    monkeypatch.setenv("MONGODB_DATABASE", "pr8_test")