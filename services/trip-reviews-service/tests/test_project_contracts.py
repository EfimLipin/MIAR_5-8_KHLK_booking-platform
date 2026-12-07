import pytest
from pathlib import Path

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]

def test_trip_reviews_service_has_exactly_five_pr6_routes():
    source = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    for route in ('@router.get("/trips"', '@router.get("/trips/{trip_id}"', '@router.post("/trips/{trip_id}/reviews"', '@router.get("/reviews/{review_id}"', '@router.get("/tours/{tour_id}/rating"'):
        assert source.count(route) == 1

def test_pr5_event_types_are_present_in_implementation():
    trip_service = (ROOT / "app/services/trip_service.py").read_text(encoding="utf-8")
    consumer = (ROOT / "app/messaging/consumer.py").read_text(encoding="utf-8")
    for event in ("booking.confirmed", "booking.cancelled", "documents.ready", "trip.completed", "review.created", "tour.rating.updated"):
        assert event in trip_service or event in consumer
    assert "customer.profile.updated" in consumer

def test_rabbit_topology_is_durable_direct_and_manual_ack():
    consumer = (ROOT / "app/messaging/consumer.py").read_text(encoding="utf-8")
    publisher = (ROOT / "app/messaging/publisher.py").read_text(encoding="utf-8")
    assert "ExchangeType.DIRECT" in consumer
    assert "durable=True" in consumer
    assert "message.process(requeue=False)" in consumer
    assert "DeliveryMode.PERSISTENT" in publisher

def test_booking_sync_contract_matches_pr6():
    client = (ROOT / "app/services/booking_client.py").read_text(encoding="utf-8")
    assert "/api/v1/bookings/{booking_id}/review-eligibility" in client
    assert '"Authorization": authorization' in client