import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def test_notification_send_retry_and_scoping(load_service, monkeypatch):
    with load_service("services/notification-service") as svc:
        assert svc.client.get("/health").status_code == 200

        sent_calls = []

        def fake_send_email(recipient: str, subject: str, body: str) -> None:
            sent_calls.append((recipient, subject, body))

        monkeypatch.setattr(svc.services, "send_email", fake_send_email)

        user_a = uuid.uuid4()
        user_b = uuid.uuid4()

        r1 = svc.client.post(
            "/api/v1/internal/notifications/send",
            headers=INTERNAL_HEADERS,
            json={
                "user_id": str(user_a),
                "type": "RECEIPT",
                "recipient_email": "alice@example.com",
                "subject": "Confirmed",
                "body": "Booking confirmed.",
            },
        )
        assert r1.status_code == 201
        assert r1.json()["status"] == "SENT"
        assert len(sent_calls) == 1

        def broken_send_email(_r: str, _s: str, _b: str) -> None:
            raise RuntimeError("SMTP unreachable")

        monkeypatch.setattr(svc.services, "send_email", broken_send_email)
        r2 = svc.client.post(
            "/api/v1/internal/notifications/send",
            headers=INTERNAL_HEADERS,
            json={
                "user_id": str(user_b),
                "type": "OTP",
                "recipient_email": "bob@example.com",
                "subject": "OTP",
                "body": "123456",
            },
        )
        assert r2.status_code == 201
        assert r2.json()["status"] == "FAILED"
        assert r2.json()["sent_at"] is None

        svc.set_actor(role="CUSTOMER", user_id=user_a)
        customer_logs = svc.client.get(f"/api/v1/notifications?user_id={user_b}").json()
        assert len(customer_logs) == 1
        assert customer_logs[0]["user_id"] == str(user_a)

        svc.set_actor(role="ADMIN")
        admin_filtered = svc.client.get(f"/api/v1/notifications?user_id={user_b}").json()
        assert len(admin_filtered) == 1
        assert admin_filtered[0]["user_id"] == str(user_b)


def test_gmail_plus_addressing_resolution(load_service, monkeypatch):
    import importlib

    with load_service("services/notification-service"):
        mailer_mod = importlib.import_module("app.mailer")

        monkeypatch.setattr(mailer_mod.settings, "smtp_plus_alias_email", "demo.user@gmail.com")
        assert mailer_mod.resolve_delivery_recipient("customer@hotel.vn") == "demo.user+customer@gmail.com"
        assert mailer_mod.resolve_delivery_recipient("partner@hotel.vn") == "demo.user+partner@gmail.com"
        assert mailer_mod.resolve_delivery_recipient("staff@hotel.vn") == "demo.user+staff@gmail.com"
        assert mailer_mod.resolve_delivery_recipient("admin@hotel.vn") == "demo.user+admin@gmail.com"
        assert mailer_mod.resolve_delivery_recipient("real.guest+vip@gmail.com") == "real.guest+vip@gmail.com"

        monkeypatch.setattr(mailer_mod.settings, "smtp_plus_alias_email", "")
        assert mailer_mod.resolve_delivery_recipient("customer@hotel.vn") == "customer@hotel.vn"
