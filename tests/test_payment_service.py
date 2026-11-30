from datetime import date, timedelta
import uuid


def test_payment_webhook_vat_dispute_and_payout_settlement(load_service, monkeypatch):
    with load_service("services/payment-settlement-service") as svc:
        assert svc.client.get("/health").status_code == 200

        customer_id = uuid.uuid4()
        partner_id = uuid.uuid4()
        hotel_id = uuid.uuid4()
        booking_1_id = uuid.uuid4()
        booking_2_id = uuid.uuid4()

        bookings_map = {
            str(booking_1_id): {
                "booking_id": str(booking_1_id),
                "booking_code": "BK-PAY-001",
                "hotel_id": str(hotel_id),
                "customer_id": str(customer_id),
                "primary_guest_email": "alice@example.com",
                "source": "ONLINE",
                "status": "PENDING_PAYMENT",
                "room_subtotal": 1_731_602,
                "service_charge": 86_580,
                "vat_amount": 181_818,
                "total_amount": 2_000_000,
                "paid_amount": 0,
                "check_in_date": date.today().isoformat(),
                "check_out_date": (date.today() + timedelta(days=2)).isoformat(),
                "items": [],
            },
            str(booking_2_id): {
                "booking_id": str(booking_2_id),
                "booking_code": "BK-PAY-002",
                "hotel_id": str(hotel_id),
                "customer_id": str(customer_id),
                "primary_guest_email": "alice@example.com",
                "source": "ONLINE",
                "status": "PENDING_PAYMENT",
                "room_subtotal": 1_731_602,
                "service_charge": 86_580,
                "vat_amount": 181_818,
                "total_amount": 2_000_000,
                "paid_amount": 0,
                "check_in_date": date.today().isoformat(),
                "check_out_date": (date.today() + timedelta(days=2)).isoformat(),
                "items": [],
            },
        }

        paid_notifications = []
        email_events = []

        monkeypatch.setattr(svc.services, "get_booking", lambda bid: bookings_map[str(bid)])
        monkeypatch.setattr(
            svc.services,
            "get_hotel",
            lambda _hid: {
                "hotel_id": str(hotel_id),
                "partner_user_id": str(partner_id),
                "name": "Saigon Palace",
                "tax_code": "0300112233",
                "city": "Ho Chi Minh",
                "address": "1 Le Loi",
                "commission_rate": "0.1500",
            },
        )
        monkeypatch.setattr(
            svc.services,
            "get_user_internal",
            lambda _uid: {"email": "partner@hotel.vn"},
        )
        monkeypatch.setattr(
            svc.services,
            "mark_booking_paid",
            lambda bid, amt, pid, allow_expired_recovery=False: paid_notifications.append(
                (str(bid), amt, str(pid), allow_expired_recovery)
            ),
        )
        monkeypatch.setattr(svc.services, "publish_payment_succeeded", lambda _evt: None)
        monkeypatch.setattr(
            svc.services,
            "publish_email_event",
            lambda *args, **kwargs: email_events.append((args, kwargs)),
        )

        svc.set_actor(role="CUSTOMER", user_id=customer_id, email="alice@example.com")
        init_1 = svc.client.post(
            "/api/v1/payments/init",
            json={
                "booking_id": str(booking_1_id),
                "payment_stage": "FULL",
                "gateway": "VNPAY",
            },
        )
        assert init_1.status_code == 200
        p1 = init_1.json()
        assert p1["amount"] == 2_000_000
        assert p1["commission_amount"] == 300_000
        assert p1["hotel_payout_amount"] == 1_700_000

        bad_hook = svc.client.post(
            "/api/v1/payments/webhook",
            headers={"X-Webhook-Signature": "forged"},
            json={
                "payment_id": p1["payment_id"],
                "gateway_txn_id": "VNP-001",
                "amount": 2_000_000,
                "status": "SUCCESS",
            },
        )
        assert bad_hook.status_code == 401

        sig_1 = svc.services.compute_webhook_signature(
            uuid.UUID(p1["payment_id"]), "VNP-001", 2_000_000, "SUCCESS"
        )
        ok_hook = svc.client.post(
            "/api/v1/payments/webhook",
            headers={"X-Webhook-Signature": sig_1},
            json={
                "payment_id": p1["payment_id"],
                "gateway_txn_id": "VNP-001",
                "amount": 2_000_000,
                "status": "SUCCESS",
            },
        )
        assert ok_hook.status_code == 200
        assert ok_hook.json()["status"] == "PAID"
        assert len(paid_notifications) == 1

        # Replaying the same gateway_txn_id must be idempotent.
        dup_hook = svc.client.post(
            "/api/v1/payments/webhook",
            headers={"X-Webhook-Signature": sig_1},
            json={
                "payment_id": p1["payment_id"],
                "gateway_txn_id": "VNP-001",
                "amount": 2_000_000,
                "status": "SUCCESS",
            },
        )
        assert dup_hook.status_code == 200
        assert len(paid_notifications) == 1

        vat_reg = svc.client.post(
            "/api/v1/vat-invoices/register",
            json={
                "booking_id": str(booking_1_id),
                "buyer_name": "ABC Co Ltd",
                "buyer_tax_code": "0312345678",
                "buyer_address": "10 Nguyen Hue",
                "receiver_email": "tax@abc.vn",
            },
        )
        assert vat_reg.status_code == 201
        invoice_id = vat_reg.json()["invoice_id"]

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        assert svc.client.post(f"/api/v1/vat-invoices/{invoice_id}/issue", json={}).status_code == 409

        bookings_map[str(booking_1_id)]["status"] = "COMPLETED"
        issued = svc.client.post(f"/api/v1/vat-invoices/{invoice_id}/issue", json={})
        assert issued.status_code == 200
        assert issued.json()["status"] == "ISSUED"

        # Pay booking_2 and mark its payment disputed so payout settlement excludes it.
        svc.set_actor(role="CUSTOMER", user_id=customer_id, email="alice@example.com")
        init_2 = svc.client.post(
            "/api/v1/payments/init",
            json={
                "booking_id": str(booking_2_id),
                "payment_stage": "FULL",
                "gateway": "MOMO",
            },
        ).json()
        sig_2 = svc.services.compute_webhook_signature(
            uuid.UUID(init_2["payment_id"]), "MOMO-002", 2_000_000, "SUCCESS"
        )
        svc.client.post(
            "/api/v1/payments/webhook",
            headers={"X-Webhook-Signature": sig_2},
            json={
                "payment_id": init_2["payment_id"],
                "gateway_txn_id": "MOMO-002",
                "amount": 2_000_000,
                "status": "SUCCESS",
            },
        )

        svc.set_actor(role="ADMIN", email="admin@platform.vn")
        disp = svc.client.patch(
            f"/api/v1/admin/payments/{init_2['payment_id']}/dispute",
            json={"is_disputed": True},
        )
        assert disp.status_code == 200
        assert disp.json()["is_disputed"] is True

        svc.set_actor(role="HOTEL_PARTNER", user_id=partner_id, hotel_id=hotel_id)
        report = svc.client.get(f"/api/v1/reports/hotels/{hotel_id}/revenue")
        assert report.status_code == 200
        assert report.json()["unsettled_amount"] == 1_700_000
        assert report.json()["disputed_amount"] == 1_700_000

        svc.set_actor(role="ADMIN", email="admin@platform.vn")
        otp_resp = svc.client.post("/api/v1/admin/payouts/otp", json={"hotel_id": str(hotel_id)})
        assert otp_resp.status_code == 200
        otp_code = otp_resp.json()["dev_otp_code"]

        settle = svc.client.post(
            "/api/v1/admin/payouts/settle",
            json={
                "hotel_id": str(hotel_id),
                "period_start": (date.today() - timedelta(days=1)).isoformat(),
                "period_end": (date.today() + timedelta(days=1)).isoformat(),
                "otp_code": otp_code,
            },
        )
        assert settle.status_code == 200
        batch = settle.json()
        assert batch["total_gross_amount"] == 2_000_000
        assert batch["total_commission"] == 300_000
        assert batch["net_payout_amount"] == 1_700_000
