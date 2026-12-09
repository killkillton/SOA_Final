(function () {
  const {
    state,
    el,
    setChildren,
    badge,
    formatVnd,
    isoDateOffset,
    resolveHotelImageUrl,
    showToast,
    apiRequest,
    openModal,
    closeModal,
  } = window.StayApp;

  const ALLOWED_NEXT_STATUS = {
    AVAILABLE: ["MAINTENANCE"],
    OCCUPIED: ["CLEANING", "MAINTENANCE"],
    CLEANING: ["AVAILABLE", "MAINTENANCE"],
    MAINTENANCE: ["AVAILABLE", "CLEANING"],
  };

  let partnerTab = "rooms";
  let partnerBookingFilter = "ALL";
  let selectedHotelId = "";
  let selectedCalendarRtId = "";

  function openCreateHotelModal(onDone) {
    const nameIn = el("input", { type: "text", placeholder: "e.g. Saigon Riverside Hotel" });
    const taxIn = el("input", { type: "text", placeholder: "e.g. 0309998881" });
    const cityIn = el("input", { type: "text", value: "Ho Chi Minh" });
    const addrIn = el("input", { type: "text", placeholder: "Street & District" });
    const starIn = el("input", { type: "number", min: 1, max: 5, value: 4 });
    const ciIn = el("input", { type: "time", value: "14:00" });
    const coIn = el("input", { type: "time", value: "12:00" });
    const saveBtn = el("button", { type: "button", className: "btn btn-primary", text: "Register Property" });

    saveBtn.onclick = async () => {
      saveBtn.disabled = true;
      try {
        const hotel = await apiRequest("POST", "/api/v1/hotels", {
          body: {
            name: nameIn.value.trim(),
            tax_code: taxIn.value.trim(),
            city: cityIn.value.trim(),
            address: addrIn.value.trim() || null,
            star_rating: Number(starIn.value || 4),
            check_in_time: `${ciIn.value}:00`,
            check_out_time: `${coIn.value}:00`,
          },
        });
        selectedHotelId = hotel.hotel_id;
        showToast("Property registered! Awaiting Admin approval.", "success");
        closeModal();
        onDone();
      } finally {
        saveBtn.disabled = false;
      }
    };

    openModal(
      "Register New Property",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Hotel Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Business Tax Code" }), taxIn),
          el("div", { className: "field" }, el("label", { text: "City" }), cityIn),
          el("div", { className: "field" }, el("label", { text: "Address" }), addrIn),
          el("div", { className: "field" }, el("label", { text: "Star Rating (1-5)" }), starIn),
          el("div", { className: "field" }, el("label", { text: "Check-in Time" }), ciIn),
          el("div", { className: "field" }, el("label", { text: "Check-out Time" }), coIn)
        ),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          saveBtn
        )
      )
    );
  }

  function openRoomTypeModal(hotelId, onDone) {
    const nameIn = el("input", { type: "text", placeholder: "e.g. Deluxe King" });
    const adultsIn = el("input", { type: "number", min: 1, value: 2 });
    const childIn = el("input", { type: "number", min: 0, value: 1 });
    const priceIn = el("input", { type: "number", min: 0, step: 50000, value: 1200000 });
    const totalIn = el("input", { type: "number", min: 1, value: 5 });
    const accessCheck = el("input", { type: "checkbox" });
    const workCheck = el("input", { type: "checkbox", checked: true });
    const saveBtn = el("button", { type: "button", className: "btn btn-primary", text: "Create Room Type" });

    saveBtn.onclick = async () => {
      saveBtn.disabled = true;
      try {
        await apiRequest("POST", `/api/v1/hotels/${hotelId}/room-types`, {
          body: {
            name: nameIn.value.trim(),
            max_adults: Number(adultsIn.value),
            max_children: Number(childIn.value),
            base_price: Number(priceIn.value),
            total_rooms: Number(totalIn.value),
            is_accessible: accessCheck.checked,
            has_workspace: workCheck.checked,
          },
        });
        showToast("Room type created.", "success");
        closeModal();
        onDone();
      } finally {
        saveBtn.disabled = false;
      }
    };

    openModal(
      "Add Room Type",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Room Type Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Base Price / Night (VND)" }), priceIn),
          el("div", { className: "field" }, el("label", { text: "Max Adults" }), adultsIn),
          el("div", { className: "field" }, el("label", { text: "Max Children" }), childIn),
          el("div", { className: "field" }, el("label", { text: "Total Rooms" }), totalIn)
        ),
        el(
          "div",
          { className: "row-gap-sm", style: "margin-top:12px" },
          el("label", { className: "check-label" }, accessCheck, "Accessible"),
          el("label", { className: "check-label" }, workCheck, "Workspace")
        ),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          saveBtn
        )
      )
    );
  }

  function openPhysicalRoomModal(roomType, onDone) {
    const numIn = el("input", { type: "text", placeholder: "e.g. 101" });
    const floorIn = el("input", { type: "number", value: 1 });
    const elevCheck = el("input", { type: "checkbox" });
    const saveBtn = el("button", { type: "button", className: "btn btn-primary", text: "Add Unit" });

    saveBtn.onclick = async () => {
      saveBtn.disabled = true;
      try {
        await apiRequest("POST", `/api/v1/room-types/${roomType.room_type_id}/physical-rooms`, {
          body: {
            room_number: numIn.value.trim(),
            floor: Number(floorIn.value),
            is_near_elevator: elevCheck.checked,
          },
        });
        showToast(`Room ${numIn.value.trim()} added.`, "success");
        closeModal();
        onDone();
      } finally {
        saveBtn.disabled = false;
      }
    };

    openModal(
      `Add Physical Room — ${roomType.name}`,
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Room Number" }), numIn),
          el("div", { className: "field" }, el("label", { text: "Floor" }), floorIn)
        ),
        el("label", { className: "check-label", style: "margin-top:12px" }, elevCheck, "Near Elevator"),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          saveBtn
        )
      )
    );
  }

  function openPhysicalRoomStatusModal(room, onDone) {
    const options = ALLOWED_NEXT_STATUS[room.status] || ["AVAILABLE"];
    const select = el(
      "select",
      {},
      options.map((s) => el("option", { value: s, text: s }))
    );
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Update Status" });
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("PATCH", `/api/v1/physical-rooms/${room.physical_room_id}/status`, {
          body: { status: select.value },
        });
        showToast(`Room ${room.room_number} marked ${select.value}.`, "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      `Room ${room.room_number} Status`,
      el(
        "div",
        {},
        el("p", { className: "muted", text: `Current status: ${room.status}` }),
        el("div", { className: "field" }, el("label", { text: "New Status" }), select),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      )
    );
  }

  function openRatePlanModal(roomTypes, defaultRtId, onDone) {
    const rtSelect = el(
      "select",
      {},
      roomTypes.map((rt) => el("option", { value: rt.room_type_id, text: rt.name }))
    );
    if (defaultRtId) rtSelect.value = defaultRtId;

    const nameIn = el("input", { type: "text", placeholder: "e.g. Flexible Standard" });
    const segSelect = el(
      "select",
      {},
      el("option", { value: "", text: "All Guests" }),
      el("option", { value: "STUDENT", text: "STUDENT" }),
      el("option", { value: "BUSINESS", text: "BUSINESS" }),
      el("option", { value: "SENIOR", text: "SENIOR" })
    );
    const modIn = el("input", { type: "number", step: 10000, value: 0 });
    const cancelHoursIn = el("input", { type: "number", min: 0, value: 24 });
    const adultFeeIn = el("input", { type: "number", min: 0, value: 0 });
    const childFeeIn = el("input", { type: "number", min: 0, value: 0 });
    const refundCheck = el("input", { type: "checkbox", checked: true });

    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Create Rate Plan" });
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("POST", `/api/v1/room-types/${rtSelect.value}/rate-plans`, {
          body: {
            name: nameIn.value.trim(),
            target_segment: segSelect.value || null,
            price_modifier: Number(modIn.value || 0),
            is_refundable: refundCheck.checked,
            free_cancel_hours: refundCheck.checked ? Number(cancelHoursIn.value || 24) : null,
            extra_adult_fee: Number(adultFeeIn.value || 0),
            extra_child_fee: Number(childFeeIn.value || 0),
          },
        });
        showToast("Rate plan created.", "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      "Add Rate Plan",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Room Type" }), rtSelect),
          el("div", { className: "field" }, el("label", { text: "Rate Plan Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Target Segment" }), segSelect),
          el("div", { className: "field" }, el("label", { text: "Price Modifier (VND, +/-)" }), modIn),
          el("div", { className: "field" }, el("label", { text: "Free Cancel Hours Prior" }), cancelHoursIn),
          el("div", { className: "field" }, el("label", { text: "Extra Adult Fee / Night" }), adultFeeIn),
          el("div", { className: "field" }, el("label", { text: "Extra Child Fee / Night" }), childFeeIn)
        ),
        el("label", { className: "check-label", style: "margin-top:12px" }, refundCheck, "Refundable Rate"),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      )
    );
  }

  function openCalendarModal(roomType, onDone) {
    const startIn = el("input", { type: "date", value: isoDateOffset(1) });
    const endIn = el("input", { type: "date", value: isoDateOffset(14) });
    const allotIn = el("input", { type: "number", min: 0, value: roomType.total_rooms || 5 });
    const overrideIn = el("input", { type: "number", min: 0, placeholder: "Leave blank for base price" });
    const stopCheck = el("input", { type: "checkbox" });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Apply Calendar Update" });

    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("PUT", `/api/v1/room-types/${roomType.room_type_id}/calendar`, {
          body: {
            start_date: startIn.value,
            end_date: endIn.value,
            allotment: Number(allotIn.value),
            override_price: overrideIn.value.trim() ? Number(overrideIn.value) : null,
            is_stop_sell: stopCheck.checked,
          },
        });
        showToast("Calendar inventory updated.", "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      `Update Availability — ${roomType.name}`,
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Start Date" }), startIn),
          el("div", { className: "field" }, el("label", { text: "End Date" }), endIn),
          el("div", { className: "field" }, el("label", { text: "Room Allotment" }), allotIn),
          el("div", { className: "field" }, el("label", { text: "Override Nightly Price (VND)" }), overrideIn)
        ),
        el("label", { className: "check-label", style: "margin-top:12px" }, stopCheck, "Stop Sell for this range"),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      )
    );
  }

  function openHotelServiceModal(hotelId, existingService, onDone) {
    const isEdit = Boolean(existingService);
    const catSel = el(
      "select",
      {},
      el("option", { value: "DINING", text: "Dining / F&B (Ăn uống)" }),
      el("option", { value: "TRANSPORT", text: "Transport / Pickup (Đưa đón)" }),
      el("option", { value: "LAUNDRY", text: "Laundry (Giặt ủi)" }),
      el("option", { value: "OTHER", text: "Other Service (Khác)" })
    );
    if (existingService?.category) catSel.value = existingService.category;

    const nameIn = el("input", {
      type: "text",
      placeholder: "e.g. Buffet Brunch / Airport Pickup",
      value: existingService?.name || "",
    });
    const priceIn = el("input", {
      type: "number",
      min: 0,
      step: 10000,
      value: existingService ? existingService.unit_price : 250000,
    });
    const descIn = el("input", {
      type: "text",
      placeholder: "Optional details (e.g. per guest / one-way sedan)",
      value: existingService?.description || "",
    });
    const activeCheck = el("input", {
      type: "checkbox",
      checked: existingService ? Boolean(existingService.is_active) : true,
    });
    const saveBtn = el("button", {
      type: "button",
      className: "btn btn-primary",
      text: isEdit ? "Save Service" : "Create Service",
    });

    saveBtn.onclick = async () => {
      const trimmedName = nameIn.value.trim();
      const unitPrice = Math.trunc(Number(priceIn.value));
      if (!trimmedName || Number.isNaN(unitPrice) || unitPrice < 0) {
        showToast("Please enter a valid service name and non-negative VND price.", "error");
        return;
      }
      saveBtn.disabled = true;
      try {
        if (isEdit) {
          await apiRequest("PATCH", `/api/v1/partner/services/${existingService.service_id}`, {
            body: {
              category: catSel.value,
              name: trimmedName,
              description: descIn.value.trim() || null,
              unit_price: unitPrice,
              is_active: activeCheck.checked,
            },
          });
          showToast("Hotel service updated.", "success");
        } else {
          await apiRequest("POST", "/api/v1/partner/services", {
            body: {
              hotel_id: hotelId,
              category: catSel.value,
              name: trimmedName,
              description: descIn.value.trim() || null,
              unit_price: unitPrice,
              is_active: activeCheck.checked,
            },
          });
          showToast("Hotel service created.", "success");
        }
        closeModal();
        onDone();
      } finally {
        saveBtn.disabled = false;
      }
    };

    openModal(
      isEdit ? "Edit Hotel Service" : "Add Hotel Service",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Category" }), catSel),
          el("div", { className: "field" }, el("label", { text: "Service Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Unit Price (VND)" }), priceIn),
          el("div", { className: "field" }, el("label", { text: "Description" }), descIn)
        ),
        el("label", { className: "check-label", style: "margin-top:12px" }, activeCheck, "Active (available at front desk)"),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          saveBtn
        )
      )
    );
  }

  function openAddStaffModal(hotelId, onDone) {
    const emailIn = el("input", { type: "email", placeholder: "frontdesk@hotel.vn" });
    const nameIn = el("input", { type: "text", placeholder: "Staff full name" });
    const phoneIn = el("input", { type: "text", placeholder: "Phone number" });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Create Staff Account" });

    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("POST", "/api/v1/staff", {
          body: {
            email: emailIn.value.trim(),
            full_name: nameIn.value.trim(),
            phone: phoneIn.value.trim() || null,
            hotel_id: hotelId,
          },
        });
        showToast("Front-desk staff invited! Linked on first sign-in.", "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      "Invite Front-Desk Staff",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Staff Email" }), emailIn),
          el("div", { className: "field" }, el("label", { text: "Full Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Phone" }), phoneIn)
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

  async function renderPartnerView(root) {
    const container = el("div", { className: "container" });
    root.replaceChildren(container);

    if (!state.user || !["HOTEL_PARTNER", "ADMIN"].includes(state.user.role)) {
      container.appendChild(
        el(
          "div",
          { className: "empty-state" },
          el("h2", { text: "Hotel Partner Workspace" }),
          el("p", { className: "muted", text: "Sign in with a Hotel Partner or Admin account to manage properties, inventory, and revenue." }),
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "Switch Account / Sign In",
            onClick: () => window.StayAppShell.openAuthModal(() => renderPartnerView(root)),
          })
        )
      );
      return;
    }

    let hotels = [];
    try {
      hotels = await apiRequest("GET", "/api/v1/hotels/mine");
    } catch (_) {
      container.appendChild(el("div", { className: "empty-state", text: "Failed to load your properties." }));
      return;
    }

    if (!hotels.length) {
      container.appendChild(
        el(
          "div",
          { className: "empty-state" },
          el("h2", { text: "Welcome to luma stay Partner Portal" }),
          el("p", { className: "muted", text: "Register your first hotel property to start setting up rooms, rates, and availability." }),
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "+ Register Property",
            onClick: () => openCreateHotelModal(() => renderPartnerView(root)),
          })
        )
      );
      return;
    }

    if (!selectedHotelId || !hotels.some((h) => h.hotel_id === selectedHotelId)) {
      selectedHotelId = hotels[0].hotel_id;
    }
    const hotel = hotels.find((h) => h.hotel_id === selectedHotelId);

    const hotelSelect = el(
      "select",
      { style: "width:auto;min-width:240px" },
      hotels.map((h) => el("option", { value: h.hotel_id, text: `${h.name} (${h.city}) - ${h.status}` }))
    );
    hotelSelect.value = hotel.hotel_id;
    hotelSelect.addEventListener("change", () => {
      selectedHotelId = hotelSelect.value;
      selectedCalendarRtId = "";
      renderPartnerView(root);
    });

    container.appendChild(
      el(
        "div",
        { className: "page-header" },
        el(
          "div",
          {},
          el("div", { className: "row-gap-sm" }, el("h1", { className: "page-title", text: hotel.name }), badge(hotel.status)),
          el("p", { className: "page-subtitle", text: `${hotel.city} | Tax Code: ${hotel.tax_code} | Platform Commission: ${(Number(hotel.commission_rate) * 100).toFixed(1)}%` })
        ),
        el(
          "div",
          { className: "row-gap-sm" },
          hotelSelect,
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "+ Add Property",
            onClick: () => openCreateHotelModal(() => renderPartnerView(root)),
          })
        )
      )
    );

    if (hotel.status !== "ACTIVE") {
      container.appendChild(
        el(
          "div",
          { className: "summary-box", style: "margin-bottom:16px;border-color:#fcd34d;background:#fffbeb" },
          el("strong", { text: `Property is currently ${hotel.status}. ` }),
          el("span", { text: "You can configure rooms and calendar now; an Admin must set status to ACTIVE before guests can find it in Search." })
        )
      );
    }

    const kpiSlot = el("div", { className: "kpi-grid" });
    const opsSlot = el("div", { className: "card", style: "margin-bottom:16px" });
    container.appendChild(kpiSlot);
    container.appendChild(opsSlot);
    apiRequest("GET", `/api/v1/reports/hotels/${hotel.hotel_id}/revenue`, { silentError: true })
      .then((rep) => {
        kpiSlot.replaceChildren(
          el("div", { className: "kpi-card" }, el("div", { className: "kpi-label", text: "Gross Revenue" }), el("div", { className: "kpi-value", text: formatVnd(rep.total_gross_amount) })),
          el("div", { className: "kpi-card" }, el("div", { className: "kpi-label", text: "Platform Commission" }), el("div", { className: "kpi-value", text: formatVnd(rep.total_commission) })),
          el("div", { className: "kpi-card" }, el("div", { className: "kpi-label", text: "Net Hotel Payout" }), el("div", { className: "kpi-value", text: formatVnd(rep.net_hotel_payout) })),
          el(
            "div",
            { className: "kpi-card" },
            el("div", { className: "kpi-label", text: "Unsettled / Disputed" }),
            el("div", { className: "kpi-value", text: formatVnd(rep.unsettled_amount) }),
            el("div", { className: "kpi-sub", text: `Settled: ${formatVnd(rep.settled_amount)} | Disputed: ${formatVnd(rep.disputed_amount)}` })
          )
        );
      })
      .catch(() => {});

    apiRequest("GET", `/api/v1/staff/daily-operations?hotel_id=${encodeURIComponent(hotel.hotel_id)}`, { silentError: true })
      .then((ops) => {
        const arr = ops.arrivals || {};
        const dep = ops.departures || {};
        const rc = ops.room_counts || {};
        opsSlot.replaceChildren(
          el(
            "div",
            { className: "card-header" },
            el(
              "div",
              {},
              el("h2", { className: "card-title", text: `Today's Operations (${ops.date})` }),
              el("p", { className: "muted", text: "Live room occupancy alongside today's scheduled arrivals and departures." })
            ),
            el(
              "div",
              { className: "row-gap-sm" },
              el("button", {
                type: "button",
                className: "btn btn-secondary btn-sm",
                text: "Open Front Desk",
                onClick: () => window.StayAppShell?.navigate?.("staff"),
              }),
              el("button", {
                type: "button",
                className: "btn btn-secondary btn-sm",
                text: "Room Rack & Floor Map",
                onClick: () => window.StayAppShell?.navigate?.("rack"),
              })
            )
          ),
          el(
            "div",
            { className: "kpi-grid" },
            el(
              "div",
              { className: "kpi-card" },
              el("div", { className: "kpi-label", text: "Arrivals Today" }),
              el("div", { className: "kpi-value", text: String(arr.total ?? 0) }),
              el("div", { className: "kpi-sub", text: `Pending: ${arr.pending_checkin_count ?? 0} | Checked In: ${arr.checked_in_count ?? 0}` })
            ),
            el(
              "div",
              { className: "kpi-card" },
              el("div", { className: "kpi-label", text: "Departures Today" }),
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
          )
        );
      })
      .catch(() => {
        opsSlot.remove();
      });

    const subtabBar = el("div", { className: "subtabs" });
    const tabContent = el("div");
    container.append(subtabBar, tabContent);

    const tabs = [
      ["rooms", "Rooms & Units"],
      ["photos", "Photos"],
      ["rates", "Rate Plans"],
      ["calendar", "Calendar & Allotment"],
      ["services", "Hotel Services"],
      ["bookings", "Bookings"],
      ["staff", "Front-Desk Staff"],
    ];

    async function renderSubTab() {
      setChildren(
        subtabBar,
        tabs.map(([id, label]) =>
          el("button", {
            type: "button",
            className: `subtab ${partnerTab === id ? "active" : ""}`,
            text: label,
            onClick: () => {
              partnerTab = id;
              renderSubTab();
            },
          })
        )
      );

      tabContent.replaceChildren(el("div", { className: "empty-state", text: "Loading..." }));
      const roomTypes = await apiRequest("GET", `/api/v1/hotels/${hotel.hotel_id}/room-types`);

      if (partnerTab === "rooms") {
        const header = el(
          "div",
          { className: "row-between", style: "margin-bottom:14px" },
          el("h2", { className: "card-title", text: `Room Types (${roomTypes.length})` }),
          el("button", {
            type: "button",
            className: "btn btn-primary btn-sm",
            text: "+ Add Room Type",
            onClick: () => openRoomTypeModal(hotel.hotel_id, renderSubTab),
          })
        );

        if (!roomTypes.length) {
          tabContent.replaceChildren(header, el("div", { className: "empty-state", text: "No room types defined yet." }));
          return;
        }

        const physicalLists = await Promise.all(
          roomTypes.map((rt) =>
            apiRequest("GET", `/api/v1/room-types/${rt.room_type_id}/physical-rooms`, { silentError: true }).catch(() => [])
          )
        );

        const cards = roomTypes.map((rt, idx) => {
          const units = physicalLists[idx];
          return el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el(
                "div",
                {},
                el("strong", { style: "font-size:1.05rem", text: rt.name }),
                el("div", { className: "muted", text: `Base: ${formatVnd(rt.base_price)} / night | Allotment cap: ${rt.total_rooms} | Capacity: ${rt.max_adults}A + ${rt.max_children}C` })
              ),
              el(
                "div",
                { className: "row-gap-sm" },
                rt.is_accessible ? badge("Accessible", "info") : null,
                rt.has_workspace ? badge("Workspace", "info") : null,
                el("button", {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  text: "+ Add Room Unit",
                  onClick: () => openPhysicalRoomModal(rt, renderSubTab),
                })
              )
            ),
            units.length
              ? el(
                  "div",
                  { className: "room-tile-grid" },
                  units.map((u) =>
                    el(
                      "button",
                      {
                        type: "button",
                        className: `room-tile status-${u.status}`,
                        onClick: () => openPhysicalRoomStatusModal(u, renderSubTab),
                      },
                      el("span", { className: "room-tile-num", text: `Room ${u.room_number}` }),
                      el("span", { className: "room-tile-sub", text: `${u.status}${u.floor !== null ? ` · Fl ${u.floor}` : ""}` })
                    )
                  )
                )
              : el("div", { className: "muted", text: "No physical room numbers registered yet." })
          );
        });
        setChildren(tabContent, header, cards);
      } else if (partnerTab === "rates") {
        const header = el(
          "div",
          { className: "row-between", style: "margin-bottom:14px" },
          el("h2", { className: "card-title", text: "Rate Plans" }),
          roomTypes.length
            ? el("button", {
                type: "button",
                className: "btn btn-primary btn-sm",
                text: "+ Add Rate Plan",
                onClick: () => openRatePlanModal(roomTypes, roomTypes[0].room_type_id, renderSubTab),
              })
            : null
        );
        if (!roomTypes.length) {
          tabContent.replaceChildren(header, el("div", { className: "empty-state", text: "Create a Room Type first." }));
          return;
        }
        const plansByRt = await Promise.all(
          roomTypes.map((rt) =>
            apiRequest("GET", `/api/v1/room-types/${rt.room_type_id}/rate-plans`, { silentError: true }).catch(() => [])
          )
        );
        const cards = roomTypes.map((rt, idx) => {
          const plans = plansByRt[idx];
          return el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("strong", { text: `${rt.name} (Base ${formatVnd(rt.base_price)})` }),
              el("button", {
                type: "button",
                className: "btn btn-secondary btn-sm",
                text: "+ Add Rate Plan",
                onClick: () => openRatePlanModal(roomTypes, rt.room_type_id, renderSubTab),
              })
            ),
            plans.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Name" }), el("th", { text: "Segment" }), el("th", { text: "Modifier" }), el("th", { text: "Effective Nightly" }), el("th", { text: "Cancellation" }))),
                    el(
                      "tbody",
                      {},
                      plans.map((rp) =>
                        el(
                          "tr",
                          {},
                          el("td", { text: rp.name }),
                          el("td", {}, rp.target_segment ? badge(rp.target_segment, "info") : badge("All Guests", "neutral")),
                          el("td", { text: formatVnd(rp.price_modifier) }),
                          el("td", { text: formatVnd(Math.max(0, rt.base_price + rp.price_modifier)) }),
                          el("td", {}, rp.is_refundable ? badge(`Free cancel ${rp.free_cancel_hours ?? 0}h`, "success") : badge("Non-refundable", "neutral"))
                        )
                      )
                    )
                  )
                )
              : el("div", { className: "muted", text: "No rate plans yet." })
          );
        });
        setChildren(tabContent, header, cards);
      } else if (partnerTab === "calendar") {
        if (!roomTypes.length) {
          tabContent.replaceChildren(el("div", { className: "empty-state", text: "Create a Room Type before managing calendar allotment." }));
          return;
        }
        if (!selectedCalendarRtId || !roomTypes.some((rt) => rt.room_type_id === selectedCalendarRtId)) {
          selectedCalendarRtId = roomTypes[0].room_type_id;
        }
        const activeRt = roomTypes.find((rt) => rt.room_type_id === selectedCalendarRtId);
        const rtSelect = el(
          "select",
          { style: "width:auto;min-width:220px" },
          roomTypes.map((rt) => el("option", { value: rt.room_type_id, text: rt.name }))
        );
        rtSelect.value = activeRt.room_type_id;
        rtSelect.addEventListener("change", () => {
          selectedCalendarRtId = rtSelect.value;
          renderSubTab();
        });

        const calRows = await apiRequest(
          "GET",
          `/api/v1/room-types/${activeRt.room_type_id}/calendar?start_date=${isoDateOffset(0)}&end_date=${isoDateOffset(14)}`
        );

        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("div", { className: "row-gap-sm" }, el("strong", { text: "14-Day Allotment & Rates" }), rtSelect),
              el("button", {
                type: "button",
                className: "btn btn-primary btn-sm",
                text: "Update Date Range",
                onClick: () => openCalendarModal(activeRt, renderSubTab),
              })
            ),
            calRows.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Date" }), el("th", { text: "Allotment" }), el("th", { text: "Reserved" }), el("th", { text: "Remaining" }), el("th", { text: "Nightly Rate" }), el("th", { text: "Status" }))),
                    el(
                      "tbody",
                      {},
                      calRows.map((d) =>
                        el(
                          "tr",
                          {},
                          el("td", { text: d.date }),
                          el("td", { text: d.allotment }),
                          el("td", { text: d.reserved_count }),
                          el("td", { text: Math.max(0, d.allotment - d.reserved_count) }),
                          el("td", { text: formatVnd(d.override_price !== null ? d.override_price : activeRt.base_price) }),
                          el("td", {}, d.is_stop_sell ? badge("STOP SELL", "danger") : badge("OPEN", "success"))
                        )
                      )
                    )
                  )
                )
              : el("div", { className: "empty-state", text: "No calendar days initialized in the next 14 days. Click Update Date Range." })
          )
        );
      } else if (partnerTab === "services") {
        const services = await apiRequest(
          "GET",
          `/api/v1/partner/services?hotel_id=${hotel.hotel_id}&include_inactive=true`,
          { silentError: true }
        ).catch(() => []);

        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el(
                "div",
                {},
                el("h2", { className: "card-title", text: `Hotel Add-on Services (${services.length})` }),
                el("p", {
                  className: "muted",
                  text: "Configure dining, airport transfer, laundry, and add-on charges staff can bill to guest folios.",
                })
              ),
              el("button", {
                type: "button",
                className: "btn btn-primary btn-sm",
                text: "+ Add Service",
                onClick: () => openHotelServiceModal(hotel.hotel_id, null, renderSubTab),
              })
            ),
            services.length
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
                        el("th", { text: "Category" }),
                        el("th", { text: "Service" }),
                        el("th", { text: "Unit Price (VND)" }),
                        el("th", { text: "Status" }),
                        el("th", { text: "Actions" })
                      )
                    ),
                    el(
                      "tbody",
                      {},
                      services.map((svc) =>
                        el(
                          "tr",
                          {},
                          el("td", {}, badge(svc.category, "info")),
                          el(
                            "td",
                            {},
                            el("strong", { text: svc.name }),
                            svc.description ? el("div", { className: "muted", text: svc.description }) : null
                          ),
                          el("td", { text: formatVnd(svc.unit_price) }),
                          el("td", {}, svc.is_active ? badge("Active", "success") : badge("Inactive", "danger")),
                          el(
                            "td",
                            {},
                            el(
                              "div",
                              { className: "row-gap-sm" },
                              el("button", {
                                type: "button",
                                className: "btn btn-secondary btn-sm",
                                text: "Edit",
                                onClick: () => openHotelServiceModal(hotel.hotel_id, svc, renderSubTab),
                              }),
                              el("button", {
                                type: "button",
                                className: "btn btn-secondary btn-sm",
                                text: svc.is_active ? "Disable" : "Enable",
                                onClick: async (e) => {
                                  const btn = e.currentTarget;
                                  btn.disabled = true;
                                  try {
                                    await apiRequest("PATCH", `/api/v1/partner/services/${svc.service_id}`, {
                                      body: { is_active: !svc.is_active },
                                    });
                                    showToast(`Service ${svc.is_active ? "disabled" : "enabled"}.`, "success");
                                    await renderSubTab();
                                  } finally {
                                    btn.disabled = false;
                                  }
                                },
                              })
                            )
                          )
                        )
                      )
                    )
                  )
                )
              : el("div", {
                  className: "empty-state",
                  text: "No hotel services configured yet. Add dining, transfer, or laundry options above.",
                })
          )
        );
      } else if (partnerTab === "bookings") {
        const bookings = await apiRequest(
          "GET",
          `/api/v1/bookings/me?hotel_id=${encodeURIComponent(hotel.hotel_id)}`,
          { silentError: true }
        ).catch(() => []);

        const filters = [
          ["ALL", "All"],
          ["PENDING_PAYMENT", "Pending Payment"],
          ["CONFIRMED", "Confirmed"],
          ["COMPLETED", "Completed"],
          ["CANCELLED", "Cancelled"],
          ["NO_SHOW", "No-Show"],
        ];
        const filterChips = filters.map(([key, label]) =>
          el("button", {
            type: "button",
            className: `chip ${partnerBookingFilter === key ? "active" : ""}`,
            text: label,
            onClick: () => {
              partnerBookingFilter = key;
              renderSubTab();
            },
          })
        );
        const shown =
          partnerBookingFilter === "ALL"
            ? bookings
            : bookings.filter((b) => b.status === partnerBookingFilter);

        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("h2", { className: "card-title", text: `Property Bookings (${bookings.length})` }),
              el("div", { className: "chip-row" }, filterChips)
            ),
            shown.length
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
                        el("th", { text: "Booking" }),
                        el("th", { text: "Guest" }),
                        el("th", { text: "Stay Dates" }),
                        el("th", { text: "Status" }),
                        el("th", { text: "Paid / Total" }),
                        el("th", { text: "Latest Update" })
                      )
                    ),
                    el(
                      "tbody",
                      {},
                      shown.map((b) => {
                        const latestLog = b.logs && b.logs.length ? b.logs[b.logs.length - 1] : null;
                        return el(
                          "tr",
                          {},
                          el(
                            "td",
                            {},
                            el("strong", { text: b.booking_code }),
                            el("div", { className: "muted", text: b.source })
                          ),
                          el(
                            "td",
                            {},
                            el("div", { text: b.primary_guest_name }),
                            el("div", { className: "muted", text: b.primary_guest_phone })
                          ),
                          el("td", { text: `${b.check_in_date} -> ${b.check_out_date}` }),
                          el("td", {}, badge(b.status)),
                          el("td", { text: `${formatVnd(b.paid_amount)} / ${formatVnd(b.total_amount)}` }),
                          el("td", { className: "muted", text: latestLog?.reason || "-" })
                        );
                      })
                    )
                  )
                )
              : el("div", { className: "empty-state", text: "No bookings match this filter." })
          )
        );
      } else if (partnerTab === "photos") {
        const freshHotel = await apiRequest("GET", `/api/v1/hotels/${hotel.hotel_id}`);
        const urls = Array.isArray(freshHotel.image_urls) ? [...freshHotel.image_urls] : [];
        const fileInput = el("input", {
          type: "file",
          accept: "image/jpeg,image/png,image/webp",
          multiple: true,
        });
        const uploadBtn = el("button", { type: "button", className: "btn btn-primary btn-sm", text: "Upload Photos" });
        uploadBtn.onclick = async () => {
          const files = Array.from(fileInput.files || []);
          if (!files.length) {
            showToast("Please choose at least one image file.", "error");
            return;
          }
          uploadBtn.disabled = true;
          try {
            let uploadedCount = 0;
            for (const f of files) {
              const fd = new FormData();
              fd.append("file", f);
              await apiRequest("POST", `/api/v1/hotels/${hotel.hotel_id}/images`, { body: fd });
              uploadedCount += 1;
            }
            showToast(`Uploaded ${uploadedCount} hotel photo(s).`, "success");
            renderSubTab();
          } finally {
            uploadBtn.disabled = false;
          }
        };

        const urlInput = el("input", { type: "url", placeholder: "https://example.com/hotel-photo.jpg" });
        const addUrlBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Add Image URL" });
        addUrlBtn.onclick = async () => {
          const rawUrl = urlInput.value.trim();
          if (!/^https?:\/\/\S+/i.test(rawUrl)) {
            showToast("Please enter a valid http(s):// image URL.", "error");
            return;
          }
          if (urls.length >= 12) {
            showToast("Maximum 12 images allowed per hotel.", "error");
            return;
          }
          addUrlBtn.disabled = true;
          try {
            await apiRequest("PATCH", `/api/v1/hotels/${hotel.hotel_id}`, {
              body: { image_urls: [...urls, rawUrl] },
            });
            showToast("Image URL added.", "success");
            renderSubTab();
          } finally {
            addUrlBtn.disabled = false;
          }
        };

        const uploadPrefix = `/api/v1/hotels/${hotel.hotel_id}/images/`;
        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("h2", { className: "card-title", text: `Property Photos (${urls.length}/12)` }),
              el("span", { className: "muted", text: "First image is used as the primary hotel cover on Explore & Search." })
            ),
            el(
              "div",
              { className: "form-grid", style: "margin-bottom:16px" },
              el(
                "div",
                { className: "field" },
                el("label", { text: "Upload JPG / PNG / WebP (max 5 MB each)" }),
                el("div", { className: "row-gap-sm" }, fileInput, uploadBtn)
              ),
              el(
                "div",
                { className: "field" },
                el("label", { text: "Or add external image URL" }),
                el("div", { className: "row-gap-sm" }, urlInput, addUrlBtn)
              )
            ),
            urls.length
              ? el(
                  "div",
                  { className: "partner-photo-grid" },
                  urls.map((imgUrl, idx) => {
                    const isLocalUpload = String(imgUrl).startsWith(uploadPrefix);
                    const fileName = isLocalUpload ? String(imgUrl).slice(uploadPrefix.length) : "";
                    return el(
                      "div",
                      { className: "partner-photo-card" },
                      el("img", {
                        className: "partner-photo-thumb",
                        src: resolveHotelImageUrl(imgUrl),
                        alt: `${hotel.name} photo ${idx + 1}`,
                      }),
                      el(
                        "div",
                        { className: "partner-photo-meta" },
                        idx === 0 ? badge("Cover Photo", "success") : badge(`Photo #${idx + 1}`, "neutral"),
                        el(
                          "div",
                          { className: "row-gap-sm" },
                          idx > 0
                            ? el("button", {
                                type: "button",
                                className: "btn btn-secondary btn-sm",
                                text: "Set as Cover",
                                onClick: async () => {
                                  const reordered = [imgUrl, ...urls.filter((_, j) => j !== idx)];
                                  await apiRequest("PATCH", `/api/v1/hotels/${hotel.hotel_id}`, {
                                    body: { image_urls: reordered },
                                  });
                                  showToast("Primary cover photo updated.", "success");
                                  renderSubTab();
                                },
                              })
                            : null,
                          el("button", {
                            type: "button",
                            className: "btn btn-danger btn-sm",
                            text: "Remove",
                            onClick: async () => {
                              if (isLocalUpload && fileName) {
                                await apiRequest("DELETE", `/api/v1/hotels/${hotel.hotel_id}/images/${encodeURIComponent(fileName)}`);
                              } else {
                                const remaining = urls.filter((_, j) => j !== idx);
                                await apiRequest("PATCH", `/api/v1/hotels/${hotel.hotel_id}`, {
                                  body: { image_urls: remaining },
                                });
                              }
                              showToast("Photo removed.", "info");
                              renderSubTab();
                            },
                          })
                        )
                      )
                    );
                  })
                )
              : el("div", { className: "empty-state", text: "No property photos assigned yet. Upload images above to showcase this hotel." })
          )
        );
      } else if (partnerTab === "staff") {
        const staffList = await apiRequest("GET", `/api/v1/staff?hotel_id=${hotel.hotel_id}`, { silentError: true }).catch(() => []);
        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("h2", { className: "card-title", text: `Front-Desk Staff (${staffList.length})` }),
              el("button", {
                type: "button",
                className: "btn btn-primary btn-sm",
                text: "+ Invite Staff",
                onClick: () => openAddStaffModal(hotel.hotel_id, renderSubTab),
              })
            ),
            staffList.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Name" }), el("th", { text: "Email" }), el("th", { text: "Phone" }), el("th", { text: "Linked" }), el("th", { text: "Status" }), el("th", { text: "Action" }))),
                    el(
                      "tbody",
                      {},
                      staffList.map((s) =>
                        el(
                          "tr",
                          {},
                          el("td", { text: s.full_name }),
                          el("td", { text: s.email }),
                          el("td", { text: s.phone || "-" }),
                          el("td", {}, s.firebase_uid ? badge("Linked", "success") : badge("Pending Login", "warning")),
                          el("td", {}, s.is_active ? badge("Active", "success") : badge("Inactive", "danger")),
                          el(
                            "td",
                            {},
                            el("button", {
                              type: "button",
                              className: "btn btn-secondary btn-sm",
                              text: s.is_active ? "Deactivate" : "Activate",
                              onClick: async () => {
                                await apiRequest("PATCH", `/api/v1/staff/${s.user_id}`, { body: { is_active: !s.is_active } });
                                renderSubTab();
                              },
                            })
                          )
                        )
                      )
                    )
                  )
                )
              : el("div", { className: "empty-state", text: "No front-desk staff assigned yet." })
          )
        );
      }
    }

    await renderSubTab();
  }

  window.StayPartnerViews = {
    renderPartnerView,
  };
})();
