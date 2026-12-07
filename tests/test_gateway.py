import importlib
import httpx


def test_gateway_routing_internal_block_and_rate_limit(load_service, monkeypatch):
    with load_service("gateway") as gw:
        assert gw.client.get("/health").json()["status"] == "ok"
        assert gw.client.get("/api/v1/internal/bookings/123").status_code == 403
        assert gw.client.get("/api/v1/unknown/route").status_code == 404

        recorded = []

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def request(self, method, url, headers=None, params=None, content=b""):
                recorded.append((method, url, headers, params, content))
                return httpx.Response(
                    status_code=200,
                    json={"proxied": True, "url": url},
                    headers={"content-type": "application/json"},
                )

        main_mod = importlib.import_module("app.main")
        monkeypatch.setattr(main_mod.httpx, "AsyncClient", FakeAsyncClient)

        routes = [
            ("/api/v1/auth/verify", "http://auth-user-service:8001/api/v1/auth/verify"),
            ("/api/v1/staff", "http://auth-user-service:8001/api/v1/staff"),
            ("/api/v1/staff/floor-map", "http://checkin-stay-service:8005/api/v1/staff/floor-map"),
            ("/api/v1/staff/room-rack", "http://checkin-stay-service:8005/api/v1/staff/room-rack"),
            ("/api/v1/staff/residency-export", "http://checkin-stay-service:8005/api/v1/staff/residency-export"),
            ("/api/v1/staff/residency-export/preview", "http://checkin-stay-service:8005/api/v1/staff/residency-export/preview"),
            ("/api/v1/staff/residency-export/history", "http://checkin-stay-service:8005/api/v1/staff/residency-export/history"),
            ("/api/v1/staff/guest-profiles", "http://checkin-stay-service:8005/api/v1/staff/guest-profiles"),
            ("/api/v1/staff/daily-operations", "http://checkin-stay-service:8005/api/v1/staff/daily-operations"),
            ("/api/v1/partner/services", "http://room-inventory-service:8002/api/v1/partner/services"),
            ("/api/v1/partner/services/123", "http://room-inventory-service:8002/api/v1/partner/services/123"),
            ("/api/v1/staff/services", "http://room-inventory-service:8002/api/v1/staff/services"),
            ("/api/v1/admin/student-verifications", "http://auth-user-service:8001/api/v1/admin/student-verifications"),
            ("/api/v1/hotels", "http://room-inventory-service:8002/api/v1/hotels"),
            ("/api/v1/admin/hotels/1/status", "http://room-inventory-service:8002/api/v1/admin/hotels/1/status"),
            ("/api/v1/bookings/me", "http://reservation-booking-service:8003/api/v1/bookings/me"),
            ("/api/v1/payments/init", "http://payment-settlement-service:8004/api/v1/payments/init"),
            ("/api/v1/payments/vnpay/create-payment-url", "http://payment-settlement-service:8004/api/v1/payments/vnpay/create-payment-url"),
            ("/api/v1/payments/vnpay/return", "http://payment-settlement-service:8004/api/v1/payments/vnpay/return"),
            ("/api/v1/payments/vnpay/ipn", "http://payment-settlement-service:8004/api/v1/payments/vnpay/ipn"),
            ("/api/v1/refunds/booking/1", "http://payment-settlement-service:8004/api/v1/refunds/booking/1"),
            ("/api/v1/admin/refunds", "http://payment-settlement-service:8004/api/v1/admin/refunds"),
            ("/api/v1/reports/hotels/1/revenue", "http://payment-settlement-service:8004/api/v1/reports/hotels/1/revenue"),
            ("/api/v1/stays", "http://checkin-stay-service:8005/api/v1/stays"),
            ("/api/v1/notifications", "http://notification-service:8006/api/v1/notifications"),
        ]
        for path, expected_url in routes:
            resp = gw.client.get(
                path,
                headers={
                    "Authorization": "Bearer dev:u1:u@x.com:U",
                    "Idempotency-Key": "key-1",
                    "X-Webhook-Signature": "sig-1",
                },
            )
            assert resp.status_code == 200
            assert resp.json()["url"] == expected_url

        _, _, forwarded_headers, _, _ = recorded[-1]
        assert forwarded_headers["authorization"] == "Bearer dev:u1:u@x.com:U"
        assert forwarded_headers["idempotency-key"] == "key-1"
        assert forwarded_headers["x-webhook-signature"] == "sig-1"

        gw.config.settings.rate_limit_requests = 2
        rl_mod = importlib.import_module("app.rate_limit")
        rl_mod.redis_client.delete("gw:rl:testclient")

        assert gw.client.get("/api/v1/auth/verify").status_code == 200
        assert gw.client.get("/api/v1/auth/verify").status_code == 200
        assert gw.client.get("/api/v1/auth/verify").status_code == 429
