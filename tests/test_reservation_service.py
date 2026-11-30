from datetime import date, timedelta
import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def test_booking_idempotency_payment_cancel_expiry_and_walkin(load_service, monkeypatch):
    with load_service("services/reservation-booking-service") as svc:
        assert svc.client.get("/health").status_code == 200

        hotel_id = uuid.uuid4()
        room_type_id = uuid.uuid4()
        rate_plan_id = uuid.uuid4()

        hold_calls = []
        confirmed_holds = []
        released_holds = []
        expired_holds = []
        refund_calls = []
        delayed_msgs = []
        email_events = []

        def fake_quote(**_kwargs):
            return {
                "unit_price_snapshot": 1_000_000,
                "policy_snapshot_json": {"is_refundable": True, "free_cancel_hours": 24},
                "price": {
                    "nights": 2,
                    "room_subtotal": 2_000_000,
                    "service_charge": 100_000,
                    "vat_amount": 210_000,
                    "total_amount": 2_310_000,
                },
            }

        def fake_create_hold(**_kwargs):
            hid = str(uuid.uuid4())
            hold_calls.append(hid)
            return {"hold_id": hid}

        monkeypatch.setattr(svc.services, "fetch_quote", fake_quote)
        monkeypatch.setattr(svc.services, "create_hold", fake_create_hold)
        monkeypatch.setattr(svc.services, "confirm_hold", lambda hid: confirmed_holds.append(hid))
        monkeypatch.setattr(svc.services, "release_hold", lambda hid: released_holds.append(hid))
        monkeypatch.setattr(svc.services, "expire_hold", lambda hid: expired_holds.append(hid))
        monkeypatch.setattr(
            svc.services,
            "trigger_refund",
            lambda bid, amt, reason: refund_calls.append((bid, amt, reason)),
        )
        monkeypatch.setattr(
            svc.services,
            "publish_booking_delay_15m",
            lambda bid, hids: delayed_msgs.append((bid, hids)),
        )
        monkeypatch.setattr(
            svc.services,
            "publish_email_event",
            lambda *args, **kwargs: email_events.append((args, kwargs)),
        )

        customer = svc.set_actor(role="CUSTOMER", email="alice@example.com")
        checkin = date.today() + timedelta(days=10)
        checkout = checkin + timedelta(days=2)
        payload = {
            "hotel_id": str(hotel_id),
            "check_in_date": checkin.isoformat(),
            "check_out_date": checkout.isoformat(),
            "primary_guest_name": "Alice Customer",
            "primary_guest_phone": "0901234567",
            "primary_guest_email": "alice@example.com",
            "require_vat_invoice": True,
            "items": [
                {
                    "room_type_id": str(room_type_id),
                    "rate_plan_id": str(rate_plan_id),
                    "rooms_count": 1,
                    "num_adults": 2,
                    "num_children": 0,
                }
            ],
        }

        b1 = svc.client.post("/api/v1/bookings", json=payload, headers={"Idempotency-Key": "idem-001"})
        assert b1.status_code == 201
        b1_id = b1.json()["booking_id"]
        assert b1.json()["total_amount"] == 2_310_000
        assert b1.json()["status"] == "PENDING_PAYMENT"
        assert len(hold_calls) == 1
        assert len(delayed_msgs) == 1

        # Replaying the same Idempotency-Key must return the original booking without another hold.
        b1_dup = svc.client.post("/api/v1/bookings", json=payload, headers={"Idempotency-Key": "idem-001"})
        assert b1_dup.status_code == 201
        assert b1_dup.json()["booking_id"] == b1_id
        assert len(hold_calls) == 1

        pay_id = str(uuid.uuid4())
        paid_1 = svc.client.post(
            f"/api/v1/internal/bookings/{b1_id}/mark-paid",
            headers=INTERNAL_HEADERS,
            json={"paid_amount": 2_310_000, "payment_id": pay_id},
        )
        assert paid_1.status_code == 200
        assert paid_1.json()["status"] == "CONFIRMED"
        assert paid_1.json()["paid_amount"] == 2_310_000

        paid_dup = svc.client.post(
            f"/api/v1/internal/bookings/{b1_id}/mark-paid",
            headers=INTERNAL_HEADERS,
            json={"paid_amount": 2_310_000, "payment_id": pay_id},
        )
        assert paid_dup.status_code == 200
        assert paid_dup.json()["paid_amount"] == 2_310_000
        assert len(confirmed_holds) == 1

        otp_resp = svc.client.post(f"/api/v1/bookings/{b1_id}/otp", json={"purpose": "CANCEL"})
        assert otp_resp.status_code == 200
        otp_code = otp_resp.json()["dev_otp_code"]

        bad_cancel = svc.client.post(
            f"/api/v1/bookings/{b1_id}/cancel",
            json={"otp_code": "000000", "reason": "test"},
        )
        assert bad_cancel.status_code == 400

        ok_cancel = svc.client.post(
            f"/api/v1/bookings/{b1_id}/cancel",
            json={"otp_code": otp_code, "reason": "Change of plans"},
        )
        assert ok_cancel.status_code == 200
        assert ok_cancel.json()["status"] == "CANCELLED"
        assert len(released_holds) == 1
        assert len(refund_calls) == 1
        assert refund_calls[0][1] == 2_310_000

        b2 = svc.client.post("/api/v1/bookings", json=payload, headers={"Idempotency-Key": "idem-002"})
        assert b2.status_code == 201
        b2_id = b2.json()["booking_id"]
        with svc.session_factory() as db:
            expired = svc.services.expire_booking_if_pending(db, uuid.UUID(b2_id))
            assert expired.status.value == "EXPIRED"
        assert len(expired_holds) == 1

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        walkin = svc.client.post(
            "/api/v1/bookings/walk-in",
            json={
                "check_in_date": checkin.isoformat(),
                "check_out_date": checkout.isoformat(),
                "primary_guest_name": "Walk-In Guest",
                "primary_guest_phone": "0988777666",
                "paid_amount": 2_310_000,
                "items": payload["items"],
            },
        )
        assert walkin.status_code == 201
        assert walkin.json()["source"] == "WALK_IN"
        assert walkin.json()["status"] == "CONFIRMED"
        assert customer.user_id is not None
