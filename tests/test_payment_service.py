from datetime import date, timedelta
import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def _setup_payment_mocks(svc, monkeypatch, bookings_map, hotel_id, partner_id):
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
    return paid_notifications, email_events


def test_payment_otp_webhook_vat_dispute_and_payout_settlement(load_service, monkeypatch):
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
                "source": "OTA",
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
                "source": "OTA",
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
        paid_notifications, _ = _setup_payment_mocks(svc, monkeypatch, bookings_map, hotel_id, partner_id)

        svc.set_actor(role="CUSTOMER", user_id=customer_id, email="alice@example.com")
        svc.config.settings.require_payment_otp = True
        # Payment OTP is required when require_payment_otp is enabled.
        no_otp = svc.client.post(
            "/api/v1/payments/init",
            json={"booking_id": str(booking_1_id), "payment_stage": "FULL", "gateway": "VNPAY"},
        )
        assert no_otp.status_code == 400

        pay_otp_1 = svc.client.post("/api/v1/payments/otp", json={"booking_id": str(booking_1_id)}).json()["dev_otp_code"]
        init_1 = svc.client.post(
            "/api/v1/payments/init",
            json={
                "booking_id": str(booking_1_id),
                "payment_stage": "FULL",
                "gateway": "VNPAY",
                "otp_code": pay_otp_1,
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
        pay_otp_2 = svc.client.post("/api/v1/payments/otp", json={"booking_id": str(booking_2_id)}).json()["dev_otp_code"]
        init_2 = svc.client.post(
            "/api/v1/payments/init",
            json={
                "booking_id": str(booking_2_id),
                "payment_stage": "FULL",
                "gateway": "MOMO",
                "otp_code": pay_otp_2,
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

        # Direct settle requires transfer_reference bank proof.
        missing_ref = svc.client.post(
            "/api/v1/admin/payouts/settle",
            json={
                "hotel_id": str(hotel_id),
                "period_start": (date.today() - timedelta(days=1)).isoformat(),
                "period_end": (date.today() + timedelta(days=1)).isoformat(),
                "otp_code": otp_code,
            },
        )
        assert missing_ref.status_code == 422

        otp_code_2 = svc.client.post("/api/v1/admin/payouts/otp", json={"hotel_id": str(hotel_id)}).json()["dev_otp_code"]
        settle = svc.client.post(
            "/api/v1/admin/payouts/settle",
            json={
                "hotel_id": str(hotel_id),
                "period_start": (date.today() - timedelta(days=1)).isoformat(),
                "period_end": (date.today() + timedelta(days=1)).isoformat(),
                "otp_code": otp_code_2,
                "transfer_reference": "VCB-FT-20261201-01",
                "bank_name": "Vietcombank",
            },
        )
        assert settle.status_code == 200
        batch = settle.json()
        assert batch["status"] == "SETTLED"
        assert batch["transfer_reference"] == "VCB-FT-20261201-01"
        assert batch["total_gross_amount"] == 2_000_000
        assert batch["total_commission"] == 300_000
        assert batch["net_payout_amount"] == 1_700_000


def test_refund_retry_manual_complete_vat_void_and_payout_booking_filter(load_service, monkeypatch):
    with load_service("services/payment-settlement-service") as svc:
        customer_id = uuid.uuid4()
        partner_id = uuid.uuid4()
        hotel_id = uuid.uuid4()
        b_cancel_penalty = uuid.uuid4()
        b_confirmed_not_done = uuid.uuid4()
        b_noshow = uuid.uuid4()

        bookings_map = {
            str(bid): {
                "booking_id": str(bid),
                "booking_code": f"BK-{idx}",
                "hotel_id": str(hotel_id),
                "customer_id": str(customer_id),
                "primary_guest_email": "guest@example.com",
                "source": "OTA",
                "status": "CONFIRMED",
                "room_subtotal": 900_000,
                "service_charge": 45_000,
                "vat_amount": 55_000,
                "total_amount": 1_000_000,
                "paid_amount": 0,
                "check_in_date": date.today().isoformat(),
                "check_out_date": (date.today() + timedelta(days=1)).isoformat(),
                "items": [],
            }
            for idx, bid in enumerate((b_cancel_penalty, b_confirmed_not_done, b_noshow), start=1)
        }
        _setup_payment_mocks(svc, monkeypatch, bookings_map, hotel_id, partner_id)

        svc.set_actor(role="CUSTOMER", user_id=customer_id, email="guest@example.com")
        for idx, bid in enumerate((b_cancel_penalty, b_confirmed_not_done, b_noshow), start=1):
            otp = svc.client.post("/api/v1/payments/otp", json={"booking_id": str(bid)}).json()["dev_otp_code"]
            pay = svc.client.post(
                "/api/v1/payments/init",
                json={"booking_id": str(bid), "payment_stage": "FULL", "gateway": "VNPAY", "otp_code": otp},
            ).json()
            sig = svc.services.compute_webhook_signature(uuid.UUID(pay["payment_id"]), f"TX-{idx}", 1_000_000, "SUCCESS")
            svc.client.post(
                "/api/v1/payments/webhook",
                headers={"X-Webhook-Signature": sig},
                json={"payment_id": pay["payment_id"], "gateway_txn_id": f"TX-{idx}", "amount": 1_000_000, "status": "SUCCESS"},
            )

        # Register VAT on b_cancel_penalty, then simulate gateway refund failure during cancel-settlement.
        svc.client.post(
            "/api/v1/vat-invoices/register",
            json={
                "booking_id": str(b_cancel_penalty),
                "buyer_name": "XYZ Corp",
                "buyer_tax_code": "0309998887",
                "buyer_address": "HCMC",
                "receiver_email": "vat@xyz.vn",
            },
        )

        bookings_map[str(b_cancel_penalty)]["status"] = "CANCELLED"
        cs = svc.client.post(
            f"/api/v1/internal/bookings/{b_cancel_penalty}/cancel-settlement",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(b_cancel_penalty),
                "refund_amount": 500_000,
                "retained_penalty_amount": 500_000,
                "reason": "Late cancel 50%",
                "simulate_gateway_failure": True,
            },
        )
        assert cs.status_code == 200
        cs_data = cs.json()
        assert cs_data["refund_status"] == "FAILED"
        assert cs_data["adjusted_commission_amount"] == 75_000
        assert cs_data["adjusted_hotel_payout_amount"] == 425_000
        assert len(cs_data["voided_vat_invoice_ids"]) == 1

        # Verify VAT invoice is VOID.
        vat_list = svc.client.get(f"/api/v1/vat-invoices/booking/{b_cancel_penalty}").json()
        assert vat_list[0]["status"] == "VOID"

        # Admin lists failed refunds and retries (succeeds on mock retry).
        svc.set_actor(role="ADMIN", email="admin@platform.vn")
        refunds = svc.client.get("/api/v1/admin/refunds", params={"status": "FAILED"}).json()
        assert len(refunds) == 1
        assert refunds[0]["retry_count"] == 3

        retried = svc.client.post(f"/api/v1/admin/refunds/{refunds[0]['refund_id']}/retry")
        assert retried.status_code == 200
        assert retried.json()["status"] == "COMPLETED"
        assert retried.json()["gateway_refund_id"].startswith("RF-VNPAY-")

        # Payout settlement: b_confirmed_not_done is CONFIRMED (excluded!), b_noshow (NO_SHOW) + b_cancel_penalty (retained penalty 500k) are included!
        bookings_map[str(b_noshow)]["status"] = "NO_SHOW"
        pending_batch = svc.client.post(
            "/api/v1/admin/payouts/settle",
            json={
                "hotel_id": str(hotel_id),
                "period_start": (date.today() - timedelta(days=1)).isoformat(),
                "period_end": (date.today() + timedelta(days=1)).isoformat(),
                "create_as_pending": True,
            },
        )
        assert pending_batch.status_code == 200
        pb = pending_batch.json()
        assert pb["status"] == "PENDING"
        # b_noshow net (850k) + b_cancel_penalty retained (425k) = 1,275,000; commission = 150k + 75k = 225k
        assert pb["total_commission"] == 225_000
        assert pb["net_payout_amount"] == 1_275_000

        otp_confirm = svc.client.post("/api/v1/admin/payouts/otp", json={"hotel_id": str(hotel_id)}).json()["dev_otp_code"]
        confirmed_batch = svc.client.post(
            f"/api/v1/admin/payouts/{pb['payout_id']}/confirm-transfer",
            json={"otp_code": otp_confirm, "transfer_reference": "MB-TRF-998811"},
        )
        assert confirmed_batch.status_code == 200
        assert confirmed_batch.json()["status"] == "SETTLED"
        assert confirmed_batch.json()["transfer_reference"] == "MB-TRF-998811"


def test_vnpay_sandbox_create_url_return_ipn_and_idempotency(load_service, monkeypatch):
    import urllib.parse
    import importlib

    with load_service("services/payment-settlement-service") as svc:
        customer_id = uuid.uuid4()
        partner_id = uuid.uuid4()
        hotel_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        booking_fail_id = uuid.uuid4()

        bookings_map = {
            str(booking_id): {
                "booking_id": str(booking_id),
                "booking_code": "BK-VNP-001",
                "hotel_id": str(hotel_id),
                "customer_id": str(customer_id),
                "primary_guest_email": "vnp@example.com",
                "source": "OTA",
                "status": "PENDING_PAYMENT",
                "room_subtotal": 1_000_000,
                "service_charge": 50_000,
                "vat_amount": 105_000,
                "total_amount": 1_155_000,
                "paid_amount": 0,
                "check_in_date": date.today().isoformat(),
                "check_out_date": (date.today() + timedelta(days=1)).isoformat(),
                "items": [],
            },
            str(booking_fail_id): {
                "booking_id": str(booking_fail_id),
                "booking_code": "BK-VNP-002",
                "hotel_id": str(hotel_id),
                "customer_id": str(customer_id),
                "primary_guest_email": "vnp@example.com",
                "source": "OTA",
                "status": "PENDING_PAYMENT",
                "room_subtotal": 1_000_000,
                "service_charge": 50_000,
                "vat_amount": 105_000,
                "total_amount": 1_155_000,
                "paid_amount": 0,
                "check_in_date": date.today().isoformat(),
                "check_out_date": (date.today() + timedelta(days=1)).isoformat(),
                "items": [],
            },
        }
        paid_notifications, _ = _setup_payment_mocks(svc, monkeypatch, bookings_map, hotel_id, partner_id)
        mq_events = []
        monkeypatch.setattr(svc.services, "publish_payment_succeeded", lambda evt: mq_events.append(evt))

        # Configure VNPay sandbox credentials on settings.
        svc.config.settings.require_payment_otp = True
        svc.config.settings.vnp_tmn_code = "DEMOTMN1"
        svc.config.settings.vnp_hash_secret = "SUPERSECRETKEY1234567890"
        svc.config.settings.vnp_url = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
        svc.config.settings.vnp_return_url = "http://localhost:3000/payment/vnpay-return"

        svc.set_actor(role="CUSTOMER", user_id=customer_id, email="vnp@example.com")
        otp_1 = svc.client.post("/api/v1/payments/otp", json={"booking_id": str(booking_id)}).json()["dev_otp_code"]
        res = svc.client.post(
            "/api/v1/payments/vnpay/create-payment-url",
            json={"order_id": str(booking_id), "amount": 1_155_000, "otp_code": otp_1},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "PENDING"
        assert body["amount"] == 1_155_000
        txn_ref = body["vnp_txn_ref"]

        parsed = urllib.parse.urlparse(body["payment_url"])
        assert parsed.netloc == "sandbox.vnpayment.vn"
        q = dict(urllib.parse.parse_qsl(parsed.query))
        assert q["vnp_Version"] == "2.1.0"
        assert q["vnp_Command"] == "pay"
        assert q["vnp_TmnCode"] == "DEMOTMN1"
        assert q["vnp_Amount"] == str(1_155_000 * 100)
        assert q["vnp_CurrCode"] == "VND"
        assert q["vnp_Locale"] == "vn"
        assert q["vnp_OrderType"] == "other"
        assert q["vnp_IpAddr"] == "203.0.113.10"
        assert q["vnp_ReturnUrl"] == "http://localhost:3000/payment/vnpay-return"
        assert len(q["vnp_CreateDate"]) == 14
        assert len(q["vnp_ExpireDate"]) == 14
        assert q["vnp_ExpireDate"] > q["vnp_CreateDate"]

        gw_adapter = importlib.import_module("app.gateway_adapter")
        assert gw_adapter.verify_vnpay_signature(q, "SUPERSECRETKEY1234567890") is True

        # Tampered signature must be rejected on return (400) and IPN (97).
        bad_params = {
            "vnp_TmnCode": "DEMOTMN1",
            "vnp_Amount": str(1_155_000 * 100),
            "vnp_TxnRef": txn_ref,
            "vnp_ResponseCode": "00",
            "vnp_TransactionStatus": "00",
            "vnp_TransactionNo": "14455667",
            "vnp_SecureHash": "0" * 128,
        }
        assert svc.client.get("/api/v1/payments/vnpay/return", params=bad_params).status_code == 400
        assert svc.client.get("/api/v1/payments/vnpay/ipn", params=bad_params).json()["RspCode"] == "97"

        # Build valid signed return callback params.
        cb_params = {
            "vnp_TmnCode": "DEMOTMN1",
            "vnp_Amount": str(1_155_000 * 100),
            "vnp_BankCode": "NCB",
            "vnp_OrderInfo": q["vnp_OrderInfo"],
            "vnp_PayDate": q["vnp_CreateDate"],
            "vnp_ResponseCode": "00",
            "vnp_TransactionNo": "14455667",
            "vnp_TransactionStatus": "00",
            "vnp_TxnRef": txn_ref,
        }
        _, cb_hash = gw_adapter.sign_vnpay_params(cb_params, "SUPERSECRETKEY1234567890")
        cb_params["vnp_SecureHash"] = cb_hash

        ret_ok = svc.client.get("/api/v1/payments/vnpay/return", params=cb_params)
        assert ret_ok.status_code == 200
        ret_data = ret_ok.json()
        assert ret_data["verified"] is True
        assert ret_data["status"] == "SUCCESS"
        assert ret_data["payment_status"] == "PAID"
        assert ret_data["already_processed"] is False
        assert len(paid_notifications) == 1
        assert len(mq_events) == 1

        # Idempotency: replaying return and IPN must NOT trigger duplicate updates or MQ events.
        ret_dup = svc.client.get("/api/v1/payments/vnpay/return", params=cb_params)
        assert ret_dup.status_code == 200
        assert ret_dup.json()["already_processed"] is True
        assert len(paid_notifications) == 1
        assert len(mq_events) == 1

        ipn_dup = svc.client.get("/api/v1/payments/vnpay/ipn", params=cb_params)
        assert ipn_dup.status_code == 200
        assert ipn_dup.json() == {"RspCode": "02", "Message": "Order already confirmed"}

        # Failed payment callback marks payment FAILED and does not confirm booking.
        otp_2 = svc.client.post("/api/v1/payments/otp", json={"booking_id": str(booking_fail_id)}).json()["dev_otp_code"]
        res_2 = svc.client.post(
            "/api/v1/payments/vnpay/create-payment-url",
            json={"order_id": str(booking_fail_id), "amount": 1_155_000, "otp_code": otp_2},
        ).json()
        fail_params = {
            "vnp_TmnCode": "DEMOTMN1",
            "vnp_Amount": str(1_155_000 * 100),
            "vnp_ResponseCode": "24",
            "vnp_TransactionStatus": "02",
            "vnp_TxnRef": res_2["vnp_txn_ref"],
        }
        _, fail_hash = gw_adapter.sign_vnpay_params(fail_params, "SUPERSECRETKEY1234567890")
        fail_params["vnp_SecureHash"] = fail_hash

        ipn_fail = svc.client.get("/api/v1/payments/vnpay/ipn", params=fail_params)
        assert ipn_fail.status_code == 200
        assert ipn_fail.json() == {"RspCode": "00", "Message": "Confirm Success"}

        with svc.session_factory() as db:
            p_fail = db.get(svc.models.Payment, uuid.UUID(res_2["payment_id"]))
            assert p_fail.status.value == "FAILED"
        assert len(paid_notifications) == 1


def test_cancel_settlement_idempotency_over_refund_guard_and_vat_void_lock(load_service, monkeypatch):
    with load_service("services/payment-settlement-service") as svc:
        hotel_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        customer_id = uuid.uuid4()

        bookings_map = {
            str(booking_id): {
                "booking_id": str(booking_id),
                "booking_code": "BK-IDEM1",
                "hotel_id": str(hotel_id),
                "customer_id": str(customer_id),
                "status": "PENDING_PAYMENT",
                "total_amount": 1_000_000,
                "paid_amount": 0,
                "room_subtotal": 865_801,
                "service_charge": 43_290,
                "vat_amount": 90_909,
                "primary_guest_email": "guest@example.com",
            }
        }
        monkeypatch.setattr(svc.services, "get_booking", lambda bid: bookings_map[str(bid)])
        monkeypatch.setattr(
            svc.services,
            "get_hotel",
            lambda _hid: {"hotel_id": str(hotel_id), "commission_rate": "0.1500", "partner_user_id": str(uuid.uuid4())},
        )
        monkeypatch.setattr(svc.services, "mark_booking_paid", lambda *_a, **_kw: None)
        monkeypatch.setattr(svc.services, "publish_payment_succeeded", lambda *_a, **_kw: None)
        monkeypatch.setattr(svc.services, "publish_email_event", lambda *_a, **_kw: None)

        svc.set_actor(user_id=customer_id, role="CUSTOMER", email="guest@example.com")
        otp = svc.client.post("/api/v1/payments/otp", json={"booking_id": str(booking_id)}).json()["dev_otp_code"]
        init_pay = svc.client.post(
            "/api/v1/payments/init",
            json={"booking_id": str(booking_id), "payment_stage": "FULL", "gateway": "VNPAY", "otp_code": otp},
        ).json()
        txn_id = f"VNPAY-{init_pay['payment_id'][:8]}"
        sig = svc.services.compute_webhook_signature(
            uuid.UUID(init_pay["payment_id"]), txn_id, 1_000_000, "SUCCESS"
        )
        wh = svc.client.post(
            "/api/v1/payments/webhook",
            headers={"X-Webhook-Signature": sig},
            json={
                "payment_id": init_pay["payment_id"],
                "gateway_txn_id": txn_id,
                "amount": 1_000_000,
                "status": "SUCCESS",
            },
        )
        assert wh.status_code == 200
        assert wh.json()["status"] == "PAID"

        # Register VAT invoice for booking.
        vat_reg = svc.client.post(
            "/api/v1/internal/vat-invoices/register",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(booking_id),
                "buyer_name": "Acme Corp",
                "buyer_tax_code": "0301112223",
                "buyer_address": "HCMC",
                "receiver_email": "vat@acme.vn",
                "subtotal_amount": 909_091,
                "vat_amount": 90_909,
                "total_amount": 1_000_000,
            },
        )
        assert vat_reg.status_code == 201
        vat_id = vat_reg.json()["invoice_id"]

        # First cancel-settlement call -> refunds 500,000 VND and voids VAT invoice.
        cs1 = svc.client.post(
            f"/api/v1/internal/bookings/{booking_id}/cancel-settlement",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(booking_id),
                "refund_amount": 500_000,
                "retained_penalty_amount": 500_000,
                "reason": "Partial refund",
            },
        )
        assert cs1.status_code == 200
        d1 = cs1.json()
        assert d1["refund_status"] == "COMPLETED"
        assert d1["refund_amount"] == 500_000
        assert vat_id in d1["voided_vat_invoice_ids"]

        # Second identical call (retry/duplicate) MUST be idempotent: same refund_id, no duplicate row!
        cs2 = svc.client.post(
            f"/api/v1/internal/bookings/{booking_id}/cancel-settlement",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(booking_id),
                "refund_amount": 500_000,
                "retained_penalty_amount": 500_000,
                "reason": "Partial refund",
            },
        )
        assert cs2.status_code == 200
        d2 = cs2.json()
        assert d2["refund_id"] == d1["refund_id"]
        assert d2["refund_amount"] == 500_000

        refunds = svc.client.get(f"/api/v1/refunds/booking/{booking_id}").json()
        assert len(refunds) == 1

        # Over-refund attempt (> remaining 500,000 VND) via internal /refunds must fail cleanly with 409.
        over_ref = svc.client.post(
            "/api/v1/internal/refunds",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(booking_id),
                "refund_amount": 600_000,
                "reason": "Over-refund attempt",
            },
        )
        assert over_ref.status_code == 409

        # VOID VAT invoice cannot be re-opened via internal register or issued.
        re_reg = svc.client.post(
            "/api/v1/internal/vat-invoices/register",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(booking_id),
                "buyer_name": "Acme Corp",
                "buyer_tax_code": "0301112223",
                "buyer_address": "HCMC",
                "receiver_email": "vat@acme.vn",
                "subtotal_amount": 909_091,
                "vat_amount": 90_909,
                "total_amount": 1_000_000,
            },
        )
        assert re_reg.status_code == 409

        svc.set_actor(role="HOTEL_STAFF", hotel_id=hotel_id)
        issue_void = svc.client.post(f"/api/v1/vat-invoices/{vat_id}/issue", json={})
        assert issue_void.status_code == 409

