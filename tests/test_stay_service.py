from datetime import date, datetime, time, timedelta
import importlib
import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def test_stay_checkin_pii_encryption_move_folio_and_checkout(load_service, monkeypatch):
    with load_service("services/checkin-stay-service") as svc:
        assert svc.client.get("/health").status_code == 200

        hotel_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        booking_item_id = uuid.uuid4()
        room_101 = uuid.uuid4()
        room_102 = uuid.uuid4()

        stay_resp = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(booking_id),
                "booking_item_id": str(booking_item_id),
                "hotel_id": str(hotel_id),
            },
        )
        assert stay_resp.status_code == 201
        stay_id = stay_resp.json()["stay_id"]
        qr = stay_resp.json()["voucher_qr_code"]
        assert qr

        room_updates = []
        completed_bookings = []
        checked_in_bookings = []
        future_checkout = (date.today() + timedelta(days=2)).isoformat()
        booking_state = {"status": "PARTIALLY_PAID", "paid_amount": 1_000_000}

        monkeypatch.setattr(
            svc.services,
            "get_booking",
            lambda _bid: {
                "booking_id": str(booking_id),
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": booking_state["status"],
                "check_out_date": future_checkout,
                "room_subtotal": 2_000_000,
                "service_charge": 100_000,
                "vat_amount": 210_000,
                "total_amount": 2_310_000,
                "paid_amount": booking_state["paid_amount"],
                "items": [
                    {
                        "item_id": str(booking_item_id),
                        "unit_price_snapshot": 1_000_000,
                        "subtotal": 2_310_000,
                        "policy_snapshot_json": {"check_out_time": "12:00"},
                    }
                ],
            },
        )
        monkeypatch.setattr(
            svc.services,
            "update_physical_room_status",
            lambda pid, st, expected_hotel_id=None: room_updates.append((pid, st, expected_hotel_id)),
        )
        monkeypatch.setattr(
            svc.services,
            "create_extra_charge_payment",
            lambda *_args, **_kwargs: {"payment_id": str(uuid.uuid4())},
        )
        monkeypatch.setattr(
            svc.services,
            "mark_booking_checked_in",
            lambda bid: checked_in_bookings.append(bid),
        )
        monkeypatch.setattr(
            svc.services,
            "complete_booking",
            lambda bid: completed_bookings.append(bid),
        )

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        by_qr = svc.client.get(f"/api/v1/stays/by-qr/{qr}")
        assert by_qr.status_code == 200
        assert by_qr.json()["stay_id"] == stay_id
        assert by_qr.json()["can_check_in"] is True

        # Unpaid balance blocks check-in until remaining booking balance is collected.
        unpaid_ci = svc.client.post(
            f"/api/v1/stays/{stay_id}/check-in",
            json={
                "physical_room_id": str(room_101),
                "incidental_deposit_amount": 500_000,
                "guests": [
                    {
                        "full_name": "Nguyen Van A",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203001234",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    }
                ],
            },
        )
        assert unpaid_ci.status_code == 409

        booking_state["status"] = "CONFIRMED"
        booking_state["paid_amount"] = 2_310_000
        ci = svc.client.post(
            f"/api/v1/stays/{stay_id}/check-in",
            json={
                "physical_room_id": str(room_101),
                "incidental_deposit_amount": 500_000,
                "guests": [
                    {
                        "full_name": "Nguyen Van A",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203001234",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    }
                ],
            },
        )
        assert ci.status_code == 200
        assert ci.json()["status"] == "CHECKED_IN"
        assert ci.json()["guests"][0]["id_document_masked"] == "********1234"
        assert checked_in_bookings == [booking_id]
        # Initial folio lines: ROOM_CHARGE, SERVICE_CHARGE, VAT, ONLINE_PAYMENT -> balanced to 0.
        folio_types = {f["item_type"] for f in ci.json()["folio_items"]}
        assert folio_types == {"ROOM_CHARGE", "SERVICE_CHARGE", "VAT", "ONLINE_PAYMENT"}
        assert ci.json()["folio_balance_due"] == 0

        crypto_mod = importlib.import_module("app.crypto")
        with svc.session_factory() as db:
            guest = db.query(svc.models.StayGuest).one()
            assert guest.id_document_encrypted != "079203001234"
            assert crypto_mod.decrypt_document_number(guest.id_document_encrypted) == "079203001234"

        moved = svc.client.post(
            f"/api/v1/stays/{stay_id}/move-room",
            json={"new_physical_room_id": str(room_102)},
        )
        assert moved.status_code == 200
        assert moved.json()["current_physical_room_id"] == str(room_102)
        assert len(moved.json()["assignments"]) == 2

        folio = svc.client.post(
            f"/api/v1/stays/{stay_id}/folio-items",
            json={
                "item_type": "EXTRA_CHARGE",
                "description": "Minibar snacks",
                "amount": 150_000,
                "record_payment": False,
            },
        )
        assert folio.status_code == 200
        assert folio.json()["folio_balance_due"] == 150_000

        assert svc.client.post(f"/api/v1/stays/{stay_id}/check-out").status_code == 409

        settled = svc.client.post(
            f"/api/v1/stays/{stay_id}/settle-deposit",
            json={"action": "DEDUCT", "deducted_amount": 150_000},
        )
        assert settled.status_code == 200
        assert settled.json()["deposit_status"] == "DEDUCTED"
        assert settled.json()["folio_balance_due"] == 0

        co = svc.client.post(f"/api/v1/stays/{stay_id}/check-out")
        assert co.status_code == 200
        assert co.json()["status"] == "CHECKED_OUT"
        assert co.json()["folio_status"] == "SETTLED"
        assert completed_bookings == [booking_id]
        assert (room_102, "CLEANING", hotel_id) in room_updates


def test_cancelled_booking_qr_blocked_and_late_checkout_fee_auto_posted(load_service, monkeypatch):
    with load_service("services/checkin-stay-service") as svc:
        hotel_id = uuid.uuid4()
        b_cancel = uuid.uuid4()
        b_item_cancel = uuid.uuid4()

        stay_cancel = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(b_cancel),
                "booking_item_id": str(b_item_cancel),
                "hotel_id": str(hotel_id),
            },
        ).json()

        # Invalidate stay for cancelled booking.
        inv = svc.client.post(
            f"/api/v1/internal/stays/by-booking/{b_cancel}/invalidate",
            headers=INTERNAL_HEADERS,
            json={"reason_status": "CANCELLED"},
        )
        assert inv.status_code == 200
        assert inv.json()[0]["is_qr_valid"] is False
        assert inv.json()[0]["status"] == "CANCELLED"

        monkeypatch.setattr(
            svc.services,
            "get_booking",
            lambda _bid: {
                "booking_id": str(b_cancel),
                "hotel_id": str(hotel_id),
                "status": "CANCELLED",
                "total_amount": 1_000_000,
                "paid_amount": 1_000_000,
            },
        )
        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        qr_res = svc.client.get(f"/api/v1/stays/by-qr/{stay_cancel['voucher_qr_code']}").json()
        assert qr_res["can_check_in"] is False
        assert "hủy" in qr_res["check_in_block_reason"].lower()

        blocked_ci = svc.client.post(
            f"/api/v1/stays/{stay_cancel['stay_id']}/check-in",
            json={
                "physical_room_id": str(uuid.uuid4()),
                "incidental_deposit_amount": 0,
                "guests": [
                    {
                        "full_name": "Cancelled Guest",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203009999",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    }
                ],
            },
        )
        assert blocked_ci.status_code == 409

        # Late check-out fee calculation test (16:00 VN_TZ on check_out_date -> 50% tier = 500,000 VND).
        b_late = uuid.uuid4()
        b_item_late = uuid.uuid4()
        stay_late = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(b_late),
                "booking_item_id": str(b_item_late),
                "hotel_id": str(hotel_id),
            },
        ).json()
        today_vn = datetime.now(svc.services.VN_TZ).date()
        late_booking = {
            "booking_id": str(b_late),
            "hotel_id": str(hotel_id),
            "source": "OTA",
            "status": "CONFIRMED",
            "check_out_date": today_vn.isoformat(),
            "room_subtotal": 1_000_000,
            "service_charge": 50_000,
            "vat_amount": 105_000,
            "total_amount": 1_155_000,
            "paid_amount": 1_155_000,
            "items": [
                {
                    "item_id": str(b_item_late),
                    "unit_price_snapshot": 1_000_000,
                    "subtotal": 1_155_000,
                    "policy_snapshot_json": {
                        "check_out_time": "12:00",
                        "late_checkout_policy_json": {
                            "tiers": [
                                {"from": "12:00", "to": "15:00", "rate": 0.30},
                                {"from": "15:00", "to": "18:00", "rate": 0.50},
                                {"from": "18:00", "to": "24:00", "rate": 1.00},
                            ]
                        },
                    },
                }
            ],
        }
        monkeypatch.setattr(svc.services, "get_booking", lambda _bid: late_booking)
        monkeypatch.setattr(svc.services, "update_physical_room_status", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "mark_booking_checked_in", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "complete_booking", lambda *_args, **_kwargs: None)

        svc.client.post(
            f"/api/v1/stays/{stay_late['stay_id']}/check-in",
            json={
                "physical_room_id": str(uuid.uuid4()),
                "incidental_deposit_amount": 0,
                "guests": [
                    {
                        "full_name": "Late Guest",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203005555",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    }
                ],
            },
        )
        # Cannot invalidate a CHECKED_IN stay.
        assert (
            svc.client.post(
                f"/api/v1/internal/stays/by-booking/{b_late}/invalidate",
                headers=INTERNAL_HEADERS,
                json={"reason_status": "CANCELLED"},
            ).status_code
            == 409
        )

        with svc.session_factory() as db:
            stay_obj = db.get(svc.models.Stay, uuid.UUID(stay_late["stay_id"]))
            fee_16h, _ = svc.services.calculate_late_checkout_fee(
                late_booking,
                stay_obj,
                now_vn=datetime.combine(today_vn, time(16, 0), tzinfo=svc.services.VN_TZ),
            )
            assert fee_16h == 500_000
            # Checkout at 16:00 posts LATE_CHECKOUT fee and blocks with 409 until paid.
            actor = svc.make_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
            try:
                svc.services.checkout_stay(
                    db,
                    stay_obj.stay_id,
                    actor,
                    now_vn=datetime.combine(today_vn, time(16, 0), tzinfo=svc.services.VN_TZ),
                )
                assert False, "Expected 409 conflict when late checkout fee is unpaid"
            except Exception as exc:
                assert getattr(exc, "status_code", None) == 409


def test_staff_floor_map_and_room_rack_multi_tenant_isolation(load_service, monkeypatch):
    with load_service("services/checkin-stay-service") as svc:
        hotel_id = uuid.uuid4()
        other_hotel_id = uuid.uuid4()
        rt_deluxe = uuid.uuid4()
        rt_suite = uuid.uuid4()
        rm_101 = uuid.uuid4()
        rm_201 = uuid.uuid4()
        rm_202 = uuid.uuid4()

        b_in = uuid.uuid4()
        b_item_in = uuid.uuid4()
        b_wait = uuid.uuid4()
        b_item_wait = uuid.uuid4()

        stay_in = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(b_in), "booking_item_id": str(b_item_in), "hotel_id": str(hotel_id)},
        ).json()
        svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(b_wait), "booking_item_id": str(b_item_wait), "hotel_id": str(hotel_id)},
        )

        today_vn = datetime.now(svc.services.VN_TZ).date()
        bookings_list = [
            {
                "booking_id": str(b_in),
                "booking_code": "BK-IN101",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Nguyen Van A",
                "primary_guest_phone": "0901112222",
                "check_in_date": today_vn.isoformat(),
                "check_out_date": (today_vn + timedelta(days=2)).isoformat(),
                "room_subtotal": 1_200_000,
                "service_charge": 60_000,
                "vat_amount": 126_000,
                "total_amount": 1_386_000,
                "paid_amount": 1_386_000,
                "items": [
                    {
                        "item_id": str(b_item_in),
                        "room_type_id": str(rt_deluxe),
                        "unit_price_snapshot": 1_200_000,
                        "subtotal": 1_386_000,
                        "policy_snapshot_json": {"check_out_time": "12:00"},
                    }
                ],
            },
            {
                "booking_id": str(b_wait),
                "booking_code": "BK-WAIT201",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Tran Thi B",
                "primary_guest_phone": "0903334444",
                "check_in_date": today_vn.isoformat(),
                "check_out_date": (today_vn + timedelta(days=1)).isoformat(),
                "room_subtotal": 2_400_000,
                "service_charge": 120_000,
                "vat_amount": 252_000,
                "total_amount": 2_772_000,
                "paid_amount": 2_772_000,
                "items": [
                    {
                        "item_id": str(b_item_wait),
                        "room_type_id": str(rt_suite),
                        "unit_price_snapshot": 2_400_000,
                        "subtotal": 2_772_000,
                        "policy_snapshot_json": {"check_out_time": "12:00"},
                    }
                ],
            },
        ]

        monkeypatch.setattr(svc.services, "get_booking", lambda bid: next(b for b in bookings_list if b["booking_id"] == str(bid)))
        monkeypatch.setattr(svc.services, "update_physical_room_status", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "mark_booking_checked_in", lambda *_args, **_kwargs: None)

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        svc.client.post(
            f"/api/v1/stays/{stay_in['stay_id']}/check-in",
            json={
                "physical_room_id": str(rm_101),
                "incidental_deposit_amount": 500_000,
                "guests": [
                    {
                        "full_name": "Nguyen Van A",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203009999",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    }
                ],
            },
        )

        rooms_payload = [
            {
                "physical_room_id": str(rm_101),
                "room_type_id": str(rt_deluxe),
                "room_type_name": "Deluxe King",
                "base_price": 1_200_000,
                "room_number": "101",
                "floor": 1,
                "is_near_elevator": True,
                "status": "OCCUPIED",
            },
            {
                "physical_room_id": str(rm_201),
                "room_type_id": str(rt_suite),
                "room_type_name": "Premier Suite",
                "base_price": 2_400_000,
                "room_number": "201",
                "floor": 2,
                "is_near_elevator": False,
                "status": "AVAILABLE",
            },
            {
                "physical_room_id": str(rm_202),
                "room_type_id": str(rt_suite),
                "room_type_name": "Premier Suite",
                "base_price": 2_400_000,
                "room_number": "202",
                "floor": 2,
                "is_near_elevator": False,
                "status": "CLEANING",
            },
        ]

        seen_hotel_ids = []

        def fake_rooms(hid):
            seen_hotel_ids.append(hid)
            return rooms_payload

        monkeypatch.setattr(svc.services, "list_hotel_physical_rooms_internal", fake_rooms)
        monkeypatch.setattr(svc.services, "list_hotel_bookings_internal", lambda _hid, **_kw: bookings_list)

        # HOTEL_STAFF passing forged ?hotel_id=<other_hotel_id> must still use actor.hotel_id (BR-15).
        fm_resp = svc.client.get(f"/api/v1/staff/floor-map?hotel_id={other_hotel_id}")
        assert fm_resp.status_code == 200
        fm = fm_resp.json()
        assert fm["hotel_id"] == str(hotel_id)
        assert seen_hotel_ids[-1] == hotel_id
        assert fm["summary"]["arrivals_today"] == 2
        assert fm["summary"]["in_house_count"] == 1
        assert fm["summary"]["occupied_rooms"] == 1
        assert fm["summary"]["available_rooms"] == 1
        assert fm["summary"]["cleaning_rooms"] == 1
        assert len(fm["floors"]) == 2
        assert fm["floors"][0]["label"] == "Floor 1"
        assert fm["floors"][0]["rooms"][0]["active_stay"]["guest_name"] == "Nguyen Van A"
        assert fm["floors"][1]["label"] == "Floor 2"

        rk_resp = svc.client.get(f"/api/v1/staff/room-rack?start_date={today_vn.isoformat()}&days=7&hotel_id={other_hotel_id}")
        assert rk_resp.status_code == 200
        rk = rk_resp.json()
        assert rk["hotel_id"] == str(hotel_id)
        assert len(rk["dates"]) == 7
        assert len(rk["room_type_groups"]) == 2
        deluxe_group = next(g for g in rk["room_type_groups"] if g["room_type_name"] == "Deluxe King")
        assert deluxe_group["rooms"][0]["blocks"][0]["booking_code"] == "BK-IN101"
        assert len(rk["unassigned_stays"]) == 1
        assert rk["unassigned_stays"][0]["booking_code"] == "BK-WAIT201"
        assert rk["unassigned_stays"][0]["room_type_id"] == str(rt_suite)
