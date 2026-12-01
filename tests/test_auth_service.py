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


def test_student_verification_requires_otp_or_admin_and_staff_ownership_enforced(load_service, monkeypatch):
    with load_service("services/auth-user-service") as svc:
        stu_headers = {"Authorization": "Bearer dev:stu-1:sv@hcmus.edu.vn:Student"}
        sync_resp = svc.client.post("/api/v1/auth/sync", headers=stu_headers, json={})
        assert sync_resp.status_code == 200
        # .edu email alone must NOT auto-verify student status.
        assert sync_resp.json()["student_verified"] is False

        monkeypatch.setattr(svc.services, "send_notification_internal", lambda *args, **kwargs: None)
        req_resp = svc.client.post(
            "/api/v1/users/me/student-verification/request",
            headers=stu_headers,
            json={"edu_email": "sv@hcmus.edu.vn", "school_name": "HCMUS"},
        )
        assert req_resp.status_code == 201
        req_data = req_resp.json()
        assert req_data["status"] == "PENDING"
        assert req_data["dev_otp_code"]

        confirm_resp = svc.client.post(
            "/api/v1/users/me/student-verification/confirm-otp",
            headers=stu_headers,
            json={"request_id": req_data["request_id"], "otp_code": req_data["dev_otp_code"]},
        )
        assert confirm_resp.status_code == 200
        assert confirm_resp.json()["status"] == "APPROVED"

        me = svc.client.get("/api/v1/users/me", headers=stu_headers).json()
        assert me["student_verified"] is True
        assert me["customer_segment"] == "STUDENT"

        # Multi-tenant staff ownership: partner with hotel_id=None cannot create/list staff for unowned hotel.
        owned_hotel = uuid.uuid4()
        other_hotel = uuid.uuid4()
        partner_headers = {"Authorization": "Bearer dev:partner-nohotel:p@hotel.vn:Partner"}
        p_sync = svc.client.post("/api/v1/auth/sync", headers=partner_headers, json={}).json()
        partner_id = uuid.UUID(p_sync["user_id"])
        with svc.session_factory() as db:
            p_user = db.get(svc.models.User, partner_id)
            p_user.role = svc.models.UserRole.HOTEL_PARTNER
            p_user.hotel_id = None
            db.commit()

        monkeypatch.setattr(
            svc.services,
            "get_hotel_internal",
            lambda hid: {"hotel_id": str(hid), "partner_user_id": str(partner_id if hid == owned_hotel else uuid.uuid4())},
        )
        monkeypatch.setattr(
            svc.services,
            "list_partner_hotels_internal",
            lambda _pid: [{"hotel_id": str(owned_hotel)}],
        )

        forbidden_staff = svc.client.post(
            "/api/v1/staff",
            headers=partner_headers,
            json={"email": "s_other@hotel.vn", "full_name": "Staff Other", "hotel_id": str(other_hotel)},
        )
        assert forbidden_staff.status_code == 403

        ok_staff = svc.client.post(
            "/api/v1/staff",
            headers=partner_headers,
            json={"email": "s_owned@hotel.vn", "full_name": "Staff Owned", "hotel_id": str(owned_hotel)},
        )
        assert ok_staff.status_code == 201
        listed = svc.client.get("/api/v1/staff", headers=partner_headers)
        assert listed.status_code == 200
        assert [u["email"] for u in listed.json()] == ["s_owned@hotel.vn"]
