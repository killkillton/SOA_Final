(function () {
  const STORAGE_KEY = "stayvn_language";
  const pairs = [
    ["Explore Stays", "Khám phá chỗ nghỉ"],
    ["My Trips", "Chuyến đi"],
    ["Partner Portal", "Đối tác"],
    ["Front Desk", "Lễ tân"],
    ["Admin", "Quản trị"],
    ["Sign In", "Đăng nhập"],
    ["Sign in", "Đăng nhập"],
    ["Sign Out", "Đăng xuất"],
    ["Close", "Đóng"],
    ["Cancel", "Hủy"],
    ["Save", "Lưu"],
    ["Refresh", "Làm mới"],
    ["Edit", "Chỉnh sửa"],
    ["Delete", "Xóa"],
    ["Search", "Tìm kiếm"],
    ["Loading...", "Đang tải..."],
    ["Hotel", "Khách sạn"],
    ["Room", "Phòng"],
    ["Rooms", "Phòng"],
    ["Guest", "Khách"],
    ["Guests", "Khách"],
    ["Name", "Tên"],
    ["Email", "Email"],
    ["Phone", "Điện thoại"],
    ["Address", "Địa chỉ"],
    ["Status", "Trạng thái"],
    ["Actions", "Thao tác"],
    ["Action", "Thao tác"],
    ["Date", "Ngày"],
    ["Amount", "Số tiền"],
    ["Description", "Mô tả"],
    ["Type", "Loại"],
    ["Period", "Kỳ"],
    ["None", "Không có"],
    ["All", "Tất cả"],
    ["Apply", "Áp dụng"],
    ["Continue", "Tiếp tục"],
    ["Later", "Để sau"],
    ["Back", "Quay lại"],
    ["Approve", "Duyệt"],
    ["Suspend", "Tạm ngưng"],
    ["Pending", "Đang chờ"],
    ["Active", "Đang hoạt động"],
    ["Suspended", "Đã tạm ngưng"],
    ["Paid", "Đã thanh toán"],
    ["Failed", "Thất bại"],
    ["Confirmed", "Đã xác nhận"],
    ["Cancelled", "Đã hủy"],
    ["Pending Payment", "Chờ thanh toán"],
    ["Partially Paid", "Đã thanh toán một phần"],
    ["Checked In", "Đã nhận phòng"],
    ["Checked Out", "Đã trả phòng"],
    ["Available", "Còn trống"],
    ["Occupied", "Đang có khách"],
    ["Cleaning", "Đang dọn phòng"],
    ["Maintenance", "Đang bảo trì"],
    ["Customer", "Khách hàng"],
    ["Hotel Partner", "Đối tác khách sạn"],
    ["System Admin", "Quản trị hệ thống"],
    ["Front Desk Staff", "Nhân viên lễ tân"],
    ["Explore", "Khám phá"],
    ["Partner", "Đối tác"],
    ["Role", "Vai trò"],
    ["Segment", "Phân khúc"],
    ["Verified", "Đã xác minh"],
    ["Property", "Khách sạn"],
    ["Properties", "Khách sạn"],
    ["City", "Thành phố"],
    ["Tax Code", "Mã số thuế"],
    ["Commission", "Hoa hồng"],
    ["No assigned hotel", "Chưa phân công khách sạn"],
    ["Optional phone", "Số điện thoại (không bắt buộc)"],
    ["Leave blank for base price", "Để trống để dùng giá cơ bản"],
    ["6-digit OTP", "OTP 6 chữ số"],
    ["6-Digit OTP", "OTP 6 chữ số"],
    ["Request a payout OTP before releasing hotel settlement funds.", "Yêu cầu OTP quyết toán trước khi chuyển tiền cho khách sạn."],
    ["No rate plans available", "Không có gói giá"],
    ["No AVAILABLE physical rooms", "Không có phòng thực tế đang trống"],
    ["No spare AVAILABLE rooms", "Không còn phòng trống"],
    ["Loading stay details...", "Đang tải thông tin lưu trú..."],
    ["Unpaid Room Balance", "Số tiền phòng chưa thanh toán"],
    ["CCCD (National ID)", "CCCD (Căn cước công dân)"],
    ["Passport", "Hộ chiếu"],
    ["Student ID", "Thẻ sinh viên"],
    ["Doc", "Giấy tờ"],
    ["Masked ID", "Mã giấy tờ đã ẩn"],
    ["Minibar", "Minibar"],
    ["Room Service", "Dịch vụ phòng"],
    ["Damage Fee", "Phí hư hỏng"],
    ["Late Checkout Fee", "Phí trả phòng muộn"],
    ["Record Cash Payment", "Ghi nhận thanh toán tiền mặt"],
    ["No extra folio charges yet.", "Chưa có chi phí phát sinh."],
    ["Deduct Charges from Deposit", "Khấu trừ chi phí từ tiền cọc"],
    ["Deposit Action", "Thao tác tiền cọc"],
    ["Deduct Amount (VND)", "Số tiền khấu trừ (VND)"],
    ["No bookings yet", "Chưa có đặt phòng"],
    ["No booking selected.", "Chưa chọn đặt phòng."],
    ["No payment records for this booking.", "Không có giao dịch thanh toán cho đặt phòng này."],
    ["No partner payouts settled yet.", "Chưa có khoản thanh toán nào cho đối tác."],
    ["No stays found matching this filter.", "Không tìm thấy lượt lưu trú phù hợp."],
    ["No rate plans yet.", "Chưa có gói giá nào."],
    ["No room types defined yet.", "Chưa có loại phòng nào."],
    ["Create a Room Type first.", "Hãy tạo loại phòng trước."],
    ["Switch Account / Sign In", "Đổi tài khoản / Đăng nhập"],
    ["Promote this demo Admin once via SQL, then refresh:", "Cấp quyền Quản trị cho tài khoản demo bằng SQL rồi tải lại:"],
    ["No requests logged yet.", "Chưa có yêu cầu nào được ghi nhận."],
    ["Cleared.", "Đã xóa."],
    ["Payment", "Thanh toán"],
    ["Paid", "Đã thanh toán"],
    ["PENDING", "ĐANG CHỜ"],
    ["PENDING PAYMENT", "CHỜ THANH TOÁN"],
    ["PARTIALLY PAID", "ĐÃ THANH TOÁN MỘT PHẦN"],
    ["CONFIRMED", "ĐÃ XÁC NHẬN"],
    ["CANCELLED", "ĐÃ HỦY"],
    ["CHECKED IN", "ĐÃ NHẬN PHÒNG"],
    ["CHECKED OUT", "ĐÃ TRẢ PHÒNG"],
    ["AVAILABLE", "CÒN TRỐNG"],
    ["OCCUPIED", "ĐANG CÓ KHÁCH"],
    ["MAINTENANCE", "ĐANG BẢO TRÌ"],
    ["CLEANING", "ĐANG DỌN PHÒNG"],
    ["ACTIVE", "ĐANG HOẠT ĐỘNG"],
    ["SUSPENDED", "ĐÃ TẠM NGƯNG"],
    ["PAID", "ĐÃ THANH TOÁN"],
    ["FAILED", "THẤT BẠI"],
    ["REFUNDED", "ĐÃ HOÀN TIỀN"],
    ["SETTLED", "ĐÃ QUYẾT TOÁN"],
    ["luma — Explore your next stay", "luma — Khám phá kỳ nghỉ của bạn"],
    ["Select language", "Chọn ngôn ngữ"],
    ["Switch to English", "Chuyển sang tiếng Anh"],
    ["Switch to Vietnamese", "Chuyển sang tiếng Việt"],
    ["Find your next stay across Vietnam", "Khám phá kỳ nghỉ tiếp theo tại Việt Nam"],
    ["Direct Hotel Rates in VND", "Giá khách sạn trực tiếp bằng VND"],
    ["Destination", "Điểm đến"],
    ["Check-in", "Nhận phòng"],
    ["Check-out", "Trả phòng"],
    ["Adults", "Người lớn"],
    ["Children", "Trẻ em"],
    ["Wheelchair Accessible", "Có hỗ trợ tiếp cận"],
    ["Dedicated Workspace", "Có bàn làm việc"],
    ["Featured Active Properties", "Khách sạn nổi bật"],
    ["Book Room", "Chọn phòng"],
    ["Refundable", "Có thể hoàn tiền"],
    ["Non-refundable", "Không hoàn tiền"],
    ["Primary Guest Name", "Tên khách chính"],
    ["Confirmation Email", "Email xác nhận"],
    ["Special Requests", "Yêu cầu đặc biệt"],
    ["Reserve & Pay", "Đặt phòng và thanh toán"],
    ["Payment Option", "Hình thức thanh toán"],
    ["Payment Method", "Phương thức thanh toán"],
    ["Full Payment", "Thanh toán toàn bộ"],
    ["Deposit Payment", "Thanh toán một phần"],
    ["VNPay QR / E-Banking", "VNPay QR / Ngân hàng điện tử"],
    ["MoMo Wallet", "Ví MoMo"],
    ["Cash at Hotel Front Desk", "Tiền mặt tại quầy khách sạn"],
    ["Continue to Gateway", "Tiếp tục thanh toán"],
    ["Authorize & Pay", "Xác nhận và thanh toán"],
    ["Complete Payment", "Hoàn tất thanh toán"],
    ["Payment Session Ready", "Phiên thanh toán đã sẵn sàng"],
    ["Amount due", "Số tiền cần thanh toán"],
    ["Confirm cash collection to finalize.", "Xác nhận đã thu tiền mặt để hoàn tất."],
    ["Continue to booking", "Tiếp tục đặt phòng"],
    ["Guest details", "Thông tin người đặt"],
    ["Booking confirmation details will be sent to you.", "Thông tin xác nhận đặt phòng sẽ được gửi đến bạn."],
    ["Full name", "Họ và tên"],
    ["Phone number", "Số điện thoại"],
    ["Confirmation email", "Email xác nhận"],
    ["Special requests", "Yêu cầu đặc biệt"],
    ["Notes for the hotel (optional)", "Ghi chú cho khách sạn (không bắt buộc)"],
    ["I need a VAT invoice for my company", "Tôi cần hóa đơn VAT cho công ty"],
    ["Complete your booking", "Sắp hoàn tất đặt phòng"],
    ["Payment", "Thanh toán"],
    ["Secure payment, your stay is almost ready.", "Thanh toán an toàn, kỳ nghỉ sẵn sàng."],
    ["Choose a payment method", "Chọn phương thức thanh toán"],
    ["Currency: Vietnamese Dong (VND)", "Tiền tệ: Việt Nam Đồng (VND)"],
    ["VNPay", "VNPay"],
    ["MoMo", "MoMo"],
    ["Tiền mặt", "Cash"],
    ["Thẻ ATM nội địa, tài khoản ngân hàng hoặc quét QR", "Domestic ATM card, bank account, or QR code"],
    ["Pay with MoMo wallet or a banking app", "Thanh toán bằng ví MoMo hoặc ứng dụng ngân hàng"],
    ["Pay at the hotel front desk", "Thanh toán tại quầy lễ tân của khách sạn"],
    ["Payment type", "Hình thức thanh toán"],
    ["Payment amount (VND)", "Số tiền muốn thanh toán (VND)"],
    ["The total includes room charges, service fee, and VAT.", "Mức giá đã bao gồm tiền phòng, phí dịch vụ và VAT."],
    ["What happens next?", "Điều gì xảy ra tiếp theo?"],
    ["A payment session will be created for this booking.", "Tạo phiên thanh toán cho đơn đặt phòng."],
    ["Confirm the transaction to complete your booking.", "Xác nhận giao dịch để hoàn tất đặt phòng."],
    ["Paid bookings will appear in My Trips.", "Đơn đặt phòng đã thanh toán sẽ xuất hiện trong Chuyến đi."],
    ["Room charges", "Tiền phòng"],
    ["Service fee", "Phí dịch vụ"],
    ["Total", "Tổng cộng"],
    ["Paid:", "Đã thanh toán:"],
    ["Pay with VNPay", "Thanh toán qua VNPay"],
    ["Pay with MoMo", "Thanh toán qua MoMo"],
    ["Confirm cash payment at hotel", "Xác nhận thanh toán tại khách sạn"],
    ["Confirm and pay", "Xác nhận và thanh toán"],
    ["This booking is already fully paid.", "Đơn đặt phòng đã được thanh toán đầy đủ."],
    ["Payment complete. Your booking has been updated.", "Thanh toán hoàn tất, đơn đặt phòng đã được cập nhật."],
    ["Explore featured destinations", "Khám phá những điểm đến nổi bật"],
    ["RECOMMENDED FOR YOU", "GỢI Ý CHO BẠN"],
    ["TAKE A TRIP, TRY SOMETHING NEW", "ĐI MỘT CHUYẾN, THỬ THÊM MỘT CHÚT"],
    ["A place to pause,\na thousand memories.", "Một chốn dừng chân,\nngàn điều đáng nhớ."],
    ["Find a stay that suits you, from a quick getaway to your next business trip.", "Tìm nơi phù hợp với bạn, từ kỳ nghỉ ngắn ngày đến chuyến công tác tiếp theo."],
    ["DESTINATION", "ĐIỂM ĐẾN"],
    ["CHECK-IN", "NHẬN PHÒNG"],
    ["CHECK-OUT", "TRẢ PHÒNG"],
    ["ROOMS", "SỐ PHÒNG"],
    ["ADULTS", "NGƯỜI LỚN"],
    ["CHILDREN", "TRẺ EM"],
    ["Find stays →", "Tìm phòng →"],
    ["Popular:", "Điểm đến:"],
    ["Accessible stays", "Có hỗ trợ tiếp cận"],
    ["Dedicated workspace", "Có bàn làm việc"],
    ["Select room", "Chọn phòng"],
    ["Clear search", "Xóa tìm kiếm"],
    ["View all hotels", "Xem tất cả khách sạn"],
    ["Enter a destination to find available rooms.", "Nhập điểm đến để tìm phòng phù hợp."],
    ["No featured hotels available yet.", "Chưa có khách sạn nào được giới thiệu."],
    ["Approved hotels will appear here.", "Các khách sạn đã được duyệt sẽ xuất hiện tại đây."],
    ["Could not load availability. Check your connection or stay dates.", "Chưa thể tải tình trạng phòng. Vui lòng kiểm tra kết nối hoặc ngày lưu trú."],
    ["Try changing the destination or stay dates.", "Thử đổi điểm đến hoặc thời gian lưu trú nhé."],
    ["Connection settings", "Cài đặt kết nối"],
    ["System log", "Nhật ký hệ thống"],
    ["luma stay · Stays made for you · Prices in VND", "luma stay · Kỳ nghỉ theo cách của bạn · Giá hiển thị bằng VND"],
    ["Sign in", "Đăng nhập"],
    ["Welcome back", "Chào mừng trở lại"],
    ["Hospitality Booking & Mini-PMS Platform", "Nền tảng đặt phòng khách sạn và quản lý vận hành"],
    ["Sign in to search direct VND hotel stays, manage your properties and allotment, run front-desk check-ins, or oversee platform settlements.", "Đăng nhập để tìm phòng khách sạn với giá VND, quản lý khách sạn và số phòng, vận hành nhận phòng hoặc theo dõi quyết toán."],
    ["15-minute atomic room inventory holds & idempotent booking", "Giữ phòng 15 phút và xử lý đặt phòng an toàn, không trùng lặp"],
    ["VND pricing with 5% service charge and 10% VAT", "Giá bằng VND, gồm 5% phí dịch vụ và 10% VAT"],
    ["Front-desk check-in, encrypted guest IDs, folios & e-VAT", "Nhận phòng tại quầy, mã hóa giấy tờ khách, hóa đơn và VAT điện tử"],
    ["Partner revenue analytics & OTP-verified payout settlement", "Thống kê doanh thu đối tác và quyết toán bằng OTP"],
    ["Sign in with your account email or choose a workspace role below.", "Đăng nhập bằng email hoặc chọn vai trò bên dưới."],
    ["Full name", "Họ và tên"],
    ["Enter", "Chọn"],
    ["Search hotels, reserve & pay", "Tìm khách sạn, đặt phòng và thanh toán"],
    ["Manage properties, rates & staff", "Quản lý khách sạn, giá và nhân viên"],
    ["Check-in, folios & VAT invoices", "Nhận phòng, hóa đơn và VAT"],
    ["Approve hotels, users & payouts", "Duyệt khách sạn, người dùng và quyết toán"],
    ["Email Address", "Địa chỉ email"],
    ["Full Name", "Họ và tên"],
    ["Sign In with Email", "Đăng nhập bằng email"],
    ["Authenticate Token", "Xác thực bằng token"],
    ["Quick Role Sign-In", "Đăng nhập nhanh theo vai trò"],
    ["Just looking around?", "Bạn chỉ muốn tham khảo?"],
    ["Continue as Guest to Browse Hotels ->", "Tiếp tục với tư cách khách để xem khách sạn →"],
    ["Use Firebase ID Token / Custom Bearer Token", "Dùng Firebase ID Token / Bearer Token tùy chỉnh"],
    ["Sign in to luma stay", "Đăng nhập vào luma stay"],
    ["Your Account", "Tài khoản của bạn"],
    ["Edit Profile", "Chỉnh sửa hồ sơ"],
    ["Switch Account", "Đổi tài khoản"],
    ["Hotel Partner Workspace", "Không gian đối tác khách sạn"],
    ["Welcome to luma stay Partner Portal", "Chào mừng đến với cổng đối tác luma stay"],
    ["Sign in with a Hotel Partner or Admin account to manage properties, inventory, and revenue.", "Đăng nhập bằng tài khoản đối tác khách sạn hoặc quản trị viên để quản lý khách sạn, phòng và doanh thu."],
    ["Failed to load your properties.", "Không thể tải danh sách khách sạn."],
    ["You can configure rooms and calendar now; an Admin must set status to ACTIVE before guests can find it in Search.", "Bạn có thể thiết lập phòng và lịch ngay; quản trị viên cần kích hoạt khách sạn trước khi khách có thể tìm thấy."],
    ["No physical room numbers registered yet.", "Chưa đăng ký số phòng thực tế."],
    ["Create a Room Type before managing calendar allotment.", "Hãy tạo loại phòng trước khi quản lý lịch phân bổ."],
    ["14-Day Allotment & Rates", "Phân bổ phòng và giá trong 14 ngày"],
    ["No calendar days initialized in the next 14 days. Click Update Date Range.", "Chưa khởi tạo lịch cho 14 ngày tới. Nhấn Cập nhật khoảng ngày."],
    ["No front-desk staff assigned yet.", "Chưa phân công nhân viên lễ tân."],
    ["Street & District", "Đường và quận"],
    ["e.g. Saigon Riverside Hotel", "Ví dụ: Saigon Riverside Hotel"],
    ["e.g. Deluxe King", "Ví dụ: Deluxe King"],
    ["e.g. 101", "Ví dụ: 101"],
    ["e.g. Flexible Standard", "Ví dụ: Tiêu chuẩn linh hoạt"],
    ["e.g. 0309998881", "Ví dụ: 0309998881"],
    ["Staff full name", "Họ và tên nhân viên"],
    ["Front Desk Staff full name", "Họ và tên nhân viên lễ tân"],
    ["Create Staff Account", "Tạo tài khoản nhân viên"],
    ["No physical room numbers registered yet.", "Chưa đăng ký số phòng thực tế."],
    ["No front-desk staff assigned yet.", "Chưa phân công nhân viên lễ tân."],
    ["Modifier", "Mức điều chỉnh"],
    ["Effective Nightly", "Giá mỗi đêm áp dụng"],
    ["Cancellation", "Hủy đặt phòng"],
    ["Allotment", "Số phòng phân bổ"],
    ["Reserved", "Đã đặt"],
    ["Remaining", "Còn lại"],
    ["Nightly Rate", "Giá mỗi đêm"],
    ["No room types defined yet.", "Chưa có loại phòng nào."],
    ["Loading...", "Đang tải..."],
    ["Register your first hotel property to start setting up rooms, rates, and availability.", "Đăng ký khách sạn đầu tiên để bắt đầu thiết lập phòng, giá và tình trạng phòng."],
    ["Register Property", "Đăng ký khách sạn"],
    ["Hotel Name", "Tên khách sạn"],
    ["Business Tax Code", "Mã số thuế doanh nghiệp"],
    ["Star Rating (1-5)", "Xếp hạng sao (1-5)"],
    ["Check-in Time", "Giờ nhận phòng"],
    ["Check-out Time", "Giờ trả phòng"],
    ["Create Room Type", "Tạo loại phòng"],
    ["Room Type Name", "Tên loại phòng"],
    ["Base Price / Night (VND)", "Giá cơ bản / đêm (VND)"],
    ["Max Adults", "Số người lớn tối đa"],
    ["Max Children", "Số trẻ em tối đa"],
    ["Total Rooms", "Tổng số phòng"],
    ["Add Unit", "Thêm phòng"],
    ["Room Number", "Số phòng"],
    ["Floor", "Tầng"],
    ["Update Status", "Cập nhật trạng thái"],
    ["New Status", "Trạng thái mới"],
    ["All Guests", "Tất cả khách"],
    ["Create Rate Plan", "Tạo gói giá"],
    ["Room Type", "Loại phòng"],
    ["Rate Plan Name", "Tên gói giá"],
    ["Target Segment", "Nhóm khách hàng mục tiêu"],
    ["Price Modifier (VND, +/-)", "Điều chỉnh giá (VND, +/-)"],
    ["Free Cancel Hours Prior", "Số giờ được hủy miễn phí"],
    ["Extra Adult Fee / Night", "Phụ phí người lớn / đêm"],
    ["Extra Child Fee / Night", "Phụ phí trẻ em / đêm"],
    ["Apply Calendar Update", "Cập nhật lịch phòng"],
    ["Start Date", "Ngày bắt đầu"],
    ["End Date", "Ngày kết thúc"],
    ["Room Allotment", "Số phòng phân bổ"],
    ["Override Nightly Price (VND)", "Điều chỉnh giá mỗi đêm (VND)"],
    ["Create Staff Account", "Tạo tài khoản nhân viên"],
    ["Staff Email", "Email nhân viên"],
    ["Current status:", "Trạng thái hiện tại:"],
    ["Gross Revenue", "Doanh thu gộp"],
    ["Platform Commission", "Hoa hồng nền tảng"],
    ["Net Hotel Payout", "Tiền trả khách sạn"],
    ["Unsettled / Disputed", "Chưa quyết toán / Tranh chấp"],
    ["Rate Plans", "Gói giá"],
    ["Front-Desk Staff", "Nhân viên lễ tân"],
    ["Update Date Range", "Cập nhật khoảng ngày"],
    ["No room types defined yet.", "Chưa có loại phòng nào."],
    ["No rate plans yet.", "Chưa có gói giá nào."],
    ["Create a Room Type first.", "Hãy tạo loại phòng trước."],
    ["Front Desk Mini-PMS", "Hệ thống quản lý lễ tân"],
    ["Front Desk & Stay Operations", "Lễ tân và vận hành lưu trú"],
    ["Create Walk-In Booking", "Tạo đặt phòng trực tiếp"],
    ["Guest Name", "Tên khách"],
    ["Guest Phone", "Điện thoại khách"],
    ["Collected at Desk (VND)", "Thu tại quầy (VND)"],
    ["Complete Check-In", "Hoàn tất nhận phòng"],
    ["Assign Room", "Phân phòng"],
    ["Assign Room & Declare Guest ID", "Phân phòng và khai báo giấy tờ khách"],
    ["Incidental Deposit (VND)", "Tiền đặt cọc phát sinh (VND)"],
    ["Primary Guest Name", "Tên khách chính"],
    ["Document Type", "Loại giấy tờ"],
    ["Document Number (AES encrypted)", "Số giấy tờ (đã mã hóa AES)"],
    ["Nationality", "Quốc tịch"],
    ["Registered Guests (Masked PII)", "Khách đã đăng ký (ẩn thông tin cá nhân)"],
    ["Relocate Guest Room", "Chuyển phòng cho khách"],
    ["Move Room", "Chuyển phòng"],
    ["Folio & Incidentals", "Hóa đơn và chi phí phát sinh"],
    ["Add Item", "Thêm khoản"],
    ["Item Type", "Loại khoản mục"],
    ["Amount (VND)", "Số tiền (VND)"],
    ["Deposit Settlement & Check-Out", "Quyết toán tiền cọc và trả phòng"],
    ["Settle Deposit", "Quyết toán tiền cọc"],
    ["Complete Check-Out", "Hoàn tất trả phòng"],
    ["Room Assignment Log", "Lịch sử phân phòng"],
    ["No stays found matching this filter.", "Không tìm thấy lượt lưu trú phù hợp."],
    ["No rate plans available", "Không có gói giá"],
    ["Walk-in guest name", "Tên khách đến trực tiếp"],
    ["Create Walk-In Booking", "Tạo đặt phòng trực tiếp"],
    ["Rate Plan", "Gói giá"],
    ["Collected at Desk (VND)", "Thu tại quầy (VND)"],
    ["Loading stay details...", "Đang tải thông tin lưu trú..."],
    ["Unpaid Room Balance", "Số tiền phòng chưa thanh toán"],
    ["No AVAILABLE physical rooms", "Không có phòng thực tế đang trống"],
    ["CCCD (National ID)", "CCCD (Căn cước công dân)"],
    ["Passport", "Hộ chiếu"],
    ["Student ID", "Thẻ sinh viên"],
    ["e.g. 079203001234", "Ví dụ: 079203001234"],
    ["Assign Room & Declare Guest ID", "Phân phòng và khai báo giấy tờ khách"],
    ["Nationality", "Quốc tịch"],
    ["Registered Guests (Masked PII)", "Khách đã đăng ký (ẩn thông tin cá nhân)"],
    ["Doc", "Giấy tờ"],
    ["Masked ID", "Mã giấy tờ đã ẩn"],
    ["No spare AVAILABLE rooms", "Không còn phòng trống"],
    ["Move Room", "Chuyển phòng"],
    ["Relocate Guest Room", "Chuyển phòng cho khách"],
    ["Minibar", "Minibar"],
    ["Room Service", "Dịch vụ phòng"],
    ["Damage Fee", "Phí hư hỏng"],
    ["Late Checkout Fee", "Phí trả phòng muộn"],
    ["Record Cash Payment", "Ghi nhận thanh toán tiền mặt"],
    ["No extra folio charges yet.", "Chưa có chi phí phát sinh."],
    ["Deduct Charges from Deposit", "Khấu trừ chi phí từ tiền cọc"],
    ["Settle Deposit", "Quyết toán tiền cọc"],
    ["Deposit Action", "Thao tác tiền cọc"],
    ["Deduct Amount (VND)", "Số tiền khấu trừ (VND)"],
    ["Room Assignment Log", "Lịch sử phân phòng"],
    ["Sign in with a Hotel Staff, Partner, or Admin account to check guests in, manage folios, and issue VAT invoices.", "Đăng nhập bằng tài khoản nhân viên khách sạn, đối tác hoặc quản trị viên để nhận phòng, quản lý hóa đơn và xuất hóa đơn VAT."],
    ["Scan / paste QR voucher code", "Quét hoặc dán mã QR voucher"],
    ["QR Lookup", "Tra cứu QR"],
    ["Manage arrivals, room assignments, guest folios, check-outs, and VAT invoices.", "Quản lý khách đến, phân phòng, hóa đơn lưu trú, trả phòng và hóa đơn VAT."],
    ["Booking / Guest", "Đặt phòng / Khách"],
    ["Voucher QR", "QR voucher"],
    ["Folio Due", "Chi phí còn lại"],
    ["Manage Stay", "Quản lý lưu trú"],
    ["Booking", "Đặt phòng"],
    ["Dates", "Ngày lưu trú"],
    ["Paid / Total", "Đã trả / Tổng"],
    ["VAT Invoice", "Hóa đơn VAT"],
    ["Issue VAT", "Xuất hóa đơn VAT"],
    ["No-Show", "Không đến"],
    ["No bookings found for this property.", "Không tìm thấy đặt phòng nào cho khách sạn này."],
    ["Save Rate", "Lưu tỷ lệ"],
    ["Commission Percentage (%)", "Tỷ lệ hoa hồng (%)"],
    ["Optional phone", "Số điện thoại (không bắt buộc)"],
    ["Assigned Hotel (for Staff)", "Khách sạn được phân công (cho nhân viên)"],
    ["Request a payout OTP before releasing hotel settlement funds.", "Yêu cầu OTP quyết toán trước khi chuyển tiền cho khách sạn."],
    ["Platform Admin Console", "Bảng điều khiển quản trị nền tảng"],
    ["Sign in as an ADMIN account to approve properties, assign roles, flag disputes, and settle payouts.", "Đăng nhập bằng tài khoản quản trị để duyệt khách sạn, phân quyền, xử lý tranh chấp và quyết toán."],
    ["Platform Administration", "Quản trị nền tảng"],
    ["Property moderation, user governance, payment disputes, and partner payout settlements.", "Duyệt khách sạn, quản lý người dùng, tranh chấp thanh toán và quyết toán cho đối tác."],
    ["Tax Code", "Mã số thuế"],
    ["Create User", "Tạo người dùng"],
    ["No bookings yet", "Chưa có đặt phòng"],
    ["Stage", "Giai đoạn"],
    ["Gateway", "Cổng thanh toán"],
    ["Gross", "Tổng doanh thu"],
    ["Payout", "Khoản chi trả"],
    ["Dispute", "Tranh chấp"],
    ["Net Payout", "Tiền thực nhận"],
    ["Settled At", "Thời điểm quyết toán"],
    ["Inspect Booking Payments & Disputes", "Kiểm tra thanh toán và tranh chấp đặt phòng"],
    ["HOTEL_PARTNER", "ĐỐI TÁC KHÁCH SẠN"],
    ["HOTEL_STAFF", "NHÂN VIÊN LỄ TÂN"],
    ["CUSTOMER", "KHÁCH HÀNG"],
    ["ADMIN", "QUẢN TRỊ"],
    ["STUDENT", "SINH VIÊN"],
    ["BUSINESS", "CÔNG TÁC"],
    ["SENIOR", "NGƯỜI CAO TUỔI"],
    ["Add Property", "Thêm khách sạn"],
    ["Add Room Type", "Thêm loại phòng"],
    ["Add Room Unit", "Thêm phòng"],
    ["Add Rate Plan", "Thêm gói giá"],
    ["Invite Staff", "Mời nhân viên"],
    ["Walk-In", "Khách đến trực tiếp"],
    ["Save VAT Request", "Lưu thông tin hóa đơn VAT"],
    ["Company Legal Name", "Tên pháp lý công ty"],
    ["Registered company address", "Địa chỉ đăng ký công ty"],
    ["Company / Buyer Name", "Tên công ty / người mua"],
    ["Tax Code (MST)", "Mã số thuế"],
    ["Receiver Email", "Email người nhận"],
    ["Official e-invoices are issued by the hotel after stay check-out completes.", "Khách sạn sẽ phát hành hóa đơn điện tử sau khi hoàn tất trả phòng."],
    ["6-digit code", "Mã gồm 6 chữ số"],
    ["Optional cancellation reason", "Lý do hủy (không bắt buộc)"],
    ["Request a verification OTP to confirm cancellation.", "Yêu cầu mã OTP để xác nhận hủy đặt phòng."],
    ["Send OTP", "Gửi OTP"],
    ["Confirm Cancellation", "Xác nhận hủy"],
    ["Keep Booking", "Giữ đặt phòng"],
    ["Payments", "Thanh toán"],
    ["No VAT invoice registered yet.", "Chưa đăng ký hóa đơn VAT."],
    ["No payment attempts yet.", "Chưa có lần thanh toán nào."],
    ["Loading payments and VAT details...", "Đang tải thông tin thanh toán và VAT..."],
    ["Company / Buyer Name", "Tên công ty / người mua"],
    ["Please enter a valid email address.", "Vui lòng nhập địa chỉ email hợp lệ."],
    ["Signed out.", "Đã đăng xuất."],
    ["Platform commission updated.", "Đã cập nhật tỷ lệ hoa hồng."],
    ["Property registered! Awaiting Admin approval.", "Đã đăng ký khách sạn! Đang chờ quản trị viên duyệt."],
    ["This property has no room types configured yet.", "Khách sạn chưa thiết lập loại phòng."],
    ["Please create a rate plan for this room type first.", "Vui lòng tạo gói giá cho loại phòng này trước."],
    ["Verification OTP generated.", "Đã tạo mã OTP xác minh."],
    ["Official VAT invoice issued!", "Đã phát hành hóa đơn VAT."],
    ["Dispute flag updated.", "Đã cập nhật trạng thái tranh chấp."],
    ["No bookings found for this property.", "Không tìm thấy đặt phòng nào cho khách sạn này."],
    ["Stage", "Giai đoạn"],
    ["Gateway", "Cổng thanh toán"],
    ["Gross", "Tổng doanh thu"],
    ["Payout", "Khoản chi trả"],
    ["Dispute", "Tranh chấp"],
    ["Net Payout", "Tiền thực nhận"],
    ["Settled At", "Thời điểm quyết toán"],
    ["Effective Nightly", "Giá mỗi đêm áp dụng"],
    ["No front-desk staff assigned yet.", "Chưa phân công nhân viên lễ tân."],
    ["Platform Admin Console", "Bảng điều khiển quản trị nền tảng"],
    ["Platform Administration", "Quản trị nền tảng"],
    ["Property moderation, user governance, payment disputes, and partner payout settlements.", "Duyệt khách sạn, quản lý người dùng, tranh chấp thanh toán và quyết toán cho đối tác."],
    ["Save Rate", "Lưu tỷ lệ"],
    ["Commission Percentage (%)", "Tỷ lệ hoa hồng (%)"],
    ["Create User", "Tạo người dùng"],
    ["Assigned Hotel", "Khách sạn được phân công"],
    ["Save Changes", "Lưu thay đổi"],
    ["Send Payout OTP", "Gửi OTP quyết toán"],
    ["Settle Payout", "Quyết toán"],
    ["Period Start", "Ngày bắt đầu kỳ"],
    ["Period End", "Ngày kết thúc kỳ"],
    ["Settle New Payout", "Tạo quyết toán mới"],
    ["Registered Accounts", "Tài khoản đã đăng ký"],
    ["Inspect Booking Payments & Disputes", "Kiểm tra thanh toán và tranh chấp đặt phòng"],
    ["No properties registered on the platform yet.", "Chưa có khách sạn nào trên nền tảng."],
    ["No bookings yet", "Chưa có đặt phòng"],
    ["No booking selected.", "Chưa chọn đặt phòng."],
    ["No payment records for this booking.", "Không có giao dịch thanh toán cho đặt phòng này."],
    ["No partner payouts settled yet.", "Chưa có khoản thanh toán nào cho đối tác."],
    ["Test Connection", "Kiểm tra kết nối"],
    ["Save URL", "Lưu địa chỉ"],
    ["API Connection Settings", "Cài đặt kết nối API"],
    ["API Gateway Base URL", "Địa chỉ API Gateway"],
    ["Notifications", "Thông báo"],
    ["Inbox", "Hộp thư"],
    ["Clear", "Xóa"],
    ["API Activity Log", "Nhật ký hoạt động API"],
    ["Your inbox is empty.", "Hộp thư của bạn đang trống."],
    ["Could not load notifications.", "Không thể tải thông báo."],
    ["Reason", "Lý do"],
    ["Status Timeline", "Lịch sử trạng thái"],
    ["Time", "Thời gian"],
    ["Note", "Ghi chú"],
    ["Sign in to view your reservations", "Đăng nhập để xem đặt phòng"],
    ["Access upcoming stays, complete pending payments, request VAT invoices, or manage cancellations.", "Theo dõi kỳ lưu trú sắp tới, thanh toán đơn còn chờ, yêu cầu hóa đơn VAT hoặc quản lý hủy phòng."],
    ["My Trips & Reservations", "Chuyến đi và đặt phòng"],
    ["Track payment progress, VAT invoices, and booking status.", "Theo dõi thanh toán, hóa đơn VAT và trạng thái đặt phòng."],
    ["Unable to load bookings.", "Không thể tải danh sách đặt phòng."],
    ["No reservations match this filter.", "Không có đặt phòng phù hợp với bộ lọc này."],
    ["Explore hotels to create your next stay.", "Khám phá khách sạn để lên kế hoạch cho kỳ nghỉ tiếp theo."],
    ["Browse Hotels", "Khám phá khách sạn"],
    ["Details & History", "Chi tiết và lịch sử"],
    ["Cancel Booking", "Hủy đặt phòng"],
    ["Standard (None)", "Tiêu chuẩn (không)"],
    ["Student (.edu eligible)", "Sinh viên (đủ điều kiện email .edu)"],
    ["Business Traveler", "Khách công tác"],
    ["Senior (Age 60+)", "Người cao tuổi (từ 60 tuổi)"],
    ["Save Profile", "Lưu hồ sơ"],
    ["Student Rate Eligibility:", "Điều kiện áp dụng giá sinh viên:"],
    ["Date of Birth", "Ngày sinh"],
    ["Customer Segment", "Nhóm khách hàng"],
    ["Loading notifications...", "Đang tải thông báo..."],
    ["Linked", "Đã liên kết"],
    ["From", "Từ"],
    ["To", "Đến"],
    ["Deposit", "Tiền cọc"],
    ["Finding available rooms...", "Đang tìm phòng phù hợp..."],
    ["Please enter your full name and phone number.", "Vui lòng nhập họ tên và số điện thoại."],
    ["Please enter a destination.", "Vui lòng nhập điểm đến."],
    ["VAT invoice details registered. Hotel issues it upon check-out.", "Đã lưu thông tin hóa đơn VAT. Khách sạn sẽ xuất hóa đơn khi trả phòng."],
    ["Official e-invoices are issued by the hotel after stay check-out completes.", "Khách sạn sẽ phát hành hóa đơn điện tử sau khi hoàn tất trả phòng."],
    ["Request a verification OTP to confirm cancellation.", "Yêu cầu mã OTP để xác nhận hủy đặt phòng."],
    ["Verification OTP generated.", "Đã tạo mã OTP xác minh."],
    ["No VAT invoice registered yet.", "Chưa đăng ký hóa đơn VAT."],
    ["No payment attempts yet.", "Chưa có lần thanh toán nào."],
    ["This property has no room types configured yet.", "Khách sạn chưa thiết lập loại phòng."],
    ["Please create a rate plan for this room type first.", "Vui lòng tạo gói giá cho loại phòng này trước."],
    ["Platform commission updated.", "Đã cập nhật tỷ lệ hoa hồng."],
    ["Dispute flag updated.", "Đã cập nhật trạng thái tranh chấp."],
    ["e.g. 0312345678", "Ví dụ: 0312345678"],
    ["Company / Buyer Name", "Tên công ty / người mua"],
    ["Payments", "Thanh toán"],
    ["Total:", "Tổng cộng:"],
    ["Stay:", "Lưu trú:"],
    ["Subtotal:", "Tiền phòng:"],
    ["Service:", "Phí dịch vụ:"],
    ["Email:", "Email:"],
    ["VNPAY", "VNPay"],
    ["MOMO", "MoMo"],
    ["CASH", "Tiền mặt"],
    ["Cash at hotel", "Tiền mặt tại khách sạn"],
    ["Choose room", "Chọn phòng"],
    ["01 Choose room", "01 Chọn phòng"],
    ["02 Details", "02 Thông tin"],
    ["03 Payment", "03 Thanh toán"],
    ["High floor, quiet room, late check-in...", "Phòng tầng cao, yên tĩnh, nhận phòng muộn..."],
    ["Company Legal Name", "Tên pháp lý công ty"],
    ["Registered company address", "Địa chỉ đăng ký công ty"],
    ["Save VAT Request", "Lưu thông tin hóa đơn VAT"],
    ["Payments", "Thanh toán"],
    ["VOID", "ĐÃ HỦY (VOID)"],
    ["PROCESSING", "ĐANG XỬ LÝ"],
    ["OTA", "ĐẶT TRỰC TUYẾN (OTA)"],
    ["EXTRA_CHARGE", "Phụ phí phát sinh"],
    ["EARLY_CHECKIN", "Phụ thu nhận phòng sớm"],
    ["LATE_CHECKOUT", "Phụ thu trả phòng trễ"],
    ["ONLINE_PAYMENT", "Đã thanh toán online"],
    ["ROOM_CHARGE", "Tiền phòng"],
    ["SERVICE_CHARGE", "Phí dịch vụ"],
    ["ADJUSTMENT", "Bù trừ điều chỉnh"],
    ["Transfer Reference", "Mã giao dịch chuyển khoản"],
    ["Transfer Ref", "Mã CK"],
    ["Modify Booking", "Sửa đặt phòng"],
    ["Modify Dates", "Đổi ngày ở"],
    ["Refund Preview", "Xem trước hoàn tiền"],
    ["Refunds", "Hoàn tiền"],
    ["Refund Queue & Retries", "Hàng đợi hoàn tiền & Thử lại"],
    ["Manual Complete", "Xác nhận hoàn thủ công"],
    ["Student Verification Requests", "Yêu cầu xác minh sinh viên"],
    ["SUCCESS", "THÀNH CÔNG"],
    ["Explore", "Khám phá"],
    ["Register", "Đăng ký"],
    ["Create Account", "Tạo tài khoản"],
    ["Bookings", "Đặt phòng"],
    ["Stay Dates", "Ngày lưu trú"],
    ["Paid / Total", "Đã trả / Tổng"],
    ["Latest Update", "Cập nhật gần nhất"],
    ["No bookings match this filter.", "Không có đặt phòng nào phù hợp bộ lọc."],
    ["e.g. Nguyễn Văn A", "Ví dụ: Nguyễn Văn A"],
    ["Please enter your full name.", "Vui lòng nhập họ tên đầy đủ."],
    ["Phone Number", "Số điện thoại"],
    ["Password", "Mật khẩu"],
    ["Enter your password", "Nhập mật khẩu"],
    ["At least 6 characters", "Ít nhất 6 ký tự"],
    ["Forgot password?", "Quên mật khẩu?"],
    ["Please enter your password.", "Vui lòng nhập mật khẩu."],
    ["Password must be at least 6 characters.", "Mật khẩu phải có ít nhất 6 ký tự."],
    ["Password reset email sent. Check your inbox.", "Đã gửi email đặt lại mật khẩu. Vui lòng kiểm tra hộp thư."],
    ["Demo accounts (Firebase Auth)", "Tài khoản mẫu (Firebase Auth)"],
    ["Continue with Google", "Tiếp tục với Google"],
    ["Room Rack & Floor Map", "Sơ đồ Phòng & Lịch trống"],
    ["Calendar (Room Rack)", "Lịch phòng (Room Rack)"],
    ["Floor Map", "Sơ đồ tầng"],
    ["Arrivals Today", "Khách đến hôm nay"],
    ["Departures Today", "Khách đi hôm nay"],
    ["In-House", "Đang lưu trú"],
    ["Available Rooms", "Phòng trống"],
    ["Occupancy", "Công suất"],
    ["7 Days", "7 ngày"],
    ["14 Days", "14 ngày"],
    ["Prev", "Trước"],
    ["Today", "Hôm nay"],
    ["Next", "Sau"],
    ["All Room Types", "Tất cả hạng phòng"],
    ["All Floors", "Tất cả tầng"],
    ["All Statuses", "Tất cả trạng thái"],
    ["Room # or guest...", "Số phòng hoặc tên khách..."],
    ["New Walk-In Booking", "Tạo đặt phòng vãng lai"],
    ["Open Active Stay", "Mở hồ sơ lưu trú"],
    ["Quick Room Status", "Cập nhật trạng thái phòng"],
    ["No physical rooms match the current filters.", "Không có phòng phù hợp bộ lọc."],
    ["Multi-day room availability calendar and interactive floor layout.", "Lịch tình trạng phòng nhiều ngày và sơ đồ tầng trực quan."],
  ];

  const enToVi = new Map(pairs);
  const viToEn = new Map();
  pairs.forEach(([english, vietnamese]) => {
    if (!viToEn.has(vietnamese)) viToEn.set(vietnamese, english);
  });
  const textStates = new WeakMap();
  const attributeStates = new WeakMap();
  const textAttributes = ["alt", "aria-label", "placeholder", "title"];
  let language = localStorage.getItem(STORAGE_KEY) === "en" ? "en" : "vi";

  function translateText(value) {
    const text = String(value);
    const dictionary = language === "en" ? viToEn : enToVi;
    if (dictionary.has(text)) return dictionary.get(text);

    if (language === "en") {
      const addAction = text.match(/^\+\s+(.+)$/);
      if (addAction) {
        const translatedAction = translateText(addAction[1]);
        if (translatedAction !== addAction[1]) return `+ ${translatedAction}`;
      }
      const maximumGuests = text.match(/^Tối đa (\d+) người lớn, (\d+) trẻ em$/);
      if (maximumGuests) return `Up to ${maximumGuests[1]} adults, ${maximumGuests[2]} children`;
      const checkTimes = text.match(/^Nhận phòng (.+) · Trả phòng (.+)$/);
      if (checkTimes) return `Check-in ${checkTimes[1]} · Check-out ${checkTimes[2]}`;
      const bookingHeld = text.match(/^Booking (.+) held for 15 minutes!$/);
      if (bookingHeld) return `Booking ${bookingHeld[1]} is held for 15 minutes!`;
      const bookingCancelled = text.match(/^Booking (.+) cancelled\.$/);
      if (bookingCancelled) return `Booking ${bookingCancelled[1]} cancelled.`;
      const hotelCount = text.match(/^(\d+) khách sạn phù hợp tại (.+)$/);
      if (hotelCount) return `${hotelCount[1]} hotels found in ${hotelCount[2]}`;
      const noRooms = text.match(/^Chưa tìm thấy phòng tại "(.+)" trong ngày (.+) – (.+)\.$/);
      if (noRooms) return `No rooms available in "${noRooms[1]}" for ${noRooms[2]} - ${noRooms[3]}.`;
      const exploreDestination = text.match(/^Khám phá (.+)$/);
      if (exploreDestination) return `Explore ${exploreDestination[1]}`;
      const exampleDestination = text.match(/^Ví dụ: (.+)$/);
      if (exampleDestination) return `e.g. ${exampleDestination[1]}`;
      const starRating = text.match(/^(\d+) sao$/);
      if (starRating) return `${starRating[1]} stars`;
      const fullPayment = text.match(/^Thanh toán toàn bộ \((.+)\)$/);
      if (fullPayment) return `Full payment (${fullPayment[1]})`;
      const balancePayment = text.match(/^Thanh toán số dư \((.+)\)$/);
      if (balancePayment) return `Pay balance (${balancePayment[1]})`;
      const paymentConfirmation = text.match(/^Xác nhận và thanh toán (.+)$/);
      if (paymentConfirmation) return `Confirm and pay ${paymentConfirmation[1]}`;
      const rateSummary = text.match(/^(\d+) đêm: Tiền phòng (.+) \+ phí dịch vụ (.+) \+ VAT (.+)$/);
      if (rateSummary) return `${rateSummary[1]} nights: Room charges ${rateSummary[2]} + service fee ${rateSummary[3]} + VAT ${rateSummary[4]}`;
      return text.replace(/(\d{1,3}(?:\.\d{3})+) VND/g, (amount) => amount.replace(/\./g, ","));
    }

    const addAction = text.match(/^\+\s+(.+)$/);
    if (addAction) {
      const translatedAction = translateText(addAction[1]);
      if (translatedAction !== addAction[1]) return `+ ${translatedAction}`;
    }
    const maximumGuests = text.match(/^Up to (\d+) adults, (\d+) children$/);
    if (maximumGuests) return `Tối đa ${maximumGuests[1]} người lớn, ${maximumGuests[2]} trẻ em`;
    const checkTimes = text.match(/^Check-in (.+) · Check-out (.+)$/);
    if (checkTimes) return `Nhận phòng ${checkTimes[1]} · Trả phòng ${checkTimes[2]}`;
    const bookingHeld = text.match(/^Booking (.+) is held for 15 minutes!$/);
    if (bookingHeld) return `Đặt phòng ${bookingHeld[1]} được giữ trong 15 phút!`;
    const bookingCancelled = text.match(/^Booking (.+) cancelled\.$/);
    if (bookingCancelled) return `Đặt phòng ${bookingCancelled[1]} đã được hủy.`;
    const paymentConfirmation = text.match(/^Confirm and pay (.+)$/);
    if (paymentConfirmation) return `Xác nhận và thanh toán ${paymentConfirmation[1]}`;
    const englishHotelCount = text.match(/^(\d+) hotel(?:s)? found in (.+)$/);
    if (englishHotelCount) return `${englishHotelCount[1]} khách sạn phù hợp tại ${englishHotelCount[2]}`;
    const exploreDestination = text.match(/^Explore (.+)$/);
    if (exploreDestination) return `Khám phá ${exploreDestination[1]}`;
    const exampleDestination = text.match(/^e\.g\. (.+)$/);
    if (exampleDestination) return `Ví dụ: ${exampleDestination[1]}`;
    const starRating = text.match(/^(\d+) stars$/);
    if (starRating) return `${starRating[1]} sao`;
    return text.replace(/(\d{1,3}(?:,\d{3})+) VND/g, (amount) => amount.replace(/,/g, "."));
  }

  function translateTextNode(node) {
    if (node.parentElement && node.parentElement.closest("pre, code, script, style")) return;
    let state = textStates.get(node);
    if (!state || node.nodeValue !== state.translated) {
      state = { original: node.nodeValue, translated: node.nodeValue };
    }
    const translated = translateText(state.original);
    state.translated = translated;
    textStates.set(node, state);
    if (node.nodeValue !== translated) node.nodeValue = translated;
  }

  function translateAttributes(node) {
    let states = attributeStates.get(node);
    if (!states) {
      states = new Map();
      attributeStates.set(node, states);
    }
    textAttributes.forEach((name) => {
      if (!node.hasAttribute(name)) return;
      const current = node.getAttribute(name);
      let state = states.get(name);
      if (!state || current !== state.translated) state = { original: current, translated: current };
      const translated = translateText(state.original);
      state.translated = translated;
      states.set(name, state);
      if (current !== translated) node.setAttribute(name, translated);
    });
  }

  function translateNode(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      translateTextNode(node);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE && node.nodeType !== Node.DOCUMENT_NODE) return;
    if (node.nodeType === Node.ELEMENT_NODE) {
      if (["PRE", "CODE", "SCRIPT", "STYLE"].includes(node.tagName)) return;
      translateAttributes(node);
    }
    node.childNodes.forEach(translateNode);
  }

  function renderLanguageSwitch() {
    document.documentElement.lang = language;
    document.title = translateText("luma — Khám phá kỳ nghỉ của bạn");
    document.querySelectorAll("[data-language]").forEach((button) => {
      const active = button.dataset.language === language;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }

  function setLanguage(nextLanguage) {
    if (nextLanguage !== "en" && nextLanguage !== "vi") return;
    language = nextLanguage;
    localStorage.setItem(STORAGE_KEY, language);
    renderLanguageSwitch();
    translateNode(document.body);
  }

  const observer = new MutationObserver((mutations) => {
    mutations.forEach((mutation) => {
      if (mutation.type === "characterData") translateTextNode(mutation.target);
      if (mutation.type === "attributes") translateAttributes(mutation.target);
      mutation.addedNodes.forEach(translateNode);
    });
  });

  renderLanguageSwitch();
  translateNode(document.body);
  observer.observe(document.body, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: textAttributes,
  });

  window.StayI18n = {
    getLanguage: () => language,
    setLanguage,
    translateText,
    translateNode,
  };
})();
