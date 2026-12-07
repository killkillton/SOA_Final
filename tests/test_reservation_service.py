from datetime import date, datetime, time, timedelta
import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def _setup_booking_mocks(svc, monkeypatch):
    state = {
        "hold_calls": [],
        "confirmed_holds": [],
        "released_holds": [],
        "expired_holds": [],
        "cancel_settlements": [],
        "modify_settlements": [],
        "invalidated_stays": [],
        "vat_registrations": [],
        "stays_by_booking": {},
        "delayed_msgs": [],
        "email_events": [],
        "quote_total": 2_310_000,
        "quote_policy": {
            "is_refundable": True,
            "free_cancel_hours": 48,
            "cancellation_penalty_rate": "0.5000",
            "check_in_time": "14:00",
        },
    }

    def fake_quote(**_kwargs):
        return {
            "commission_rate": "0.1500",
            "unit_price_snapshot": 1_000_000,
            "policy_snapshot_json": dict(state["quote_policy"]),
            "price": {
                "nights": 2,
                "room_subtotal": 2_000_000,
                "service_charge": 100_000,
                "vat_amount": 210_000,
                "total_amount": state["quote_total"],
            },
        }

    def fake_create_hold(**_kwargs):
        hid = str(uuid.uuid4())
        state["hold_calls"].append(hid)
        return {"hold_id": hid}

    monkeypatch.setattr(svc.services, "fetch_quote", fake_quote)
    monkeypatch.setattr(svc.services, "create_hold", fake_create_hold)
    monkeypatch.setattr(svc.services, "confirm_hold", lambda hid: state["confirmed_holds"].append(hid))
    monkeypatch.setattr(
        svc.services,
        "release_hold",
        lambda hid, from_date=None: state["released_holds"].append((hid, from_date)),
    )
    monkeypatch.setattr(svc.services, "expire_hold", lambda hid: state["expired_holds"].append(hid))
    monkeypatch.setattr(
        svc.services,
        "get_stays_by_booking",
        lambda bid: state["stays_by_booking"].get(str(bid), []),
    )
    monkeypatch.setattr(
        svc.services,
        "invalidate_stays_for_booking",
        lambda bid, reason_status="CANCELLED": state["invalidated_stays"].append((str(bid), reason_status)) or [],
    )
    monkeypatch.setattr(
        svc.services,
        "trigger_cancel_settlement",
        lambda **kwargs: state["cancel_settlements"].append(kwargs) or {"refund_status": "COMPLETED"},
    )
    monkeypatch.setattr(
        svc.services,
        "trigger_modify_settlement",
        lambda **kwargs: state["modify_settlements"].append(kwargs) or {"refund_status": "COMPLETED"},
    )
    monkeypatch.setattr(
        svc.services,
        "register_vat_invoice_internal",
        lambda *args, **kwargs: state["vat_registrations"].append((args, kwargs)) or {},
    )
    monkeypatch.setattr(
        svc.services,
        "publish_booking_delay_15m",
        lambda bid, hids: state["delayed_msgs"].append((bid, hids)),
    )
    monkeypatch.setattr(
        svc.services,
        "publish_email_event",
        lambda *args, **kwargs: state["email_events"].append((args, kwargs)),
    )
    monkeypatch.setattr(svc.services, "publish_booking_event", lambda *args, **kwargs: None)
    return state


def test_booking_idempotency_payment_cancel_expiry_and_walkin(load_service, monkeypatch):
    with load_service("services/reservation-booking-service") as svc:
        assert svc.client.get("/health").status_code == 200
        mocks = _setup_booking_mocks(svc, monkeypatch)

        hotel_id = uuid.uuid4()
        room_type_id = uuid.uuid4()
        rate_plan_id = uuid.uuid4()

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
            "vat_info": {
                "buyer_name": "ABC Tech",
                "buyer_tax_code": "0312345678",
                "buyer_address": "1 Le Loi",
                "receiver_email": "tax@abc.vn",
            },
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
        assert b1.json()["source"] == "OTA"
        assert b1.json()["total_amount"] == 2_310_000
        assert b1.json()["status"] == "PENDING_PAYMENT"
        assert len(mocks["hold_calls"]) == 1
        assert len(mocks["delayed_msgs"]) == 1
        assert len(mocks["vat_registrations"]) == 1

        # Replaying the same Idempotency-Key must return the original booking without another hold.
        b1_dup = svc.client.post("/api/v1/bookings", json=payload, headers={"Idempotency-Key": "idem-001"})
        assert b1_dup.status_code == 201
        assert b1_dup.json()["booking_id"] == b1_id
        assert len(mocks["hold_calls"]) == 1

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
        assert len(mocks["confirmed_holds"]) == 1

        preview = svc.client.get(f"/api/v1/bookings/{b1_id}/cancel-preview")
        assert preview.status_code == 200
        assert preview.json()["can_cancel"] is True
        assert preview.json()["refund_amount"] == 2_310_000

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
        assert ok_cancel.json()["refunded_amount"] == 2_310_000
        assert len(mocks["released_holds"]) == 1
        assert len(mocks["invalidated_stays"]) == 1
        assert len(mocks["cancel_settlements"]) == 1
        assert mocks["cancel_settlements"][0]["refund_amount"] == 2_310_000

        b2 = svc.client.post("/api/v1/bookings", json=payload, headers={"Idempotency-Key": "idem-002"})
        assert b2.status_code == 201
        b2_id = b2.json()["booking_id"]
        with svc.session_factory() as db:
            expired = svc.services.expire_booking_if_pending(db, uuid.UUID(b2_id))
            assert expired.status.value == "EXPIRED"
        assert len(mocks["expired_holds"]) == 1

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


def test_cancel_penalty_deposit_cap_and_checked_in_block(load_service, monkeypatch):
    with load_service("services/reservation-booking-service") as svc:
        mocks = _setup_booking_mocks(svc, monkeypatch)
        mocks["quote_total"] = 1_000_000

        hotel_id = uuid.uuid4()
        customer = svc.set_actor(role="CUSTOMER", email="cap@example.com")
        # Check-in tomorrow -> within 48h penalty window (50% of 1,000,000 = 500,000 penalty).
        checkin = date.today() + timedelta(days=1)
        checkout = checkin + timedelta(days=1)
        b_resp = svc.client.post(
            "/api/v1/bookings",
            headers={"Idempotency-Key": "idem-cap"},
            json={
                "hotel_id": str(hotel_id),
                "check_in_date": checkin.isoformat(),
                "check_out_date": checkout.isoformat(),
                "primary_guest_name": "Cap Guest",
                "primary_guest_phone": "0900111222",
                "items": [
                    {
                        "room_type_id": str(uuid.uuid4()),
                        "rate_plan_id": str(uuid.uuid4()),
                        "rooms_count": 1,
                        "num_adults": 1,
                    }
                ],
            },
        )
        assert b_resp.status_code == 201
        bid = b_resp.json()["booking_id"]

        # Deposit 300,000 VND (PARTIALLY_PAID). Scheduled penalty 500,000 -> retained 300,000, refund 0!
        svc.client.post(
            f"/api/v1/internal/bookings/{bid}/mark-paid",
            headers=INTERNAL_HEADERS,
            json={"paid_amount": 300_000, "payment_id": str(uuid.uuid4())},
        )
        preview = svc.client.get(f"/api/v1/bookings/{bid}/cancel-preview").json()
        assert preview["scheduled_penalty_amount"] == 500_000
        assert preview["retained_penalty_amount"] == 300_000
        assert preview["refund_amount"] == 0
        assert preview["free_cancel_deadline"] is not None

        # If stay is CHECKED_IN, cancel preview and cancel must both block!
        mocks["stays_by_booking"][bid] = [{"status": "CHECKED_IN"}]
        blocked_preview = svc.client.get(f"/api/v1/bookings/{bid}/cancel-preview").json()
        assert blocked_preview["can_cancel"] is False
        otp_code = svc.client.post(f"/api/v1/bookings/{bid}/otp", json={"purpose": "CANCEL"}).json()["dev_otp_code"]
        assert (
            svc.client.post(
                f"/api/v1/bookings/{bid}/cancel",
                json={"otp_code": otp_code},
            ).status_code
            == 409
        )

        # Also if booking itself is transitioned to CHECKED_IN, cancel must be rejected 409.
        mocks["stays_by_booking"][bid] = []
        assert (
            svc.client.post(f"/api/v1/internal/bookings/{bid}/check-in", headers=INTERNAL_HEADERS).status_code
            == 200
        )
        assert (
            svc.client.post(f"/api/v1/bookings/{bid}/cancel", json={"otp_code": otp_code}).status_code
            == 409
        )
        assert customer.user_id is not None


def test_modify_price_diff_and_noshow_partial_release_and_auto_cutoff(load_service, monkeypatch):
    with load_service("services/reservation-booking-service") as svc:
        mocks = _setup_booking_mocks(svc, monkeypatch)
        hotel_id = uuid.uuid4()
        svc.set_actor(role="CUSTOMER", email="mod@example.com")

        checkin = date.today() + timedelta(days=5)
        checkout = checkin + timedelta(days=2)
        items = [
            {
                "room_type_id": str(uuid.uuid4()),
                "rate_plan_id": str(uuid.uuid4()),
                "rooms_count": 1,
                "num_adults": 2,
            }
        ]
        b = svc.client.post(
            "/api/v1/bookings",
            headers={"Idempotency-Key": "idem-mod"},
            json={
                "hotel_id": str(hotel_id),
                "check_in_date": checkin.isoformat(),
                "check_out_date": checkout.isoformat(),
                "primary_guest_name": "Mod Guest",
                "primary_guest_phone": "0912345678",
                "require_vat_invoice": True,
                "items": items,
            },
        ).json()
        bid = b["booking_id"]
        svc.client.post(
            f"/api/v1/internal/bookings/{bid}/mark-paid",
            headers=INTERNAL_HEADERS,
            json={"paid_amount": 2_310_000, "payment_id": str(uuid.uuid4())},
        )

        # Modify to higher total (3,000,000) -> status transitions CONFIRMED -> PARTIALLY_PAID.
        mocks["quote_total"] = 3_000_000
        up_mod = svc.client.patch(
            f"/api/v1/bookings/{bid}/modify",
            json={
                "check_in_date": checkin.isoformat(),
                "check_out_date": (checkout + timedelta(days=1)).isoformat(),
                "items": items,
            },
        )
        assert up_mod.status_code == 200
        assert up_mod.json()["status"] == "PARTIALLY_PAID"
        assert up_mod.json()["price_diff"] == 690_000
        assert up_mod.json()["additional_amount_due"] == 690_000

        # Modify to lower total (1,500,000) -> triggers refund of 810,000 and status CONFIRMED.
        mocks["quote_total"] = 1_500_000
        down_mod = svc.client.patch(
            f"/api/v1/bookings/{bid}/modify",
            json={
                "check_in_date": checkin.isoformat(),
                "check_out_date": (checkin + timedelta(days=1)).isoformat(),
                "items": items,
            },
        )
        assert down_mod.status_code == 200
        assert down_mod.json()["status"] == "CONFIRMED"
        assert down_mod.json()["paid_amount"] == 1_500_000
        assert down_mod.json()["refunded_amount"] == 810_000
        assert any(m["refund_amount"] == 810_000 for m in mocks["modify_settlements"])

        # Multi-night No-Show: partial release from check_in_date + 1, invalidates stays & triggers settlement.
        b_ns = svc.client.post(
            "/api/v1/bookings",
            headers={"Idempotency-Key": "idem-ns"},
            json={
                "hotel_id": str(hotel_id),
                "check_in_date": checkin.isoformat(),
                "check_out_date": (checkin + timedelta(days=3)).isoformat(),
                "primary_guest_name": "NoShow Guest",
                "primary_guest_phone": "0912345679",
                "items": items,
            },
        ).json()
        ns_id = b_ns["booking_id"]
        svc.client.post(
            f"/api/v1/internal/bookings/{ns_id}/mark-paid",
            headers=INTERNAL_HEADERS,
            json={"paid_amount": 1_500_000, "payment_id": str(uuid.uuid4())},
        )

        # Auto cutoff at checkin + 1 12:30 VN_TZ marks overdue booking NO_SHOW.
        with svc.session_factory() as db:
            cutoff_now = datetime.combine(checkin + timedelta(days=1), time(12, 30), tzinfo=svc.services.VN_TZ)
            marked = svc.services.process_overdue_no_shows(db, now_vn=cutoff_now)
            assert uuid.UUID(ns_id) in marked

        assert any(from_dt == checkin + timedelta(days=1) for _, from_dt in mocks["released_holds"])
        assert any(bid_str == ns_id and r == "NO_SHOW" for bid_str, r in mocks["invalidated_stays"])
        assert any(str(c["booking_id"]) == ns_id and c["retained_penalty_amount"] == 1_500_000 for c in mocks["cancel_settlements"])

        # Partner with hotel_id=None can fetch hotel-scoped bookings (including NO_SHOW/CANCELLED) and gets 403 for unowned hotels.
        svc.set_actor(role="HOTEL_PARTNER", hotel_id=None)
        monkeypatch.setattr(
            svc.services,
            "list_partner_hotels_internal",
            lambda _uid: [{"hotel_id": str(hotel_id)}],
        )
        partner_list = svc.client.get(f"/api/v1/bookings/me?hotel_id={hotel_id}")
        assert partner_list.status_code == 200
        assert "NO_SHOW" in {b["status"] for b in partner_list.json()}
        assert svc.client.get(f"/api/v1/bookings/me?hotel_id={uuid.uuid4()}").status_code == 403

        internal_hotel_bks = svc.client.get(
            f"/api/v1/internal/bookings/by-hotel/{hotel_id}",
            params={"start_date": checkin.isoformat(), "end_date": (checkin + timedelta(days=2)).isoformat()},
            headers=INTERNAL_HEADERS,
        )
        assert internal_hotel_bks.status_code == 200
        assert len(internal_hotel_bks.json()) >= 2


def test_cancel_non_blocking_mq_and_rejected_statuses(load_service, monkeypatch):
    with load_service("services/reservation-booking-service") as svc:
        mocks = _setup_booking_mocks(svc, monkeypatch)
        hotel_id = uuid.uuid4()
        customer = svc.set_actor(role="CUSTOMER", email="nb@example.com")
        checkin = date.today() + timedelta(days=5)
        checkout = checkin + timedelta(days=1)

        b = svc.client.post(
            "/api/v1/bookings",
            headers={"Idempotency-Key": "idem-nb-cancel"},
            json={
                "hotel_id": str(hotel_id),
                "check_in_date": checkin.isoformat(),
                "check_out_date": checkout.isoformat(),
                "primary_guest_name": "NB Guest",
                "primary_guest_phone": "0905556666",
                "items": [{"room_type_id": str(uuid.uuid4()), "rate_plan_id": str(uuid.uuid4()), "rooms_count": 1, "num_adults": 1}],
            },
        ).json()
        bid = b["booking_id"]
        svc.client.post(
            f"/api/v1/internal/bookings/{bid}/mark-paid",
            headers=INTERNAL_HEADERS,
            json={"paid_amount": 1_000_000, "payment_id": str(uuid.uuid4())},
        )

        otp_code = svc.client.post(f"/api/v1/bookings/{bid}/otp", json={"purpose": "CANCEL"}).json()["dev_otp_code"]

        # Simulate transient RabbitMQ outage during cancellation notification publishing.
        def broken_mq(*_args, **_kwargs):
            raise RuntimeError("RabbitMQ connection lost")

        monkeypatch.setattr(svc.services, "publish_booking_event", broken_mq)
        monkeypatch.setattr(svc.services, "publish_email_event", broken_mq)

        res = svc.client.post(f"/api/v1/bookings/{bid}/cancel", json={"otp_code": otp_code, "reason": "Change of plans"})
        assert res.status_code == 200
        assert res.json()["status"] == "CANCELLED"
        assert res.json()["refunded_amount"] == 1_000_000
        assert customer.user_id is not None

        # Cancelling an already CANCELLED booking must be rejected cleanly (409).
        res2 = svc.client.post(f"/api/v1/bookings/{bid}/cancel", json={"otp_code": otp_code})
        assert res2.status_code == 409
