# DỰ ÁN CUỐI KỲ: HỆ THỐNG ĐẶT PHÒNG KHÁCH SẠN (MULTI-HOTEL OTA & MINI-PMS — STAYVN)
**Môn học:** Kiến Trúc Hướng Dịch Vụ (504070) – HK1/2026-2027  
**Trường Đại học Tôn Đức Thắng – Khoa Công nghệ Thông tin**

### Thông tin Thành viên Nhóm Thực hiện:
| STT | Họ và tên Sinh viên | Mã số Sinh viên (MSSV) | Email Sinh viên |
| :---: | :--- | :---: | :--- |
| 1 | **Trần Minh Nghĩa** | `524K0032` | `524k0032@student.tdtu.edu.vn` |
| 2 | **Huỳnh Trung Tín** | `524K0033` | `524k0033@student.tdtu.edu.vn` |
| 3 | **Phan Nguyễn Thảo Như** | `524V0007` | `524v0007@student.tdtu.edu.vn` |

### Tài khoản đăng nhập dùng khi Demo (`AUTH_DEV_MODE=true`):
Hệ thống hỗ trợ đăng nhập trực tiếp tại màn hình **Sign In** (`http://localhost:3000/#login`) bằng nút chọn nhanh **Quick Role Sign-In**, nhập email/tên hoặc Bearer token tổng hợp `dev:<uid>:<email>:<name>` (khi cấu hình Firebase credentials có thể dùng Firebase ID Token thật):

| Vai trò (Role) | Email đăng nhập | Họ và tên | Phân khúc / Ghi chú | Synthetic Dev Token |
| :--- | :--- | :--- | :--- | :--- |
| `CUSTOMER` | `customer@hotel.vn` | Minh Anh | `STUDENT` *(đã xác thực, xem giá Student)* | `dev:cust-1:customer@hotel.vn:Minh Anh` |
| `CUSTOMER` | `business@hotel.vn` | Tran Quoc Bao | `BUSINESS` *(đăng nhập bằng form Email hoặc Token)* | `dev:cust-biz:business@hotel.vn:Tran Quoc Bao` |
| `HOTEL_PARTNER` | `partner@hotel.vn` | Saigon Partner | Chủ sở hữu các khách sạn mẫu | `dev:partner-1:partner@hotel.vn:Saigon Partner` |
| `HOTEL_STAFF` | `staff@hotel.vn` | Hoang Staff | Lễ tân gán sẵn cho *Saigon Riverside Hotel* | `dev:staff-1:staff@hotel.vn:Hoang Staff` |
| `ADMIN` | `admin@hotel.vn` | Platform Admin | Duyệt khách sạn, phân quyền & đối soát Payout | `dev:admin-1:admin@hotel.vn:Platform Admin` |

> **Lưu ý:** Sau khi chạy script nạp dữ liệu mẫu (`docker compose --profile seed run --rm seed`), toàn bộ vai trò (`ADMIN`, `HOTEL_PARTNER`, `HOTEL_STAFF`), phân khúc khách hàng và danh sách khách sạn/phòng/lịch giá 30 ngày sẽ được tạo sẵn tự động. Nếu không dùng script seed mà đăng nhập thủ công từ DB trắng, tài khoản mặc định là `CUSTOMER` (có thể thăng cấp Admin lần đầu bằng lệnh SQL ở Mục 2.3). Email thông báo qua Gmail SMTP cấu hình bằng các biến `SMTP_*` trong `.env`.

---

## 1. TỔNG QUAN HỆ THỐNG & CƠ CHẾ KỸ THUẬT CHÍNH

**StayVN** là nền tảng **Multi-Hotel OTA & Mini-PMS** xây dựng theo kiến trúc **Microservices** (API Gateway + 6 dịch vụ nghiệp vụ độc lập + mô hình Database-per-Service trên PostgreSQL 16 + Redis 7 + RabbitMQ 3.13 + Alembic migration tự động khi khởi động).

### Các cơ chế nghiệp vụ & kỹ thuật trọng tâm:
1. **Tìm phòng theo từng đêm & Phân khúc khách hàng (`room-inventory-service`):**
   - Áp dụng **VND-only** (`BIGINT` ở DB / `int` trong Python, làm tròn `Decimal` `ROUND_HALF_UP`): tính tiền phòng theo từng đêm, phí người lớn/trẻ em phát sinh, **5% phí dịch vụ** và **10% VAT**.
   - Các gói giá (`RatePlan`) gắn `target_segment` (`STUDENT`, `BUSINESS`, `SENIOR`) được lọc hiển thị và áp dụng đúng theo phân khúc tài khoản.
   - Cache danh sách khách sạn `ACTIVE` theo thành phố trên Redis (`cache:hotel:<city>`) và tự động xóa cache khi cập nhật thông tin.
2. **Chống Overbooking & Giữ chỗ nguyên tử 15 phút (`room-inventory-service` & `reservation-booking-service`):**
   - Dùng **Redis Distributed Lock** (`lock:room:<room_type_id>:<date>`, sắp xếp ngày tăng dần để tránh deadlock, giải phóng an toàn bằng Lua script so sánh token) kết hợp **Optimistic Locking** (`version` + `CHECK (reserved_count >= 0 AND reserved_count <= allotment)`).
   - Đặt phòng online yêu cầu header `Idempotency-Key` (lưu Redis + DB) để chống tạo trùng booking khi client retry.
   - Tin nhắn giữ chỗ được đẩy vào RabbitMQ `booking.delay_15m` (TTL 15 phút -> Dead-Letter Exchange `booking.dlx` -> `booking.expired`); nếu quá hạn chưa thanh toán sẽ tự động chuyển `EXPIRED` và hoàn trả tồn kho.
3. **Thanh toán Idempotent, Khôi phục Webhook trễ, Hóa đơn VAT & Đối soát (`payment-settlement-service`):**
   - Hỗ trợ `FULL`, `DEPOSIT` (đảm bảo lớn hơn hoa hồng nền tảng), `BALANCE` và `EXTRA_CHARGE` qua `VNPAY`, `MOMO`, `CASH`; xác thực webhook bằng chữ ký HMAC-SHA256 (`X-Webhook-Signature`) và chống xử lý trùng theo `gateway_txn_id` / `payment_id`.
   - Nếu webhook đến sau khi booking vừa `EXPIRED`: hệ thống tự thử giữ phòng lại (*recovery*); nếu hết phòng sẽ tự động ghi nhận **hoàn tiền (`REFUNDED`)** và đánh dấu booking `OVERPAID_CONFLICT`.
   - Hóa đơn VAT (`HOTEL_TO_CUSTOMER`) chỉ được xuất chính thức sau khi khách đã hoàn tất check-out (`COMPLETED`); khi Admin chốt **Partner Payout** (xác thực OTP 6 số, loại trừ giao dịch đang `is_disputed`), hệ thống tự sinh hóa đơn hoa hồng `PLATFORM_TO_HOTEL`.
4. **Vận hành Tiền sảnh Mini-PMS & Bảo mật PII (`checkin-stay-service`):**
   - Ngay khi thanh toán thành công qua event `payment.succeeded` trên RabbitMQ, hệ thống tự tạo hồ sơ lưu trú (`Stay`) kèm mã QR check-in.
   - Không cho phép check-in nếu booking còn dư nợ tiền phòng; yêu cầu khai báo giấy tờ tùy thân (`CCCD`, `PASSPORT`, `STUDENT_ID`) và mã hóa bằng **AES-256-GCM** trước khi lưu DB (chỉ trả về chuỗi che dạng `********1234` qua API).
   - Hỗ trợ đổi phòng (`move-room`), ghi nhận phụ phí phát sinh (`MINIBAR`, `DAMAGE_FEE`, `LATE_CHECKOUT_FEE`, `SERVICE`), tất toán tiền cọc (`REFUND` / `DEDUCT`) và tự động chuyển booking sang `COMPLETED` khi check-out xong.
5. **Xác thực OTP & Cô lập nội bộ:**
   - Hủy phòng (`POST /api/v1/bookings/{id}/cancel`) và chốt thanh toán đối tác (`POST /api/v1/admin/payouts/settle`) đều yêu cầu OTP 6 chữ số có TTL 180s và giới hạn số lần nhập sai trên Redis.
   - API Gateway chặn công khai toàn bộ route `/api/v1/internal/*` (`403 Forbidden`), áp dụng Fixed-Window Rate Limiting theo IP và chuyển tiếp request nội bộ bằng `X-Internal-API-Key`.

---

## 2. HƯỚNG DẪN CÀI ĐẶT, KHỞI CHẠY & SEED / RESET DEMO

### 2.1. Yêu cầu môi trường:
- **Docker** và **Docker Compose** (Docker Desktop trên Windows/macOS hoặc Docker Engine trên Linux).

### 2.2. Khởi chạy toàn bộ hệ thống (`cmd.exe` / Terminal):
1. Tạo file `.env` từ mẫu:
   ```bat
   copy .env.example .env
   ```
2. Build và khởi chạy toàn bộ hạ tầng, 6 microservices, API Gateway và Frontend:
   ```bat
   docker compose up -d --build
   ```

### 2.3. Nạp & Reset dữ liệu mẫu (Seed / Reset Demo):
- **Nạp dữ liệu mẫu lần đầu** (bỏ qua nếu DB đã có dữ liệu khách sạn):
  ```bat
  docker compose --profile seed run --rm seed
  ```
- **Reset về đúng trạng thái Seed ban đầu** (xóa sạch toàn bộ dữ liệu nghiệp vụ trên cả 6 PostgreSQL DB nhưng giữ nguyên schema Alembic, xóa cache/lock Redis, sau đó nạp lại bộ demo chuẩn):
  ```bat
  docker compose --profile seed run --rm seed --reset
  ```
- **Xóa trắng toàn bộ dữ liệu** (không nạp lại seed):
  ```bat
  docker compose --profile seed run --rm seed --reset-only
  ```

> *(Tùy chọn)* Nếu tự test trên DB trắng không chạy script seed và muốn cấp quyền `ADMIN` cho tài khoản `admin@hotel.vn` sau khi đăng nhập lần đầu:
> ```bat
> docker exec hotel-postgres psql -U postgres -d auth_db -c "UPDATE users SET role='ADMIN' WHERE email='admin@hotel.vn';"
> ```

### 2.4. Danh sách Cổng dịch vụ (Service Ports):
| Thành phần | URL / Port | Logical DB | Mô tả |
| :--- | :--- | :--- | :--- |
| **Giao diện Web (Frontend)** | [http://localhost:3000](http://localhost:3000) | — | Giao diện **StayVN** đa vai trò (`#login`, `#explore`, `#trips`, `#partner`, `#staff`, `#admin`) |
| **API Gateway** | [http://localhost:8000](http://localhost:8000) | — | Cổng vào duy nhất (`/api/v1/*`), CORS, Rate Limit & chặn `/api/v1/internal/*` |
| **Auth & User Service** | `localhost:8001` | `auth_db` | Đồng bộ Firebase / Dev Token, quản lý Role, Staff & Customer Segment |
| **Room Inventory Service** | `localhost:8002` | `room_inventory_db` | Khách sạn, Loại phòng, Phòng vật lý, Rate Plan, Lịch phòng 30 ngày & Redis Hold |
| **Reservation Booking Service** | `localhost:8003` | `reservation_db` | Đặt phòng Online/Walk-in, Idempotency-Key, Hủy OTP & hết hạn giữ chỗ 15m |
| **Payment Settlement Service** | `localhost:8004` | `payment_db` | Khởi tạo giao dịch, Webhook HMAC-SHA256, Hoàn tiền, Hóa đơn VAT & Payout |
| **Check-in & Stay Service** | `localhost:8005` | `stay_db` | Check-in QR, mã hóa CCCD/Passport AES-256-GCM, Folio, Cọc & Check-out |
| **Notification Service** | `localhost:8006` | `notification_db` | RabbitMQ Email Consumer, gửi SMTP có retry & lưu lịch sử thông báo |
| **PostgreSQL 16** | `localhost:5432` | 6 logical DBs | Chạy 6 database tách biệt trong cùng instance (`infra/postgres/init-databases.sql`) |
| **Redis 7** | `localhost:6379` | DB `0` | Distributed Lock (`PX 5000ms`), City Search Cache, OTP & Rate Limiting |
| **RedisInsight** | [http://localhost:5540](http://localhost:5540) | — | Giao diện quản trị Redis; thêm database với host `redis` và port `6379` |
| **RabbitMQ Management** | [http://localhost:15672](http://localhost:15672) | — | Broker (`guest` / `guest`) cho `booking.delay_15m`, `payment.succeeded`, `notification.email.queue` |

### 2.5. Kiểm tra PostgreSQL bằng Command Prompt:
1. Mở `cmd.exe`, chuyển đến thư mục dự án và khởi động PostgreSQL nếu chưa chạy:
   ```bat
   cd C:\Users\HOME\OneDrive\Desktop\SOA_Final
   docker compose up -d postgres
   ```
2. Mở `psql` trong container PostgreSQL:
   ```bat
   docker exec -it hotel-postgres psql -U postgres -d postgres
   ```
3. Tại dấu nhắc `psql`, dùng các lệnh sau để liệt kê database và kết nối vào database cần kiểm tra:
   ```text
   \l
   \c auth_db
   \dt
   ```
   Dự án có sáu database nghiệp vụ: `auth_db`, `room_inventory_db`, `reservation_db`, `payment_db`, `stay_db` và `notification_db`. Thay `auth_db` bằng tên database cần xem.
4. Xem cấu trúc bảng và một số dòng dữ liệu (ví dụ bảng `users` trong `auth_db`):
   ```sql
   \d users
   SELECT * FROM users LIMIT 5;
   ```
5. Thoát `psql`:
   ```text
   \q
   ```

---

## 3. DỮ LIỆU MẪU TỪ SCRIPT SEED (`scripts/seed_demo.py`)

Khi chạy `docker compose --profile seed run --rm seed`, hệ thống nạp sẵn:

| Khách sạn | Thành phố | Hạng sao | Trạng thái | Hoa hồng | Loại phòng & Giá gốc / đêm | Phòng vật lý | Gói giá (Rate Plans) |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| **Saigon Riverside Hotel** | `Ho Chi Minh` | 4★ | `ACTIVE` | `15%` | `Deluxe King` (`1,200,000 VNĐ`, 5 phòng)<br>`Premier River Suite` (`2,400,000 VNĐ`, 3 phòng) | `101`, `102`, `103`<br>`201`, `202` | `Flexible Standard`, `Student Saver` (`-150k`), `Business Executive` (`+200k`), `Suite Flexible` |
| **Hanoi Old Quarter Boutique** | `Ha Noi` | 4★ | `ACTIVE` | `12%` | `Heritage Queen` (`1,050,000 VNĐ`, 6 phòng) | `301`, `302` | `Best Available Rate`, `Senior Leisure` (`-100k`) |
| **Da Nang Oceanfront Resort** | `Da Nang` | 5★ | `ACTIVE` | `15%` | `Ocean View Deluxe` (`1,850,000 VNĐ`, 8 phòng) | `401`, `402` | `Resort Flexible` |
| **Phu Quoc Sunset Villas** | `Phu Quoc` | 5★ | `PENDING` | `15%` | `Garden Pool Villa` (`3,200,000 VNĐ`, 4 phòng) | `V01` | `Villa Standard` *(chờ Admin duyệt)* |

- **Lịch phòng (`room_inventory_calendar`):** Mở bán sẵn liên tục **30 ngày** tính từ ngày hiện tại cho toàn bộ loại phòng trên.
- **Đặt phòng & VAT mẫu:** Tạo sẵn 1 đơn đặt phòng đã thanh toán `VNPAY` cho `customer@hotel.vn` tại *Saigon Riverside Hotel* (`Deluxe King`, 2 đêm từ ngày mai) kèm yêu cầu hóa đơn VAT ở trạng thái `REGISTERED` và 1 hồ sơ `Stay` (`WAITING`) để test ngay quy trình Check-in/Check-out ở **Front Desk**.

---

## 4. CHẠY BỘ KIỂM THỬ TỰ ĐỘNG (PYTEST)

Thư mục `tests/` sử dụng **SQLite in-memory (`StaticPool`)** tương thích kiểu `UUID`/`JSONB` và `FakeRedis` trong [tests/conftest.py](./tests/conftest.py), giúp chạy toàn bộ kiểm thử mà không cần bật PostgreSQL, Redis hay RabbitMQ.

- **Chạy bằng Docker (khuyến nghị, không cần cài Python trên máy):**
  ```bat
  docker compose --profile test run --rm tests
  ```
- **Hoặc chạy trực tiếp bằng Python trên máy:**
  ```bat
  pip install -r tests\requirements-test.txt
  pytest tests -c tests\pytest.ini -v
  ```

Bộ kiểm thử gồm **7 module**:
1. **[`tests/test_auth_service.py`](./tests/test_auth_service.py):** Kiểm tra `/health`, đồng bộ dev-token (bao gồm domain `.local`), auto-link `firebase_uid` cho staff được tạo sẵn, phân khúc `STUDENT`/`BUSINESS`/`SENIOR`, từ chối `FOREIGNER`, phân quyền Admin và `X-Internal-API-Key`.
2. **[`tests/test_room_inventory_service.py`](./tests/test_room_inventory_service.py):** Tạo và duyệt khách sạn, tính giá VND từng đêm + 5% phí dịch vụ + 10% VAT, ẩn/hiện gói giá `STUDENT`, giữ phòng nguyên tử (`create`/`confirm`/`release`/`409` khi vượt allotment) và chuyển trạng thái phòng vật lý.
3. **[`tests/test_reservation_service.py`](./tests/test_reservation_service.py):** Chống trùng booking bằng `Idempotency-Key`, idempotency `mark-paid` theo `payment_id`, xác thực OTP khi hủy và tính hoàn tiền, hết hạn `PENDING_PAYMENT -> EXPIRED`, và đặt phòng `WALK_IN`.
4. **[`tests/test_payment_service.py`](./tests/test_payment_service.py):** Tính hoa hồng VND, xác thực/từ chối chữ ký HMAC webhook, idempotency theo `gateway_txn_id`, đăng ký và xuất VAT sau check-out, gắn cờ tranh chấp `is_disputed` và chốt Payout OTP loại trừ giao dịch tranh chấp.
5. **[`tests/test_stay_service.py`](./tests/test_stay_service.py):** Tra cứu Stay bằng mã QR, chặn check-in khi còn dư nợ, mã hóa AES-256-GCM và che số CCCD, đổi phòng (`move-room`), ghi folio, tất toán cọc và check-out.
6. **[`tests/test_notification_service.py`](./tests/test_notification_service.py):** Gửi email nội bộ, ghi trạng thái `SENT`/`FAILED` khi SMTP lỗi và giới hạn quyền xem log theo người dùng/Admin.
7. **[`tests/test_gateway.py`](./tests/test_gateway.py):** Chặn `403` các route `/api/v1/internal/*`, định tuyến prefix tới đúng 6 service, giữ nguyên header (`Authorization`, `Idempotency-Key`, `X-Webhook-Signature`) và giới hạn tốc độ (`429 Rate limit exceeded`).
