(function () {
  const {
    state,
    el,
    setChildren,
    badge,
    formatVnd,
    isoDateOffset,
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

  let activeTab = "calendar";
  let startDate = isoDateOffset(0);
  let daysCount = 14;
  let selectedHotelId = "";
  let filterRoomType = "ALL";
  let filterFloor = "ALL";
  let filterStatus = "ALL";
  let filterQuery = "";
  let selectedFloorTab = "ALL";

  function addDaysIso(iso, delta) {
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d));
    dt.setUTCDate(dt.getUTCDate() + delta);
    return dt.toISOString().slice(0, 10);
  }

  function formatHeaderDate(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d));
    const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    return {
      dayMonth: `${String(d).padStart(2, "0")}/${String(m).padStart(2, "0")}`,
      weekday: weekdays[dt.getUTCDay()],
    };
  }

  function statusClass(status) {
    const s = String(status || "").toUpperCase();
    if (s === "AVAILABLE") return "status-available";
    if (s === "OCCUPIED") return "status-occupied";
    if (s === "CLEANING") return "status-cleaning";
    if (s === "MAINTENANCE") return "status-maintenance";
    return "status-neutral";
  }

  function buildScopedQuery(extra = {}) {
    const params = new URLSearchParams();
    Object.entries(extra).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
    });
    if (["HOTEL_PARTNER", "ADMIN"].includes(state.user?.role) && selectedHotelId) {
      params.set("hotel_id", selectedHotelId);
    }
    const qs = params.toString();
    return qs ? `?${qs}` : "";
  }

  async function loadBookingMap(hotelId) {
    const qs = ["HOTEL_PARTNER", "ADMIN"].includes(state.user?.role) && hotelId
      ? `?hotel_id=${encodeURIComponent(hotelId)}`
      : "";
    const bookings = await apiRequest("GET", `/api/v1/bookings/me${qs}`, { silentError: true }).catch(() => []);
    const map = {};
    bookings.forEach((b) => {
      map[b.booking_id] = b;
    });
    return map;
  }

  async function openStayFromOps(stayId, hotelId, onChanged) {
    const bookingMap = await loadBookingMap(hotelId);
    await window.StayStaffViews.openStayDrawer(stayId, bookingMap, onChanged);
  }

  function renderSummaryBar(summary) {
    return el(
      "div",
      { className: "rack-kpi-grid" },
      [
        ["Arrivals Today", summary.arrivals_today, "info"],
        ["Departures Today", summary.departures_today, "warning"],
        ["In-House", summary.in_house_count, "danger"],
        ["Available Rooms", `${summary.available_rooms} / ${summary.total_rooms}`, "success"],
        ["Occupancy", `${summary.occupancy_pct}%`, "primary"],
      ].map(([label, value, tone]) =>
        el(
          "div",
          { className: `rack-kpi-card rack-kpi-${tone}` },
          el("span", { className: "rack-kpi-label", text: label }),
          el("strong", { className: "rack-kpi-value", text: String(value) })
        )
      )
    );
  }

  function openAvailableSlotModal(room, dateIso, rackData, onRefresh) {
    const matchingUnassigned = (rackData.unassigned_stays || [])
      .filter((u) => u.check_in_date <= dateIso && u.check_out_date > dateIso)
      .sort((a, b) => {
        const am = a.room_type_id === room.room_type_id ? 0 : 1;
        const bm = b.room_type_id === room.room_type_id ? 0 : 1;
        return am - bm;
      });

    const walkInBtn = el("button", {
      type: "button",
      className: "btn btn-primary",
      text: "New Walk-In Booking",
      onClick: () => {
        closeModal();
        window.StayStaffViews.openWalkInModal(rackData.hotel_id, onRefresh, {
          roomTypeId: room.room_type_id,
          checkInDate: dateIso,
          checkOutDate: addDaysIso(dateIso, 1),
        });
      },
    });

    const pendingList = matchingUnassigned.length
      ? el(
          "div",
          { style: "margin-top:14px" },
          el("strong", { text: "Pending Arrivals (Ready for Check-In)" }),
          el(
            "div",
            { style: "display:flex;flex-direction:column;gap:8px;margin-top:8px;max-height:220px;overflow-y:auto" },
            matchingUnassigned.map((u) =>
              el(
                "div",
                { className: "summary-box row-between" },
                el(
                  "div",
                  {},
                  el("strong", { text: `${u.booking_code} — ${u.guest_name}` }),
                  el("div", { className: "muted", text: `${u.check_in_date} -> ${u.check_out_date}${u.voucher_qr_code ? ` · ${u.voucher_qr_code}` : ""}` })
                ),
                el("button", {
                  type: "button",
                  className: "btn btn-success btn-sm",
                  text: "Check In",
                  onClick: async () => {
                    closeModal();
                    await openStayFromOps(u.stay_id, rackData.hotel_id, onRefresh);
                  },
                })
              )
            )
          )
        )
      : el("p", { className: "muted", style: "margin-top:12px", text: "No pending unassigned arrivals for this date." });

    openModal(
      `Room ${room.room_number} — ${dateIso}`,
      el(
        "div",
        {},
        el(
          "div",
          { className: "summary-box" },
          el("div", { className: "row-between" }, el("strong", { text: `Room ${room.room_number} (${room.room_type_name})` }), badge(room.status)),
          el("div", { className: "muted", style: "margin-top:4px", text: `${room.floor !== null && room.floor !== undefined ? `Floor ${room.floor}` : "Unassigned floor"}${room.is_near_elevator ? " · Near Elevator" : ""}` })
        ),
        pendingList,
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Close", onClick: closeModal }),
          walkInBtn
        )
      )
    );
  }

  function openRoomActionModal(room, hotelId, onRefresh) {
    const nextStatuses = ALLOWED_NEXT_STATUS[room.status] || [];
    const statusActions = nextStatuses.map((nextSt) => {
      const btn = el("button", {
        type: "button",
        className: `btn btn-sm ${nextSt === "AVAILABLE" ? "btn-success" : "btn-secondary"}`,
        text: `Mark ${nextSt}`,
        onClick: async () => {
          btn.disabled = true;
          try {
            await apiRequest("PATCH", `/api/v1/physical-rooms/${room.physical_room_id}/status`, {
              body: { status: nextSt },
            });
            showToast(`Room ${room.room_number} marked ${nextSt}.`, "success");
            closeModal();
            onRefresh();
          } finally {
            btn.disabled = false;
          }
        },
      });
      return btn;
    });

    const stayBox = room.active_stay
      ? el(
          "div",
          { className: "summary-box", style: "margin-top:12px;border-color:#fca5a5;background:#fef2f2" },
          el("div", { className: "row-between" }, el("strong", { text: `${room.active_stay.booking_code} — ${room.active_stay.guest_name}` }), badge(room.active_stay.stay_status)),
          el("div", { className: "muted", style: "margin-top:4px", text: `Stay: ${room.active_stay.check_in_date} -> ${room.active_stay.check_out_date}` }),
          el("div", { className: "muted", text: `Folio Due: ${formatVnd(room.active_stay.folio_balance_due)} · Deposit: ${room.active_stay.deposit_status}` }),
          el("div", { style: "margin-top:10px" },
            el("button", {
              type: "button",
              className: "btn btn-primary btn-sm",
              text: "Open Active Stay",
              onClick: async () => {
                closeModal();
                await openStayFromOps(room.active_stay.stay_id, hotelId, onRefresh);
              },
            })
          )
        )
      : null;

    const walkInShortcut = room.status === "AVAILABLE"
      ? el("button", {
          type: "button",
          className: "btn btn-primary btn-sm",
          text: "+ Walk-In",
          onClick: () => {
            closeModal();
            window.StayStaffViews.openWalkInModal(hotelId, onRefresh, {
              roomTypeId: room.room_type_id,
              checkInDate: isoDateOffset(0),
              checkOutDate: isoDateOffset(1),
            });
          },
        })
      : null;

    openModal(
      `Room ${room.room_number} (${room.room_type_name})`,
      el(
        "div",
        {},
        el(
          "div",
          { className: "summary-box" },
          el("div", { className: "row-between" }, el("strong", { text: room.floor !== null && room.floor !== undefined ? `Floor ${room.floor}` : "Unassigned Floor" }), badge(room.status)),
          room.is_near_elevator ? el("div", { className: "muted", style: "margin-top:4px", text: "Near Elevator" }) : null
        ),
        stayBox,
        el(
          "div",
          { style: "margin-top:14px" },
          el("strong", { text: "Quick Room Status" }),
          el("div", { className: "row-gap-sm", style: "margin-top:8px;flex-wrap:wrap" }, statusActions, walkInShortcut)
        ),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Close", onClick: closeModal })
        )
      )
    );
  }

  function renderCalendarTab(host, rackData, onRefresh) {
    const dates = rackData.dates || [];
    const todayIso = rackData.summary.today;
    const endDateIso = rackData.end_date;

    const allRooms = [];
    (rackData.room_type_groups || []).forEach((g) => {
      (g.rooms || []).forEach((r) => allRooms.push(r));
    });
    const uniqueFloors = Array.from(new Set(allRooms.map((r) => r.floor).filter((f) => f !== null && f !== undefined))).sort((a, b) => a - b);

    const prevBtn = el("button", {
      type: "button",
      className: "btn btn-secondary btn-sm",
      text: "Prev",
      onClick: () => {
        startDate = addDaysIso(startDate, -daysCount);
        onRefresh();
      },
    });
    const todayBtn = el("button", {
      type: "button",
      className: "btn btn-secondary btn-sm",
      text: "Today",
      onClick: () => {
        startDate = isoDateOffset(0);
        onRefresh();
      },
    });
    const nextBtn = el("button", {
      type: "button",
      className: "btn btn-secondary btn-sm",
      text: "Next",
      onClick: () => {
        startDate = addDaysIso(startDate, daysCount);
        onRefresh();
      },
    });

    const toggle7Btn = el("button", {
      type: "button",
      className: `chip ${daysCount === 7 ? "active" : ""}`,
      text: "7 Days",
      onClick: () => {
        if (daysCount !== 7) {
          daysCount = 7;
          onRefresh();
        }
      },
    });
    const toggle14Btn = el("button", {
      type: "button",
      className: `chip ${daysCount === 14 ? "active" : ""}`,
      text: "14 Days",
      onClick: () => {
        if (daysCount !== 14) {
          daysCount = 14;
          onRefresh();
        }
      },
    });

    const rtFilterSel = el(
      "select",
      { style: "width:auto;min-width:150px" },
      el("option", { value: "ALL", text: "All Room Types" }),
      (rackData.room_type_groups || []).map((g) => el("option", { value: g.room_type_id, text: g.room_type_name }))
    );
    rtFilterSel.value = filterRoomType;

    const flFilterSel = el(
      "select",
      { style: "width:auto;min-width:120px" },
      el("option", { value: "ALL", text: "All Floors" }),
      uniqueFloors.map((f) => el("option", { value: String(f), text: `Floor ${f}` }))
    );
    flFilterSel.value = filterFloor;

    const stFilterSel = el(
      "select",
      { style: "width:auto;min-width:130px" },
      el("option", { value: "ALL", text: "All Statuses" }),
      ["AVAILABLE", "OCCUPIED", "CLEANING", "MAINTENANCE"].map((st) => el("option", { value: st, text: st }))
    );
    stFilterSel.value = filterStatus;

    const searchIn = el("input", {
      type: "text",
      value: filterQuery,
      placeholder: "Room # or guest...",
      style: "width:170px",
    });

    const gridHost = el("div");

    function renderGrid() {
      const q = filterQuery.trim().toLowerCase();
      const filteredGroups = (rackData.room_type_groups || [])
        .filter((g) => filterRoomType === "ALL" || g.room_type_id === filterRoomType)
        .map((g) => {
          const rooms = (g.rooms || []).filter((r) => {
            if (filterFloor !== "ALL" && String(r.floor) !== filterFloor) return false;
            if (filterStatus !== "ALL" && r.status !== filterStatus) return false;
            if (q) {
              const roomMatch = String(r.room_number).toLowerCase().includes(q) || String(r.room_type_name).toLowerCase().includes(q);
              const guestMatch = (r.blocks || []).some(
                (blk) =>
                  String(blk.guest_name).toLowerCase().includes(q) ||
                  String(blk.booking_code).toLowerCase().includes(q)
              );
              if (!roomMatch && !guestMatch) return false;
            }
            return true;
          });
          return { ...g, rooms };
        })
        .filter((g) => g.rooms.length > 0);

      if (!filteredGroups.length) {
        setChildren(gridHost, el("div", { className: "empty-state", text: "No physical rooms match the current filters." }));
        return;
      }

      const headerRow = el(
        "tr",
        {},
        el("th", { className: "rack-sticky-col rack-room-col", text: "Room" }),
        dates.map((dIso) => {
          const fmt = formatHeaderDate(dIso);
          return el(
            "th",
            { className: `rack-date-col ${dIso === todayIso ? "is-today" : ""}` },
            el("div", { className: "rack-date-wd", text: fmt.weekday }),
            el("div", { className: "rack-date-dm", text: fmt.dayMonth })
          );
        })
      );

      const bodyRows = [];
      filteredGroups.forEach((grp) => {
        bodyRows.push(
          el(
            "tr",
            { className: "rack-group-row" },
            el("td", { className: "rack-sticky-col rack-group-cell", colSpan: 1 + dates.length },
              el("strong", { text: grp.room_type_name }),
              el("span", { className: "muted", style: "margin-left:8px", text: `(${grp.rooms.length} rooms · ${formatVnd(grp.base_price)}/night)` })
            )
          )
        );

        grp.rooms.forEach((room) => {
          const cells = [];
          let idx = 0;
          while (idx < dates.length) {
            const dIso = dates[idx];
            const matchingBlock = (room.blocks || []).find(
              (blk) => blk.check_in_date <= dIso && blk.check_out_date > dIso
            );

            if (matchingBlock) {
              const effEnd = matchingBlock.check_out_date < endDateIso ? matchingBlock.check_out_date : endDateIso;
              let span = 1;
              while (idx + span < dates.length && dates[idx + span] < effEnd) {
                span += 1;
              }
              const blockClass = matchingBlock.stay_status === "CHECKED_OUT" ? "rack-block-out" : "rack-block-in";
              cells.push(
                el(
                  "td",
                  { colSpan: span, className: "rack-block-cell" },
                  el(
                    "button",
                    {
                      type: "button",
                      className: `rack-block ${blockClass}`,
                      title: `${matchingBlock.booking_code} · ${matchingBlock.guest_name} (${matchingBlock.check_in_date} -> ${matchingBlock.check_out_date})`,
                      onClick: () => openStayFromOps(matchingBlock.stay_id, rackData.hotel_id, onRefresh),
                    },
                    el("span", { className: "rack-block-guest", text: matchingBlock.guest_name }),
                    el("span", { className: "rack-block-code", text: matchingBlock.booking_code })
                  )
                )
              );
              idx += span;
            } else {
              cells.push(
                el(
                  "td",
                  { className: `rack-slot-cell ${dIso === todayIso ? "is-today" : ""}` },
                  el("button", {
                    type: "button",
                    className: "rack-cell-avail",
                    title: `Room ${room.room_number} · ${dIso}`,
                    onClick: () => openAvailableSlotModal(room, dIso, rackData, onRefresh),
                  })
                )
              );
              idx += 1;
            }
          }

          bodyRows.push(
            el(
              "tr",
              {},
              el(
                "td",
                { className: "rack-sticky-col rack-room-cell" },
                el(
                  "div",
                  { className: "row-between" },
                  el("strong", { text: `#${room.room_number}` }),
                  el("span", { className: `rack-status-dot ${statusClass(room.status)}`, title: room.status })
                ),
                el(
                  "div",
                  { className: "rack-room-meta" },
                  el("span", { text: room.floor !== null && room.floor !== undefined ? `F${room.floor}` : "-" }),
                  room.is_near_elevator ? el("span", { title: "Near Elevator", text: " · Elev" }) : null,
                  el("span", { text: ` · ${room.status}` })
                )
              ),
              cells
            )
          );
        });
      });

      setChildren(
        gridHost,
        el(
          "div",
          { className: "card rack-table-wrap" },
          el(
            "table",
            { className: "rack-table" },
            el("thead", {}, headerRow),
            el("tbody", {}, bodyRows)
          )
        )
      );
    }

    rtFilterSel.addEventListener("change", () => {
      filterRoomType = rtFilterSel.value;
      renderGrid();
    });
    flFilterSel.addEventListener("change", () => {
      filterFloor = flFilterSel.value;
      renderGrid();
    });
    stFilterSel.addEventListener("change", () => {
      filterStatus = stFilterSel.value;
      renderGrid();
    });
    searchIn.addEventListener("input", () => {
      filterQuery = searchIn.value;
      renderGrid();
    });

    renderGrid();

    const rangeLabel = el("span", {
      className: "muted",
      style: "font-weight:600",
      text: `${rackData.start_date} -> ${addDaysIso(rackData.end_date, -1)}`,
    });

    setChildren(
      host,
      el(
        "div",
        { className: "card rack-toolbar" },
        el("div", { className: "row-gap-sm", style: "flex-wrap:wrap" }, prevBtn, todayBtn, nextBtn, toggle7Btn, toggle14Btn, rangeLabel),
        el("div", { className: "row-gap-sm", style: "flex-wrap:wrap" }, rtFilterSel, flFilterSel, stFilterSel, searchIn)
      ),
      gridHost
    );
  }

  function renderFloorMapTab(host, floorData, onRefresh) {
    const floors = floorData.floors || [];
    if (selectedFloorTab !== "ALL" && !floors.some((f) => String(f.floor) === selectedFloorTab)) {
      selectedFloorTab = "ALL";
    }

    const legend = el(
      "div",
      { className: "card floor-legend" },
      [
        ["Available", "status-available"],
        ["Occupied", "status-occupied"],
        ["Cleaning", "status-cleaning"],
        ["Maintenance", "status-maintenance"],
      ].map(([label, cls]) =>
        el(
          "span",
          { className: "floor-legend-item" },
          el("span", { className: `rack-status-dot ${cls}` }),
          el("span", { text: label })
        )
      ),
      el("span", { className: "floor-legend-item muted", text: "Elev = Near Elevator" })
    );

    const floorTabs = el("div", { className: "chip-row", style: "margin-bottom:14px" });
    const mapHost = el("div");

    function renderFloors() {
      setChildren(
        floorTabs,
        [["ALL", "All Floors"], ...floors.map((f) => [String(f.floor), `${f.label} (${f.rooms.length})`])].map(
          ([key, label]) =>
            el("button", {
              type: "button",
              className: `chip ${selectedFloorTab === key ? "active" : ""}`,
              text: label,
              onClick: () => {
                selectedFloorTab = key;
                renderFloors();
              },
            })
        )
      );

      const shownFloors = selectedFloorTab === "ALL"
        ? floors
        : floors.filter((f) => String(f.floor) === selectedFloorTab);

      if (!shownFloors.length) {
        setChildren(mapHost, el("div", { className: "empty-state", text: "No physical rooms configured for this hotel yet." }));
        return;
      }

      setChildren(
        mapHost,
        shownFloors.map((fl) =>
          el(
            "div",
            { className: "card", style: "margin-bottom:16px" },
            el("div", { className: "row-between", style: "margin-bottom:12px" },
              el("h3", { className: "card-title", text: fl.label }),
              el("span", { className: "muted", text: `${fl.rooms.length} rooms` })
            ),
            el(
              "div",
              { className: "floor-grid" },
              fl.rooms.map((room) =>
                el(
                  "button",
                  {
                    type: "button",
                    className: `floor-room-card ${statusClass(room.status)}`,
                    onClick: () => openRoomActionModal(room, floorData.hotel_id, onRefresh),
                  },
                  el(
                    "div",
                    { className: "row-between" },
                    el("strong", { className: "floor-room-num", text: `#${room.room_number}` }),
                    room.is_near_elevator ? el("span", { className: "floor-elev-tag", title: "Near Elevator", text: "Elev" }) : null
                  ),
                  el("div", { className: "floor-room-type", text: room.room_type_name }),
                  el("div", { className: "floor-room-status", text: room.status }),
                  room.active_stay
                    ? el(
                        "div",
                        { className: "floor-room-guest" },
                        el("div", { text: room.active_stay.guest_name }),
                        el("small", { text: `${room.active_stay.check_in_date} -> ${room.active_stay.check_out_date}` })
                      )
                    : null
                )
              )
            )
          )
        )
      );
    }

    renderFloors();
    setChildren(host, legend, floorTabs, mapHost);
  }

  async function renderRackAndMapView(root) {
    const container = el("div", { className: "container" });
    root.replaceChildren(container);

    if (!state.user || !["HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN"].includes(state.user.role)) {
      container.appendChild(
        el(
          "div",
          { className: "empty-state" },
          el("h2", { text: "Room Rack & Floor Map" }),
          el("p", { className: "muted", text: "Sign in with a Hotel Staff, Partner, or Admin account to view the room rack and floor map." }),
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "Switch Account / Sign In",
            onClick: () => window.StayAppShell.openAuthModal(() => renderRackAndMapView(root)),
          })
        )
      );
      return;
    }

    let hotels = [];
    if (["HOTEL_PARTNER", "ADMIN"].includes(state.user.role)) {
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
        renderRackAndMapView(root);
      });
    }

    const refreshBtn = el("button", {
      type: "button",
      className: "btn btn-secondary",
      text: "Refresh",
      onClick: () => renderRackAndMapView(root),
    });

    container.appendChild(
      el(
        "div",
        { className: "page-header" },
        el("div", {}, el("h1", { className: "page-title", text: "Room Rack & Floor Map" }), el("p", { className: "page-subtitle", text: "Multi-day room availability calendar and interactive floor layout." })),
        el("div", { className: "row-gap-sm" }, hotelPicker, refreshBtn)
      )
    );

    const kpiHost = el("div");
    const subtabBar = el("div", { className: "subtabs" });
    const tabHost = el("div");
    container.append(kpiHost, subtabBar, tabHost);

    async function loadActiveTab() {
      setChildren(
        subtabBar,
        [
          ["calendar", "Calendar (Room Rack)"],
          ["floormap", "Floor Map"],
        ].map(([id, label]) =>
          el("button", {
            type: "button",
            className: `subtab ${activeTab === id ? "active" : ""}`,
            text: label,
            onClick: () => {
              activeTab = id;
              loadActiveTab();
            },
          })
        )
      );

      if (activeTab === "calendar") {
        const rackData = await apiRequest(
          "GET",
          `/api/v1/staff/room-rack${buildScopedQuery({ start_date: startDate, days: daysCount })}`
        );
        setChildren(kpiHost, renderSummaryBar(rackData.summary));
        renderCalendarTab(tabHost, rackData, loadActiveTab);
      } else {
        const floorData = await apiRequest("GET", `/api/v1/staff/floor-map${buildScopedQuery()}`);
        setChildren(kpiHost, renderSummaryBar(floorData.summary));
        renderFloorMapTab(tabHost, floorData, loadActiveTab);
      }
    }

    await loadActiveTab();
  }

  window.StayRackViews = {
    renderRackAndMapView,
  };
})();
