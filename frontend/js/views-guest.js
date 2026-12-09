(function () {
  const {
    state,
    el,
    setChildren,
    badge,
    formatVnd,
    isoDateOffset,
    formatDateTime,
    hotelCoverSvg,
    resolveHotelImageUrl,
    hotelPrimaryImage,
    showToast,
    apiRequest,
    openModal,
    closeModal,
    openDrawer,
    saveSession,
  } = window.StayApp;

  const searchState = {
    city: "Ho Chi Minh",
    checkIn: isoDateOffset(1),
    checkOut: isoDateOffset(3),
    roomsCount: 1,
    numAdults: 2,
    numChildren: 0,
    isAccessible: false,
    hasWorkspace: false,
    results: null,
  };

  let tripsFilter = "ALL";

  function openHotelGalleryModal(hotel, startIndex = 0) {
    const urls = Array.isArray(hotel?.image_urls) && hotel.image_urls.length
      ? hotel.image_urls.map((u) => resolveHotelImageUrl(u))
      : [hotelPrimaryImage(hotel)];
    let currentIndex = Math.max(0, Math.min(startIndex, urls.length - 1));

    const mainImg = el("img", { className: "gallery-modal-main", src: urls[currentIndex], alt: hotel.name });
    const counterBadge = el("span", { className: "muted", text: `${currentIndex + 1} / ${urls.length}` });
    const prevBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "← Trước" });
    const nextBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Tiếp →" });
    const thumbButtons = urls.map((src, idx) =>
      el(
        "button",
        {
          type: "button",
          className: `gallery-modal-thumb-btn${idx === currentIndex ? " active" : ""}`,
          onClick: () => setSlide(idx),
        },
        el("img", { className: "gallery-modal-thumb", src, alt: `${hotel.name} ${idx + 1}` })
      )
    );

    function setSlide(idx) {
      currentIndex = (idx + urls.length) % urls.length;
      mainImg.src = urls[currentIndex];
      counterBadge.textContent = `${currentIndex + 1} / ${urls.length}`;
      thumbButtons.forEach((btn, i) => btn.classList.toggle("active", i === currentIndex));
    }

    prevBtn.onclick = () => setSlide(currentIndex - 1);
    nextBtn.onclick = () => setSlide(currentIndex + 1);

    openModal(
      `${hotel.name} — Thư viện ảnh`,
      el(
        "div",
        { className: "gallery-modal-body" },
        mainImg,
        urls.length > 1
          ? el("div", { className: "row-between", style: "margin-top:10px" }, prevBtn, counterBadge, nextBtn)
          : null,
        urls.length > 1 ? el("div", { className: "gallery-modal-thumbs" }, thumbButtons) : null
      ),
      { wide: true }
    );
  }

  function hotelStarRating(rating) {
    const stars = Number(rating);
    if (!Number.isInteger(stars) || stars < 1 || stars > 5) return null;
    return el("span", {
      className: "hotel-star-rating",
      role: "img",
      "aria-label": `${stars} sao`,
      title: `${stars} sao`,
      text: "★".repeat(stars),
    });
  }

  function openPaymentModal(booking, onDone, stayInfo) {
    const remaining = Math.max(0, Number(booking.total_amount) - Number(booking.paid_amount));
    if (remaining <= 0) {
      showToast("Đơn đặt phòng đã được thanh toán đầy đủ.", "info");
      return;
    }
    const stageSelect = el(
      "select",
      {},
      booking.paid_amount === 0
        ? [
            el("option", { value: "FULL", text: `Thanh toán toàn bộ (${formatVnd(remaining)})` }),
            el("option", { value: "DEPOSIT", text: "Thanh toán một phần" }),
          ]
        : el("option", { value: "BALANCE", text: `Thanh toán số dư (${formatVnd(remaining)})` })
    );
    const paymentStageLabel = () => {
      if (stageSelect.value === "DEPOSIT") return "MỘT PHẦN";
      if (stageSelect.value === "BALANCE") return "SỐ DƯ CÒN LẠI";
      return "TOÀN PHẦN";
    };
    const depositAmountInput = el("input", {
      type: "number",
      min: 1,
      max: remaining,
      value: Math.round(remaining * 0.5),
    });
    const depositField = el(
      "div",
      { className: "field payment-deposit-field", hidden: true },
      el("label", { text: "Số tiền muốn thanh toán (VND)" }),
      depositAmountInput
    );
    stageSelect.addEventListener("change", () => {
      depositField.hidden = stageSelect.value !== "DEPOSIT";
    });

    const allowCash = state.user?.role && state.user.role !== "CUSTOMER";
    const gatewaySelect = el(
      "select",
      { className: "payment-gateway-state", "aria-hidden": "true", tabindex: "-1" },
      el("option", { value: "VNPAY", text: "VNPay" }),
      el("option", { value: "MOMO", text: "MoMo" }),
      allowCash ? el("option", { value: "CASH", text: "Tiền mặt tại khách sạn" }) : null
    );
    const stepContainer = el("div");
    const initBtn = el("button", { type: "button", className: "btn btn-primary payment-submit", text: "Thanh toán qua VNPay" });
    const gatewayMethods = [
      { value: "VNPAY", name: "VNPay", mark: "VNPAY", description: "Thẻ ATM nội địa, tài khoản ngân hàng hoặc quét QR", className: "vnpay" },
      { value: "MOMO", name: "MoMo", mark: "M", description: "Thanh toán bằng ví MoMo hoặc ứng dụng ngân hàng", className: "momo" },
      ...(allowCash
        ? [{ value: "CASH", name: "Tiền mặt", mark: "₫", description: "Thanh toán tại quầy lễ tân của khách sạn", className: "cash" }]
        : []),
    ];
    const paymentMethods = el("div", {
      className: "payment-method-list",
      role: "radiogroup",
      "aria-label": "Phương thức thanh toán",
    });
    const methodCards = gatewayMethods.map((method, index) => {
      const radio = el("input", {
        type: "radio",
        name: "checkout-payment-method",
        value: method.value,
        checked: index === 0,
      });
      const card = el(
        "label",
        { className: `payment-method-card ${method.className}${index === 0 ? " selected" : ""}` },
        radio,
        el("span", { className: `payment-method-mark ${method.className}`, text: method.mark }),
        el("span", { className: "payment-method-copy" },
          el("strong", { text: method.name }),
          el("span", { className: "muted", text: method.description })
        )
      );
      radio.addEventListener("change", () => {
        if (!radio.checked) return;
        gatewaySelect.value = method.value;
        methodCards.forEach((item) => item.classList.toggle("selected", item === card));
        initBtn.textContent = method.value === "CASH" ? "Xác nhận thanh toán tại khách sạn" : `Thanh toán qua ${method.name}`;
      });
      return card;
    });
    paymentMethods.replaceChildren(...methodCards);

    initBtn.onclick = async () => {
      initBtn.disabled = true;
      try {
        const payload = {
          booking_id: booking.booking_id,
          payment_stage: stageSelect.value,
          gateway: gatewaySelect.value,
        };
        if (stageSelect.value === "DEPOSIT") {
          payload.amount = Number(depositAmountInput.value);
        }

        if (gatewaySelect.value === "VNPAY") {
          const vnpRes = await apiRequest("POST", "/api/v1/payments/vnpay/create-payment-url", {
            body: {
              order_id: booking.booking_id,
              booking_id: booking.booking_id,
              payment_stage: stageSelect.value,
              amount: stageSelect.value === "DEPOSIT" ? Number(depositAmountInput.value) : remaining,
            },
          });
          showToast("Đang chuyển hướng sang cổng thanh toán VNPay Sandbox...", "info");
          window.location.href = vnpRes.payment_url;
          return;
        }

        const payment = await apiRequest("POST", "/api/v1/payments/init", { body: payload });

        if (payment.status === "PAID") {
          showToast("Thanh toán hoàn tất, đơn đặt phòng đã được cập nhật.", "success");
          closeModal();
          if (typeof onDone === "function") onDone();
          return;
        }

        const mockTxnId = `${payment.gateway}-${payment.payment_id.replace(/-/g, "").slice(0, 10)}`;
        const confirmBtn = el("button", {
          type: "button",
          className: "btn btn-success btn-lg",
          text: `Xác nhận và thanh toán ${formatVnd(payment.amount)}`,
        });
        confirmBtn.onclick = async () => {
          confirmBtn.disabled = true;
          try {
            await apiRequest("POST", "/api/v1/payments/webhook", {
              body: {
                payment_id: payment.payment_id,
                gateway_txn_id: mockTxnId,
                amount: payment.amount,
                status: "SUCCESS",
              },
              headers: { "X-Webhook-Signature": payment.dev_webhook_signature },
            });
            showToast("Thanh toán hoàn tất, đơn đặt phòng đã được cập nhật.", "success");
            closeModal();
            if (typeof onDone === "function") onDone();
          } finally {
            confirmBtn.disabled = false;
          }
        };

        stepContainer.replaceChildren(
          el(
            "div",
            { className: "summary-box payment-session-ready" },
            el("div", { className: "row-between" }, el("strong", { text: "Phiên thanh toán đã sẵn sàng" }), badge(payment.gateway, "info")),
            el("p", { className: "muted", text: `Số tiền cần thanh toán: ${formatVnd(payment.amount)}` }),
            payment.payment_url
              ? el("p", { className: "muted", text: `Mã giao dịch: ${payment.payment_id}` })
              : el("p", { className: "muted", text: "Xác nhận đã thu tiền mặt để hoàn tất." })
          ),
          el("div", { className: "modal-actions" }, confirmBtn)
        );
      } finally {
        initBtn.disabled = false;
      }
    };

    const hotelName = stayInfo?.hotelName || `Đơn ${booking.booking_code}`;
    const bookingDates = `${stayInfo?.checkIn || booking.check_in_date || ""} – ${stayInfo?.checkOut || booking.check_out_date || ""}`;
    const paymentDetails = el(
      "div",
      { className: "payment-checkout" },
      el(
        "section",
        { className: "payment-main" },
        el("div", { className: "checkout-progress" },
          el("span", { className: "checkout-progress-done", text: "01 Chọn phòng" }),
          el("span", { text: "→" }),
          el("span", { className: "checkout-progress-done", text: "02 Thông tin" }),
          el("span", { text: "→" }),
          el("strong", { text: "03 Thanh toán" })
        ),
        el("h2", { className: "payment-page-title", text: "Thanh toán an toàn, kỳ nghỉ sẵn sàng." }),
        el(
          "section",
          { className: "payment-method-panel" },
          el("div", { className: "payment-section-heading" },
            el("strong", { text: "Chọn phương thức thanh toán" }),
            el("span", { className: "muted", text: "Tiền tệ: Việt Nam Đồng (VND)" })
          ),
          paymentMethods,
          gatewaySelect,
          el("div", { className: "payment-stage-row" },
            el("div", { className: "field" }, el("label", { text: "Hình thức thanh toán" }), stageSelect),
            depositField
          ),
          el("p", { className: "payment-note", text: "Mức giá đã bao gồm tiền phòng, phí dịch vụ và VAT." })
        ),
        el(
          "section",
          { className: "payment-next-panel" },
          el("strong", { text: "Điều gì xảy ra tiếp theo?" }),
          el("ol", {},
            el("li", { text: "Tạo phiên thanh toán cho đơn đặt phòng." }),
            el("li", { text: "Xác nhận giao dịch để hoàn tất đặt phòng." }),
            el("li", { text: "Đơn đặt phòng đã thanh toán sẽ xuất hiện trong Chuyến đi." })
          )
        )
      ),
      el(
        "aside",
        { className: "payment-order-panel" },
        el("div", { className: "payment-order-title" },
          el("strong", { text: `Đơn #${booking.booking_code}` }),
          badge(booking.status, "info")
        ),
        el("strong", { className: "payment-hotel-name", text: hotelName }),
        bookingDates ? el("div", { className: "muted", text: `${bookingDates}${stayInfo?.roomsCount ? ` · ${stayInfo.roomsCount} phòng` : ""}` }) : null,
        stayInfo?.roomName ? el("div", { className: "muted payment-room-name", text: stayInfo.roomName }) : null,
        el("div", { className: "payment-price-list" },
          el("div", { className: "payment-price-row" }, el("span", { text: "Tiền phòng" }), el("span", { text: formatVnd(booking.room_subtotal) })),
          el("div", { className: "payment-price-row" }, el("span", { text: "Phí dịch vụ" }), el("span", { text: formatVnd(booking.service_charge) })),
          el("div", { className: "payment-price-row" }, el("span", { text: "VAT" }), el("span", { text: formatVnd(booking.vat_amount) }))
        ),
        el("div", { className: "payment-total-label", text: `THANH TOÁN ${paymentStageLabel()}` }),
        el("strong", { className: "payment-total", text: formatVnd(remaining) }),
        booking.paid_amount > 0 ? el("div", { className: "muted", text: `Đã thanh toán: ${formatVnd(booking.paid_amount)}` }) : null,
        initBtn,
        el("button", { type: "button", className: "link-btn payment-later", text: "Để sau", onClick: closeModal })
      )
    );

    stageSelect.addEventListener("change", () => {
      const totalLabel = paymentDetails.querySelector(".payment-total-label");
      const totalValue = paymentDetails.querySelector(".payment-total");
      if (totalLabel) totalLabel.textContent = `THANH TOÁN ${paymentStageLabel()}`;
      if (totalValue) {
        const amount = stageSelect.value === "DEPOSIT" ? Number(depositAmountInput.value) || 0 : remaining;
        totalValue.textContent = formatVnd(amount);
      }
    });
    depositAmountInput.addEventListener("input", () => {
      if (stageSelect.value === "DEPOSIT") {
        const totalValue = paymentDetails.querySelector(".payment-total");
        if (totalValue) totalValue.textContent = formatVnd(Number(depositAmountInput.value) || 0);
      }
    });
    stepContainer.append(paymentDetails);
    openModal("Thanh toán", stepContainer, { wide: true });
    const modalPanel = document.querySelector("#modal-root .modal-panel");
    if (modalPanel) {
      modalPanel.classList.add("payment-modal-panel");
      const closeButton = modalPanel.querySelector(".modal-head .btn");
      if (closeButton) closeButton.textContent = "Đóng";
    }
  }

  function openBookingModal(hotel, roomType, ratePlan) {
    if (!state.user) {
      window.StayAppShell.openAuthModal(() => openBookingModal(hotel, roomType, ratePlan));
      return;
    }

    const nameInput = el("input", { type: "text", value: state.user.full_name || "" });
    const phoneInput = el("input", { type: "text", value: state.user.phone || "0901234567" });
    const emailInput = el("input", { type: "email", value: state.user.email || "" });
    const reqInput = el("textarea", { rows: 2, placeholder: "Phòng tầng cao, yên tĩnh, nhận phòng muộn..." });
    const vatCheckbox = el("input", { type: "checkbox" });
    const vatBuyerNameIn = el("input", { type: "text", placeholder: "Company Legal Name" });
    const vatTaxCodeIn = el("input", { type: "text", placeholder: "e.g. 0312345678" });
    const vatAddressIn = el("input", { type: "text", placeholder: "Registered company address" });
    const vatEmailIn = el("input", { type: "email", value: state.user.email || "", placeholder: "finance@company.vn" });
    const vatFieldsWrap = el(
      "div",
      { className: "form-grid", style: "margin-top:10px", hidden: true },
      el("div", { className: "field" }, el("label", { text: "Company / Buyer Name" }), vatBuyerNameIn),
      el("div", { className: "field" }, el("label", { text: "Tax Code (MST)" }), vatTaxCodeIn),
      el("div", { className: "field" }, el("label", { text: "Company Address" }), vatAddressIn),
      el("div", { className: "field" }, el("label", { text: "VAT Receiver Email" }), vatEmailIn)
    );
    vatCheckbox.addEventListener("change", () => {
      vatFieldsWrap.hidden = !vatCheckbox.checked;
    });
    const submitBtn = el("button", { type: "button", className: "btn btn-primary", text: "Tiếp tục đặt phòng" });

    submitBtn.onclick = async () => {
      if (!nameInput.value.trim() || !phoneInput.value.trim()) {
        showToast("Vui lòng nhập họ tên và số điện thoại.", "error");
        return;
      }
      let vatInfo = null;
      if (vatCheckbox.checked) {
        if (!vatBuyerNameIn.value.trim() || !vatTaxCodeIn.value.trim() || !vatAddressIn.value.trim() || !vatEmailIn.value.trim()) {
          showToast("Vui lòng nhập đầy đủ thông tin xuất hóa đơn VAT.", "error");
          return;
        }
        vatInfo = {
          buyer_name: vatBuyerNameIn.value.trim(),
          buyer_tax_code: vatTaxCodeIn.value.trim(),
          buyer_address: vatAddressIn.value.trim(),
          receiver_email: vatEmailIn.value.trim(),
        };
      }
      submitBtn.disabled = true;
      try {
        const idemKey = crypto.randomUUID ? crypto.randomUUID() : `bk-${Date.now()}`;
        const booking = await apiRequest("POST", "/api/v1/bookings", {
          body: {
            hotel_id: hotel.hotel_id,
            check_in_date: searchState.checkIn,
            check_out_date: searchState.checkOut,
            primary_guest_name: nameInput.value.trim(),
            primary_guest_phone: phoneInput.value.trim(),
            primary_guest_email: emailInput.value.trim() || null,
            special_requests: reqInput.value.trim() || null,
            require_vat_invoice: vatCheckbox.checked,
            vat_info: vatInfo,
            idempotency_key: idemKey,
            items: [
              {
                room_type_id: roomType.room_type_id,
                rate_plan_id: ratePlan.rate_plan_id,
                rooms_count: Number(searchState.roomsCount),
                num_adults: Number(searchState.numAdults),
                num_children: Number(searchState.numChildren),
              },
            ],
          },
          headers: { "Idempotency-Key": idemKey },
        });
        showToast(`Booking ${booking.booking_code} held for 15 minutes!`, "success");
        openPaymentModal(
          booking,
          () => {
            window.StayAppShell.navigate("trips");
          },
          {
            hotelName: hotel.name,
            checkIn: searchState.checkIn,
            checkOut: searchState.checkOut,
            roomName: roomType.name,
            roomsCount: Number(searchState.roomsCount),
          }
        );
      } finally {
        submitBtn.disabled = false;
      }
    };

    const content = el(
      "div",
      { className: "booking-layout" },
      el(
        "section",
        { className: "booking-form" },
        el("div", { className: "booking-step-title" }, el("span", { text: "01" }), el("strong", { text: "Thông tin người đặt" })),
        el("p", { className: "muted", text: "Thông tin xác nhận đặt phòng sẽ được gửi đến bạn." }),
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Họ và tên" }), nameInput),
          el("div", { className: "field" }, el("label", { text: "Số điện thoại" }), phoneInput),
          el("div", { className: "field" }, el("label", { text: "Email xác nhận" }), emailInput)
        ),
        el("div", { className: "booking-step-title booking-step-secondary" }, el("span", { text: "02" }), el("strong", { text: "Yêu cầu đặc biệt" })),
        el("div", { className: "field" }, el("label", { text: "Ghi chú cho khách sạn (không bắt buộc)" }), reqInput),
        el("label", { className: "check-label booking-vat" }, vatCheckbox, "Tôi cần hóa đơn VAT cho công ty"),
        vatFieldsWrap,
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Quay lại", onClick: closeModal }),
          submitBtn
        )
      ),
      el(
        "aside",
        { className: "booking-summary" },
        el("img", { className: "booking-summary-cover", src: hotelPrimaryImage(hotel), alt: hotel.name }),
        el("div", { className: "booking-summary-body" },
          el("strong", { className: "booking-hotel-name", text: hotel.name }),
          el("div", { className: "muted" },
            hotel.city,
            hotel.star_rating ? el("span", { text: " · " }) : null,
            hotelStarRating(hotel.star_rating)
          ),
          el("div", { className: "booking-summary-dates", text: `${searchState.checkIn} → ${searchState.checkOut} · ${ratePlan.price.nights} đêm` }),
          el("div", { className: "muted", text: `${searchState.roomsCount} phòng · ${searchState.numAdults} người lớn${searchState.numChildren ? ` · ${searchState.numChildren} trẻ em` : ""}` }),
          el("div", { className: "booking-room-name", text: `${roomType.name} · ${ratePlan.name}` }),
          el("div", { className: "booking-price-row" }, el("span", { text: "Tiền phòng" }), el("span", { text: formatVnd(ratePlan.price.room_subtotal) })),
          el("div", { className: "booking-price-row" }, el("span", { text: "Phí dịch vụ" }), el("span", { text: formatVnd(ratePlan.price.service_charge) })),
          el("div", { className: "booking-price-row" }, el("span", { text: "VAT" }), el("span", { text: formatVnd(ratePlan.price.vat_amount) })),
          el("div", { className: "booking-total-row" }, el("strong", { text: "Tổng cộng" }), el("strong", { className: "price-strong", text: formatVnd(ratePlan.price.total_amount) }))
        )
      )
    );
    openModal("Sắp hoàn tất đặt phòng", content, { wide: true });
  }

  function renderHotelResultCard(hotel) {
    const roomNodes = hotel.room_types.map((rt) => {
      const rateNodes = rt.rate_plans.map((rp) => {
        const policyBadge = rp.is_refundable
          ? badge(rp.free_cancel_hours ? `Hủy miễn phí trước ${rp.free_cancel_hours} giờ` : "Có thể hoàn tiền", "success")
          : badge("Không hoàn tiền", "neutral");
        const segBadge = rp.target_segment ? badge(`Ưu đãi ${rp.target_segment}`, "info") : null;

        return el(
          "div",
          { className: "rate-option" },
          el(
            "div",
            {},
            el("div", { className: "row-gap-sm" }, el("strong", { text: rp.name }), policyBadge, segBadge),
            el("div", {
              className: "price-break",
              text: `${rp.price.nights} đêm: Tiền phòng ${formatVnd(rp.price.room_subtotal)} + phí dịch vụ ${formatVnd(rp.price.service_charge)} + VAT ${formatVnd(rp.price.vat_amount)}`,
            })
          ),
          el(
            "div",
            { className: "rate-price-col" },
            el("span", { className: "price-strong", text: formatVnd(rp.price.total_amount) }),
            el("button", {
              type: "button",
              className: "btn btn-primary btn-sm",
              text: "Chọn phòng",
              onClick: () => openBookingModal(hotel, rt, rp),
            })
          )
        );
      });

      return el(
        "div",
        { className: "room-row" },
        el(
          "div",
          { className: "room-row-top" },
          el(
            "div",
            {},
            el("strong", { text: rt.name }),
            el("div", { className: "muted", text: `Tối đa ${rt.max_adults} người lớn, ${rt.max_children} trẻ em` })
          ),
          el(
            "div",
            { className: "row-gap-sm" },
            badge(`Còn ${rt.available_rooms} phòng`, rt.available_rooms <= 2 ? "warning" : "success"),
            rt.is_accessible ? badge("Tiếp cận thuận tiện", "info") : null,
            rt.has_workspace ? badge("Bàn làm việc", "info") : null
          )
        ),
        rateNodes
      );
    });

    const urls = Array.isArray(hotel.image_urls) ? hotel.image_urls.filter(Boolean) : [];
    const coverImg = el("img", {
      className: "hotel-result-cover",
      src: hotelPrimaryImage(hotel),
      alt: hotel.name,
      style: "cursor:pointer",
      title: "Xem thư viện ảnh khách sạn",
      onClick: () => openHotelGalleryModal(hotel, 0),
    });
    const thumbStrip = urls.length > 1
      ? el(
          "div",
          { className: "hotel-photo-strip" },
          urls.slice(0, 4).map((u, idx) =>
            el("img", {
              className: `hotel-photo-thumb${idx === 0 ? " active" : ""}`,
              src: resolveHotelImageUrl(u),
              alt: `${hotel.name} ${idx + 1}`,
              onClick: () => {
                coverImg.src = resolveHotelImageUrl(u);
                Array.from(thumbStrip.children).forEach((node, i) => node.classList.toggle("active", i === idx));
              },
            })
          )
        )
      : null;

    return el(
      "article",
      { className: "hotel-result-card" },
      el(
        "div",
        { className: "hotel-result-head" },
        el(
          "div",
          { className: "hotel-result-cover-box" },
          coverImg,
          thumbStrip
        ),
        el(
          "div",
          { className: "hotel-result-meta" },
          el(
            "div",
            {},
            el(
              "div",
              { className: "row-between" },
              el("h3", { className: "card-title", style: "font-size:1.2rem", text: hotel.name }),
              hotelStarRating(hotel.star_rating)
            ),
            el("div", { className: "muted", text: `${hotel.address ? `${hotel.address}, ` : ""}${hotel.city}` })
          ),
          el("div", { className: "muted", text: `Nhận phòng ${String(hotel.check_in_time).slice(0, 5)} · Trả phòng ${String(hotel.check_out_time).slice(0, 5)}` })
        )
      ),
      el("div", { className: "room-list" }, roomNodes)
    );
  }

  async function renderExploreView(root) {
    const cityInput = el("input", { type: "text", value: searchState.city, placeholder: "Ví dụ: Đà Nẵng" });
    const ciInput = el("input", { type: "date", value: searchState.checkIn });
    const coInput = el("input", { type: "date", value: searchState.checkOut });
    const roomsInput = el("input", { type: "number", min: 1, value: searchState.roomsCount });
    const adultsInput = el("input", { type: "number", min: 1, value: searchState.numAdults });
    const childInput = el("input", { type: "number", min: 0, value: searchState.numChildren });
    const accessCheck = el("input", { type: "checkbox", checked: searchState.isAccessible });
    const workCheck = el("input", { type: "checkbox", checked: searchState.hasWorkspace });

    const resultsContainer = el("div", { className: "container" });

    async function runSearch() {
      searchState.city = cityInput.value.trim();
      searchState.checkIn = ciInput.value;
      searchState.checkOut = coInput.value;
      searchState.roomsCount = Number(roomsInput.value || 1);
      searchState.numAdults = Number(adultsInput.value || 1);
      searchState.numChildren = Number(childInput.value || 0);
      searchState.isAccessible = accessCheck.checked;
      searchState.hasWorkspace = workCheck.checked;

      if (!searchState.city) {
        showToast("Vui lòng nhập điểm đến.", "error");
        return;
      }

      resultsContainer.replaceChildren(el("div", { className: "empty-state", text: "Đang tìm phòng phù hợp..." }));
      const params = new URLSearchParams({
        city: searchState.city,
        check_in_date: searchState.checkIn,
        check_out_date: searchState.checkOut,
        rooms_count: String(searchState.roomsCount),
        num_adults: String(searchState.numAdults),
        num_children: String(searchState.numChildren),
      });
      if (searchState.isAccessible) params.set("is_accessible", "true");
      if (searchState.hasWorkspace) params.set("has_workspace", "true");

      try {
        const hotels = await apiRequest("GET", `/api/v1/search/rooms?${params.toString()}`);
        searchState.results = hotels;
        renderResults();
      } catch (_) {
        resultsContainer.replaceChildren(
          el("div", { className: "empty-state", text: "Chưa thể tải tình trạng phòng. Vui lòng kiểm tra kết nối hoặc ngày lưu trú." })
        );
      }
    }

    async function renderFeatured() {
      resultsContainer.replaceChildren(
        el("div", { className: "row-between explore-section-heading", style: "margin-bottom:14px" },
          el("div", {}, el("span", { className: "section-eyebrow", text: "GỢI Ý CHO BẠN" }), el("h2", { className: "card-title", text: "Khám phá những điểm đến nổi bật" }))
        )
      );
      try {
        const hotels = await apiRequest("GET", "/api/v1/hotels", { silentError: true });
        if (!hotels.length) {
          resultsContainer.appendChild(
            el(
              "div",
              { className: "empty-state" },
              el("strong", { text: "Chưa có khách sạn nào được giới thiệu." }),
              el("p", { className: "muted", text: "Các khách sạn đã được duyệt sẽ xuất hiện tại đây." })
            )
          );
          return;
        }
        const grid = el("div", { className: "hotel-featured-grid" });
        hotels.forEach((h) => {
          const photoCount = Array.isArray(h.image_urls) ? h.image_urls.filter(Boolean).length : 0;
          grid.appendChild(
            el(
              "div",
              { className: "property-card" },
              el(
                "div",
                { className: "property-cover-wrap", onClick: () => openHotelGalleryModal(h, 0), style: "cursor:pointer" },
                el("img", { className: "property-cover", src: hotelPrimaryImage(h), alt: h.name }),
                photoCount > 0 ? el("span", { className: "photo-count-badge", text: `${photoCount} ảnh` }) : null
              ),
              el(
                "div",
                { className: "property-body" },
                el("div", { className: "row-between" }, el("strong", { text: h.name }), hotelStarRating(h.star_rating)),
                el("div", { className: "muted", text: `${h.city}${h.address ? ` - ${h.address}` : ""}` }),
                el("div", { style: "margin-top:auto;padding-top:8px" },
                  el("button", {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    text: `Khám phá ${h.city}`,
                    onClick: () => {
                      cityInput.value = h.city;
                      runSearch();
                    },
                  })
                )
              )
            )
          );
        });
        resultsContainer.appendChild(grid);
      } catch (_) {
        resultsContainer.appendChild(el("div", { className: "empty-state", text: "Nhập điểm đến để tìm phòng phù hợp." }));
      }
    }

    function renderResults() {
      if (searchState.results === null) {
        renderFeatured();
        return;
      }
      if (!searchState.results.length) {
        resultsContainer.replaceChildren(
          el(
            "div",
            { className: "empty-state" },
            el("strong", { text: `Chưa tìm thấy phòng tại "${searchState.city}" trong ngày ${searchState.checkIn} – ${searchState.checkOut}.` }),
            el("p", { className: "muted", text: "Thử đổi điểm đến hoặc thời gian lưu trú nhé." }),
            el("button", {
              type: "button",
              className: "btn btn-secondary btn-sm",
              text: "Xem tất cả khách sạn",
              onClick: () => {
                searchState.results = null;
                renderFeatured();
              },
            })
          )
        );
        return;
      }
      setChildren(
        resultsContainer,
        el(
          "div",
          { className: "row-between", style: "margin-bottom:14px" },
          el("h2", { className: "card-title", text: `${searchState.results.length} khách sạn phù hợp tại ${searchState.city}` }),
          el("button", {
            type: "button",
            className: "btn btn-ghost btn-sm",
            text: "Xóa tìm kiếm",
            onClick: () => {
              searchState.results = null;
              renderFeatured();
            },
          })
        ),
        searchState.results.map(renderHotelResultCard)
      );
    }

    const cityChips = ["Ho Chi Minh", "Ha Noi", "Da Nang", "Phu Quoc"].map((c) =>
      el("button", {
        type: "button",
        className: "chip",
        text: c,
        onClick: () => {
          cityInput.value = c;
          runSearch();
        },
      })
    );

    const hero = el(
      "section",
      { className: "hero" },
      el(
        "div",
        { className: "hero-inner" },
        el("span", { className: "hero-eyebrow", text: "ĐI MỘT CHUYẾN, THỬ THÊM MỘT CHÚT" }),
        el("h1", { text: "Một chốn dừng chân,\nngàn điều đáng nhớ." }),
        el("p", { text: "Tìm nơi phù hợp với bạn, từ kỳ nghỉ ngắn ngày đến chuyến công tác tiếp theo." })
      )
    );

    const dock = el(
      "div",
      { className: "search-dock-wrap" },
      el(
        "form",
        {
          className: "search-dock",
          onSubmit: (e) => {
            e.preventDefault();
            runSearch();
          },
        },
        el(
          "div",
          { className: "search-grid" },
          el("div", { className: "field" }, el("label", { text: "ĐIỂM ĐẾN" }), cityInput),
          el("div", { className: "field" }, el("label", { text: "NHẬN PHÒNG" }), ciInput),
          el("div", { className: "field" }, el("label", { text: "TRẢ PHÒNG" }), coInput),
          el("div", { className: "field" }, el("label", { text: "SỐ PHÒNG" }), roomsInput),
          el("div", { className: "field" }, el("label", { text: "NGƯỜI LỚN" }), adultsInput),
          el("div", { className: "field" }, el("label", { text: "TRẺ EM" }), childInput),
          el("button", { type: "submit", className: "btn btn-primary btn-lg", text: "Tìm phòng →" })
        ),
        el(
          "div",
          { className: "search-extras" },
          el("div", { className: "chip-row" }, el("span", { className: "muted", text: "Điểm đến:" }), cityChips),
          el(
            "div",
            { className: "row-gap-sm" },
            el("label", { className: "check-label" }, accessCheck, "Có hỗ trợ tiếp cận"),
            el("label", { className: "check-label" }, workCheck, "Có bàn làm việc")
          )
        )
      )
    );

    resultsContainer.classList.add("container", "explore-results");
    root.replaceChildren(el("div", { className: "explore-page" }, hero, dock, resultsContainer));
    renderResults();
  }

  function openVatRegisterModal(booking, onDone) {
    const buyerName = el("input", { type: "text", placeholder: "Company Legal Name" });
    const taxCode = el("input", { type: "text", placeholder: "e.g. 0312345678" });
    const buyerAddress = el("input", { type: "text", placeholder: "Registered company address" });
    const emailInput = el("input", { type: "email", value: booking.primary_guest_email || state.user?.email || "" });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Save VAT Request" });

    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("POST", "/api/v1/vat-invoices/register", {
          body: {
            booking_id: booking.booking_id,
            buyer_name: buyerName.value.trim(),
            buyer_tax_code: taxCode.value.trim(),
            buyer_address: buyerAddress.value.trim(),
            receiver_email: emailInput.value.trim(),
          },
        });
        showToast("VAT invoice details registered. Hotel issues it upon check-out.", "success");
        closeModal();
        if (onDone) onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      `Register VAT Invoice — ${booking.booking_code}`,
      el(
        "div",
        {},
        el("p", { className: "muted", text: "Official e-invoices are issued by the hotel after stay check-out completes." }),
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Company / Buyer Name" }), buyerName),
          el("div", { className: "field" }, el("label", { text: "Tax Code (MST)" }), taxCode),
          el("div", { className: "field" }, el("label", { text: "Address" }), buyerAddress),
          el("div", { className: "field" }, el("label", { text: "Receiver Email" }), emailInput)
        ),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      )
    );
  }

  async function openCancelOtpModal(booking, onDone) {
    const previewBox = el("div", { className: "summary-box", style: "margin-bottom:12px", text: "Loading refund preview..." });
    const otpInput = el("input", { type: "text", maxLength: 6, placeholder: "6-digit code" });
    const reasonInput = el("input", { type: "text", placeholder: "Optional cancellation reason" });
    const hintBox = el("div", { className: "summary-box", style: "margin-bottom:12px", text: "Request a verification OTP to confirm cancellation." });
    const reqOtpBtn = el("button", { type: "button", className: "btn btn-secondary", text: "Send OTP" });
    const confirmBtn = el("button", { type: "button", className: "btn btn-danger", text: "Confirm Cancellation", disabled: true });

    let canCancel = true;

    reqOtpBtn.onclick = async () => {
      reqOtpBtn.disabled = true;
      try {
        const res = await apiRequest("POST", `/api/v1/bookings/${booking.booking_id}/otp`, { body: { purpose: "CANCEL" } });
        otpInput.value = res.dev_otp_code;
        confirmBtn.disabled = !canCancel;
        hintBox.textContent = `OTP dispatched (Dev preview code: ${res.dev_otp_code}, expires in ${res.expires_in_seconds}s).`;
        showToast("Verification OTP generated.", "info");
      } finally {
        reqOtpBtn.disabled = false;
      }
    };

    confirmBtn.onclick = async () => {
      confirmBtn.disabled = true;
      try {
        const cancelled = await apiRequest("POST", `/api/v1/bookings/${booking.booking_id}/cancel`, {
          body: { otp_code: otpInput.value.trim(), reason: reasonInput.value.trim() || null },
        });
        const statusPart = cancelled.refund_status ? ` (${cancelled.refund_status})` : "";
        showToast(`Booking ${booking.booking_code} cancelled. Refund: ${formatVnd(cancelled.refunded_amount || 0)}${statusPart}.`, "success");
        closeModal();
        if (onDone) onDone();
      } finally {
        confirmBtn.disabled = !canCancel;
      }
    };

    openModal(
      `Cancel Booking — ${booking.booking_code}`,
      el(
        "div",
        {},
        previewBox,
        hintBox,
        el("div", { style: "margin-bottom:12px" }, reqOtpBtn),
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "6-Digit OTP" }), otpInput),
          el("div", { className: "field" }, el("label", { text: "Reason" }), reasonInput)
        ),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Keep Booking", onClick: closeModal }),
          confirmBtn
        )
      )
    );

    try {
      const preview = await apiRequest("GET", `/api/v1/bookings/${booking.booking_id}/cancel-preview`, { silentError: true });
      canCancel = Boolean(preview.can_cancel);
      if (!canCancel) {
        reqOtpBtn.disabled = true;
        confirmBtn.disabled = true;
      }
      setChildren(
        previewBox,
        el("div", { className: "row-between" }, el("strong", { text: "Refund Preview" }), badge(preview.is_free_cancel ? "Free Cancel" : "Penalty Applies", preview.is_free_cancel ? "success" : "warning")),
        el("div", { className: "muted", style: "margin-top:6px", text: `Total: ${formatVnd(preview.total_amount)} | Paid: ${formatVnd(preview.paid_amount)}` }),
        el("div", { className: "muted", text: `Cancellation Fee (Retained): ${formatVnd(preview.retained_penalty_amount)} | Refund Amount: ${formatVnd(preview.refund_amount)}` }),
        preview.free_cancel_deadline ? el("div", { className: "muted", text: `Free cancellation before: ${formatDateTime(preview.free_cancel_deadline)} (UTC+7)` }) : null,
        preview.block_reason ? el("div", { style: "color:var(--danger);margin-top:6px;font-weight:600", text: preview.block_reason }) : null
      );
    } catch (_) {
      previewBox.textContent = "Could not load cancellation preview.";
    }
  }

  function openModifyBookingModal(booking, onDone) {
    const ciIn = el("input", { type: "date", value: booking.check_in_date });
    const coIn = el("input", { type: "date", value: booking.check_out_date });
    const reqIn = el("textarea", { rows: 2, value: booking.special_requests || "" });
    const infoBox = el("div", { className: "summary-box", style: "margin-bottom:12px", text: `Current Total: ${formatVnd(booking.total_amount)} | Paid: ${formatVnd(booking.paid_amount)}` });
    const saveBtn = el("button", { type: "button", className: "btn btn-primary", text: "Save Modified Dates" });

    saveBtn.onclick = async () => {
      if (!ciIn.value || !coIn.value || coIn.value <= ciIn.value) {
        showToast("Check-out date must be after check-in date.", "error");
        return;
      }
      saveBtn.disabled = true;
      try {
        const itemsPayload = (booking.items || []).map((it) => ({
          room_type_id: it.room_type_id,
          rate_plan_id: it.rate_plan_id,
          rooms_count: Number(it.rooms_count || 1),
          num_adults: Number(it.num_adults || 1),
          num_children: Number(it.num_children || 0),
        }));
        const updated = await apiRequest("PATCH", `/api/v1/bookings/${booking.booking_id}/modify`, {
          body: {
            check_in_date: ciIn.value,
            check_out_date: coIn.value,
            items: itemsPayload,
            special_requests: reqIn.value.trim() || null,
          },
        });
        const diff = Number(updated.price_diff || 0);
        const msg = diff > 0
          ? `Modified! Price increased by ${formatVnd(diff)}.`
          : diff < 0
            ? `Modified! Price decreased by ${formatVnd(Math.abs(diff))}.`
            : "Booking dates updated.";
        showToast(msg, "success");
        closeModal();
        if (onDone) onDone();
      } finally {
        saveBtn.disabled = false;
      }
    };

    openModal(
      `Modify Booking — ${booking.booking_code}`,
      el(
        "div",
        {},
        infoBox,
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "New Check-in" }), ciIn),
          el("div", { className: "field" }, el("label", { text: "New Check-out" }), coIn)
        ),
        el("div", { className: "field", style: "margin-top:10px" }, el("label", { text: "Special Requests" }), reqIn),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          saveBtn
        )
      )
    );
  }

  async function openBookingDetailsModal(booking, hotelMap = {}) {
    const hotel = hotelMap[booking.hotel_id];
    const hotelLabel = hotel ? `${hotel.name} (${hotel.city})` : null;
    const body = el("div", {}, el("p", { className: "muted", text: "Loading payments and VAT details..." }));
    openModal(`Booking Details — ${booking.booking_code}`, body, { wide: true });

    const [payments, vatList, refunds] = await Promise.all([
      apiRequest("GET", `/api/v1/payments/booking/${booking.booking_id}`, { silentError: true }).catch(() => []),
      apiRequest("GET", `/api/v1/vat-invoices/booking/${booking.booking_id}`, { silentError: true }).catch(() => []),
      apiRequest("GET", `/api/v1/refunds/booking/${booking.booking_id}`, { silentError: true }).catch(() => []),
    ]);

    const logRows = (booking.logs || []).map((l) =>
      el(
        "tr",
        {},
        el("td", { text: formatDateTime(l.created_at) }),
        el("td", {}, badge(l.new_status)),
        el("td", { text: l.reason || "-" })
      )
    );

    const payRows = payments.map((p) =>
      el(
        "tr",
        {},
        el("td", { text: p.payment_stage }),
        el("td", { text: p.gateway }),
        el("td", { text: formatVnd(p.amount) }),
        el("td", {}, badge(p.status))
      )
    );

    const refundRows = refunds.map((r) =>
      el(
        "tr",
        {},
        el("td", { text: formatVnd(r.refund_amount) }),
        el("td", { text: r.gateway_refund_id || "-" }),
        el("td", {}, badge(r.status)),
        el("td", { text: r.last_error || r.reason || "-" })
      )
    );

    const vatSection = vatList.length
      ? vatList.map((v) =>
          el("div", { className: "summary-box", style: "margin-top:8px" },
            el("div", { className: "row-between" }, el("strong", { text: `${v.buyer_name} (${v.buyer_tax_code})` }), badge(v.status)),
            el("div", { className: "muted", text: `Total: ${formatVnd(v.total_amount)} | Email: ${v.receiver_email}` })
          )
        )
      : el("p", { className: "muted", text: "No VAT invoice registered yet." });

    setChildren(
      body,
      el(
        "div",
        { className: "summary-box", style: "margin-bottom:14px" },
        el("div", { className: "row-between" }, el("strong", { text: `${booking.primary_guest_name} (${booking.primary_guest_phone})` }), badge(booking.status)),
        hotelLabel ? el("div", { style: "margin-top:4px;font-weight:600", text: hotelLabel }) : null,
        el("div", { className: "muted", text: `Stay: ${booking.check_in_date} -> ${booking.check_out_date} | Subtotal: ${formatVnd(booking.room_subtotal)} | Service: ${formatVnd(booking.service_charge)} | VAT: ${formatVnd(booking.vat_amount)}` })
      ),
      el("h4", { text: "Payments", style: "margin:10px 0 6px" }),
      payRows.length
        ? el("div", { className: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Stage" }), el("th", { text: "Gateway" }), el("th", { text: "Amount" }), el("th", { text: "Status" }))), el("tbody", {}, payRows)))
        : el("p", { className: "muted", text: "No payment attempts yet." }),
      refundRows.length
        ? el("div", {},
            el("h4", { text: "Refunds", style: "margin:14px 0 6px" }),
            el("div", { className: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Amount" }), el("th", { text: "Gateway Ref" }), el("th", { text: "Status" }), el("th", { text: "Note" }))), el("tbody", {}, refundRows)))
          )
        : null,
      el("h4", { text: "VAT Invoice", style: "margin:14px 0 6px" }),
      vatSection,
      el("h4", { text: "Status Timeline", style: "margin:14px 0 6px" }),
      el("div", { className: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Time" }), el("th", { text: "Status" }), el("th", { text: "Note" }))), el("tbody", {}, logRows)))
    );
  }

  async function renderTripsView(root) {
    const container = el("div", { className: "container" });
    root.replaceChildren(container);

    if (!state.user) {
      container.appendChild(
        el(
          "div",
          { className: "empty-state" },
          el("h2", { text: "Sign in to view your reservations" }),
          el("p", { className: "muted", text: "Access upcoming stays, complete pending payments, request VAT invoices, or manage cancellations." }),
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "Sign In",
            onClick: () => window.StayAppShell.openAuthModal(() => renderTripsView(root)),
          })
        )
      );
      return;
    }

    container.appendChild(
      el(
        "div",
        { className: "page-header" },
        el("div", {}, el("h1", { className: "page-title", text: "My Trips & Reservations" }), el("p", { className: "page-subtitle", text: "Track payment progress, VAT invoices, and booking status." })),
        el("button", { type: "button", className: "btn btn-secondary", text: "Refresh", onClick: () => renderTripsView(root) })
      )
    );

    const filterBar = el("div", { className: "chip-row", style: "margin-bottom:16px" });
    const listWrap = el("div");
    container.append(filterBar, listWrap);

    let bookings = [];
    const hotelMap = {};
    try {
      const [fetchedBookings, publicHotels] = await Promise.all([
        apiRequest("GET", "/api/v1/bookings/me"),
        apiRequest("GET", "/api/v1/hotels", { silentError: true }).catch(() => []),
      ]);
      bookings = fetchedBookings;
      publicHotels.forEach((h) => {
        hotelMap[h.hotel_id] = h;
      });
    } catch (_) {
      listWrap.appendChild(el("div", { className: "empty-state", text: "Unable to load bookings." }));
      return;
    }

    function paintList() {
      const filters = [
        ["ALL", "All"],
        ["PENDING_PAYMENT", "Pending Payment"],
        ["CONFIRMED", "Confirmed"],
        ["COMPLETED", "Completed"],
        ["CANCELLED", "Cancelled"],
      ];
      setChildren(
        filterBar,
        filters.map(([key, label]) =>
          el("button", {
            type: "button",
            className: `chip ${tripsFilter === key ? "active" : ""}`,
            text: label,
            onClick: () => {
              tripsFilter = key;
              paintList();
            },
          })
        )
      );

      const shown = tripsFilter === "ALL" ? bookings : bookings.filter((b) => b.status === tripsFilter);
      if (!shown.length) {
        listWrap.replaceChildren(
          el(
            "div",
            { className: "empty-state" },
            el("strong", { text: "No reservations match this filter." }),
            el("p", { className: "muted", text: "Explore hotels to create your next stay." }),
            el("button", {
              type: "button",
              className: "btn btn-primary btn-sm",
              text: "Browse Hotels",
              onClick: () => window.StayAppShell.navigate("explore"),
            })
          )
        );
        return;
      }

      setChildren(
        listWrap,
        shown.map((b) => {
          const pct = b.total_amount > 0 ? Math.min(100, Math.round((b.paid_amount / b.total_amount) * 100)) : 100;
          const canPay = ["PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"].includes(b.status) && b.paid_amount < b.total_amount;
          const canModify = ["PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"].includes(b.status);
          const canCancel = ["PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"].includes(b.status);
          const hotel = hotelMap[b.hotel_id];
          const hotelLabel = hotel ? `${hotel.name} · ${hotel.city}` : null;
          const totalRooms = (b.items || []).reduce((acc, item) => acc + Number(item.rooms_count || 0), 0);

          return el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "row-between", style: "margin-bottom:10px" },
              el("div", { className: "row-gap-sm" }, el("strong", { style: "font-size:1.05rem", text: b.booking_code }), badge(b.status), badge(b.source, "neutral")),
              el("strong", { className: "price-strong", text: formatVnd(b.total_amount) })
            ),
            hotelLabel ? el("div", { style: "margin-bottom:6px;font-weight:600", text: hotelLabel }) : null,
            el(
              "div",
              { className: "grid-2" },
              el(
                "div",
                {},
                el("div", { className: "muted", text: `Dates: ${b.check_in_date} -> ${b.check_out_date}${totalRooms ? ` (${totalRooms} room${totalRooms > 1 ? "s" : ""})` : ""}` }),
                el("div", { className: "muted", text: `Guest: ${b.primary_guest_name} (${b.primary_guest_phone})` })
              ),
              el(
                "div",
                {},
                el("div", { className: "row-between muted" }, el("span", { text: `Paid: ${formatVnd(b.paid_amount)}` }), el("span", { text: `${pct}%` })),
                el("div", { className: "progress-track" }, el("div", { className: "progress-fill", style: `width:${pct}%` }))
              )
            ),
            el(
              "div",
              { className: "row-gap-sm", style: "margin-top:14px" },
              canPay
                ? el("button", {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    text: b.paid_amount > 0 ? "Pay Remaining Balance" : "Pay Now",
                    onClick: () => openPaymentModal(b, () => renderTripsView(root), { hotelName: hotel ? hotel.name : undefined, roomsCount: totalRooms || undefined }),
                  })
                : null,
              canModify
                ? el("button", {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    text: "Modify Dates",
                    onClick: () => openModifyBookingModal(b, () => renderTripsView(root)),
                  })
                : null,
              el("button", {
                type: "button",
                className: "btn btn-secondary btn-sm",
                text: "VAT Invoice",
                onClick: () => openVatRegisterModal(b, () => renderTripsView(root)),
              }),
              el("button", {
                type: "button",
                className: "btn btn-secondary btn-sm",
                text: "Details & History",
                onClick: () => openBookingDetailsModal(b, hotelMap),
              }),
              canCancel
                ? el("button", {
                    type: "button",
                    className: "btn btn-ghost btn-sm",
                    style: "color:var(--danger)",
                    text: "Cancel Booking",
                    onClick: () => openCancelOtpModal(b, () => renderTripsView(root)),
                  })
                : null
            )
          );
        })
      );
    }

    paintList();
  }

  function openProfileModal(onUpdated) {
    if (!state.user) return;
    const u = state.user;
    const nameInput = el("input", { type: "text", value: u.full_name || "" });
    const phoneInput = el("input", { type: "text", value: u.phone || "" });
    const dobInput = el("input", { type: "date", value: u.date_of_birth || "" });
    const segSelect = el(
      "select",
      {},
      el("option", { value: "", text: "Standard (None)" }),
      el("option", { value: "STUDENT", text: "Student (.edu eligible)" }),
      el("option", { value: "BUSINESS", text: "Business Traveler" }),
      el("option", { value: "SENIOR", text: "Senior (Age 60+)" })
    );
    segSelect.value = u.customer_segment || "";

    const saveBtn = el("button", { type: "button", className: "btn btn-primary", text: "Save Profile" });
    saveBtn.onclick = async () => {
      saveBtn.disabled = true;
      try {
        const updated = await apiRequest("PATCH", "/api/v1/users/me", {
          body: {
            full_name: nameInput.value.trim() || null,
            phone: phoneInput.value.trim() || null,
            date_of_birth: dobInput.value || null,
            customer_segment: segSelect.value || null,
          },
        });
        saveSession(state.token, updated);
        showToast("Profile updated.", "success");
        closeModal();
        if (onUpdated) onUpdated();
      } finally {
        saveBtn.disabled = false;
      }
    };

    const eduEmailIn = el("input", { type: "email", value: u.email || "", placeholder: "student@university.edu.vn" });
    const studentIdIn = el("input", { type: "text", placeholder: "Student ID (optional for .edu)" });
    const schoolNameIn = el("input", { type: "text", placeholder: "University name" });
    const stuOtpIn = el("input", { type: "text", maxLength: 6, placeholder: "6-digit OTP" });
    const stuMsg = el("div", { className: "muted", style: "margin-top:6px" });
    let pendingVerifyReqId = null;

    const reqStuBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Request Student Verification" });
    const confirmStuBtn = el("button", { type: "button", className: "btn btn-success btn-sm", text: "Confirm Student OTP", disabled: true });

    reqStuBtn.onclick = async () => {
      reqStuBtn.disabled = true;
      try {
        const res = await apiRequest("POST", "/api/v1/users/me/student-verification/request", {
          body: {
            edu_email: eduEmailIn.value.trim(),
            student_id_number: studentIdIn.value.trim() || null,
            school_name: schoolNameIn.value.trim() || null,
          },
        });
        pendingVerifyReqId = res.request_id;
        if (res.dev_otp_code) {
          stuOtpIn.value = res.dev_otp_code;
          confirmStuBtn.disabled = false;
          stuMsg.textContent = `OTP sent (Dev: ${res.dev_otp_code}). Confirm to activate student rate.`;
        } else {
          confirmStuBtn.disabled = !eduEmailIn.value.toLowerCase().includes(".edu");
          stuMsg.textContent = "Verification request submitted for OTP / Admin review.";
        }
      } finally {
        reqStuBtn.disabled = false;
      }
    };

    confirmStuBtn.onclick = async () => {
      if (!pendingVerifyReqId) return;
      confirmStuBtn.disabled = true;
      try {
        await apiRequest("POST", "/api/v1/users/me/student-verification/confirm-otp", {
          body: { request_id: pendingVerifyReqId, otp_code: stuOtpIn.value.trim() },
        });
        const refreshed = await apiRequest("GET", "/api/v1/users/me");
        saveSession(state.token, refreshed);
        showToast("Student status verified!", "success");
        closeModal();
        if (onUpdated) onUpdated();
      } finally {
        confirmStuBtn.disabled = false;
      }
    };

    openModal(
      "Account Profile",
      el(
        "div",
        {},
        el(
          "div",
          { className: "summary-box", style: "margin-bottom:14px" },
          el("div", { className: "row-between" }, el("strong", { text: u.email }), badge(u.role, "info")),
          el("div", { className: "row-gap-sm", style: "margin-top:6px" },
            el("span", { className: "muted", text: "Student Rate Eligibility:" }),
            badge(u.student_verified ? "Verified" : "Unverified", u.student_verified ? "success" : "neutral")
          )
        ),
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Full Name" }), nameInput),
          el("div", { className: "field" }, el("label", { text: "Phone" }), phoneInput),
          el("div", { className: "field" }, el("label", { text: "Date of Birth" }), dobInput),
          el("div", { className: "field" }, el("label", { text: "Customer Segment" }), segSelect)
        ),
        !u.student_verified
          ? el(
              "div",
              { className: "summary-box", style: "margin-top:14px" },
              el("strong", { text: "Student Verification (.edu OTP)" }),
              el(
                "div",
                { className: "form-grid", style: "margin-top:8px" },
                el("div", { className: "field" }, el("label", { text: ".edu Email" }), eduEmailIn),
                el("div", { className: "field" }, el("label", { text: "Student ID" }), studentIdIn),
                el("div", { className: "field" }, el("label", { text: "School" }), schoolNameIn),
                el("div", { className: "field" }, el("label", { text: "OTP Code" }), stuOtpIn)
              ),
              el("div", { className: "row-gap-sm", style: "margin-top:8px" }, reqStuBtn, confirmStuBtn),
              stuMsg
            )
          : null,
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Close", onClick: closeModal }),
          saveBtn
        )
      )
    );
  }

  async function openNotificationsDrawer() {
    const content = el("div", {}, el("p", { className: "muted", text: "Loading notifications..." }));
    openDrawer("Inbox & Email Logs", content);
    try {
      const logs = await apiRequest("GET", "/api/v1/notifications");
      const badgeEl = document.getElementById("notif-badge");
      if (badgeEl) {
        badgeEl.textContent = String(logs.length);
        badgeEl.hidden = logs.length === 0;
      }
      if (!logs.length) {
        content.replaceChildren(el("div", { className: "empty-state", text: "Your inbox is empty." }));
        return;
      }
      setChildren(
        content,
        logs.map((n) =>
          el(
            "div",
            { className: "card", style: "margin-bottom:10px" },
            el("div", { className: "row-between" }, badge(n.type, "info"), badge(n.status)),
            el("div", { style: "margin-top:6px;font-weight:600", text: n.recipient_email }),
            el("div", { className: "muted", text: formatDateTime(n.sent_at || n.created_at) })
          )
        )
      );
    } catch (_) {
      content.replaceChildren(el("div", { className: "empty-state", text: "Could not load notifications." }));
    }
  }

  async function renderVnpayReturnView(root) {
    const container = el("div", { className: "container", style: "max-width:680px;margin:32px auto" });
    const card = el(
      "div",
      { className: "card" },
      el("h2", { className: "card-title", text: "Xác thực kết quả thanh toán VNPay" }),
      el("p", { className: "muted", text: "Đang đối chiếu chữ ký điện tử vnp_SecureHash với máy chủ..." })
    );
    container.appendChild(card);
    root.replaceChildren(container);

    const qs = window.location.search || "";
    const params = new URLSearchParams(qs);
    const rawTxnRef = params.get("vnp_TxnRef") || "-";

    const backToTripsBtn = el("button", {
      type: "button",
      className: "btn btn-primary",
      text: "Xem đơn đặt phòng",
      onClick: () => {
        if (window.location.pathname !== "/") {
          window.history.replaceState(null, "", "/#trips");
        }
        window.StayAppShell.navigate(state.user ? "trips" : "explore");
      },
    });

    if (!qs || !params.has("vnp_TxnRef")) {
      setChildren(
        card,
        el("div", { className: "row-between" }, el("h2", { className: "card-title", text: "Thiếu thông tin giao dịch VNPay" }), badge("FAILED", "danger")),
        el("p", { className: "muted", text: "Không tìm thấy tham số callback từ VNPay." }),
        el("div", { style: "margin-top:16px" }, backToTripsBtn)
      );
      return;
    }

    try {
      const res = await apiRequest("GET", `/api/v1/payments/vnpay/return${qs}`, { silentError: true });
      const ok = res.status === "SUCCESS";
      setChildren(
        card,
        el(
          "div",
          { className: "row-between", style: "margin-bottom:12px" },
          el("h2", { className: "card-title", text: ok ? "Thanh toán VNPay thành công" : "Thanh toán VNPay thất bại" }),
          badge(res.status, ok ? "success" : "danger")
        ),
        el(
          "div",
          { className: "summary-box", style: "margin-bottom:14px" },
          el("div", { className: "row-between" }, el("span", { className: "muted", text: "Mã giao dịch (vnp_TxnRef)" }), el("strong", { text: res.vnp_txn_ref || rawTxnRef })),
          res.vnp_transaction_no ? el("div", { className: "row-between" }, el("span", { className: "muted", text: "Mã VNPay (vnp_TransactionNo)" }), el("strong", { text: res.vnp_transaction_no })) : null,
          el("div", { className: "row-between" }, el("span", { className: "muted", text: "Số tiền" }), el("strong", { text: formatVnd(res.amount) })),
          el("div", { className: "row-between" }, el("span", { className: "muted", text: "Mã phản hồi" }), el("span", { text: `${res.vnp_response_code} / ${res.vnp_transaction_status}` })),
          el("div", { className: "row-between" }, el("span", { className: "muted", text: "Trạng thái giao dịch" }), badge(res.payment_status))
        ),
        el("p", { className: "muted", text: res.message }),
        el("div", { style: "margin-top:16px" }, backToTripsBtn)
      );
    } catch (err) {
      setChildren(
        card,
        el("div", { className: "row-between", style: "margin-bottom:12px" }, el("h2", { className: "card-title", text: "Xác thực VNPay thất bại" }), badge("FAILED", "danger")),
        el("div", { className: "summary-box", style: "margin-bottom:14px" },
          el("div", { className: "row-between" }, el("span", { className: "muted", text: "Mã giao dịch (vnp_TxnRef)" }), el("strong", { text: rawTxnRef })),
          el("div", { className: "muted", style: "margin-top:6px", text: err?.message || "Chữ ký không hợp lệ hoặc không thể xác minh giao dịch." })
        ),
        el("div", { style: "margin-top:16px" }, backToTripsBtn)
      );
    }
  }

  window.StayGuestViews = {
    renderExploreView,
    renderTripsView,
    renderVnpayReturnView,
    openPaymentModal,
    openProfileModal,
    openNotificationsDrawer,
  };
})();
