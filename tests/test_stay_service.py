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


def test_residency_export_preview_csv_xlsx_reexport_and_isolation(load_service, monkeypatch):
    import io
    from openpyxl import load_workbook

    with load_service("services/checkin-stay-service") as svc:
        hotel_id = uuid.uuid4()
        other_hotel_id = uuid.uuid4()
        rt_id = uuid.uuid4()
        rm_101 = uuid.uuid4()
        booking_id = uuid.uuid4()
        booking_item_id = uuid.uuid4()

        stay = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(booking_id), "booking_item_id": str(booking_item_id), "hotel_id": str(hotel_id)},
        ).json()

        today_vn = datetime.now(svc.services.VN_TZ).date()
        booking_payload = {
            "booking_id": str(booking_id),
            "booking_code": "BK-RES01",
            "hotel_id": str(hotel_id),
            "source": "OTA",
            "status": "CONFIRMED",
            "primary_guest_name": "Nguyen Van An",
            "primary_guest_phone": "0901234567",
            "check_in_date": today_vn.isoformat(),
            "check_out_date": (today_vn + timedelta(days=2)).isoformat(),
            "room_subtotal": 1_200_000,
            "service_charge": 60_000,
            "vat_amount": 126_000,
            "total_amount": 1_386_000,
            "paid_amount": 1_386_000,
            "items": [
                {
                    "item_id": str(booking_item_id),
                    "room_type_id": str(rt_id),
                    "unit_price_snapshot": 1_200_000,
                    "subtotal": 1_386_000,
                    "policy_snapshot_json": {"check_out_time": "12:00"},
                }
            ],
        }
        rooms_payload = [
            {
                "physical_room_id": str(rm_101),
                "room_type_id": str(rt_id),
                "room_type_name": "Deluxe King",
                "base_price": 1_200_000,
                "room_number": "101",
                "floor": 1,
                "is_near_elevator": True,
                "status": "OCCUPIED",
            }
        ]

        monkeypatch.setattr(svc.services, "get_booking", lambda _bid: booking_payload)
        monkeypatch.setattr(svc.services, "update_physical_room_status", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "mark_booking_checked_in", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "list_hotel_physical_rooms_internal", lambda _hid: rooms_payload)
        monkeypatch.setattr(svc.services, "list_hotel_bookings_internal", lambda _hid, **_kw: [booking_payload])

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        checkin_resp = svc.client.post(
            f"/api/v1/stays/{stay['stay_id']}/check-in",
            json={
                "physical_room_id": str(rm_101),
                "incidental_deposit_amount": 500_000,
                "guests": [
                    {
                        "full_name": "Nguyen Van An",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203001234",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    },
                    {
                        "full_name": "Jane Doe",
                        "id_document_type": "PASSPORT",
                        "id_document_number": "P99887766",
                        "nationality": "USA",
                        "is_primary_guest": False,
                    },
                ],
            },
        )
        assert checkin_resp.status_code == 200
        # Newly checked-in guests must start undeclared (residence_declared_at = None).
        assert all(g["residence_declared_at"] is None for g in checkin_resp.json()["guests"])

        # Preview returns masked IDs only and does NOT mark guests declared or log export.
        prev = svc.client.get(
            f"/api/v1/staff/residency-export/preview?date={today_vn.isoformat()}&hotel_id={other_hotel_id}"
        )
        assert prev.status_code == 200
        prev_data = prev.json()
        assert prev_data["hotel_id"] == str(hotel_id)
        assert prev_data["total_guests"] == 2
        assert prev_data["undeclared_count"] == 2
        assert all(not g["is_declared"] for g in prev_data["guests"])
        assert {g["id_document_masked"] for g in prev_data["guests"]} == {"********1234", "*****7766"}
        assert {g["guest_category"] for g in prev_data["guests"]} == {"VIETNAMESE", "FOREIGN"}

        # CSV export decrypts IDs in memory, stamps residence_declared_at, and writes export log.
        csv_resp = svc.client.get(
            f"/api/v1/staff/residency-export?format=csv&date={today_vn.isoformat()}&hotel_id={other_hotel_id}"
        )
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        csv_text = csv_resp.content.decode("utf-8-sig")
        assert "079203001234" in csv_text
        assert "P99887766" in csv_text
        assert "Nguyen Van An" in csv_text
        assert "Jane Doe" in csv_text

        with svc.session_factory() as db:
            guest_rows = list(db.scalars(svc.services.select(svc.models.StayGuest)))
            first_declared_map = {g.stay_guest_id: g.residence_declared_at for g in guest_rows}
            assert all(ts is not None for ts in first_declared_map.values())

        # Re-checking preview with include_declared=false now returns 0 guests.
        prev_after = svc.client.get(
            f"/api/v1/staff/residency-export/preview?date={today_vn.isoformat()}&include_declared=false"
        ).json()
        assert prev_after["total_guests"] == 0

        # Re-exporting with include_declared=true & format=xlsx produces valid XLSX and preserves first declared_at.
        xlsx_resp = svc.client.get(
            f"/api/v1/staff/residency-export?format=xlsx&date={today_vn.isoformat()}&include_declared=true"
        )
        assert xlsx_resp.status_code == 200
        wb = load_workbook(io.BytesIO(xlsx_resp.content))
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        assert len(rows) == 3  # header + 2 guests
        assert rows[1][4] == "079203001234"
        assert rows[2][4] == "P99887766"

        with svc.session_factory() as db:
            guest_rows_after = list(db.scalars(svc.services.select(svc.models.StayGuest)))
            for g in guest_rows_after:
                assert g.residence_declared_at == first_declared_map[g.stay_guest_id]

        hist = svc.client.get(f"/api/v1/staff/residency-export/history?hotel_id={other_hotel_id}")
        assert hist.status_code == 200
        hist_data = hist.json()
        assert len(hist_data) == 2
        assert {h["file_format"] for h in hist_data} == {"CSV", "XLSX"}
        assert all(h["hotel_id"] == str(hotel_id) and h["guest_count"] == 2 for h in hist_data)


def test_master_guest_profiles_dedup_payer_occupant_swap_and_companion_guest(load_service, monkeypatch):
    with load_service("services/checkin-stay-service") as svc:
        hotel_id = uuid.uuid4()
        other_hotel_id = uuid.uuid4()
        rt_id = uuid.uuid4()
        rm_101 = uuid.uuid4()
        rm_102 = uuid.uuid4()

        user_a = uuid.uuid4()
        user_b = uuid.uuid4()
        booking_ab = uuid.uuid4()
        b_item_ab_1 = uuid.uuid4()
        b_item_ab_2 = uuid.uuid4()
        booking_ba = uuid.uuid4()
        b_item_ba = uuid.uuid4()

        # Booking 1: A pays for 2 rooms where B, C, D stay.
        stay_ab_1 = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(booking_ab), "booking_item_id": str(b_item_ab_1), "hotel_id": str(hotel_id)},
        ).json()
        svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(booking_ab), "booking_item_id": str(b_item_ab_2), "hotel_id": str(hotel_id)},
        )
        # Booking 2: B pays later for A's stay.
        stay_ba = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(booking_ba), "booking_item_id": str(b_item_ba), "hotel_id": str(hotel_id)},
        ).json()

        today_vn = datetime.now(svc.services.VN_TZ).date()
        bookings_map = {
            str(booking_ab): {
                "booking_id": str(booking_ab),
                "booking_code": "BK-A2B",
                "hotel_id": str(hotel_id),
                "customer_id": str(user_a),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Guest B",
                "primary_guest_phone": "0902222222",
                "primary_guest_email": "shared-corp@company.vn",
                "check_in_date": today_vn.isoformat(),
                "check_out_date": (today_vn + timedelta(days=2)).isoformat(),
                "room_subtotal": 2_000_000,
                "service_charge": 100_000,
                "vat_amount": 210_000,
                "total_amount": 2_310_000,
                "paid_amount": 2_310_000,
                "items": [
                    {
                        "item_id": str(b_item_ab_1),
                        "room_type_id": str(rt_id),
                        "unit_price_snapshot": 1_000_000,
                        "subtotal": 1_155_000,
                        "policy_snapshot_json": {"check_out_time": "12:00"},
                    },
                    {
                        "item_id": str(b_item_ab_2),
                        "room_type_id": str(rt_id),
                        "unit_price_snapshot": 1_000_000,
                        "subtotal": 1_155_000,
                        "policy_snapshot_json": {"check_out_time": "12:00"},
                    },
                ],
            },
            str(booking_ba): {
                "booking_id": str(booking_ba),
                "booking_code": "BK-B2A",
                "hotel_id": str(hotel_id),
                "customer_id": str(user_b),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Guest A",
                "primary_guest_phone": "0901111111",
                "primary_guest_email": "a@example.com",
                "check_in_date": (today_vn + timedelta(days=5)).isoformat(),
                "check_out_date": (today_vn + timedelta(days=7)).isoformat(),
                "room_subtotal": 1_000_000,
                "service_charge": 50_000,
                "vat_amount": 105_000,
                "total_amount": 1_155_000,
                "paid_amount": 1_155_000,
                "items": [
                    {
                        "item_id": str(b_item_ba),
                        "room_type_id": str(rt_id),
                        "unit_price_snapshot": 1_000_000,
                        "subtotal": 1_155_000,
                        "policy_snapshot_json": {"check_out_time": "12:00"},
                    }
                ],
            },
        }
        users_map = {
            str(user_a): {"user_id": str(user_a), "full_name": "Payer A", "email": "a@example.com"},
            str(user_b): {"user_id": str(user_b), "full_name": "Guest B", "email": "b@example.com"},
        }
        rooms_payload = [
            {
                "physical_room_id": str(rm_101),
                "room_type_id": str(rt_id),
                "room_type_name": "Deluxe",
                "base_price": 1_000_000,
                "room_number": "101",
                "floor": 1,
                "is_near_elevator": True,
                "status": "OCCUPIED",
            },
            {
                "physical_room_id": str(rm_102),
                "room_type_id": str(rt_id),
                "room_type_name": "Deluxe",
                "base_price": 1_000_000,
                "room_number": "102",
                "floor": 1,
                "is_near_elevator": False,
                "status": "OCCUPIED",
            },
        ]

        monkeypatch.setattr(svc.services, "get_booking", lambda bid: bookings_map[str(bid)])
        monkeypatch.setattr(svc.services, "get_user_internal", lambda uid: users_map.get(str(uid)))
        monkeypatch.setattr(svc.services, "update_physical_room_status", lambda *_a, **_kw: None)
        monkeypatch.setattr(svc.services, "mark_booking_checked_in", lambda *_a, **_kw: None)
        monkeypatch.setattr(svc.services, "complete_booking", lambda *_a, **_kw: None)
        monkeypatch.setattr(svc.services, "list_hotel_physical_rooms_internal", lambda _hid: rooms_payload)
        monkeypatch.setattr(svc.services, "list_hotel_bookings_internal", lambda _hid, **_kw: list(bookings_map.values()))

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)

        # Check in B and C into Room 101 (both share corporate email, but have distinct CCCDs -> must NOT merge!).
        ci_ab = svc.client.post(
            f"/api/v1/stays/{stay_ab_1['stay_id']}/check-in",
            json={
                "physical_room_id": str(rm_101),
                "incidental_deposit_amount": 500_000,
                "guests": [
                    {
                        "full_name": "Guest B",
                        "id_document_type": "CCCD",
                        "id_document_number": " 079203002222 ",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                        "phone": "090-222-2222",
                        "email": "b@example.com",
                    },
                    {
                        "full_name": "Guest C",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203003333",
                        "nationality": "Vietnam",
                        "is_primary_guest": False,
                        "email": "b@example.com",
                    },
                ],
            },
        )
        assert ci_ab.status_code == 200
        ci_ab_data = ci_ab.json()
        rs = ci_ab_data["responsibility_summary"]
        assert rs["payer_name"] == "Payer A"
        assert rs["booking_rooms_count"] == 2
        assert rs["prepaid_online_amount"] == 2_310_000
        assert rs["occupants_count"] == 2

        # Add companion guest D while CHECKED_IN -> starts undeclared (residence_declared_at is None).
        add_d = svc.client.post(
            f"/api/v1/stays/{stay_ab_1['stay_id']}/guests",
            json={
                "full_name": "Guest D",
                "id_document_type": "PASSPORT",
                "id_document_number": " p1234 5678 ",
                "nationality": "Singapore",
            },
        )
        assert add_d.status_code == 200
        assert len(add_d.json()["guests"]) == 3
        assert all(g["residence_declared_at"] is None for g in add_d.json()["guests"])

        # Check in Booking 2 (B pays for A, plus B also checks in using whitespace/variant CCCD -> must deduplicate!).
        ci_ba = svc.client.post(
            f"/api/v1/stays/{stay_ba['stay_id']}/check-in",
            json={
                "physical_room_id": str(rm_102),
                "incidental_deposit_amount": 0,
                "guests": [
                    {
                        "full_name": "Payer A",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203001111",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                        "email": "A@EXAMPLE.COM",
                    },
                    {
                        "full_name": "Guest B",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203002222",
                        "nationality": "Vietnam",
                        "is_primary_guest": False,
                    },
                ],
            },
        )
        assert ci_ba.status_code == 200
        assert ci_ba.json()["responsibility_summary"]["payer_name"] == "Guest B"

        # Verify Master Guest Directory deduplication & A <-> B role swaps (BR-15 ignores forged ?hotel_id=).
        dir_resp = svc.client.get(f"/api/v1/staff/guest-profiles?hotel_id={other_hotel_id}")
        assert dir_resp.status_code == 200
        dir_data = dir_resp.json()
        assert dir_data["hotel_id"] == str(hotel_id)
        # Exactly 4 master profiles (A, B, C, D) — B & C did NOT merge despite sharing email; B did NOT duplicate across stays!
        assert dir_data["total_profiles"] == 4
        by_name = {p["full_name"]: p for p in dir_data["profiles"]}

        prof_a = by_name["Payer A"]
        assert prof_a["stays_as_occupant"] == 1
        assert prof_a["stays_as_payer"] >= 1
        assert {h["role_in_stay"] for h in prof_a["stay_history"]} >= {"PAYER_ONLY", "OCCUPANT"}

        prof_b = by_name["Guest B"]
        assert prof_b["stays_as_occupant"] == 2
        assert prof_b["stays_as_payer"] == 1
        assert {h["role_in_stay"] for h in prof_b["stay_history"]} == {"OCCUPANT", "PAYER_AND_OCCUPANT"}

        # Search filter works and masks IDs.
        search_d = svc.client.get("/api/v1/staff/guest-profiles?search=5678").json()
        assert search_d["total_profiles"] == 1
        assert search_d["profiles"][0]["full_name"] == "Guest D"
        assert search_d["profiles"][0]["id_document_masked"] == "*****5678"

        # Resilient fallback when auth-user-service is unreachable (get_user_internal returns None).
        monkeypatch.setattr(svc.services, "get_user_internal", lambda _uid: None)
        resilient = svc.client.get(f"/api/v1/stays/{stay_ab_1['stay_id']}")
        assert resilient.status_code == 200
        assert resilient.json()["responsibility_summary"]["payer_user_id"] == str(user_a)
        assert resilient.json()["responsibility_summary"]["payer_name"] is None

        # State-machine guard: cannot add companion guest after check-out.
        svc.client.post(f"/api/v1/stays/{stay_ba['stay_id']}/check-out", json={})
        after_co = svc.client.post(
            f"/api/v1/stays/{stay_ba['stay_id']}/guests",
            json={
                "full_name": "Late Guest",
                "id_document_type": "CCCD",
                "id_document_number": "079203009998",
                "nationality": "Vietnam",
            },
        )
        assert after_co.status_code == 409


def test_charge_configured_hotel_service_to_stay_folio(load_service, monkeypatch):
    from fastapi import HTTPException, status as http_status

    with load_service("services/checkin-stay-service") as svc:
        hotel_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        booking_item_id = uuid.uuid4()
        room_id = uuid.uuid4()

        stay = svc.client.post(
            "/api/v1/internal/stays",
            headers=INTERNAL_HEADERS,
            json={"booking_id": str(booking_id), "booking_item_id": str(booking_item_id), "hotel_id": str(hotel_id)},
        ).json()

        booking_payload = {
            "booking_id": str(booking_id),
            "booking_code": "BK-SVC01",
            "hotel_id": str(hotel_id),
            "source": "OTA",
            "status": "CONFIRMED",
            "total_amount": 1_000_000,
            "paid_amount": 1_000_000,
            "items": [
                {
                    "item_id": str(booking_item_id),
                    "unit_price_snapshot": 1_000_000,
                    "subtotal": 1_000_000,
                    "policy_snapshot_json": {"check_out_time": "12:00"},
                }
            ],
        }
        monkeypatch.setattr(svc.services, "get_booking", lambda _bid: booking_payload)
        monkeypatch.setattr(svc.services, "update_physical_room_status", lambda *a, **kw: None)
        monkeypatch.setattr(svc.services, "mark_booking_checked_in", lambda _bid: None)

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        ci = svc.client.post(
            f"/api/v1/stays/{stay['stay_id']}/check-in",
            json={
                "physical_room_id": str(room_id),
                "incidental_deposit_amount": 0,
                "guests": [
                    {
                        "full_name": "Guest One",
                        "id_document_type": "CCCD",
                        "id_document_number": "079203007777",
                        "nationality": "Vietnam",
                        "is_primary_guest": True,
                    }
                ],
            },
        )
        assert ci.status_code == 200

        service_active_id = uuid.uuid4()
        service_inactive_id = uuid.uuid4()
        service_other_id = uuid.uuid4()

        def fake_get_svc(hid, sid):
            assert hid == hotel_id
            if sid == service_active_id:
                return {
                    "service_id": str(service_active_id),
                    "hotel_id": str(hotel_id),
                    "category": "DINING",
                    "name": "Buffet Brunch",
                    "unit_price": 250_000,
                    "is_active": True,
                }
            if sid == service_inactive_id:
                return {
                    "service_id": str(service_inactive_id),
                    "hotel_id": str(hotel_id),
                    "category": "TRANSPORT",
                    "name": "Airport Van",
                    "unit_price": 400_000,
                    "is_active": False,
                }
            raise HTTPException(
                status_code=http_status.HTTP_404_NOT_FOUND,
                detail="Hotel service not found for this hotel",
            )

        monkeypatch.setattr(svc.services, "get_hotel_service_internal", fake_get_svc)

        # Charge active service x2 -> 500,000 VND snapshot appended alongside initial check-in entries.
        res = svc.client.post(
            f"/api/v1/stays/{stay['stay_id']}/folio-items",
            json={"service_id": str(service_active_id), "quantity": 2, "description": "Table 3"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["folio_balance_due"] == 500_000
        assert len(body["folio_items"]) == 3
        added_item = body["folio_items"][-1]
        assert added_item["item_type"] == "EXTRA_CHARGE"
        assert added_item["amount"] == 500_000
        assert added_item["description"] == "[DINING] Buffet Brunch x2 (250,000 VND) - Table 3"

        # Reject inactive service cleanly with 409.
        res_inactive = svc.client.post(
            f"/api/v1/stays/{stay['stay_id']}/folio-items",
            json={"service_id": str(service_inactive_id), "quantity": 1},
        )
        assert res_inactive.status_code == 409

        # Reject cross-hotel / nonexistent service cleanly with 404.
        res_other = svc.client.post(
            f"/api/v1/stays/{stay['stay_id']}/folio-items",
            json={"service_id": str(service_other_id), "quantity": 1},
        )
        assert res_other.status_code == 404

        # Existing folio items remain intact (BR-11).
        items = svc.client.get(f"/api/v1/stays/{stay['stay_id']}/folio-items").json()
        assert len(items) == 3
        assert items[-1]["amount"] == 500_000


def test_staff_daily_operations_arrivals_departures_and_isolation(load_service, monkeypatch):
    with load_service("services/checkin-stay-service") as svc:
        hotel_id = uuid.uuid4()
        other_hotel_id = uuid.uuid4()
        rt_deluxe = uuid.uuid4()
        rt_suite = uuid.uuid4()
        rm_101 = uuid.uuid4()
        rm_102 = uuid.uuid4()
        rm_201 = uuid.uuid4()
        rm_202 = uuid.uuid4()

        today_vn = datetime.now(svc.services.VN_TZ).date()
        yesterday = today_vn - timedelta(days=1)
        tomorrow = today_vn + timedelta(days=1)

        def create_stay(bk_id, item_id):
            return svc.client.post(
                "/api/v1/internal/stays",
                headers=INTERNAL_HEADERS,
                json={"booking_id": str(bk_id), "booking_item_id": str(item_id), "hotel_id": str(hotel_id)},
            ).json()

        # 1. WAITING arrival today (unassigned room, must resolve room_type_name and room_number=None)
        bk_arr_wait, bi_arr_wait = uuid.uuid4(), uuid.uuid4()
        create_stay(bk_arr_wait, bi_arr_wait)

        # 2. CHECKED_IN arrival today (room 101)
        bk_arr_in, bi_arr_in = uuid.uuid4(), uuid.uuid4()
        st_arr_in = create_stay(bk_arr_in, bi_arr_in)

        # 3. CHECKED_IN departure today (room 102, check_out == today_vn)
        bk_dep_due, bi_dep_due = uuid.uuid4(), uuid.uuid4()
        st_dep_due = create_stay(bk_dep_due, bi_dep_due)

        # 4. CHECKED_OUT departure today (check_out == today_vn)
        bk_dep_done, bi_dep_done = uuid.uuid4(), uuid.uuid4()
        st_dep_done = create_stay(bk_dep_done, bi_dep_done)

        # 5. CANCELLED booking arriving today (must be excluded)
        bk_cancel, bi_cancel = uuid.uuid4(), uuid.uuid4()
        create_stay(bk_cancel, bi_cancel)

        # 6. Arrival tomorrow (for ?date=tomorrow filter check)
        bk_tmrw, bi_tmrw = uuid.uuid4(), uuid.uuid4()
        create_stay(bk_tmrw, bi_tmrw)

        bookings_payload = [
            {
                "booking_id": str(bk_arr_wait),
                "booking_code": "BK-AWAIT",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Arrival Waiting",
                "primary_guest_phone": "0901111111",
                "check_in_date": today_vn.isoformat(),
                "check_out_date": tomorrow.isoformat(),
                "total_amount": 1_000_000,
                "paid_amount": 1_000_000,
                "items": [{"item_id": str(bi_arr_wait), "room_type_id": str(rt_suite), "unit_price_snapshot": 1_000_000, "subtotal": 1_000_000, "policy_snapshot_json": {"check_out_time": "12:00"}}],
            },
            {
                "booking_id": str(bk_arr_in),
                "booking_code": "BK-AIN",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Arrival CheckedIn",
                "check_in_date": today_vn.isoformat(),
                "check_out_date": tomorrow.isoformat(),
                "total_amount": 1_000_000,
                "paid_amount": 1_000_000,
                "items": [{"item_id": str(bi_arr_in), "room_type_id": str(rt_deluxe), "unit_price_snapshot": 1_000_000, "subtotal": 1_000_000, "policy_snapshot_json": {"check_out_time": "12:00"}}],
            },
            {
                "booking_id": str(bk_dep_due),
                "booking_code": "BK-DDUE",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Departure Due",
                "check_in_date": yesterday.isoformat(),
                "check_out_date": today_vn.isoformat(),
                "total_amount": 1_000_000,
                "paid_amount": 1_000_000,
                "items": [{"item_id": str(bi_dep_due), "room_type_id": str(rt_deluxe), "unit_price_snapshot": 1_000_000, "subtotal": 1_000_000, "policy_snapshot_json": {"check_out_time": "12:00"}}],
            },
            {
                "booking_id": str(bk_dep_done),
                "booking_code": "BK-DDONE",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Departure Done",
                "check_in_date": yesterday.isoformat(),
                "check_out_date": today_vn.isoformat(),
                "total_amount": 1_000_000,
                "paid_amount": 1_000_000,
                "items": [{"item_id": str(bi_dep_done), "room_type_id": str(rt_suite), "unit_price_snapshot": 1_000_000, "subtotal": 1_000_000, "policy_snapshot_json": {"check_out_time": "12:00"}}],
            },
            {
                "booking_id": str(bk_cancel),
                "booking_code": "BK-CAN",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CANCELLED",
                "primary_guest_name": "Cancelled Guest",
                "check_in_date": today_vn.isoformat(),
                "check_out_date": tomorrow.isoformat(),
                "total_amount": 1_000_000,
                "paid_amount": 0,
                "items": [{"item_id": str(bi_cancel), "room_type_id": str(rt_deluxe), "unit_price_snapshot": 1_000_000, "subtotal": 1_000_000, "policy_snapshot_json": {"check_out_time": "12:00"}}],
            },
            {
                "booking_id": str(bk_tmrw),
                "booking_code": "BK-TMRW",
                "hotel_id": str(hotel_id),
                "source": "OTA",
                "status": "CONFIRMED",
                "primary_guest_name": "Tomorrow Guest",
                "check_in_date": tomorrow.isoformat(),
                "check_out_date": (tomorrow + timedelta(days=1)).isoformat(),
                "total_amount": 1_000_000,
                "paid_amount": 1_000_000,
                "items": [{"item_id": str(bi_tmrw), "room_type_id": str(rt_suite), "unit_price_snapshot": 1_000_000, "subtotal": 1_000_000, "policy_snapshot_json": {"check_out_time": "12:00"}}],
            },
        ]

        monkeypatch.setattr(svc.services, "get_booking", lambda bid: next(b for b in bookings_payload if b["booking_id"] == str(bid)))
        monkeypatch.setattr(svc.services, "update_physical_room_status", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "mark_booking_checked_in", lambda *_args, **_kwargs: None)
        monkeypatch.setattr(svc.services, "complete_booking", lambda *_args, **_kwargs: None)

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)

        def do_checkin(stay_id_str, room_uuid, guest_name, doc_num):
            resp_ci = svc.client.post(
                f"/api/v1/stays/{stay_id_str}/check-in",
                json={
                    "physical_room_id": str(room_uuid),
                    "incidental_deposit_amount": 0,
                    "guests": [
                        {
                            "full_name": guest_name,
                            "id_document_type": "CCCD",
                            "id_document_number": doc_num,
                            "nationality": "Vietnam",
                            "is_primary_guest": True,
                        }
                    ],
                },
            )
            assert resp_ci.status_code == 200

        do_checkin(st_arr_in["stay_id"], rm_101, "Arrival CheckedIn", "079203008801")
        do_checkin(st_dep_due["stay_id"], rm_102, "Departure Due", "079203008802")
        assert (
            svc.client.post(
                f"/api/v1/stays/{st_dep_due['stay_id']}/folio-items",
                json={"item_type": "EXTRA_CHARGE", "description": "Minibar", "amount": 250_000},
            ).status_code
            == 200
        )

        do_checkin(st_dep_done["stay_id"], rm_201, "Departure Done", "079203008803")
        assert svc.client.post(f"/api/v1/stays/{st_dep_done['stay_id']}/check-out", json={"waive_late_fee": True}).status_code == 200
        assert (
            svc.client.post(
                f"/api/v1/internal/stays/by-booking/{bk_cancel}/invalidate",
                headers=INTERNAL_HEADERS,
                json={"reason_status": "CANCELLED"},
            ).status_code
            == 200
        )

        rooms_payload = [
            {"physical_room_id": str(rm_101), "room_type_id": str(rt_deluxe), "room_type_name": "Deluxe King", "room_number": "101", "floor": 1, "status": "OCCUPIED"},
            {"physical_room_id": str(rm_102), "room_type_id": str(rt_deluxe), "room_type_name": "Deluxe King", "room_number": "102", "floor": 1, "status": "OCCUPIED"},
            {"physical_room_id": str(rm_201), "room_type_id": str(rt_suite), "room_type_name": "Suite", "room_number": "201", "floor": 2, "status": "CLEANING"},
            {"physical_room_id": str(rm_202), "room_type_id": str(rt_suite), "room_type_name": "Suite", "room_number": "202", "floor": 2, "status": "AVAILABLE"},
        ]

        seen_hotel_ids = []

        def fake_rooms(hid):
            seen_hotel_ids.append(hid)
            return rooms_payload

        def fake_bookings(_hid, start_date=None, end_date=None):
            if start_date is not None and end_date is not None:
                return [
                    b
                    for b in bookings_payload
                    if date.fromisoformat(b["check_in_date"]) < end_date
                    and date.fromisoformat(b["check_out_date"]) > start_date
                ]
            return bookings_payload

        monkeypatch.setattr(svc.services, "list_hotel_physical_rooms_internal", fake_rooms)
        monkeypatch.setattr(svc.services, "list_hotel_bookings_internal", fake_bookings)

        # BR-15: spoofed ?hotel_id=<other_hotel_id> is ignored for HOTEL_STAFF.
        resp = svc.client.get(f"/api/v1/staff/daily-operations?hotel_id={other_hotel_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["hotel_id"] == str(hotel_id)
        assert seen_hotel_ids[-1] == hotel_id
        assert data["date"] == today_vn.isoformat()
        assert data["today"] == today_vn.isoformat()

        assert data["arrivals"]["total"] == 2
        assert data["arrivals"]["pending_checkin_count"] == 1
        assert data["arrivals"]["checked_in_count"] == 1
        arr_codes = [i["booking_code"] for i in data["arrivals"]["items"]]
        assert arr_codes == ["BK-AWAIT", "BK-AIN"]
        assert data["arrivals"]["items"][0]["room_number"] is None
        assert data["arrivals"]["items"][0]["room_type_name"] == "Suite"

        assert data["departures"]["total"] == 2
        assert data["departures"]["due_out_count"] == 1
        assert data["departures"]["checked_out_count"] == 1
        dep_codes = [i["booking_code"] for i in data["departures"]["items"]]
        assert dep_codes == ["BK-DDUE", "BK-DDONE"]
        assert data["departures"]["items"][0]["folio_balance_due"] == 250_000

        assert data["in_house_count"] == 2
        assert data["room_counts"] == {
            "total_rooms": 4,
            "available_rooms": 1,
            "occupied_rooms": 2,
            "cleaning_rooms": 1,
            "maintenance_rooms": 0,
            "occupancy_pct": 50.0,
        }

        # Filter by tomorrow: scheduled movements update, while live room occupancy stays 50.0%.
        resp_tmrw = svc.client.get(f"/api/v1/staff/daily-operations?date={tomorrow.isoformat()}")
        assert resp_tmrw.status_code == 200
        tmrw = resp_tmrw.json()
        assert tmrw["date"] == tomorrow.isoformat()
        assert tmrw["arrivals"]["total"] == 1
        assert tmrw["arrivals"]["items"][0]["booking_code"] == "BK-TMRW"
        assert tmrw["departures"]["total"] == 1  # BK-AIN is CHECKED_IN and due out tomorrow (BK-AWAIT is still WAITING)
        assert tmrw["departures"]["items"][0]["booking_code"] == "BK-AIN"
        assert tmrw["room_counts"]["occupancy_pct"] == 50.0

        # Same-day / early check-out of BK-AIN today: Arrivals Today stays 2, Departures Today becomes 3, In-House becomes 1.
        assert (
            svc.client.post(f"/api/v1/stays/{st_arr_in['stay_id']}/check-out", json={"waive_late_fee": True}).status_code
            == 200
        )
        rooms_payload[0]["status"] = "CLEANING"
        after_co = svc.client.get("/api/v1/staff/daily-operations").json()
        assert after_co["arrivals"]["total"] == 2
        assert after_co["arrivals"]["pending_checkin_count"] == 1
        assert after_co["arrivals"]["checked_in_count"] == 1
        assert after_co["departures"]["total"] == 3
        assert after_co["departures"]["due_out_count"] == 1
        assert after_co["departures"]["checked_out_count"] == 2
        assert after_co["in_house_count"] == 1

        rack = svc.client.get("/api/v1/staff/room-rack").json()
        assert rack["summary"]["arrivals_today"] == 2
        assert rack["summary"]["departures_today"] == 3
        assert rack["summary"]["in_house_count"] == 1
