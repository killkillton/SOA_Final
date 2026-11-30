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

  function openPaymentModal(booking, onDone) {
    const remaining = Math.max(0, Number(booking.total_amount) - Number(booking.paid_amount));
    if (remaining <= 0) {
      showToast("Booking is already fully paid.", "info");
      return;
    }

    const stageSelect = el(
      "select",
      {},
      booking.paid_amount === 0
        ? [
            el("option", { value: "FULL", text: `Full Payment (${formatVnd(remaining)})` }),
            el("option", { value: "DEPOSIT", text: "Deposit Payment" }),
          ]
        : el("option", { value: "BALANCE", text: `Remaining Balance (${formatVnd(remaining)})` })
    );
    const depositAmountInput = el("input", {
      type: "number",
      min: 1,
      max: remaining,
      value: Math.round(remaining * 0.5),
    });
    const depositField = el(
      "div",
      { className: "field", style: "display:none" },
      el("label", { text: "Deposit Amount (VND)" }),
      depositAmountInput
    );
    stageSelect.addEventListener("change", () => {
      depositField.style.display = stageSelect.value === "DEPOSIT" ? "flex" : "none";
    });

    const gatewaySelect = el(
      "select",
      {},
      el("option", { value: "VNPAY", text: "VNPay QR / E-Banking" }),
      el("option", { value: "MOMO", text: "MoMo Wallet" }),
      el("option", { value: "CASH", text: "Cash at Hotel Front Desk" })
    );

    const stepContainer = el("div");
    const initBtn = el("button", { type: "button", className: "btn btn-primary", text: "Continue to Gateway" });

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
        const payment = await apiRequest("POST", "/api/v1/payments/init", { body: payload });

        if (payment.status === "PAID") {
          showToast("Payment completed and booking updated!", "success");
          closeModal();
          if (typeof onDone === "function") onDone();
          return;
        }

        const mockTxnId = `${payment.gateway}-${payment.payment_id.replace(/-/g, "").slice(0, 10)}`;
        const confirmBtn = el("button", {
          type: "button",
          className: "btn btn-success btn-lg",
          text: `Authorize & Pay ${formatVnd(payment.amount)}`,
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
            showToast("Payment completed and booking updated!", "success");
            closeModal();
            if (typeof onDone === "function") onDone();
          } finally {
            confirmBtn.disabled = false;
          }
        };

        stepContainer.replaceChildren(
          el(
            "div",
            { className: "summary-box" },
            el("div", { className: "row-between" }, el("strong", { text: "Payment Session Ready" }), badge(payment.gateway, "info")),
            el("p", { className: "muted", text: `Amount due: ${formatVnd(payment.amount)}` }),
            payment.payment_url
              ? el("p", { className: "muted", text: `Gateway Ref: ${payment.payment_id}` })
              : el("p", { className: "muted", text: "Confirm cash collection to finalize." })
          ),
          el("div", { className: "modal-actions" }, confirmBtn)
        );
      } finally {
        initBtn.disabled = false;
      }
    };

    stepContainer.append(
      el(
        "div",
        { className: "summary-box", style: "margin-bottom:14px" },
        el("div", { className: "row-between" }, el("strong", { text: `Booking ${booking.booking_code}` }), badge(booking.status)),
        el("div", { className: "muted", text: `Total: ${formatVnd(booking.total_amount)} | Paid: ${formatVnd(booking.paid_amount)} | Remaining: ${formatVnd(remaining)}` })
      ),
      el("div", { className: "form-grid" },
        el("div", { className: "field" }, el("label", { text: "Payment Option" }), stageSelect),
        el("div", { className: "field" }, el("label", { text: "Payment Method" }), gatewaySelect),
        depositField
      ),
      el(
        "div",
        { className: "modal-actions" },
        el("button", { type: "button", className: "btn btn-secondary", text: "Later", onClick: closeModal }),
        initBtn
      )
    );

    openModal("Complete Payment", stepContainer);
  }

  function openBookingModal(hotel, roomType, ratePlan) {
    if (!state.user) {
      window.StayAppShell.openAuthModal(() => openBookingModal(hotel, roomType, ratePlan));
      return;
    }

    const nameInput = el("input", { type: "text", value: state.user.full_name || "" });
    const phoneInput = el("input", { type: "text", value: state.user.phone || "0901234567" });
    const emailInput = el("input", { type: "email", value: state.user.email || "" });
    const reqInput = el("textarea", { rows: 2, placeholder: "High floor, quiet room, late arrival..." });
    const vatCheckbox = el("input", { type: "checkbox" });
    const submitBtn = el("button", { type: "button", className: "btn btn-primary", text: "Reserve & Pay" });

    submitBtn.onclick = async () => {
      if (!nameInput.value.trim() || !phoneInput.value.trim()) {
        showToast("Please enter guest name and phone number.", "error");
        return;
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
        openPaymentModal(booking, () => {
          window.StayAppShell.navigate("trips");
        });
      } finally {
        submitBtn.disabled = false;
      }
    };

    const content = el(
      "div",
      {},
      el(
        "div",
        { className: "summary-box", style: "margin-bottom:16px" },
        el("strong", { text: `${hotel.name} — ${roomType.name}` }),
        el("div", { className: "muted", text: `${ratePlan.name} | ${searchState.checkIn} to ${searchState.checkOut} (${ratePlan.price.nights} nights, ${searchState.roomsCount} room)` }),
        el("div", { className: "row-between", style: "margin-top:8px" },
          el("span", { className: "muted", text: `Room ${formatVnd(ratePlan.price.room_subtotal)} + Service ${formatVnd(ratePlan.price.service_charge)} + VAT ${formatVnd(ratePlan.price.vat_amount)}` }),
          el("strong", { className: "price-strong", text: formatVnd(ratePlan.price.total_amount) })
        )
      ),
      el(
        "div",
        { className: "form-grid" },
        el("div", { className: "field" }, el("label", { text: "Primary Guest Name" }), nameInput),
        el("div", { className: "field" }, el("label", { text: "Phone Number" }), phoneInput),
        el("div", { className: "field" }, el("label", { text: "Confirmation Email" }), emailInput)
      ),
      el("div", { className: "field", style: "margin-top:12px" }, el("label", { text: "Special Requests" }), reqInput),
      el("label", { className: "check-label", style: "margin-top:12px" }, vatCheckbox, "Request a company VAT e-invoice after check-out"),
      el(
        "div",
        { className: "modal-actions" },
        el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
        submitBtn
      )
    );
    openModal("Confirm Reservation", content, { wide: true });
  }

  function renderHotelResultCard(hotel) {
    const roomNodes = hotel.room_types.map((rt) => {
      const rateNodes = rt.rate_plans.map((rp) => {
        const policyBadge = rp.is_refundable
          ? badge(rp.free_cancel_hours ? `Free cancel ${rp.free_cancel_hours}h` : "Refundable", "success")
          : badge("Non-refundable", "neutral");
        const segBadge = rp.target_segment ? badge(`${rp.target_segment} Rate`, "info") : null;

        return el(
          "div",
          { className: "rate-option" },
          el(
            "div",
            {},
            el("div", { className: "row-gap-sm" }, el("strong", { text: rp.name }), policyBadge, segBadge),
            el("div", {
              className: "price-break",
              text: `${rp.price.nights} nights: Room ${formatVnd(rp.price.room_subtotal)} + Service ${formatVnd(rp.price.service_charge)} + VAT ${formatVnd(rp.price.vat_amount)}`,
            })
          ),
          el(
            "div",
            { className: "rate-price-col" },
            el("span", { className: "price-strong", text: formatVnd(rp.price.total_amount) }),
            el("button", {
              type: "button",
              className: "btn btn-primary btn-sm",
              text: "Book Room",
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
            el("div", { className: "muted", text: `Up to ${rt.max_adults} adults, ${rt.max_children} children` })
          ),
          el(
            "div",
            { className: "row-gap-sm" },
            badge(`${rt.available_rooms} left`, rt.available_rooms <= 2 ? "warning" : "success"),
            rt.is_accessible ? badge("Accessible", "info") : null,
            rt.has_workspace ? badge("Workspace", "info") : null
          )
        ),
        rateNodes
      );
    });

    return el(
      "article",
      { className: "hotel-result-card" },
      el(
        "div",
        { className: "hotel-result-head" },
        el("img", {
          className: "hotel-result-cover",
          src: hotelCoverSvg(hotel.name, hotel.city, hotel.star_rating),
          alt: hotel.name,
        }),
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
              hotel.star_rating ? badge(`${hotel.star_rating} Stars`, "warning") : null
            ),
            el("div", { className: "muted", text: `${hotel.address ? `${hotel.address}, ` : ""}${hotel.city}` })
          ),
          el("div", { className: "muted", text: `Check-in ${String(hotel.check_in_time).slice(0, 5)} | Check-out ${String(hotel.check_out_time).slice(0, 5)}` })
        )
      ),
      el("div", { className: "room-list" }, roomNodes)
    );
  }

  async function renderExploreView(root) {
    const cityInput = el("input", { type: "text", value: searchState.city, placeholder: "City, e.g. Ho Chi Minh" });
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
        showToast("Please enter a destination city.", "error");
        return;
      }

      resultsContainer.replaceChildren(el("div", { className: "empty-state", text: "Searching live hotel inventory..." }));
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
          el("div", { className: "empty-state", text: "Could not load availability. Check connection settings or dates." })
        );
      }
    }

    async function renderFeatured() {
      resultsContainer.replaceChildren(
        el("div", { className: "row-between", style: "margin-bottom:14px" }, el("h2", { className: "card-title", text: "Featured Active Properties" }))
      );
      try {
        const hotels = await apiRequest("GET", "/api/v1/hotels", { silentError: true });
        if (!hotels.length) {
          resultsContainer.appendChild(
            el(
              "div",
              { className: "empty-state" },
              el("strong", { text: "No active hotels listed yet." }),
              el("p", { className: "muted", text: "Partners can register properties in Partner Portal, and Admin can approve them." })
            )
          );
          return;
        }
        const grid = el("div", { className: "hotel-featured-grid" });
        hotels.forEach((h) => {
          grid.appendChild(
            el(
              "div",
              { className: "property-card" },
              el("img", { className: "property-cover", src: hotelCoverSvg(h.name, h.city, h.star_rating), alt: h.name }),
              el(
                "div",
                { className: "property-body" },
                el("div", { className: "row-between" }, el("strong", { text: h.name }), h.star_rating ? badge(`${h.star_rating} Stars`, "warning") : null),
                el("div", { className: "muted", text: `${h.city}${h.address ? ` - ${h.address}` : ""}` }),
                el("div", { style: "margin-top:auto;padding-top:8px" },
                  el("button", {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    text: `Search in ${h.city}`,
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
        resultsContainer.appendChild(el("div", { className: "empty-state", text: "Enter a city above to search rooms." }));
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
            el("strong", { text: `No rooms available in "${searchState.city}" for ${searchState.checkIn} - ${searchState.checkOut}.` }),
            el("p", { className: "muted", text: "Try another city chip, different dates, or verify hotel calendar allotment." }),
            el("button", {
              type: "button",
              className: "btn btn-secondary btn-sm",
              text: "Show All Active Hotels",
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
          el("h2", { className: "card-title", text: `${searchState.results.length} hotel(s) found in ${searchState.city}` }),
          el("button", {
            type: "button",
            className: "btn btn-ghost btn-sm",
            text: "Clear Search",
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
        el("span", { className: "hero-eyebrow", text: "Direct Hotel Rates in VND" }),
        el("h1", { text: "Find your next stay across Vietnam" }),
        el("p", { text: "Compare transparent room rates with service charge & VAT included, reserve instantly with a 15-minute inventory hold, and check in seamlessly." })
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
          el("div", { className: "field" }, el("label", { text: "Destination" }), cityInput),
          el("div", { className: "field" }, el("label", { text: "Check-in" }), ciInput),
          el("div", { className: "field" }, el("label", { text: "Check-out" }), coInput),
          el("div", { className: "field" }, el("label", { text: "Rooms" }), roomsInput),
          el("div", { className: "field" }, el("label", { text: "Adults" }), adultsInput),
          el("div", { className: "field" }, el("label", { text: "Children" }), childInput),
          el("button", { type: "submit", className: "btn btn-primary btn-lg", text: "Search" })
        ),
        el(
          "div",
          { className: "search-extras" },
          el("div", { className: "chip-row" }, el("span", { className: "muted", text: "Popular:" }), cityChips),
          el(
            "div",
            { className: "row-gap-sm" },
            el("label", { className: "check-label" }, accessCheck, "Wheelchair Accessible"),
            el("label", { className: "check-label" }, workCheck, "Dedicated Workspace")
          )
        )
      )
    );

    root.replaceChildren(hero, dock, resultsContainer);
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

  function openCancelOtpModal(booking, onDone) {
    const otpInput = el("input", { type: "text", maxLength: 6, placeholder: "6-digit code" });
    const reasonInput = el("input", { type: "text", placeholder: "Optional cancellation reason" });
    const hintBox = el("div", { className: "summary-box", style: "margin-bottom:12px", text: "Request a verification OTP to confirm cancellation." });
    const reqOtpBtn = el("button", { type: "button", className: "btn btn-secondary", text: "Send OTP" });
    const confirmBtn = el("button", { type: "button", className: "btn btn-danger", text: "Confirm Cancellation", disabled: true });

    reqOtpBtn.onclick = async () => {
      reqOtpBtn.disabled = true;
      try {
        const res = await apiRequest("POST", `/api/v1/bookings/${booking.booking_id}/otp`, { body: { purpose: "CANCEL" } });
        otpInput.value = res.dev_otp_code;
        confirmBtn.disabled = false;
        hintBox.textContent = `OTP dispatched (Dev preview code: ${res.dev_otp_code}, expires in ${res.expires_in_seconds}s).`;
        showToast("Verification OTP generated.", "info");
      } finally {
        reqOtpBtn.disabled = false;
      }
    };

    confirmBtn.onclick = async () => {
      confirmBtn.disabled = true;
      try {
        await apiRequest("POST", `/api/v1/bookings/${booking.booking_id}/cancel`, {
          body: { otp_code: otpInput.value.trim(), reason: reasonInput.value.trim() || null },
        });
        showToast(`Booking ${booking.booking_code} cancelled.`, "success");
        closeModal();
        if (onDone) onDone();
      } finally {
        confirmBtn.disabled = false;
      }
    };

    openModal(
      `Cancel Booking — ${booking.booking_code}`,
      el(
        "div",
        {},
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
  }

  async function openBookingDetailsModal(booking) {
    const body = el("div", {}, el("p", { className: "muted", text: "Loading payments and VAT details..." }));
    openModal(`Booking Details — ${booking.booking_code}`, body, { wide: true });

    const [payments, vatList] = await Promise.all([
      apiRequest("GET", `/api/v1/payments/booking/${booking.booking_id}`, { silentError: true }).catch(() => []),
      apiRequest("GET", `/api/v1/vat-invoices/booking/${booking.booking_id}`, { silentError: true }).catch(() => []),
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
        el("div", { className: "muted", text: `Stay: ${booking.check_in_date} -> ${booking.check_out_date} | Subtotal: ${formatVnd(booking.room_subtotal)} | Service: ${formatVnd(booking.service_charge)} | VAT: ${formatVnd(booking.vat_amount)}` })
      ),
      el("h4", { text: "Payments", style: "margin:10px 0 6px" }),
      payRows.length
        ? el("div", { className: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Stage" }), el("th", { text: "Gateway" }), el("th", { text: "Amount" }), el("th", { text: "Status" }))), el("tbody", {}, payRows)))
        : el("p", { className: "muted", text: "No payment attempts yet." }),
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
    try {
      bookings = await apiRequest("GET", "/api/v1/bookings/me");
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
          const canCancel = ["PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"].includes(b.status);

          return el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "row-between", style: "margin-bottom:10px" },
              el("div", { className: "row-gap-sm" }, el("strong", { style: "font-size:1.05rem", text: b.booking_code }), badge(b.status), badge(b.source, "neutral")),
              el("strong", { className: "price-strong", text: formatVnd(b.total_amount) })
            ),
            el(
              "div",
              { className: "grid-2" },
              el(
                "div",
                {},
                el("div", { className: "muted", text: `Dates: ${b.check_in_date} -> ${b.check_out_date}` }),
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
                    onClick: () => openPaymentModal(b, () => renderTripsView(root)),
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
                onClick: () => openBookingDetailsModal(b),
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

  window.StayGuestViews = {
    renderExploreView,
    renderTripsView,
    openPaymentModal,
    openProfileModal,
    openNotificationsDrawer,
  };
})();
