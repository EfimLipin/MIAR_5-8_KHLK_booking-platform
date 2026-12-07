import pytest
from pathlib import Path

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]

def test_customer_service_has_exactly_four_pr6_routes():
    source = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    assert source.count('@router.post("/customers"') == 1
    assert source.count('@router.post("/auth/tokens"') == 1
    assert source.count('@router.get("/customers/{customer_id}"') == 1
    assert source.count('@router.patch("/customers/{customer_id}"') == 1

def test_pr5_event_types_are_present_in_implementation():
    customer = (ROOT / "app/services/customer_service.py").read_text(encoding="utf-8")
    for event in ("customer.registered", "customer.profile.updated"):
        assert event in customer