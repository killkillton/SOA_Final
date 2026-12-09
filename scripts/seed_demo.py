from pathlib import Path
import argparse
from datetime import date, timedelta
import os
import sys
import time
import uuid

import httpx
import psycopg
import redis

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://gateway:8000").rstrip("/")
PG_HOST = os.getenv("POSTGRES_HOST", "postgres")
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_USER = os.getenv("POSTGRES_USER", "postgres")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "postgres")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "").strip()
FIREBASE_CREDENTIALS_PATH = os.getenv("FIREBASE_CREDENTIALS_PATH", "").strip()
FIREBASE_WEB_API_KEY = os.getenv("FIREBASE_WEB_API_KEY", "").strip()
SEED_DEMO_PASSWORD = os.getenv("SEED_DEMO_PASSWORD", "DemoPassword123!")

AUTH_DB = os.getenv("AUTH_DB_NAME", "auth_db")
ROOM_DB = os.getenv("ROOM_INVENTORY_DB_NAME", "room_inventory_db")
RES_DB = os.getenv("RESERVATION_DB_NAME", "reservation_db")
PAY_DB = os.getenv("PAYMENT_DB_NAME", "payment_db")
STAY_DB = os.getenv("STAY_DB_NAME", "stay_db")
NOTIF_DB = os.getenv("NOTIFICATION_DB_NAME", "notification_db")

DB_TABLES = {
    AUTH_DB: ["users"],
    ROOM_DB: [
        "inventory_holds",
        "room_inventory_calendar",
        "rate_plans",
        "physical_rooms",
        "room_types",
        "hotels",
    ],
    RES_DB: ["booking_logs", "booking_items", "bookings"],
    PAY_DB: ["refunds", "vat_invoices", "payments", "payout_batches"],
    STAY_DB: ["residency_export_logs", "folio_items", "stay_room_assignments", "stay_guests", "stays", "guest_profiles"],
    NOTIF_DB: ["notification_logs"],
}

DEMO_USERS = {
    "admin": {
        "email": "admin@hotel.vn",
        "full_name": "Platform Admin",
        "dev_token": "dev:admin-1:admin@hotel.vn:Platform Admin",
    },
    "partner": {
        "email": "partner@hotel.vn",
        "full_name": "Saigon Partner",
        "dev_token": "dev:partner-1:partner@hotel.vn:Saigon Partner",
    },
    "staff": {
        "email": "staff@hotel.vn",
        "full_name": "Hoang Staff",
        "dev_token": "dev:staff-1:staff@hotel.vn:Hoang Staff",
    },
    "customer": {
        "email": "customer@hotel.vn",
        "full_name": "Minh Anh",
        "dev_token": "dev:cust-1:customer@hotel.vn:Minh Anh",
    },
    "business": {
        "email": "business@hotel.vn",
        "full_name": "Tran Quoc Bao",
        "dev_token": "dev:cust-biz:business@hotel.vn:Tran Quoc Bao",
    },
}

ADMIN_TOKEN = DEMO_USERS["admin"]["dev_token"]
PARTNER_TOKEN = DEMO_USERS["partner"]["dev_token"]
STAFF_TOKEN = DEMO_USERS["staff"]["dev_token"]
CUSTOMER_TOKEN = DEMO_USERS["customer"]["dev_token"]
BUSINESS_TOKEN = DEMO_USERS["business"]["dev_token"]


def resolve_demo_tokens(client: httpx.Client) -> dict[str, str]:
    cred_path = Path(FIREBASE_CREDENTIALS_PATH) if FIREBASE_CREDENTIALS_PATH else None
    if not (cred_path and cred_path.is_file() and FIREBASE_WEB_API_KEY):
        return {key: info["dev_token"] for key, info in DEMO_USERS.items()}

    import firebase_admin
    from firebase_admin import auth as firebase_auth
    from firebase_admin import credentials

    if not firebase_admin._apps:
        options = {"projectId": FIREBASE_PROJECT_ID} if FIREBASE_PROJECT_ID else None
        firebase_admin.initialize_app(credentials.Certificate(str(cred_path)), options=options)

    print("Ensuring demo accounts exist in Firebase Auth...")
    tokens: dict[str, str] = {}
    exchange_url = (
        f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key={FIREBASE_WEB_API_KEY}"
    )
    for key, info in DEMO_USERS.items():
        email = info["email"]
        full_name = info["full_name"]
        try:
            fb_user = firebase_auth.get_user_by_email(email)
            firebase_auth.update_user(fb_user.uid, password=SEED_DEMO_PASSWORD, display_name=full_name)
        except firebase_auth.UserNotFoundError:
            fb_user = firebase_auth.create_user(
                email=email,
                password=SEED_DEMO_PASSWORD,
                display_name=full_name,
                email_verified=True,
            )

        custom_token = firebase_auth.create_custom_token(fb_user.uid)
        if isinstance(custom_token, bytes):
            custom_token = custom_token.decode("utf-8")

        resp = client.post(
            exchange_url,
            json={"token": custom_token, "returnSecureToken": True},
            timeout=15.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Firebase custom token exchange failed for {email}: {resp.text}")
        tokens[key] = resp.json()["idToken"]

    return tokens


def pg_connect(dbname: str) -> psycopg.Connection:
    return psycopg.connect(
        host=PG_HOST,
        port=PG_PORT,
        user=PG_USER,
        password=PG_PASS,
        dbname=dbname,
    )


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def api_call(
    client: httpx.Client,
    method: str,
    path: str,
    token: str | None = None,
    json_body: dict | None = None,
    extra_headers: dict[str, str] | None = None,
) -> dict | list:
    headers = dict(extra_headers or {})
    if token:
        headers.update(auth_headers(token))
    resp = client.request(method, f"{GATEWAY_URL}{path}", headers=headers, json=json_body, timeout=15.0)
    if resp.status_code >= 400:
        raise RuntimeError(f"{method} {path} failed ({resp.status_code}): {resp.text}")
    return resp.json() if resp.content else {}


def wait_for_gateway(client: httpx.Client, attempts: int = 15) -> None:
    for i in range(attempts):
        try:
            r = client.get(f"{GATEWAY_URL}/health", timeout=3.0)
            if r.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if i < attempts - 1:
            time.sleep(1.0)
    raise RuntimeError(f"API Gateway at {GATEWAY_URL} is not reachable")


def reset_all() -> None:
    print("Resetting all 6 logical databases (preserving schema migrations)...")
    for db_name, tables in DB_TABLES.items():
        table_sql = ", ".join(tables)
        with pg_connect(db_name) as conn:
            with conn.cursor() as cur:
                cur.execute(f"TRUNCATE TABLE {table_sql} RESTART IDENTITY CASCADE;")
            conn.commit()
        print(f"  - Cleared {db_name}: {table_sql}")

    r = redis.from_url(REDIS_URL, decode_responses=True)
    r.flushdb()
    print("  - Flushed Redis cache and locks.")


def seed_accounts(client: httpx.Client) -> None:
    print("Seeding accounts...")
    for tok in (ADMIN_TOKEN, PARTNER_TOKEN, STAFF_TOKEN, CUSTOMER_TOKEN, BUSINESS_TOKEN):
        api_call(client, "POST", "/api/v1/auth/sync", token=tok, json_body={})

    with pg_connect(AUTH_DB) as conn:
        with conn.cursor() as cur:
            # Normalize legacy .local emails linked to fixed demo firebase_uids.
            for uid, target_email in (
                ("admin-1", "admin@hotel.vn"),
                ("partner-1", "partner@hotel.vn"),
                ("staff-1", "staff@hotel.vn"),
                ("cust-1", "customer@hotel.vn"),
            ):
                cur.execute("SELECT 1 FROM users WHERE email = %s;", (target_email,))
                if cur.fetchone() is None:
                    cur.execute("UPDATE users SET email = %s WHERE firebase_uid = %s;", (target_email, uid))

            cur.execute("UPDATE users SET role = 'ADMIN' WHERE firebase_uid = 'admin-1' OR email = 'admin@hotel.vn';")
            cur.execute(
                "UPDATE users SET role = 'HOTEL_PARTNER' WHERE firebase_uid = 'partner-1' OR email = 'partner@hotel.vn';"
            )
            cur.execute(
                "UPDATE users SET role = 'HOTEL_STAFF' WHERE firebase_uid = 'staff-1' OR email = 'staff@hotel.vn';"
            )
            cur.execute(
                "UPDATE users SET customer_segment = 'STUDENT', student_verified = TRUE "
                "WHERE firebase_uid = 'cust-1' OR email = 'customer@hotel.vn';"
            )
            cur.execute(
                "UPDATE users SET customer_segment = 'BUSINESS' "
                "WHERE firebase_uid = 'cust-biz' OR email = 'business@hotel.vn';"
            )
        conn.commit()


def assign_staff_hotel(hotel_id: str) -> None:
    with pg_connect(AUTH_DB) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET hotel_id = %s WHERE firebase_uid = 'staff-1' OR email = 'staff@hotel.vn';",
                (hotel_id,),
            )
        conn.commit()


def seed_demo() -> None:
    global ADMIN_TOKEN, PARTNER_TOKEN, STAFF_TOKEN, CUSTOMER_TOKEN, BUSINESS_TOKEN

    today = date.today()
    cal_start = today.isoformat()
    cal_end = (today + timedelta(days=30)).isoformat()

    with httpx.Client() as client:
        wait_for_gateway(client)
        tokens = resolve_demo_tokens(client)
        ADMIN_TOKEN = tokens["admin"]
        PARTNER_TOKEN = tokens["partner"]
        STAFF_TOKEN = tokens["staff"]
        CUSTOMER_TOKEN = tokens["customer"]
        BUSINESS_TOKEN = tokens["business"]
        seed_accounts(client)

        existing = api_call(client, "GET", "/api/v1/hotels/mine", token=ADMIN_TOKEN)
        if existing:
            print(f"Demo data already present ({len(existing)} properties). Use --reset to wipe and re-seed.")
            return

        print("Creating properties, rooms, rate plans, and 30-day calendar allotments...")
        catalog_spec = [
            {
                "hotel": {
                    "name": "Saigon Riverside Hotel",
                    "tax_code": "0309998881",
                    "city": "Ho Chi Minh",
                    "address": "18 Ton Duc Thang, District 1",
                    "star_rating": 4,
                    "check_in_time": "14:00:00",
                    "check_out_time": "12:00:00",
                },
                "approve": True,
                "commission": "0.1500",
                "seed_images": [
                    "saigon-riverside-1.jpg",
                    "saigon-riverside-2.jpg",
                    "saigon-riverside-3.jpg",
                ],
                "room_types": [
                    {
                        "name": "Deluxe King",
                        "max_adults": 2,
                        "max_children": 1,
                        "base_price": 1_200_000,
                        "total_rooms": 5,
                        "is_accessible": False,
                        "has_workspace": True,
                        "allotment": 5,
                        "units": [("101", 1, True), ("102", 1, False), ("103", 2, False)],
                        "rates": [
                            {
                                "name": "Flexible Standard",
                                "target_segment": None,
                                "price_modifier": 0,
                                "is_refundable": True,
                                "free_cancel_hours": 24,
                            },
                            {
                                "name": "Student Saver",
                                "target_segment": "STUDENT",
                                "price_modifier": -150_000,
                                "is_refundable": False,
                            },
                            {
                                "name": "Business Executive",
                                "target_segment": "BUSINESS",
                                "price_modifier": 200_000,
                                "is_refundable": True,
                                "free_cancel_hours": 12,
                            },
                        ],
                    },
                    {
                        "name": "Premier River Suite",
                        "max_adults": 3,
                        "max_children": 2,
                        "base_price": 2_400_000,
                        "total_rooms": 3,
                        "is_accessible": True,
                        "has_workspace": True,
                        "allotment": 3,
                        "units": [("201", 2, True), ("202", 2, False)],
                        "rates": [
                            {
                                "name": "Suite Flexible",
                                "target_segment": None,
                                "price_modifier": 0,
                                "is_refundable": True,
                                "free_cancel_hours": 48,
                            }
                        ],
                    },
                ],
            },
            {
                "hotel": {
                    "name": "Hanoi Old Quarter Boutique",
                    "tax_code": "0108887772",
                    "city": "Ha Noi",
                    "address": "42 Hang Dao, Hoan Kiem",
                    "star_rating": 4,
                    "check_in_time": "14:00:00",
                    "check_out_time": "12:00:00",
                },
                "approve": True,
                "commission": "0.1200",
                "room_types": [
                    {
                        "name": "Heritage Queen",
                        "max_adults": 2,
                        "max_children": 1,
                        "base_price": 1_050_000,
                        "total_rooms": 6,
                        "is_accessible": False,
                        "has_workspace": True,
                        "allotment": 6,
                        "units": [("301", 3, True), ("302", 3, False)],
                        "rates": [
                            {
                                "name": "Best Available Rate",
                                "target_segment": None,
                                "price_modifier": 0,
                                "is_refundable": True,
                                "free_cancel_hours": 24,
                            },
                            {
                                "name": "Senior Leisure",
                                "target_segment": "SENIOR",
                                "price_modifier": -100_000,
                                "is_refundable": True,
                                "free_cancel_hours": 48,
                            },
                        ],
                    }
                ],
            },
            {
                "hotel": {
                    "name": "Da Nang Oceanfront Resort",
                    "tax_code": "0407776663",
                    "city": "Da Nang",
                    "address": "88 Vo Nguyen Giap, My Khe",
                    "star_rating": 5,
                    "check_in_time": "15:00:00",
                    "check_out_time": "12:00:00",
                },
                "approve": True,
                "commission": "0.1500",
                "seed_images": [
                    "saigon-riverside-1.jpg",
                    "saigon-riverside-2.jpg",
                    "saigon-riverside-3.jpg",
                ],
                "room_types": [
                    {
                        "name": "Ocean View Deluxe",
                        "max_adults": 2,
                        "max_children": 1,
                        "base_price": 1_850_000,
                        "total_rooms": 8,
                        "is_accessible": True,
                        "has_workspace": True,
                        "allotment": 8,
                        "units": [("401", 4, False), ("402", 4, True)],
                        "rates": [
                            {
                                "name": "Resort Flexible",
                                "target_segment": None,
                                "price_modifier": 0,
                                "is_refundable": True,
                                "free_cancel_hours": 48,
                            }
                        ],
                    }
                ],
            },
            {
                "hotel": {
                    "name": "Phu Quoc Sunset Villas",
                    "tax_code": "1706665554",
                    "city": "Phu Quoc",
                    "address": "Tran Hung Dao, Duong Dong",
                    "star_rating": 5,
                    "check_in_time": "15:00:00",
                    "check_out_time": "12:00:00",
                },
                "approve": False,
                "commission": "0.1500",
                "room_types": [
                    {
                        "name": "Garden Pool Villa",
                        "max_adults": 4,
                        "max_children": 2,
                        "base_price": 3_200_000,
                        "total_rooms": 4,
                        "is_accessible": True,
                        "has_workspace": False,
                        "allotment": 4,
                        "units": [("V01", 1, False)],
                        "rates": [
                            {
                                "name": "Villa Standard",
                                "target_segment": None,
                                "price_modifier": 0,
                                "is_refundable": True,
                                "free_cancel_hours": 72,
                            }
                        ],
                    }
                ],
            },
        ]

        saigon_hotel_id = None
        saigon_rt_id = None
        saigon_rp_id = None

        for entry in catalog_spec:
            hotel = api_call(client, "POST", "/api/v1/hotels", token=PARTNER_TOKEN, json_body=entry["hotel"])
            hid = hotel["hotel_id"]

            seed_media_dir = Path(__file__).resolve().parent / "seed_media"
            for img_name in entry.get("seed_images", []):
                img_path = seed_media_dir / img_name
                if img_path.is_file():
                    resp = client.post(
                        f"{GATEWAY_URL}/api/v1/hotels/{hid}/images",
                        headers=auth_headers(PARTNER_TOKEN),
                        files={"file": (img_path.name, img_path.read_bytes(), "image/jpeg")},
                        timeout=20.0,
                    )
                    if resp.status_code >= 400:
                        raise RuntimeError(f"POST /api/v1/hotels/{hid}/images failed ({resp.status_code}): {resp.text}")

            if entry["approve"]:
                api_call(
                    client,
                    "PATCH",
                    f"/api/v1/admin/hotels/{hid}/status",
                    token=ADMIN_TOKEN,
                    json_body={"status": "ACTIVE"},
                )
            api_call(
                client,
                "PATCH",
                f"/api/v1/admin/hotels/{hid}/commission",
                token=ADMIN_TOKEN,
                json_body={"commission_rate": entry["commission"]},
            )

            for rt_spec in entry["room_types"]:
                rt = api_call(
                    client,
                    "POST",
                    f"/api/v1/hotels/{hid}/room-types",
                    token=PARTNER_TOKEN,
                    json_body={
                        "name": rt_spec["name"],
                        "max_adults": rt_spec["max_adults"],
                        "max_children": rt_spec["max_children"],
                        "base_price": rt_spec["base_price"],
                        "total_rooms": rt_spec["total_rooms"],
                        "is_accessible": rt_spec["is_accessible"],
                        "has_workspace": rt_spec["has_workspace"],
                    },
                )
                rt_id = rt["room_type_id"]

                for room_num, floor, near_elev in rt_spec["units"]:
                    api_call(
                        client,
                        "POST",
                        f"/api/v1/room-types/{rt_id}/physical-rooms",
                        token=PARTNER_TOKEN,
                        json_body={
                            "room_number": room_num,
                            "floor": floor,
                            "is_near_elevator": near_elev,
                        },
                    )

                created_rates = []
                for rp_spec in rt_spec["rates"]:
                    rp = api_call(
                        client,
                        "POST",
                        f"/api/v1/room-types/{rt_id}/rate-plans",
                        token=PARTNER_TOKEN,
                        json_body=rp_spec,
                    )
                    created_rates.append(rp)

                api_call(
                    client,
                    "PUT",
                    f"/api/v1/room-types/{rt_id}/calendar",
                    token=PARTNER_TOKEN,
                    json_body={
                        "start_date": cal_start,
                        "end_date": cal_end,
                        "allotment": rt_spec["allotment"],
                        "is_stop_sell": False,
                    },
                )

                if saigon_hotel_id is None:
                    saigon_hotel_id = hid
                    saigon_rt_id = rt_id
                    saigon_rp_id = created_rates[0]["rate_plan_id"]

        if saigon_hotel_id:
            assign_staff_hotel(saigon_hotel_id)

        print("Creating sample confirmed booking + payment + VAT request...")
        booking = api_call(
            client,
            "POST",
            "/api/v1/bookings",
            token=CUSTOMER_TOKEN,
            extra_headers={"Idempotency-Key": "demo-seed-booking-1"},
            json_body={
                "hotel_id": saigon_hotel_id,
                "check_in_date": (today + timedelta(days=1)).isoformat(),
                "check_out_date": (today + timedelta(days=3)).isoformat(),
                "primary_guest_name": "Minh Anh",
                "primary_guest_phone": "0901234567",
                "primary_guest_email": "customer@hotel.vn",
                "special_requests": "Quiet room away from elevator",
                "require_vat_invoice": True,
                "vat_info": {
                    "buyer_name": "Cong ty TNHH Cong Nghe StayVN",
                    "buyer_tax_code": "0312345678",
                    "buyer_address": "123 Le Loi, District 1, Ho Chi Minh City",
                    "receiver_email": "finance@stayvn.vn",
                },
                "idempotency_key": "demo-seed-booking-1",
                "items": [
                    {
                        "room_type_id": saigon_rt_id,
                        "rate_plan_id": saigon_rp_id,
                        "rooms_count": 1,
                        "num_adults": 2,
                        "num_children": 0,
                    }
                ],
            },
        )
        pay_body = {
            "booking_id": booking["booking_id"],
            "payment_stage": "FULL",
            "gateway": "VNPAY",
        }
        if os.getenv("REQUIRE_PAYMENT_OTP", "false").lower() == "true":
            pay_otp = api_call(
                client,
                "POST",
                "/api/v1/payments/otp",
                token=CUSTOMER_TOKEN,
                json_body={"booking_id": booking["booking_id"]},
            )
            pay_body["otp_code"] = pay_otp["dev_otp_code"]
        pay = api_call(
            client,
            "POST",
            "/api/v1/payments/init",
            token=CUSTOMER_TOKEN,
            json_body=pay_body,
        )
        mock_txn_id = f"{pay['gateway']}-{uuid.UUID(pay['payment_id']).hex[:10]}"
        api_call(
            client,
            "POST",
            "/api/v1/payments/webhook",
            extra_headers={"X-Webhook-Signature": pay["dev_webhook_signature"]},
            json_body={
                "payment_id": pay["payment_id"],
                "gateway_txn_id": mock_txn_id,
                "amount": pay["amount"],
                "status": "SUCCESS",
            },
        )
        api_call(
            client,
            "POST",
            "/api/v1/vat-invoices/register",
            token=CUSTOMER_TOKEN,
            json_body={
                "booking_id": booking["booking_id"],
                "buyer_name": "Cong ty TNHH Cong Nghe StayVN",
                "buyer_tax_code": "0312345678",
                "buyer_address": "123 Le Loi, District 1, Ho Chi Minh City",
                "receiver_email": "finance@stayvn.vn",
            },
        )

        print("Demo seed complete:")
        print("  - Hotels: 3 ACTIVE (Ho Chi Minh, Ha Noi, Da Nang) + 1 PENDING (Phu Quoc)")
        print("  - Accounts: customer@hotel.vn (STUDENT), partner@hotel.vn, staff@hotel.vn, admin@hotel.vn")
        if FIREBASE_CREDENTIALS_PATH and FIREBASE_WEB_API_KEY:
            print(f"  - Firebase Demo Password: {SEED_DEMO_PASSWORD}")
        print(f"  - Sample Paid Booking: {booking['booking_code']} ({pay['amount']} VND)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed or reset StayVN demo data.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reset", action="store_true", help="Wipe all DBs + Redis and re-seed demo data.")
    group.add_argument("--reset-only", action="store_true", help="Wipe all DBs + Redis without re-seeding.")
    args = parser.parse_args()

    if args.reset or args.reset_only:
        reset_all()
    if not args.reset_only:
        seed_demo()
    return 0


if __name__ == "__main__":
    sys.exit(main())
