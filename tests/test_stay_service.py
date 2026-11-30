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

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        by_qr = svc.client.get(f"/api/v1/stays/by-qr/{qr}")
        assert by_qr.status_code == 200
        assert by_qr.json()["stay_id"] == stay_id

        room_updates = []
        completed_bookings = []
        booking_state = {"paid_amount": 1_000_000}

        monkeypatch.setattr(
            svc.services,
            "get_booking",
            lambda _bid: {
                "booking_id": str(booking_id),
                "hotel_id": str(hotel_id),
                "total_amount": 2_310_000,
                "paid_amount": booking_state["paid_amount"],
            },
        )
        monkeypatch.setattr(
            svc.services,
            "update_physical_room_status",
            lambda pid, st: room_updates.append((pid, st)),
        )
        monkeypatch.setattr(
            svc.services,
            "create_extra_charge_payment",
            lambda *_args, **_kwargs: {"payment_id": str(uuid.uuid4())},
        )
        monkeypatch.setattr(
            svc.services,
            "complete_booking",
            lambda bid: completed_bookings.append(bid),
        )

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
                "item_type": "MINIBAR",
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
        assert (room_102, "CLEANING") in room_updates
