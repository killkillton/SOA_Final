from datetime import date, timedelta
import uuid

INTERNAL_HEADERS = {"X-Internal-API-Key": "dev-internal-key"}


def _seed_active_hotel_and_inventory(svc):
    partner = svc.set_actor(role="HOTEL_PARTNER", email="partner@hotel.vn")
    hotel_resp = svc.client.post(
        "/api/v1/hotels",
        json={
            "name": "Riverside Palace",
            "tax_code": "0311223344",
            "city": "Ho Chi Minh",
            "address": "18 Ton Duc Thang",
            "star_rating": 4,
        },
    )
    assert hotel_resp.status_code == 201
    hotel_id = hotel_resp.json()["hotel_id"]
    assert hotel_resp.json()["status"] == "PENDING"

    svc.set_actor(role="CUSTOMER")
    assert svc.client.get("/api/v1/hotels").json() == []
    assert (
        svc.client.patch(
            f"/api/v1/admin/hotels/{hotel_id}/status",
            json={"status": "ACTIVE"},
        ).status_code
        == 403
    )

    svc.set_actor(role="ADMIN")
    assert (
        svc.client.patch(
            f"/api/v1/admin/hotels/{hotel_id}/status",
            json={"status": "ACTIVE"},
        ).status_code
        == 200
    )
    assert (
        svc.client.patch(
            f"/api/v1/admin/hotels/{hotel_id}/commission",
            json={"commission_rate": "0.1500"},
        ).status_code
        == 200
    )

    svc.set_actor(role="HOTEL_PARTNER", user_id=partner.user_id)
    rt = svc.client.post(
        f"/api/v1/hotels/{hotel_id}/room-types",
        json={
            "name": "Deluxe Room",
            "max_adults": 2,
            "max_children": 1,
            "base_price": 1_000_000,
            "total_rooms": 5,
            "is_accessible": True,
            "has_workspace": True,
        },
    )
    assert rt.status_code == 201
    room_type_id = rt.json()["room_type_id"]

    pr = svc.client.post(
        f"/api/v1/room-types/{room_type_id}/physical-rooms",
        json={"room_number": "101", "floor": 1, "is_near_elevator": False},
    )
    assert pr.status_code == 201
    physical_room_id = pr.json()["physical_room_id"]

    std_rp = svc.client.post(
        f"/api/v1/room-types/{room_type_id}/rate-plans",
        json={
            "name": "Standard Flexible",
            "target_segment": None,
            "price_modifier": 0,
            "is_refundable": True,
            "free_cancel_hours": 24,
        },
    )
    assert std_rp.status_code == 201

    stu_rp = svc.client.post(
        f"/api/v1/room-types/{room_type_id}/rate-plans",
        json={
            "name": "Student Deal",
            "target_segment": "STUDENT",
            "price_modifier": -100_000,
            "is_refundable": False,
        },
    )
    assert stu_rp.status_code == 201

    checkin = date.today() + timedelta(days=5)
    checkout = checkin + timedelta(days=2)
    cal = svc.client.put(
        f"/api/v1/room-types/{room_type_id}/calendar",
        json={
            "start_date": checkin.isoformat(),
            "end_date": (checkout - timedelta(days=1)).isoformat(),
            "allotment": 3,
            "is_stop_sell": False,
        },
    )
    assert cal.status_code == 200

    return {
        "hotel_id": hotel_id,
        "room_type_id": room_type_id,
        "physical_room_id": physical_room_id,
        "std_rate_plan_id": std_rp.json()["rate_plan_id"],
        "stu_rate_plan_id": stu_rp.json()["rate_plan_id"],
        "checkin": checkin,
        "checkout": checkout,
    }


def test_search_pricing_and_segment_visibility(load_service):
    with load_service("services/room-inventory-service") as svc:
        assert svc.client.get("/health").status_code == 200
        seed = _seed_active_hotel_and_inventory(svc)

        svc.clear_actor()
        anon_resp = svc.client.get(
            "/api/v1/search/rooms",
            params={
                "city": "Ho Chi Minh",
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 1,
                "num_adults": 2,
                "num_children": 0,
            },
        )
        assert anon_resp.status_code == 200
        hotels = anon_resp.json()
        assert len(hotels) == 1
        plans = hotels[0]["room_types"][0]["rate_plans"]
        assert [p["name"] for p in plans] == ["Standard Flexible"]
        assert plans[0]["price"] == {
            "nights": 2,
            "room_subtotal": 2_000_000,
            "service_charge": 100_000,
            "vat_amount": 210_000,
            "total_amount": 2_310_000,
        }

        svc.set_actor(role="CUSTOMER", customer_segment="STUDENT", student_verified=True)
        stu_resp = svc.client.get(
            "/api/v1/search/rooms",
            params={
                "city": "Ho Chi Minh",
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
            },
        )
        assert stu_resp.status_code == 200
        stu_names = {p["name"] for p in stu_resp.json()[0]["room_types"][0]["rate_plans"]}
        assert stu_names == {"Standard Flexible", "Student Deal"}


def test_holds_and_physical_room_lifecycle(load_service):
    with load_service("services/room-inventory-service") as svc:
        seed = _seed_active_hotel_and_inventory(svc)
        booking_id = str(uuid.uuid4())

        quote = svc.client.post(
            "/api/v1/internal/quote",
            headers=INTERNAL_HEADERS,
            json={
                "hotel_id": seed["hotel_id"],
                "room_type_id": seed["room_type_id"],
                "rate_plan_id": seed["std_rate_plan_id"],
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 2,
                "num_adults": 2,
                "num_children": 0,
            },
        )
        assert quote.status_code == 200
        assert quote.json()["price"]["total_amount"] == 4_620_000

        hold = svc.client.post(
            "/api/v1/internal/holds",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": booking_id,
                "room_type_id": seed["room_type_id"],
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 2,
            },
        )
        assert hold.status_code == 201
        hold_id = hold.json()["hold_id"]

        over_hold = svc.client.post(
            "/api/v1/internal/holds",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(uuid.uuid4()),
                "room_type_id": seed["room_type_id"],
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 2,
            },
        )
        assert over_hold.status_code == 409

        assert (
            svc.client.post(f"/api/v1/internal/holds/{hold_id}/release", headers=INTERNAL_HEADERS).json()[
                "status"
            ]
            == "RELEASED"
        )

        # Release returns allotment to 3, so holding 2 again must succeed and can be confirmed.
        second_hold = svc.client.post(
            "/api/v1/internal/holds",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(uuid.uuid4()),
                "room_type_id": seed["room_type_id"],
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 2,
            },
        )
        assert second_hold.status_code == 201
        assert (
            svc.client.post(
                f"/api/v1/internal/holds/{second_hold.json()['hold_id']}/confirm",
                headers=INTERNAL_HEADERS,
            ).json()["status"]
            == "CONFIRMED"
        )

        pr_id = seed["physical_room_id"]
        assert (
            svc.client.patch(
                f"/api/v1/internal/physical-rooms/{pr_id}/status",
                headers=INTERNAL_HEADERS,
                json={"status": "OCCUPIED"},
            ).status_code
            == 200
        )
        assert (
            svc.client.patch(
                f"/api/v1/internal/physical-rooms/{pr_id}/status",
                headers=INTERNAL_HEADERS,
                json={"status": "CLEANING"},
            ).status_code
            == 200
        )
        assert (
            svc.client.patch(
                f"/api/v1/internal/physical-rooms/{pr_id}/status",
                headers=INTERNAL_HEADERS,
                json={"status": "AVAILABLE"},
            ).status_code
            == 200
        )


def test_quote_snapshot_hotel_vat_8pct_and_partial_hold_release(load_service):
    with load_service("services/room-inventory-service") as svc:
        seed = _seed_active_hotel_and_inventory(svc)

        # Configure hotel-level 8% VAT and custom cancellation_penalty_rate on rate plan.
        svc.set_actor(role="ADMIN")
        upd_hotel = svc.client.patch(
            f"/api/v1/hotels/{seed['hotel_id']}",
            json={"vat_rate": "0.08"},
        )
        assert upd_hotel.status_code == 200

        upd_rp = svc.client.patch(
            f"/api/v1/rate-plans/{seed['std_rate_plan_id']}",
            json={"cancellation_penalty_rate": "0.3500"},
        )
        assert upd_rp.status_code == 200

        quote = svc.client.post(
            "/api/v1/internal/quote",
            headers=INTERNAL_HEADERS,
            json={
                "hotel_id": seed["hotel_id"],
                "room_type_id": seed["room_type_id"],
                "rate_plan_id": seed["std_rate_plan_id"],
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 1,
                "num_adults": 2,
                "num_children": 0,
            },
        )
        assert quote.status_code == 200
        q = quote.json()
        # 2 nights * 1,000,000 = 2,000,000; 5% service = 100,000; 8% VAT on 2,100,000 = 168,000
        assert q["price"]["vat_amount"] == 168_000
        assert q["price"]["total_amount"] == 2_268_000
        assert q["policy_snapshot_json"]["cancellation_penalty_rate"] == "0.3500"
        assert "tiers" in q["policy_snapshot_json"]["late_checkout_policy_json"]

        # Partial hold release for 2-night stay (from_date = checkin + 1 only frees night 2).
        hold = svc.client.post(
            "/api/v1/internal/holds",
            headers=INTERNAL_HEADERS,
            json={
                "booking_id": str(uuid.uuid4()),
                "room_type_id": seed["room_type_id"],
                "check_in_date": seed["checkin"].isoformat(),
                "check_out_date": seed["checkout"].isoformat(),
                "rooms_count": 2,
            },
        ).json()

        rel = svc.client.post(
            f"/api/v1/internal/holds/{hold['hold_id']}/release",
            headers=INTERNAL_HEADERS,
            json={"from_date": (seed["checkin"] + timedelta(days=1)).isoformat()},
        )
        assert rel.status_code == 200
        assert rel.json()["status"] == "RELEASED"

        cal = svc.client.get(
            f"/api/v1/room-types/{seed['room_type_id']}/calendar",
            params={
                "start_date": seed["checkin"].isoformat(),
                "end_date": (seed["checkout"] - timedelta(days=1)).isoformat(),
            },
        ).json()
        # Night 1 stays reserved (2), Night 2 was released (0)
        assert cal[0]["reserved_count"] == 2
        assert cal[1]["reserved_count"] == 0

        internal_rooms = svc.client.get(
            f"/api/v1/internal/hotels/{seed['hotel_id']}/physical-rooms",
            headers=INTERNAL_HEADERS,
        )
        assert internal_rooms.status_code == 200
        rooms_data = internal_rooms.json()
        assert len(rooms_data) == 1
        assert rooms_data[0]["room_number"] == "101"
        assert rooms_data[0]["room_type_name"] == "Deluxe Room"


def test_hotel_services_crud_and_multi_tenant_isolation(load_service):
    with load_service("services/room-inventory-service") as svc:
        partner1 = uuid.uuid4()
        partner2 = uuid.uuid4()
        svc.set_actor(user_id=partner1, role="HOTEL_PARTNER")
        h1 = svc.client.post(
            "/api/v1/hotels",
            json={"name": "Hotel One", "tax_code": "111", "city": "HCMC"},
        ).json()
        h1_id = uuid.UUID(h1["hotel_id"])

        svc.set_actor(user_id=partner2, role="HOTEL_PARTNER")
        h2 = svc.client.post(
            "/api/v1/hotels",
            json={"name": "Hotel Two", "tax_code": "222", "city": "Hanoi"},
        ).json()
        h2_id = uuid.UUID(h2["hotel_id"])

        # Partner 1 creates DINING & TRANSPORT services for Hotel One.
        svc.set_actor(user_id=partner1, role="HOTEL_PARTNER", hotel_id=h1_id)
        brunch = svc.client.post(
            "/api/v1/partner/services",
            json={
                "hotel_id": str(h1_id),
                "category": "DINING",
                "name": "Buffet Brunch",
                "description": "Morning buffet",
                "unit_price": 250_000,
            },
        )
        assert brunch.status_code == 201
        brunch_data = brunch.json()
        assert brunch_data["unit_price"] == 250_000
        assert brunch_data["is_active"] is True

        pickup = svc.client.post(
            "/api/v1/partner/services",
            json={
                "hotel_id": str(h1_id),
                "category": "TRANSPORT",
                "name": "Airport Pickup",
                "unit_price": 450_000,
                "is_active": False,
            },
        )
        assert pickup.status_code == 201

        # Partner 2 cannot list, create for, or patch Partner 1's hotel/service (403).
        svc.set_actor(user_id=partner2, role="HOTEL_PARTNER", hotel_id=h2_id)
        assert svc.client.get(f"/api/v1/partner/services?hotel_id={h1_id}").status_code == 403
        assert (
            svc.client.post(
                "/api/v1/partner/services",
                json={"hotel_id": str(h1_id), "category": "OTHER", "name": "Hijack", "unit_price": 1000},
            ).status_code
            == 403
        )
        assert (
            svc.client.patch(
                f"/api/v1/partner/services/{brunch_data['service_id']}",
                json={"is_active": False},
            ).status_code
            == 403
        )

        # Unbound staff (hotel_id=None) is rejected with 403.
        svc.set_actor(role="HOTEL_STAFF", hotel_id=None)
        assert svc.client.get("/api/v1/staff/services").status_code == 403

        # Bound staff of Hotel One sees only active services for Hotel One (ignores spoofed ?hotel_id=h2_id).
        svc.set_actor(role="HOTEL_STAFF", hotel_id=h1_id)
        staff_svcs = svc.client.get(f"/api/v1/staff/services?hotel_id={h2_id}")
        assert staff_svcs.status_code == 200
        assert len(staff_svcs.json()) == 1
        assert staff_svcs.json()[0]["name"] == "Buffet Brunch"

        # Internal lookup validates matching hotel_id.
        ok_int = svc.client.get(
            f"/api/v1/internal/hotels/{h1_id}/services/{brunch_data['service_id']}",
            headers=INTERNAL_HEADERS,
        )
        assert ok_int.status_code == 200
        bad_int = svc.client.get(
            f"/api/v1/internal/hotels/{h2_id}/services/{brunch_data['service_id']}",
            headers=INTERNAL_HEADERS,
        )
        assert bad_int.status_code == 404

        # Partner 1 updates price and toggles active state.
        svc.set_actor(user_id=partner1, role="HOTEL_PARTNER", hotel_id=h1_id)
        upd = svc.client.patch(
            f"/api/v1/partner/services/{brunch_data['service_id']}",
            json={"unit_price": 300_000, "is_active": False},
        )
        assert upd.status_code == 200
        assert upd.json()["unit_price"] == 300_000
        assert upd.json()["is_active"] is False


def test_hotel_image_upload_reorder_and_delete(load_service, tmp_path, monkeypatch):
    with load_service("services/room-inventory-service") as svc:
        monkeypatch.setattr("app.config.settings.media_root", str(tmp_path))
        data = _seed_active_hotel_and_inventory(svc)
        hotel_id = data["hotel_id"]

        # Non-image or empty upload is rejected.
        bad = svc.client.post(
            f"/api/v1/hotels/{hotel_id}/images",
            files={"file": ("notes.txt", b"not an image", "text/plain")},
        )
        assert bad.status_code == 400

        # Partner uploads two photos.
        up1 = svc.client.post(
            f"/api/v1/hotels/{hotel_id}/images",
            files={"file": ("pool.jpg", b"\xff\xd8\xff\xe0fake-jpeg-1", "image/jpeg")},
        )
        assert up1.status_code == 201
        urls1 = up1.json()["image_urls"]
        assert len(urls1) == 1

        up2 = svc.client.post(
            f"/api/v1/hotels/{hotel_id}/images",
            files={"file": ("exterior.jpg", b"\xff\xd8\xff\xe0fake-jpeg-2", "image/jpeg")},
        )
        assert up2.status_code == 201
        urls2 = up2.json()["image_urls"]
        assert len(urls2) == 2

        # Another partner cannot upload or delete on this hotel.
        svc.set_actor(role="HOTEL_PARTNER", email="other@hotel.vn")
        assert (
            svc.client.post(
                f"/api/v1/hotels/{hotel_id}/images",
                files={"file": ("hack.jpg", b"\xff\xd8\xff\xe0x", "image/jpeg")},
            ).status_code
            == 403
        )

        # Public image GET and search visibility.
        svc.set_actor(role="CUSTOMER")
        fetched = svc.client.get(urls2[0])
        assert fetched.status_code == 200
        assert fetched.content == b"\xff\xd8\xff\xe0fake-jpeg-1"

        search_res = svc.client.get(
            "/api/v1/search/rooms",
            params={
                "city": "Ho Chi Minh",
                "check_in_date": data["checkin"].isoformat(),
                "check_out_date": data["checkout"].isoformat(),
                "rooms_count": 1,
                "num_adults": 2,
                "num_children": 0,
            },
        )
        assert search_res.status_code == 200
        assert search_res.json()[0]["image_urls"] == urls2

        # Original partner reorders cover photo and deletes the other photo.
        svc.set_actor(role="HOTEL_PARTNER", email="partner@hotel.vn")
        # Lookup partner_user_id from hotel detail via admin to match owner
        svc.set_actor(role="ADMIN")
        hotel_obj = svc.client.get(f"/api/v1/hotels/{hotel_id}").json()
        svc.set_actor(role="HOTEL_PARTNER", user_id=uuid.UUID(hotel_obj["partner_user_id"]))

        reordered = [urls2[1], urls2[0]]
        patch_resp = svc.client.patch(f"/api/v1/hotels/{hotel_id}", json={"image_urls": reordered})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["image_urls"] == reordered

        fname_to_delete = urls2[0].rsplit("/", 1)[-1]
        del_resp = svc.client.delete(f"/api/v1/hotels/{hotel_id}/images/{fname_to_delete}")
        assert del_resp.status_code == 200
        assert del_resp.json()["image_urls"] == [urls2[1]]
        assert svc.client.get(urls2[0]).status_code == 404
