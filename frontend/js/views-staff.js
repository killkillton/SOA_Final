(function () {
  const {
    state,
    el,
    setChildren,
    badge,
    formatVnd,
    isoDateOffset,
    formatDateTime,
    showToast,
    apiRequest,
    apiDownload,
    openModal,
    closeModal,
    openDrawer,
    closeDrawer,
  } = window.StayApp;

  let staffTab = "stays";
  let stayFilter = "ALL";
  let selectedHotelId = "";
  let residencyFromDate = isoDateOffset(0);
  let residencyToDate = isoDateOffset(0);
  let residencyIncludeDeclared = false;
  let residencyFormat = "csv";
  let guestSearchQuery = "";
  let dailyOpsDate = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });
  let dailyOpsTab = "arrivals";
  let dailyOpsExpanded = true;

  async function loadHotelRoomCatalog(hotelId) {
    if (!hotelId) return { roomTypes: [], physicalRooms: [], ratePlansByRt: {} };
    const roomTypes = await apiRequest("GET", `/api/v1/hotels/${hotelId}/room-types`, { silentError: true }).catch(() => []);
    const physicalNested = await Promise.all(
      roomTypes.map((rt) =>
        apiRequest("GET", `/api/v1/room-types/${rt.room_type_id}/physical-rooms`, { silentError: true }).catch(() => [])
      )
    );
    const rateNested = await Promise.all(
      roomTypes.map((rt) =>
        apiRequest("GET", `/api/v1/room-types/${rt.room_type_id}/rate-plans`, { silentError: true }).catch(() => [])
      )
    );
    const physicalRooms = [];
    const ratePlansByRt = {};
    roomTypes.forEach((rt, i) => {
      ratePlansByRt[rt.room_type_id] = rateNested[i];
      physicalNested[i].forEach((pr) => {
        physicalRooms.push({ ...pr, room_type_name: rt.name });
      });
    });
    return { roomTypes, physicalRooms, ratePlansByRt };
  }

  async function openWalkInModal(hotelId, onDone, defaults = {}) {
    const { roomTypes, ratePlansByRt } = await loadHotelRoomCatalog(hotelId);
    if (!roomTypes.length) {
      showToast("This property has no room types configured yet.", "error");
      return;
    }

    const rtSelect = el(
      "select",
      {},
      roomTypes.map((rt) => el("option", { value: rt.room_type_id, text: `${rt.name} (${formatVnd(rt.base_price)}/night)` }))
    );
    if (defaults.roomTypeId && roomTypes.some((rt) => rt.room_type_id === defaults.roomTypeId)) {
      rtSelect.value = defaults.roomTypeId;
    }
    const rpSelect = el("select");

    function populateRates() {
      const plans = ratePlansByRt[rtSelect.value] || [];
      setChildren(
        rpSelect,
        plans.length
          ? plans.map((rp) => el("option", { value: rp.rate_plan_id, text: rp.name }))
          : el("option", { value: "", text: "No rate plans available" })
      );
    }
    rtSelect.addEventListener("change", populateRates);
    populateRates();

    const defaultCi = defaults.checkInDate || isoDateOffset(0);
    let defaultCo = defaults.checkOutDate || isoDateOffset(1);
    if (!defaults.checkOutDate && defaults.checkInDate) {
      const d = new Date(`${defaults.checkInDate}T00:00:00`);
      d.setDate(d.getDate() + 1);
      defaultCo = d.toISOString().slice(0, 10);
    }
    const ciIn = el("input", { type: "date", value: defaultCi });
    const coIn = el("input", { type: "date", value: defaultCo });
    const nameIn = el("input", { type: "text", placeholder: "Walk-in guest name" });
    const phoneIn = el("input", { type: "text", placeholder: "0911222333" });
    const paidIn = el("input", { type: "number", min: 0, value: 0 });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Create Walk-In Booking" });

    btn.onclick = async () => {
      if (!rpSelect.value) {
        showToast("Please create a rate plan for this room type first.", "error");
        return;
      }
      btn.disabled = true;
      try {
        const bk = await apiRequest("POST", "/api/v1/bookings/walk-in", {
          body: {
            hotel_id: hotelId,
            check_in_date: ciIn.value,
            check_out_date: coIn.value,
            primary_guest_name: nameIn.value.trim(),
            primary_guest_phone: phoneIn.value.trim(),
            paid_amount: Number(paidIn.value || 0),
            items: [
              {
                room_type_id: rtSelect.value,
                rate_plan_id: rpSelect.value,
                rooms_count: 1,
                num_adults: 1,
                num_children: 0,
              },
            ],
          },
        });
        showToast(`Walk-in ${bk.booking_code} confirmed (Total ${formatVnd(bk.total_amount)}).`, "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      "New Walk-In Reservation (0% Commission)",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Room Type" }), rtSelect),
          el("div", { className: "field" }, el("label", { text: "Rate Plan" }), rpSelect),
          el("div", { className: "field" }, el("label", { text: "Check-in" }), ciIn),
          el("div", { className: "field" }, el("label", { text: "Check-out" }), coIn),
          el("div", { className: "field" }, el("label", { text: "Guest Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Guest Phone" }), phoneIn),
          el("div", { className: "field" }, el("label", { text: "Collected at Desk (VND)" }), paidIn)
        ),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      ),
      { wide: true }
    );
  }

  async function openStayDrawer(stayId, bookingMap, onChanged) {
    const body = el("div", {}, el("p", { className: "muted", text: "Loading stay details..." }));
    openDrawer("Stay Operations", body);

    async function refreshDrawer() {
      const stay = await apiRequest("GET", `/api/v1/stays/${stayId}`);
      const booking = bookingMap[stay.booking_id] || null;
      const { physicalRooms } = await loadHotelRoomCatalog(stay.hotel_id);
      const availRooms = physicalRooms.filter((r) => r.status === "AVAILABLE");
      const currentRoom = physicalRooms.find((r) => r.physical_room_id === stay.current_physical_room_id);

      const sections = [];
      const unpaidBooking = booking ? Math.max(0, booking.total_amount - booking.paid_amount) : 0;

      sections.push(
        el(
          "div",
          { className: "summary-box" },
          el(
            "div",
            { className: "row-between" },
            el("strong", { text: booking ? `${booking.booking_code} — ${booking.primary_guest_name}` : `Stay ${stay.stay_id.slice(0, 8)}` }),
            badge(stay.status)
          ),
          el("div", { className: "muted", style: "margin-top:4px", text: `Voucher QR: ${stay.voucher_qr_code || "-"} | Room: ${currentRoom ? `#${currentRoom.room_number} (${currentRoom.room_type_name})` : "Unassigned"}` }),
          el("div", { className: "row-gap-sm", style: "margin-top:8px" },
            badge(`Deposit: ${stay.deposit_status} (${formatVnd(stay.incidental_deposit_amount)})`, "info"),
            badge(`Folio Due: ${formatVnd(stay.folio_balance_due)}`, stay.folio_balance_due > 0 ? "warning" : "success")
          )
        )
      );

      if (stay.responsibility_summary) {
        const rs = stay.responsibility_summary;
        const payerLabel = rs.payer_name
          ? `${rs.payer_name}${rs.payer_email ? ` (${rs.payer_email})` : ""}`
          : rs.payer_email || (rs.payer_user_id ? `User ${String(rs.payer_user_id).slice(0, 8)}` : "Counter / Walk-in");
        sections.push(
          el(
            "div",
            { className: "card", style: "padding:12px 14px" },
            el("div", { className: "row-between", style: "margin-bottom:6px" },
              el("strong", { text: "Payer vs. Occupants & Responsibility" }),
              rs.booking_rooms_count > 1 ? badge(`${rs.booking_rooms_count} rooms in booking`, "info") : null
            ),
            el("div", { className: "muted", text: `Payer / Booker: ${payerLabel}` }),
            el("div", { className: "muted", text: `Named Primary Guest: ${rs.primary_guest_name || "-"} · Registered Occupants: ${rs.occupants_count}` }),
            el("div", { className: "muted", text: `Prepaid: ${formatVnd(rs.prepaid_online_amount)} / ${formatVnd(rs.booking_total_amount)} · Counter Folio Due: ${formatVnd(rs.folio_balance_due)}` })
          )
        );
      }

      const isCheckInBlocked =
        stay.status !== "CHECKED_IN" &&
        stay.status !== "CHECKED_OUT" &&
        (!stay.is_qr_valid || stay.can_check_in === false || stay.status === "CANCELLED" || stay.status === "NO_SHOW");

      if (isCheckInBlocked) {
        sections.push(
          el(
            "div",
            { className: "card", style: "border-color:#ef4444;background:#fef2f2;color:#991b1b" },
            el("strong", { text: stay.check_in_block_reason || "Đơn đã bị hủy — Mã QR không còn hiệu lực" }),
            el("p", { className: "muted", style: "margin-top:4px;color:#b91c1c", text: "Thao tác Check-in đã bị khóa hoàn toàn trên hệ thống." })
          )
        );
      } else if (stay.status === "WAITING") {
        if (unpaidBooking > 0 && booking) {
          const collectBtn = el("button", {
            type: "button",
            className: "btn btn-primary btn-sm",
            text: `Collect Balance (${formatVnd(unpaidBooking)} CASH)`,
          });
          collectBtn.onclick = async () => {
            collectBtn.disabled = true;
            try {
              await apiRequest("POST", "/api/v1/payments/init", {
                body: { booking_id: booking.booking_id, payment_stage: "BALANCE", gateway: "CASH", amount: unpaidBooking },
              });
              booking.paid_amount = booking.total_amount;
              showToast("Remaining room balance collected!", "success");
              await refreshDrawer();
              onChanged();
            } finally {
              collectBtn.disabled = false;
            }
          };
          sections.push(
            el(
              "div",
              { className: "card", style: "border-color:#fcd34d;background:#fffbeb" },
              el("strong", { text: "Unpaid Room Balance" }),
              el("p", { className: "muted", text: `${formatVnd(unpaidBooking)} must be collected before physical room check-in.` }),
              collectBtn
            )
          );
        }

        const roomSelect = el(
          "select",
          {},
          availRooms.length
            ? availRooms.map((r) => el("option", { value: r.physical_room_id, text: `Room ${r.room_number} — ${r.room_type_name}` }))
            : el("option", { value: "", text: "No AVAILABLE physical rooms" })
        );
        const depositIn = el("input", { type: "number", min: 0, step: 100000, value: 500000 });
        const guestsHost = el("div", { style: "display:flex;flex-direction:column;gap:10px;margin-top:12px" });
        const guestForms = [];

        function addGuestRow(isPrimary, defaults = {}) {
          const nameIn = el("input", { type: "text", value: defaults.fullName || "" });
          const docTypeSel = el(
            "select",
            {},
            el("option", { value: "CCCD", text: "CCCD (National ID)" }),
            el("option", { value: "PASSPORT", text: "Passport" }),
            el("option", { value: "STUDENT_ID", text: "Student ID" })
          );
          const docNumIn = el("input", { type: "text", placeholder: "e.g. 079203001234" });
          const natIn = el("input", { type: "text", value: "Vietnam" });
          const phoneIn = el("input", { type: "tel", value: defaults.phone || "", placeholder: "Optional phone" });
          const emailIn = el("input", { type: "email", value: defaults.email || "", placeholder: "Optional email" });

          const entry = { isPrimary, nameIn, docTypeSel, docNumIn, natIn, phoneIn, emailIn };
          guestForms.push(entry);

          const removeBtn = !isPrimary
            ? el("button", {
                type: "button",
                className: "btn btn-ghost btn-sm",
                style: "color:var(--danger)",
                text: "Remove",
                onClick: () => {
                  const idx = guestForms.indexOf(entry);
                  if (idx >= 0) guestForms.splice(idx, 1);
                  rowCard.remove();
                },
              })
            : null;

          const rowCard = el(
            "div",
            { className: "summary-box" },
            el("div", { className: "row-between", style: "margin-bottom:8px" },
              el("strong", { text: isPrimary ? "Primary Occupant" : "Companion Guest" }),
              removeBtn
            ),
            el(
              "div",
              { className: "form-grid" },
              el("div", { className: "field" }, el("label", { text: "Full Name" }), nameIn),
              el("div", { className: "field" }, el("label", { text: "Document Type" }), docTypeSel),
              el("div", { className: "field" }, el("label", { text: "Document Number (AES encrypted)" }), docNumIn),
              el("div", { className: "field" }, el("label", { text: "Nationality" }), natIn),
              el("div", { className: "field" }, el("label", { text: "Phone" }), phoneIn),
              el("div", { className: "field" }, el("label", { text: "Email" }), emailIn)
            )
          );
          guestsHost.appendChild(rowCard);
        }

        addGuestRow(true, {
          fullName: booking?.primary_guest_name || "",
          phone: booking?.primary_guest_phone || "",
          email: booking?.primary_guest_email || "",
        });

        const addCompanionBtn = el("button", {
          type: "button",
          className: "btn btn-secondary btn-sm",
          text: "+ Add Companion Guest",
          onClick: () => addGuestRow(false),
        });

        const checkInBtn = el("button", { type: "button", className: "btn btn-success", text: "Complete Check-In" });
        checkInBtn.onclick = async () => {
          if (!roomSelect.value) {
            showToast("No AVAILABLE physical room to assign.", "error");
            return;
          }
          const guestsPayload = guestForms.map((gf) => ({
            full_name: gf.nameIn.value.trim(),
            id_document_type: gf.docTypeSel.value,
            id_document_number: gf.docNumIn.value.trim(),
            nationality: gf.natIn.value.trim(),
            is_primary_guest: gf.isPrimary,
            phone: gf.phoneIn.value.trim() || null,
            email: gf.emailIn.value.trim() || null,
          }));
          if (guestsPayload.some((g) => !g.full_name || g.id_document_number.length < 3)) {
            showToast("Please enter full name and valid ID number for every guest.", "error");
            return;
          }
          checkInBtn.disabled = true;
          try {
            await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/check-in`, {
              body: {
                physical_room_id: roomSelect.value,
                incidental_deposit_amount: Number(depositIn.value || 0),
                guests: guestsPayload,
              },
            });
            showToast("Guest checked in successfully!", "success");
            await refreshDrawer();
            onChanged();
          } finally {
            checkInBtn.disabled = false;
          }
        };

        sections.push(
          el(
            "div",
            { className: "card" },
            el("h4", { className: "card-title", style: "margin-bottom:12px", text: "Assign Room & Declare Guest IDs" }),
            el(
              "div",
              { className: "form-grid" },
              el("div", { className: "field" }, el("label", { text: "Assign Room" }), roomSelect),
              el("div", { className: "field" }, el("label", { text: "Incidental Deposit (VND)" }), depositIn)
            ),
            guestsHost,
            el("div", { className: "row-between", style: "margin-top:14px" }, addCompanionBtn, checkInBtn)
          )
        );
      }

      if (stay.guests?.length) {
        sections.push(
          el(
            "div",
            { className: "card" },
            el("h4", { className: "card-title", style: "margin-bottom:8px", text: "Registered Guests (Masked PII)" }),
            el(
              "div",
              { className: "table-wrap" },
              el(
                "table",
                {},
                el("thead", {}, el("tr", {}, el("th", { text: "Guest" }), el("th", { text: "Doc" }), el("th", { text: "Masked ID" }), el("th", { text: "Nationality" }), el("th", { text: "Residency" }))),
                el(
                  "tbody",
                  {},
                  stay.guests.map((g) =>
                    el(
                      "tr",
                      {},
                      el("td", { text: g.full_name }),
                      el("td", { text: g.id_document_type }),
                      el("td", { text: g.id_document_masked }),
                      el("td", { text: g.nationality }),
                      el("td", {}, g.residence_declared_at ? badge("Declared", "success") : badge("Undeclared", "warning"))
                    )
                  )
                )
              )
            )
          )
        );
      }

      if (stay.status === "CHECKED_IN") {
        const compNameIn = el("input", { type: "text", placeholder: "Companion full name" });
        const compDocTypeSel = el(
          "select",
          {},
          el("option", { value: "CCCD", text: "CCCD (National ID)" }),
          el("option", { value: "PASSPORT", text: "Passport" }),
          el("option", { value: "STUDENT_ID", text: "Student ID" })
        );
        const compDocNumIn = el("input", { type: "text", placeholder: "e.g. 079203005678" });
        const compNatIn = el("input", { type: "text", value: "Vietnam" });
        const compPhoneIn = el("input", { type: "tel", placeholder: "Optional phone" });
        const compEmailIn = el("input", { type: "email", placeholder: "Optional email" });
        const addCompBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Add Companion Guest" });
        addCompBtn.onclick = async () => {
          if (!compNameIn.value.trim() || compDocNumIn.value.trim().length < 3) {
            showToast("Please enter guest name and valid document number.", "error");
            return;
          }
          addCompBtn.disabled = true;
          try {
            await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/guests`, {
              body: {
                full_name: compNameIn.value.trim(),
                id_document_type: compDocTypeSel.value,
                id_document_number: compDocNumIn.value.trim(),
                nationality: compNatIn.value.trim() || "Vietnam",
                is_primary_guest: false,
                phone: compPhoneIn.value.trim() || null,
                email: compEmailIn.value.trim() || null,
              },
            });
            showToast("Companion guest added to stay.", "success");
            await refreshDrawer();
            onChanged();
          } finally {
            addCompBtn.disabled = false;
          }
        };
        sections.push(
          el(
            "div",
            { className: "card" },
            el("h4", { className: "card-title", style: "margin-bottom:10px", text: "Add Companion Guest" }),
            el(
              "div",
              { className: "form-grid" },
              el("div", { className: "field" }, el("label", { text: "Full Name" }), compNameIn),
              el("div", { className: "field" }, el("label", { text: "Document Type" }), compDocTypeSel),
              el("div", { className: "field" }, el("label", { text: "Document Number (AES encrypted)" }), compDocNumIn),
              el("div", { className: "field" }, el("label", { text: "Nationality" }), compNatIn),
              el("div", { className: "field" }, el("label", { text: "Phone" }), compPhoneIn),
              el("div", { className: "field" }, el("label", { text: "Email" }), compEmailIn)
            ),
            el("div", { style: "margin-top:10px" }, addCompBtn)
          )
        );
      }

      if (stay.status === "CHECKED_IN") {
        const moveSelect = el(
          "select",
          {},
          availRooms.length
            ? availRooms.map((r) => el("option", { value: r.physical_room_id, text: `Room ${r.room_number} — ${r.room_type_name}` }))
            : el("option", { value: "", text: "No spare AVAILABLE rooms" })
        );
        const moveBtn = el("button", { type: "button", className: "btn btn-secondary", text: "Move Room" });
        moveBtn.onclick = async () => {
          if (!moveSelect.value) return;
          moveBtn.disabled = true;
          try {
            await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/move-room`, {
              body: { new_physical_room_id: moveSelect.value, reason: "MAINTENANCE_MOVE", old_room_status: "MAINTENANCE" },
            });
            showToast("Room assignment updated.", "success");
            await refreshDrawer();
            onChanged();
          } finally {
            moveBtn.disabled = false;
          }
        };

        sections.push(
          el(
            "div",
            { className: "card" },
            el("h4", { className: "card-title", style: "margin-bottom:10px", text: "Relocate Guest Room" }),
            el("div", { className: "row-gap-sm" }, el("div", { style: "flex:1" }, moveSelect), moveBtn)
          )
        );

        const hotelServices = await apiRequest(
          "GET",
          `/api/v1/staff/services?hotel_id=${stay.hotel_id}&active_only=true`,
          { silentError: true }
        ).catch(() => []);

        const svcSelect = el(
          "select",
          {},
          hotelServices.length
            ? hotelServices.map((s) =>
                el("option", { value: s.service_id, text: `[${s.category}] ${s.name} - ${formatVnd(s.unit_price)}` })
              )
            : el("option", { value: "", text: "No active hotel services configured" })
        );
        const svcQtyIn = el("input", { type: "number", min: 1, max: 100, value: 1 });
        const svcNoteIn = el("input", { type: "text", placeholder: "Optional note (e.g. Table 4 / Flight)" });
        const svcSubtotalEl = el("span", { className: "muted" });

        function updateSvcSubtotal() {
          const picked = hotelServices.find((s) => s.service_id === svcSelect.value);
          const qty = Math.max(1, Math.trunc(Number(svcQtyIn.value || 1)));
          svcSubtotalEl.textContent = picked
            ? `Subtotal: ${formatVnd(Number(picked.unit_price) * qty)}`
            : "No service selected";
        }
        svcSelect.addEventListener("change", updateSvcSubtotal);
        svcQtyIn.addEventListener("input", updateSvcSubtotal);
        updateSvcSubtotal();

        const addSvcBtn = el("button", {
          type: "button",
          className: "btn btn-primary btn-sm",
          text: "Add Service Charge",
          disabled: !hotelServices.length,
        });
        addSvcBtn.onclick = async () => {
          if (!svcSelect.value) return;
          const qty = Math.max(1, Math.min(100, Math.trunc(Number(svcQtyIn.value || 1))));
          addSvcBtn.disabled = true;
          try {
            await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/folio-items`, {
              body: {
                service_id: svcSelect.value,
                quantity: qty,
                description: svcNoteIn.value.trim() || null,
              },
            });
            showToast("Hotel service added to folio.", "success");
            await refreshDrawer();
            onChanged();
          } catch (_) {
            await refreshDrawer().catch(() => {});
          } finally {
            addSvcBtn.disabled = !hotelServices.length;
          }
        };

        const itemTypeSel = el(
          "select",
          {},
          el("option", { value: "EXTRA_CHARGE", text: "Extra Charge (Minibar / Service / Damage)" }),
          el("option", { value: "EARLY_CHECKIN", text: "Early Check-in Fee" }),
          el("option", { value: "LATE_CHECKOUT", text: "Late Checkout Fee" }),
          el("option", { value: "PAYMENT", text: "Record Cash Payment" }),
          el("option", { value: "ADJUSTMENT", text: "Adjustment (Negative Audit Entry)" })
        );
        const descIn = el("input", { type: "text", placeholder: "Description / Audit reason" });
        const amtIn = el("input", { type: "number", min: 1, value: 150000 });
        const payNowCheck = el("input", { type: "checkbox", checked: true });
        const addFolioBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Add Item" });

        addFolioBtn.onclick = async () => {
          const rawAmt = Number(amtIn.value);
          if (!rawAmt) return;
          const finalAmt = itemTypeSel.value === "ADJUSTMENT" ? -Math.abs(rawAmt) : Math.abs(rawAmt);
          addFolioBtn.disabled = true;
          try {
            await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/folio-items`, {
              body: {
                item_type: itemTypeSel.value,
                description: descIn.value.trim() || itemTypeSel.value,
                amount: finalAmt,
                record_payment: itemTypeSel.value === "PAYMENT" ? payNowCheck.checked : false,
                gateway: "CASH",
              },
            });
            showToast("Folio updated.", "success");
            await refreshDrawer();
            onChanged();
          } finally {
            addFolioBtn.disabled = false;
          }
        };

        sections.push(
          el(
            "div",
            { className: "card" },
            el("h4", { className: "card-title", style: "margin-bottom:10px", text: "Folio & Incidentals" }),
            stay.folio_items?.length
              ? el(
                  "div",
                  { className: "table-wrap", style: "margin-bottom:12px" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Type" }), el("th", { text: "Description" }), el("th", { text: "Amount" }))),
                    el("tbody", {}, stay.folio_items.map((f) => el("tr", {}, el("td", { text: f.item_type }), el("td", { text: f.description }), el("td", { text: formatVnd(f.amount) }))))
                  )
                )
              : el("p", { className: "muted", text: "No extra folio charges yet." }),
            el(
              "div",
              { style: "padding:10px 12px;border:1px solid var(--border);border-radius:10px;margin-bottom:14px;background:var(--surface-alt, #f8fafc)" },
              el("strong", { style: "display:block;margin-bottom:8px", text: "Charge Hotel Service" }),
              el(
                "div",
                { className: "form-grid" },
                el("div", { className: "field" }, el("label", { text: "Hotel Service" }), svcSelect),
                el("div", { className: "field" }, el("label", { text: "Quantity" }), svcQtyIn),
                el("div", { className: "field" }, el("label", { text: "Note" }), svcNoteIn)
              ),
              el("div", { className: "row-between", style: "margin-top:10px" }, svcSubtotalEl, addSvcBtn)
            ),
            el(
              "div",
              { className: "form-grid" },
              el("div", { className: "field" }, el("label", { text: "Item Type" }), itemTypeSel),
              el("div", { className: "field" }, el("label", { text: "Description" }), descIn),
              el("div", { className: "field" }, el("label", { text: "Amount (VND)" }), amtIn)
            ),
            el("div", { className: "row-between", style: "margin-top:10px" }, el("label", { className: "check-label" }, payNowCheck, "Log cash settlement (for Payment)"), addFolioBtn)
          )
        );

        const settleWrap = el("div", { className: "card" });
        const settleTitle = el("h4", { className: "card-title", style: "margin-bottom:10px", text: "Deposit Settlement & Check-Out" });
        settleWrap.appendChild(settleTitle);

        const coPreview = await apiRequest("GET", `/api/v1/stays/${stay.stay_id}/checkout-preview`, { silentError: true }).catch(() => null);
        if (coPreview && coPreview.calculated_late_checkout_fee > 0) {
          settleWrap.appendChild(
            el(
              "div",
              { className: "summary-box", style: "margin-bottom:12px;border-color:#f59e0b;background:#fffbeb" },
              el("strong", { text: `Phí trả phòng trễ dự kiến: ${formatVnd(coPreview.calculated_late_checkout_fee)}` }),
              el("div", { className: "muted", text: coPreview.late_checkout_reason || "Áp dụng theo khung giờ check-out muộn." })
            )
          );
        }

        if (stay.deposit_status === "HELD") {
          const actionSel = el(
            "select",
            {},
            el("option", { value: "REFUND", text: `Refund Full Deposit (${formatVnd(stay.incidental_deposit_amount)})` }),
            el("option", { value: "DEDUCT", text: "Deduct Charges from Deposit" })
          );
          const dedIn = el("input", { type: "number", min: 0, max: stay.incidental_deposit_amount, value: stay.folio_balance_due || 0 });
          const settleBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Settle Deposit" });
          settleBtn.onclick = async () => {
            settleBtn.disabled = true;
            try {
              await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/settle-deposit`, {
                body: { action: actionSel.value, deducted_amount: actionSel.value === "DEDUCT" ? Number(dedIn.value || 0) : 0 },
              });
              showToast("Incidental deposit settled.", "success");
              await refreshDrawer();
              onChanged();
            } finally {
              settleBtn.disabled = false;
            }
          };
          settleWrap.append(
            el("div", { className: "form-grid" },
              el("div", { className: "field" }, el("label", { text: "Deposit Action" }), actionSel),
              el("div", { className: "field" }, el("label", { text: "Deduct Amount (VND)" }), dedIn)
            ),
            el("div", { style: "margin-top:10px;margin-bottom:14px" }, settleBtn)
          );
        }

        const coBtn = el("button", { type: "button", className: "btn btn-primary", text: "Complete Check-Out" });
        coBtn.onclick = async () => {
          coBtn.disabled = true;
          try {
            await apiRequest("POST", `/api/v1/stays/${stay.stay_id}/check-out`, { body: {} });
            showToast("Guest checked out and room queued for cleaning!", "success");
            closeDrawer();
            onChanged();
          } finally {
            coBtn.disabled = false;
          }
        };
        settleWrap.appendChild(coBtn);
        sections.push(settleWrap);
      }

      if (stay.assignments?.length) {
        sections.push(
          el(
            "div",
            { className: "card" },
            el("h4", { className: "card-title", style: "margin-bottom:8px", text: "Room Assignment Log" }),
            el(
              "div",
              { className: "table-wrap" },
              el(
                "table",
                {},
                el("thead", {}, el("tr", {}, el("th", { text: "Room" }), el("th", { text: "Reason" }), el("th", { text: "From" }), el("th", { text: "To" }))),
                el(
                  "tbody",
                  {},
                  stay.assignments.map((a) => {
                    const rm = physicalRooms.find((r) => r.physical_room_id === a.physical_room_id);
                    return el("tr", {}, el("td", { text: rm ? `#${rm.room_number}` : a.physical_room_id.slice(0, 8) }), el("td", { text: a.reason }), el("td", { text: formatDateTime(a.assigned_from) }), el("td", { text: a.assigned_to ? formatDateTime(a.assigned_to) : "Active" }));
                  })
                )
              )
            )
          )
        );
      }

      setChildren(body, sections);
    }

    await refreshDrawer();
  }

  async function renderFrontDeskView(root) {
    const container = el("div", { className: "container" });
    root.replaceChildren(container);

    if (!state.user || !["HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN"].includes(state.user.role)) {
      container.appendChild(
        el(
          "div",
          { className: "empty-state" },
          el("h2", { text: "Front Desk Mini-PMS" }),
          el("p", { className: "muted", text: "Sign in with a Hotel Staff, Partner, or Admin account to check guests in, manage folios, and issue VAT invoices." }),
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "Switch Account / Sign In",
            onClick: () => window.StayAppShell.openAuthModal(() => renderFrontDeskView(root)),
          })
        )
      );
      return;
    }

    let hotels = [];
    if (state.user.role === "HOTEL_STAFF") {
      selectedHotelId = state.user.hotel_id || "";
    } else if (["HOTEL_PARTNER", "ADMIN"].includes(state.user.role)) {
      hotels = await apiRequest("GET", "/api/v1/hotels/mine", { silentError: true }).catch(() => []);
      if (!selectedHotelId || !hotels.some((h) => h.hotel_id === selectedHotelId)) {
        selectedHotelId = state.user.hotel_id || (hotels[0] ? hotels[0].hotel_id : "");
      }
    }

    const hotelPicker = hotels.length
      ? el(
          "select",
          { style: "width:auto;min-width:220px" },
          hotels.map((h) => el("option", { value: h.hotel_id, text: `${h.name} (${h.city})` }))
        )
      : null;
    if (hotelPicker && selectedHotelId) {
      hotelPicker.value = selectedHotelId;
      hotelPicker.addEventListener("change", () => {
        selectedHotelId = hotelPicker.value;
        renderFrontDeskView(root);
      });
    }

    const qrInput = el("input", { type: "text", placeholder: "Scan / paste QR voucher code", style: "width:220px" });
    const qrBtn = el("button", { type: "button", className: "btn btn-secondary", text: "QR Lookup" });

    container.appendChild(
      el(
        "div",
        { className: "page-header" },
        el("div", {}, el("h1", { className: "page-title", text: "Front Desk & Stay Operations" }), el("p", { className: "page-subtitle", text: "Manage arrivals, room assignments, guest folios, check-outs, and VAT invoices." })),
        el(
          "div",
          { className: "row-gap-sm" },
          hotelPicker,
          qrInput,
          qrBtn,
          selectedHotelId
            ? el("button", {
                type: "button",
                className: "btn btn-primary",
                text: "+ Walk-In",
                onClick: () => openWalkInModal(selectedHotelId, () => renderFrontDeskView(root)),
              })
            : null
        )
      )
    );

    const bookingsQuery = selectedHotelId ? `?hotel_id=${encodeURIComponent(selectedHotelId)}` : "";
    const bookings = await apiRequest("GET", `/api/v1/bookings/me${bookingsQuery}`, { silentError: true }).catch(() => []);
    const bookingMap = {};
    bookings.forEach((b) => {
      bookingMap[b.booking_id] = b;
    });

    qrBtn.onclick = async () => {
      if (!qrInput.value.trim()) return;
      const stay = await apiRequest("GET", `/api/v1/stays/by-qr/${encodeURIComponent(qrInput.value.trim())}`);
      openStayDrawer(stay.stay_id, bookingMap, () => renderFrontDeskView(root));
    };

    const dailyOpsSlot = el("div", { className: "card", style: "margin-bottom:16px" }, el("p", { className: "muted", text: "Loading daily operations..." }));
    container.appendChild(dailyOpsSlot);

    async function loadDailyOps() {
      const qs = new URLSearchParams();
      if (dailyOpsDate) qs.set("date", dailyOpsDate);
      if (selectedHotelId) qs.set("hotel_id", selectedHotelId);
      const ops = await apiRequest("GET", `/api/v1/staff/daily-operations?${qs.toString()}`, { silentError: true }).catch(() => null);
      if (!ops) {
        dailyOpsSlot.replaceChildren(el("p", { className: "muted", text: "Daily operations summary is unavailable for this property." }));
        return;
      }

      const dateInput = el("input", { type: "date", value: ops.date || dailyOpsDate, style: "width:auto" });
      dateInput.addEventListener("change", () => {
        if (dateInput.value) {
          dailyOpsDate = dateInput.value;
          loadDailyOps();
        }
      });

      const todayBtn = el("button", {
        type: "button",
        className: "btn btn-secondary btn-sm",
        text: "Today",
        onClick: () => {
          dailyOpsDate = ops.today || new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });
          loadDailyOps();
        },
      });

      const rackBtn = el("button", {
        type: "button",
        className: "btn btn-secondary btn-sm",
        text: "Room Rack & Floor Map",
        onClick: () => window.StayAppShell?.navigate?.("rack"),
      });

      const isOtherDate = ops.date && ops.today && ops.date !== ops.today;
      const rc = ops.room_counts || {};
      const arr = ops.arrivals || { total: 0, pending_checkin_count: 0, checked_in_count: 0, items: [] };
      const dep = ops.departures || { total: 0, due_out_count: 0, checked_out_count: 0, items: [] };
      const activeItems = dailyOpsTab === "departures" ? (dep.items || []) : (arr.items || []);

      const listBody = !dailyOpsExpanded
        ? null
        : activeItems.length
        ? el(
            "div",
            { className: "table-wrap", style: "margin-top:10px" },
            el(
              "table",
              {},
              el(
                "thead",
                {},
                el(
                  "tr",
                  {},
                  el("th", { text: "Booking" }),
                  el("th", { text: "Guest" }),
                  el("th", { text: "Room" }),
                  el("th", { text: "Status" }),
                  el("th", { text: "Folio Due" }),
                  el("th", { text: "Action" })
                )
              ),
              el(
                "tbody",
                {},
                activeItems.map((item) => {
                  const roomLabel = item.room_number ? `Room ${item.room_number}` : "Unassigned";
                  const roomTypeLabel = item.room_type_name || "-";
                  const actionLabel =
                    item.stay_status === "WAITING"
                      ? "Check-In"
                      : item.stay_status === "CHECKED_IN"
                      ? "Check-Out / Folio"
                      : "View Stay";
                  return el(
                    "tr",
                    {},
                    el(
                      "td",
                      {},
                      el("strong", { text: item.booking_code }),
                      el("div", { className: "muted", text: `${item.check_in_date} -> ${item.check_out_date}` })
                    ),
                    el(
                      "td",
                      {},
                      el("div", { text: item.guest_name || "-" }),
                      item.guest_phone ? el("div", { className: "muted", text: item.guest_phone }) : null
                    ),
                    el(
                      "td",
                      {},
                      el("strong", { text: roomLabel }),
                      el("div", { className: "muted", text: roomTypeLabel })
                    ),
                    el("td", {}, badge(item.stay_status)),
                    el("td", { text: formatVnd(item.folio_balance_due || 0) }),
                    el(
                      "td",
                      {},
                      el("button", {
                        type: "button",
                        className: item.stay_status === "CHECKED_OUT" ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm",
                        text: actionLabel,
                        onClick: () => openStayDrawer(item.stay_id, bookingMap, () => renderFrontDeskView(root)),
                      })
                    )
                  );
                })
              )
            )
          )
        : el("p", {
            className: "muted",
            style: "margin-top:10px",
            text: dailyOpsTab === "departures" ? "No departures scheduled for this date." : "No arrivals scheduled for this date.",
          });

      dailyOpsSlot.replaceChildren(
        el(
          "div",
          { className: "card-header" },
          el(
            "div",
            {},
            el("h2", { className: "card-title", text: "Daily Arrivals, Departures & Occupancy" }),
            el("p", {
              className: "muted",
              text: isOtherDate
                ? `In-House & Occupancy reflect current live room status; Arrivals & Departures filter by ${ops.date}.`
                : `Live room status alongside scheduled arrivals and departures for ${ops.date}.`,
            })
          ),
          el("div", { className: "row-gap-sm" }, dateInput, todayBtn, rackBtn)
        ),
        el(
          "div",
          { className: "kpi-grid", style: "margin-bottom:12px" },
          el(
            "div",
            { className: "kpi-card" },
            el("div", { className: "kpi-label", text: "Arrivals" }),
            el("div", { className: "kpi-value", text: String(arr.total ?? 0) }),
            el("div", { className: "kpi-sub", text: `Pending: ${arr.pending_checkin_count ?? 0} | Checked In: ${arr.checked_in_count ?? 0}` })
          ),
          el(
            "div",
            { className: "kpi-card" },
            el("div", { className: "kpi-label", text: "Departures" }),
            el("div", { className: "kpi-value", text: String(dep.total ?? 0) }),
            el("div", { className: "kpi-sub", text: `Due Out: ${dep.due_out_count ?? 0} | Checked Out: ${dep.checked_out_count ?? 0}` })
          ),
          el(
            "div",
            { className: "kpi-card" },
            el("div", { className: "kpi-label", text: "In-House (Live)" }),
            el("div", { className: "kpi-value", text: String(ops.in_house_count ?? 0) }),
            el("div", { className: "kpi-sub", text: `Occupied: ${rc.occupied_rooms ?? 0} / ${rc.total_rooms ?? 0} rooms` })
          ),
          el(
            "div",
            { className: "kpi-card" },
            el("div", { className: "kpi-label", text: "Occupancy % (Live)" }),
            el("div", { className: "kpi-value", text: `${rc.occupancy_pct ?? 0}%` }),
            el("div", { className: "kpi-sub", text: `Avail: ${rc.available_rooms ?? 0} · Clean: ${rc.cleaning_rooms ?? 0} · Maint: ${rc.maintenance_rooms ?? 0}` })
          )
        ),
        el(
          "div",
          { className: "row-between" },
          el(
            "div",
            { className: "chip-row" },
            el("button", {
              type: "button",
              className: `chip ${dailyOpsTab === "arrivals" ? "active" : ""}`,
              text: `Arrivals (${arr.total ?? 0})`,
              onClick: () => {
                dailyOpsTab = "arrivals";
                dailyOpsExpanded = true;
                loadDailyOps();
              },
            }),
            el("button", {
              type: "button",
              className: `chip ${dailyOpsTab === "departures" ? "active" : ""}`,
              text: `Departures (${dep.total ?? 0})`,
              onClick: () => {
                dailyOpsTab = "departures";
                dailyOpsExpanded = true;
                loadDailyOps();
              },
            })
          ),
          el("button", {
            type: "button",
            className: "btn btn-secondary btn-sm",
            text: dailyOpsExpanded ? "Hide List" : "Show List",
            onClick: () => {
              dailyOpsExpanded = !dailyOpsExpanded;
              loadDailyOps();
            },
          })
        ),
        listBody
      );
    }

    loadDailyOps();

    const subtabBar = el("div", { className: "subtabs" });
    const tabContent = el("div");
    container.append(subtabBar, tabContent);

    async function renderSubTab() {
      setChildren(
        subtabBar,
        [
          ["stays", "Stays & Arrivals"],
          ["bookings", "Bookings & VAT Desk"],
          ["residency", "Residency Export (VNeID/ASM)"],
          ["guests", "Guest Directory"],
        ].map(([id, label]) =>
          el("button", {
            type: "button",
            className: `subtab ${staffTab === id ? "active" : ""}`,
            text: label,
            onClick: () => {
              staffTab = id;
              renderSubTab();
            },
          })
        )
      );

      if (staffTab === "stays") {
        const query = selectedHotelId ? `?hotel_id=${encodeURIComponent(selectedHotelId)}` : "";
        const stays = await apiRequest("GET", `/api/v1/stays${query}`, { silentError: true }).catch(() => []);
        const filterChips = [
          ["ALL", "All Stays"],
          ["WAITING", "Waiting Check-In"],
          ["CHECKED_IN", "In-House"],
          ["CHECKED_OUT", "Checked Out"],
        ].map(([key, label]) =>
          el("button", {
            type: "button",
            className: `chip ${stayFilter === key ? "active" : ""}`,
            text: label,
            onClick: () => {
              stayFilter = key;
              renderSubTab();
            },
          })
        );

        const shown = stayFilter === "ALL" ? stays : stays.filter((s) => s.status === stayFilter);
        tabContent.replaceChildren(
          el("div", { className: "chip-row", style: "margin-bottom:14px" }, filterChips),
          shown.length
            ? el(
                "div",
                { className: "card table-wrap" },
                el(
                  "table",
                  {},
                  el("thead", {}, el("tr", {}, el("th", { text: "Booking / Guest" }), el("th", { text: "Voucher QR" }), el("th", { text: "Status" }), el("th", { text: "Deposit" }), el("th", { text: "Folio Due" }), el("th", { text: "Action" }))),
                  el(
                    "tbody",
                    {},
                    shown.map((s) => {
                      const bk = bookingMap[s.booking_id];
                      return el(
                        "tr",
                        {},
                        el("td", {}, el("strong", { text: bk ? bk.booking_code : s.stay_id.slice(0, 8) }), el("div", { className: "muted", text: bk ? bk.primary_guest_name : "-" })),
                        el("td", { text: s.voucher_qr_code || "-" }),
                        el("td", {}, badge(s.status)),
                        el("td", {}, badge(s.deposit_status)),
                        el("td", { text: formatVnd(s.folio_balance_due) }),
                        el(
                          "td",
                          {},
                          el("button", {
                            type: "button",
                            className: "btn btn-primary btn-sm",
                            text: "Manage Stay",
                            onClick: () => openStayDrawer(s.stay_id, bookingMap, () => renderFrontDeskView(root)),
                          })
                        )
                      );
                    })
                  )
                )
              )
            : el("div", { className: "empty-state", text: "No stays found matching this filter." })
        );
      } else if (staffTab === "bookings") {
        const scopedBookings = selectedHotelId ? bookings.filter((b) => b.hotel_id === selectedHotelId) : bookings;
        const vatLists = await Promise.all(
          scopedBookings.map((b) =>
            apiRequest("GET", `/api/v1/vat-invoices/booking/${b.booking_id}`, { silentError: true }).catch(() => [])
          )
        );
        tabContent.replaceChildren(
          scopedBookings.length
            ? el(
                "div",
                { className: "card table-wrap" },
                el(
                  "table",
                  {},
                  el("thead", {}, el("tr", {}, el("th", { text: "Booking" }), el("th", { text: "Dates" }), el("th", { text: "Status" }), el("th", { text: "Paid / Total" }), el("th", { text: "VAT Invoice" }), el("th", { text: "Actions" }))),
                  el(
                    "tbody",
                    {},
                    scopedBookings.map((b, idx) => {
                      const vat = vatLists[idx].find((v) => v.issuer_type === "HOTEL_TO_CUSTOMER") || vatLists[idx][0];
                      const canNoShow = ["CONFIRMED", "PARTIALLY_PAID"].includes(b.status);
                      const canIssueVat = vat && vat.status === "REGISTERED" && b.status === "COMPLETED";
                      return el(
                        "tr",
                        {},
                        el("td", {}, el("strong", { text: b.booking_code }), el("div", { className: "muted", text: `${b.primary_guest_name} (${b.primary_guest_phone})` })),
                        el("td", { text: `${b.check_in_date} -> ${b.check_out_date}` }),
                        el("td", {}, badge(b.status)),
                        el("td", { text: `${formatVnd(b.paid_amount)} / ${formatVnd(b.total_amount)}` }),
                        el("td", {}, vat ? badge(`${vat.status} (${vat.buyer_tax_code})`) : el("span", { className: "muted", text: "None" })),
                        el(
                          "td",
                          {},
                          el(
                            "div",
                            { className: "row-gap-sm" },
                            canIssueVat
                              ? el("button", {
                                  type: "button",
                                  className: "btn btn-success btn-sm",
                                  text: "Issue VAT",
                                  onClick: async () => {
                                    await apiRequest("POST", `/api/v1/vat-invoices/${vat.invoice_id}/issue`, { body: {} });
                                    showToast("Official VAT invoice issued!", "success");
                                    renderSubTab();
                                  },
                                })
                              : null,
                            canNoShow
                              ? el("button", {
                                  type: "button",
                                  className: "btn btn-ghost btn-sm",
                                  style: "color:var(--danger)",
                                  text: "No-Show",
                                  onClick: async () => {
                                    await apiRequest("POST", `/api/v1/bookings/${b.booking_id}/no-show`, {
                                      body: { reason: "Guest did not arrive at front desk" },
                                    });
                                    showToast(`${b.booking_code} marked NO_SHOW.`, "info");
                                    renderFrontDeskView(root);
                                  },
                                })
                              : null
                          )
                        )
                      );
                    })
                  )
                )
              )
            : el("div", { className: "empty-state", text: "No bookings found for this property." })
        );
      } else if (staffTab === "residency") {
        const fromIn = el("input", { type: "date", value: residencyFromDate });
        const toIn = el("input", { type: "date", value: residencyToDate });
        const incCheck = el("input", { type: "checkbox", checked: residencyIncludeDeclared });
        const fmtSel = el(
          "select",
          { style: "width:auto;min-width:140px" },
          el("option", { value: "csv", text: "CSV (.csv)" }),
          el("option", { value: "xlsx", text: "Excel (.xlsx)" })
        );
        fmtSel.value = residencyFormat;

        const refreshBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Refresh Preview" });
        const downloadBtn = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "Download Export" });
        const previewHost = el("div");
        const historyHost = el("div");

        function buildResidencyParams(extra = {}) {
          const params = new URLSearchParams({
            from_date: residencyFromDate,
            to_date: residencyToDate,
            include_declared: String(residencyIncludeDeclared),
          });
          Object.entries(extra).forEach(([k, v]) => params.set(k, String(v)));
          if (["HOTEL_PARTNER", "ADMIN"].includes(state.user?.role) && selectedHotelId) {
            params.set("hotel_id", selectedHotelId);
          }
          return params.toString();
        }

        async function loadResidencyData() {
          const historyQs = ["HOTEL_PARTNER", "ADMIN"].includes(state.user?.role) && selectedHotelId
            ? `?hotel_id=${encodeURIComponent(selectedHotelId)}`
            : "";
          const [preview, history] = await Promise.all([
            apiRequest("GET", `/api/v1/staff/residency-export/preview?${buildResidencyParams()}`),
            apiRequest("GET", `/api/v1/staff/residency-export/history${historyQs}`, { silentError: true }).catch(() => []),
          ]);

          setChildren(
            previewHost,
            el(
              "div",
              { className: "card", style: "margin-bottom:16px" },
              el(
                "div",
                { className: "row-between", style: "margin-bottom:10px;flex-wrap:wrap;gap:8px" },
                el("h3", { className: "card-title", text: `Guests Ready for VNeID / ASM Export (${preview.total_guests})` }),
                el(
                  "div",
                  { className: "row-gap-sm" },
                  badge(`Undeclared: ${preview.undeclared_count}`, preview.undeclared_count > 0 ? "warning" : "success"),
                  badge("Preview: Masked IDs · Export: Decrypted in Memory", "info")
                )
              ),
              preview.guests?.length
                ? el(
                    "div",
                    { className: "table-wrap" },
                    el(
                      "table",
                      {},
                      el(
                        "thead",
                        {},
                        el(
                          "tr",
                          {},
                          el("th", { text: "Guest" }),
                          el("th", { text: "Category" }),
                          el("th", { text: "ID Type" }),
                          el("th", { text: "ID (Masked in Preview)" }),
                          el("th", { text: "Nationality" }),
                          el("th", { text: "Room" }),
                          el("th", { text: "Check-In Time" }),
                          el("th", { text: "Declaration Status" })
                        )
                      ),
                      el(
                        "tbody",
                        {},
                        preview.guests.map((g) =>
                          el(
                            "tr",
                            {},
                            el("td", {}, el("strong", { text: g.full_name }), el("div", { className: "muted", text: g.booking_code })),
                            el("td", {}, badge(g.guest_category, g.guest_category === "FOREIGN" ? "info" : "neutral")),
                            el("td", { text: g.id_document_type }),
                            el("td", {}, el("code", { text: g.id_document_masked })),
                            el("td", { text: g.nationality }),
                            el("td", { text: g.room_number ? `#${g.room_number}` : "-" }),
                            el("td", { text: formatDateTime(g.actual_check_in_at) }),
                            el(
                              "td",
                              {},
                              g.is_declared
                                ? el("div", {}, badge("Declared", "success"), el("div", { className: "muted", style: "font-size:0.72rem", text: formatDateTime(g.residence_declared_at) }))
                                : badge("Undeclared", "warning")
                            )
                          )
                        )
                      )
                    )
                  )
                : el("p", { className: "muted", text: "No guests match this residency export filter." })
            )
          );

          setChildren(
            historyHost,
            el(
              "div",
              { className: "card" },
              el("h3", { className: "card-title", style: "margin-bottom:10px", text: "Recent Residency Export History" }),
              history.length
                ? el(
                    "div",
                    { className: "table-wrap" },
                    el(
                      "table",
                      {},
                      el(
                        "thead",
                        {},
                        el("tr", {}, el("th", { text: "Exported At" }), el("th", { text: "Date Range" }), el("th", { text: "Format" }), el("th", { text: "Guests" }))
                      ),
                      el(
                        "tbody",
                        {},
                        history.map((h) =>
                          el(
                            "tr",
                            {},
                            el("td", { text: formatDateTime(h.exported_at) }),
                            el("td", { text: `${h.date_from || "-"} -> ${h.date_to || "-"}` }),
                            el("td", {}, badge(h.file_format, "info")),
                            el("td", { text: String(h.guest_count) })
                          )
                        )
                      )
                    )
                  )
                : el("p", { className: "muted", text: "No residency exports recorded yet." })
            )
          );
        }

        fromIn.addEventListener("change", () => {
          residencyFromDate = fromIn.value || isoDateOffset(0);
          loadResidencyData();
        });
        toIn.addEventListener("change", () => {
          residencyToDate = toIn.value || residencyFromDate;
          loadResidencyData();
        });
        incCheck.addEventListener("change", () => {
          residencyIncludeDeclared = incCheck.checked;
          loadResidencyData();
        });
        fmtSel.addEventListener("change", () => {
          residencyFormat = fmtSel.value;
        });
        refreshBtn.onclick = loadResidencyData;
        downloadBtn.onclick = async () => {
          downloadBtn.disabled = true;
          try {
            const filename = await apiDownload(
              `/api/v1/staff/residency-export?${buildResidencyParams({ format: residencyFormat })}`,
              { fallbackFilename: `residency_export.${residencyFormat}` }
            );
            showToast(`Exported ${filename}`, "success");
            await loadResidencyData();
          } finally {
            downloadBtn.disabled = false;
          }
        };

        tabContent.replaceChildren(
          el(
            "div",
            { className: "card", style: "margin-bottom:16px" },
            el(
              "div",
              { className: "form-grid" },
              el("div", { className: "field" }, el("label", { text: "From Date" }), fromIn),
              el("div", { className: "field" }, el("label", { text: "To Date" }), toIn),
              el("div", { className: "field" }, el("label", { text: "File Format" }), fmtSel)
            ),
            el(
              "div",
              { className: "row-between", style: "margin-top:12px;flex-wrap:wrap;gap:10px" },
              el("label", { className: "check-label" }, incCheck, "Include already declared guests"),
              el("div", { className: "row-gap-sm" }, refreshBtn, downloadBtn)
            )
          ),
          previewHost,
          historyHost
        );

        await loadResidencyData();
      } else if (staffTab === "guests") {
        const searchIn = el("input", {
          type: "text",
          value: guestSearchQuery,
          placeholder: "Search name, phone, email, masked ID, booking...",
          style: "min-width:260px",
        });
        const searchBtn = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "Search" });
        const listHost = el("div");

        async function loadGuestDirectory() {
          const params = new URLSearchParams();
          if (guestSearchQuery.trim()) params.set("search", guestSearchQuery.trim());
          if (["HOTEL_PARTNER", "ADMIN"].includes(state.user?.role) && selectedHotelId) {
            params.set("hotel_id", selectedHotelId);
          }
          const qs = params.toString() ? `?${params.toString()}` : "";
          const data = await apiRequest("GET", `/api/v1/staff/guest-profiles${qs}`);

          if (!data.profiles?.length) {
            setChildren(listHost, el("div", { className: "empty-state", text: "No master guest profiles found for this property." }));
            return;
          }

          setChildren(
            listHost,
            data.profiles.map((p) =>
              el(
                "div",
                { className: "card", style: "margin-bottom:14px" },
                el(
                  "div",
                  { className: "row-between", style: "margin-bottom:8px;flex-wrap:wrap;gap:8px" },
                  el(
                    "div",
                    {},
                    el("strong", { style: "font-size:1.05rem", text: p.full_name }),
                    el("div", { className: "muted", text: `${p.id_document_type || "-"}: ${p.id_document_masked || "-"} · ${p.nationality || "-"}` }),
                    (p.phone || p.email) ? el("div", { className: "muted", text: `${p.phone || ""}${p.phone && p.email ? " · " : ""}${p.email || ""}` }) : null
                  ),
                  el(
                    "div",
                    { className: "row-gap-sm" },
                    badge(`Occupant: ${p.stays_as_occupant}`, "info"),
                    badge(`Payer: ${p.stays_as_payer}`, p.stays_as_payer > 0 ? "success" : "neutral")
                  )
                ),
                el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el(
                      "thead",
                      {},
                      el(
                        "tr",
                        {},
                        el("th", { text: "Booking" }),
                        el("th", { text: "Room" }),
                        el("th", { text: "Dates" }),
                        el("th", { text: "Role" }),
                        el("th", { text: "Payer (A)" }),
                        el("th", { text: "Occupants (B, C...)" }),
                        el("th", { text: "Prepaid / Folio Due" })
                      )
                    ),
                    el(
                      "tbody",
                      {},
                      p.stay_history.map((h) =>
                        el(
                          "tr",
                          {},
                          el("td", {}, el("strong", { text: h.booking_code }), el("div", {}, badge(h.stay_status))),
                          el("td", { text: h.room_number ? `#${h.room_number}` : "-" }),
                          el("td", { text: `${h.check_in_date || "-"} -> ${h.check_out_date || "-"}` }),
                          el("td", {}, badge(h.role_in_stay, h.role_in_stay === "PAYER_AND_OCCUPANT" ? "success" : h.role_in_stay === "PAYER_ONLY" ? "warning" : "info")),
                          el("td", { text: h.payer_name || h.payer_email || "-" }),
                          el("td", { text: h.occupant_names?.length ? h.occupant_names.join(", ") : "-" }),
                          el("td", { text: `${formatVnd(h.prepaid_amount)} / ${formatVnd(h.folio_balance_due)}` })
                        )
                      )
                    )
                  )
                )
              )
            )
          );
        }

        searchBtn.onclick = () => {
          guestSearchQuery = searchIn.value;
          loadGuestDirectory();
        };
        searchIn.addEventListener("keydown", (e) => {
          if (e.key === "Enter") {
            guestSearchQuery = searchIn.value;
            loadGuestDirectory();
          }
        });

        tabContent.replaceChildren(
          el(
            "div",
            { className: "card row-between", style: "margin-bottom:16px;flex-wrap:wrap;gap:10px" },
            el("div", {}, el("strong", { text: "Master Guest Directory" }), el("div", { className: "muted", text: "Unified guest profiles showing Payer vs. Occupant responsibility across stays." })),
            el("div", { className: "row-gap-sm" }, searchIn, searchBtn)
          ),
          listHost
        );

        await loadGuestDirectory();
      }
    }

    await renderSubTab();
  }

  window.StayStaffViews = {
    renderFrontDeskView,
    openStayDrawer,
    openWalkInModal,
  };
})();
