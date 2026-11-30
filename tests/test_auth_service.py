import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def test_health(load_service):
    with load_service("services/auth-user-service") as svc:
        resp = svc.client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


def test_sync_allows_local_email_without_500(load_service):
    with load_service("services/auth-user-service") as svc:
        resp = svc.client.post(
            "/api/v1/auth/sync",
            headers={"Authorization": "Bearer dev:local-1:customer@hotel.local:Local User"},
            json={},
        )
        assert resp.status_code == 200
        assert resp.json()["email"] == "customer@hotel.local"


def test_dev_sync_and_autolink_precreated_staff(load_service):
    with load_service("services/auth-user-service") as svc:
        hotel_id = uuid.uuid4()
        with svc.session_factory() as db:
            precreated = svc.models.User(
                email="frontdesk@hotel.vn",
                full_name="Precreated Staff",
                role=svc.models.UserRole.HOTEL_STAFF,
                hotel_id=hotel_id,
                firebase_uid=None,
            )
            db.add(precreated)
            db.commit()

        resp = svc.client.post(
            "/api/v1/auth/sync",
            headers={"Authorization": "Bearer dev:fb-staff-99:frontdesk@hotel.vn:Minh Staff"},
            json={},
        )
        assert resp.status_code in (200, 201)
        body = resp.json()
        assert body["firebase_uid"] == "fb-staff-99"
        assert body["role"] == "HOTEL_STAFF"
        assert body["hotel_id"] == str(hotel_id)


def test_customer_segment_and_rejected_foreigner(load_service):
    with load_service("services/auth-user-service") as svc:
        headers = {"Authorization": "Bearer dev:cust-1:alice@example.com:Alice"}
        sync_resp = svc.client.post("/api/v1/auth/sync", headers=headers, json={})
        assert sync_resp.status_code in (200, 201)

        ok_resp = svc.client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"customer_segment": "STUDENT"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["customer_segment"] == "STUDENT"

        bad_resp = svc.client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"customer_segment": "FOREIGNER"},
        )
        assert bad_resp.status_code == 422


def test_admin_user_management_and_internal_lookup(load_service):
    with load_service("services/auth-user-service") as svc:
        cust_headers = {"Authorization": "Bearer dev:cust-2:bob@example.com:Bob"}
        cust_resp = svc.client.post("/api/v1/auth/sync", headers=cust_headers, json={})
        assert cust_resp.status_code in (200, 201)
        assert svc.client.get("/api/v1/admin/users", headers=cust_headers).status_code == 403

        admin_headers = {"Authorization": "Bearer dev:admin-1:admin@example.com:Admin"}
        admin_sync = svc.client.post("/api/v1/auth/sync", headers=admin_headers, json={})
        assert admin_sync.status_code in (200, 201)

        with svc.session_factory() as db:
            admin_user = db.get(svc.models.User, uuid.UUID(admin_sync.json()["user_id"]))
            admin_user.role = svc.models.UserRole.ADMIN
            db.commit()

        created = svc.client.post(
            "/api/v1/admin/users",
            headers=admin_headers,
            json={
                "email": "partner@hotel.vn",
                "full_name": "Partner One",
                "role": "HOTEL_PARTNER",
                "customer_segment": "BUSINESS",
            },
        )
        assert created.status_code == 201
        partner_id = created.json()["user_id"]

        patched = svc.client.patch(
            f"/api/v1/admin/users/{partner_id}",
            headers=admin_headers,
            json={"student_verified": True},
        )
        assert patched.status_code == 200
        assert patched.json()["student_verified"] is True

        assert svc.client.get(f"/api/v1/internal/users/{partner_id}").status_code == 403
        internal = svc.client.get(
            f"/api/v1/internal/users/{partner_id}",
            headers=INTERNAL_HEADERS,
        )
        assert internal.status_code == 200
        assert internal.json()["email"] == "partner@hotel.vn"
