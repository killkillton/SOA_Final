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
    openModal,
    closeModal,
  } = window.StayApp;

  let adminTab = "properties";

  function openCommissionModal(hotel, onDone) {
    const pctIn = el("input", {
      type: "number",
      step: 0.5,
      min: 0,
      max: 100,
      value: (Number(hotel.commission_rate) * 100).toFixed(1),
    });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Save Rate" });
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        const rate = (Number(pctIn.value) / 100).toFixed(4);
        await apiRequest("PATCH", `/api/v1/admin/hotels/${hotel.hotel_id}/commission`, {
          body: { commission_rate: rate },
        });
        showToast("Platform commission updated.", "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      `Commission Rate — ${hotel.name}`,
      el(
        "div",
        {},
        el("div", { className: "field" }, el("label", { text: "Commission Percentage (%)" }), pctIn),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      )
    );
  }

  function openCreateUserModal(hotels, onDone) {
    const emailIn = el("input", { type: "email", placeholder: "partner@hotel.vn" });
    const nameIn = el("input", { type: "text", placeholder: "Full name" });
    const phoneIn = el("input", { type: "text", placeholder: "Optional phone" });
    const roleSel = el(
      "select",
      {},
      el("option", { value: "HOTEL_PARTNER", text: "HOTEL_PARTNER" }),
      el("option", { value: "HOTEL_STAFF", text: "HOTEL_STAFF" }),
      el("option", { value: "CUSTOMER", text: "CUSTOMER" }),
      el("option", { value: "ADMIN", text: "ADMIN" })
    );
    const hotelSel = el(
      "select",
      {},
      el("option", { value: "", text: "No assigned hotel" }),
      hotels.map((h) => el("option", { value: h.hotel_id, text: `${h.name} (${h.city})` }))
    );
    const stuCheck = el("input", { type: "checkbox" });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Create User" });

    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("POST", "/api/v1/admin/users", {
          body: {
            email: emailIn.value.trim(),
            full_name: nameIn.value.trim(),
            phone: phoneIn.value.trim() || null,
            role: roleSel.value,
            hotel_id: hotelSel.value || null,
            student_verified: stuCheck.checked,
          },
        });
        showToast("User created.", "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      "Create Account",
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Email" }), emailIn),
          el("div", { className: "field" }, el("label", { text: "Full Name" }), nameIn),
          el("div", { className: "field" }, el("label", { text: "Phone" }), phoneIn),
          el("div", { className: "field" }, el("label", { text: "Role" }), roleSel),
          el("div", { className: "field" }, el("label", { text: "Assigned Hotel (for Staff)" }), hotelSel)
        ),
        el("label", { className: "check-label", style: "margin-top:12px" }, stuCheck, "Mark Student Segment Verified"),
        el(
          "div",
          { className: "modal-actions" },
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          btn
        )
      )
    );
  }

  function openEditUserModal(user, hotels, onDone) {
    const roleSel = el(
      "select",
      {},
      el("option", { value: "CUSTOMER", text: "CUSTOMER" }),
      el("option", { value: "HOTEL_PARTNER", text: "HOTEL_PARTNER" }),
      el("option", { value: "HOTEL_STAFF", text: "HOTEL_STAFF" }),
      el("option", { value: "ADMIN", text: "ADMIN" })
    );
    roleSel.value = user.role;
    const hotelSel = el(
      "select",
      {},
      el("option", { value: "", text: "None" }),
      hotels.map((h) => el("option", { value: h.hotel_id, text: `${h.name} (${h.city})` }))
    );
    hotelSel.value = user.hotel_id || "";
    const stuCheck = el("input", { type: "checkbox", checked: user.student_verified });
    const activeCheck = el("input", { type: "checkbox", checked: user.is_active });
    const btn = el("button", { type: "button", className: "btn btn-primary", text: "Save Changes" });

    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await apiRequest("PATCH", `/api/v1/admin/users/${user.user_id}`, {
          body: {
            role: roleSel.value,
            hotel_id: hotelSel.value || null,
            student_verified: stuCheck.checked,
            is_active: activeCheck.checked,
          },
        });
        showToast(`Updated ${user.email}.`, "success");
        closeModal();
        onDone();
      } finally {
        btn.disabled = false;
      }
    };

    openModal(
      `Edit Account — ${user.email}`,
      el(
        "div",
        {},
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Role" }), roleSel),
          el("div", { className: "field" }, el("label", { text: "Assigned Hotel" }), hotelSel)
        ),
        el(
          "div",
          { className: "row-gap-sm", style: "margin-top:12px" },
          el("label", { className: "check-label" }, stuCheck, "Student Verified"),
          el("label", { className: "check-label" }, activeCheck, "Account Active")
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

  function openPayoutSettleModal(hotels, onDone) {
    if (!hotels.length) {
      showToast("No hotels available to settle.", "error");
      return;
    }
    const hotelSel = el(
      "select",
      {},
      hotels.map((h) => el("option", { value: h.hotel_id, text: `${h.name} (${h.city})` }))
    );
    const startIn = el("input", { type: "date", value: isoDateOffset(-30) });
    const endIn = el("input", { type: "date", value: isoDateOffset(1) });
    const otpIn = el("input", { type: "text", maxLength: 6, placeholder: "6-digit OTP" });
    const transferRefIn = el("input", { type: "text", placeholder: "e.g. FT261201998877" });
    const bankNameIn = el("input", { type: "text", placeholder: "e.g. Vietcombank" });
    const bankAccIn = el("input", { type: "text", placeholder: "Account number" });
    const noteIn = el("input", { type: "text", placeholder: "Transfer note (optional)" });
    const hintBox = el("div", { className: "summary-box", style: "margin-bottom:12px", text: "Request a payout OTP and enter bank transfer reference proof before settling funds." });
    const otpBtn = el("button", { type: "button", className: "btn btn-secondary", text: "Send Payout OTP" });
    const settleBtn = el("button", { type: "button", className: "btn btn-primary", text: "Settle Payout", disabled: true });

    otpBtn.onclick = async () => {
      otpBtn.disabled = true;
      try {
        const res = await apiRequest("POST", "/api/v1/admin/payouts/otp", { body: { hotel_id: hotelSel.value } });
        otpIn.value = res.dev_otp_code;
        settleBtn.disabled = false;
        hintBox.textContent = `OTP ready (Dev preview: ${res.dev_otp_code}). Excludes disputed & non-completed/cancelled-free payments.`;
      } finally {
        otpBtn.disabled = false;
      }
    };

    settleBtn.onclick = async () => {
      if (!transferRefIn.value.trim()) {
        showToast("Transfer Reference is required as bank transfer proof.", "error");
        return;
      }
      settleBtn.disabled = true;
      try {
        const batch = await apiRequest("POST", "/api/v1/admin/payouts/settle", {
          body: {
            hotel_id: hotelSel.value,
            period_start: startIn.value,
            period_end: endIn.value,
            otp_code: otpIn.value.trim(),
            transfer_reference: transferRefIn.value.trim(),
            bank_name: bankNameIn.value.trim() || null,
            bank_account_number: bankAccIn.value.trim() || null,
            transfer_note: noteIn.value.trim() || null,
          },
        });
        showToast(`Payout settled: ${formatVnd(batch.net_payout_amount)} net!`, "success");
        closeModal();
        onDone();
      } finally {
        settleBtn.disabled = false;
      }
    };

    openModal(
      "Settle Partner Payout",
      el(
        "div",
        {},
        hintBox,
        el(
          "div",
          { className: "form-grid" },
          el("div", { className: "field" }, el("label", { text: "Hotel" }), hotelSel),
          el("div", { className: "field" }, el("label", { text: "Period Start" }), startIn),
          el("div", { className: "field" }, el("label", { text: "Period End" }), endIn),
          el("div", { className: "field" }, el("label", { text: "6-Digit OTP" }), otpIn),
          el("div", { className: "field" }, el("label", { text: "Transfer Reference" }), transferRefIn),
          el("div", { className: "field" }, el("label", { text: "Bank Name" }), bankNameIn),
          el("div", { className: "field" }, el("label", { text: "Bank Account" }), bankAccIn),
          el("div", { className: "field" }, el("label", { text: "Transfer Note" }), noteIn)
        ),
        el(
          "div",
          { className: "modal-actions" },
          otpBtn,
          el("button", { type: "button", className: "btn btn-secondary", text: "Cancel", onClick: closeModal }),
          settleBtn
        )
      )
    );
  }

  async function renderAdminView(root) {
    const container = el("div", { className: "container" });
    root.replaceChildren(container);

    if (!state.user || state.user.role !== "ADMIN") {
      container.appendChild(
        el(
          "div",
          { className: "empty-state" },
          el("h2", { text: "Platform Admin Console" }),
          el("p", { className: "muted", text: "Sign in as an ADMIN account to approve properties, assign roles, flag disputes, and settle payouts." }),
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "Switch Account / Sign In",
            onClick: () => window.StayAppShell.openAuthModal(() => renderAdminView(root)),
          })
        )
      );
      return;
    }

    container.appendChild(
      el(
        "div",
        { className: "page-header" },
        el("div", {}, el("h1", { className: "page-title", text: "Platform Administration" }), el("p", { className: "page-subtitle", text: "Property moderation, user governance, payment disputes, and partner payout settlements." })),
        el("button", { type: "button", className: "btn btn-secondary", text: "Refresh", onClick: () => renderAdminView(root) })
      )
    );

    const subtabBar = el("div", { className: "subtabs" });
    const tabContent = el("div");
    container.append(subtabBar, tabContent);

    async function renderSubTab() {
      setChildren(
        subtabBar,
        [
          ["properties", "Properties"],
          ["users", "Users & Roles"],
          ["finance", "Payouts & Disputes"],
        ].map(([id, label]) =>
          el("button", {
            type: "button",
            className: `subtab ${adminTab === id ? "active" : ""}`,
            text: label,
            onClick: () => {
              adminTab = id;
              renderSubTab();
            },
          })
        )
      );

      const hotels = await apiRequest("GET", "/api/v1/hotels/mine", { silentError: true }).catch(() => []);

      if (adminTab === "properties") {
        tabContent.replaceChildren(
          hotels.length
            ? el(
                "div",
                { className: "card table-wrap" },
                el(
                  "table",
                  {},
                  el("thead", {}, el("tr", {}, el("th", { text: "Property" }), el("th", { text: "City" }), el("th", { text: "Tax Code" }), el("th", { text: "Commission" }), el("th", { text: "Status" }), el("th", { text: "Actions" }))),
                  el(
                    "tbody",
                    {},
                    hotels.map((h) =>
                      el(
                        "tr",
                        {},
                        el("td", {}, el("strong", { text: h.name }), el("div", { className: "muted", text: h.address || "-" })),
                        el("td", { text: h.city }),
                        el("td", { text: h.tax_code }),
                        el("td", { text: `${(Number(h.commission_rate) * 100).toFixed(1)}%` }),
                        el("td", {}, badge(h.status)),
                        el(
                          "td",
                          {},
                          el(
                            "div",
                            { className: "row-gap-sm" },
                            h.status !== "ACTIVE"
                              ? el("button", {
                                  type: "button",
                                  className: "btn btn-success btn-sm",
                                  text: "Approve",
                                  onClick: async () => {
                                    await apiRequest("PATCH", `/api/v1/admin/hotels/${h.hotel_id}/status`, { body: { status: "ACTIVE" } });
                                    showToast(`${h.name} approved!`, "success");
                                    renderSubTab();
                                  },
                                })
                              : el("button", {
                                  type: "button",
                                  className: "btn btn-ghost btn-sm",
                                  style: "color:var(--danger)",
                                  text: "Suspend",
                                  onClick: async () => {
                                    await apiRequest("PATCH", `/api/v1/admin/hotels/${h.hotel_id}/status`, { body: { status: "SUSPENDED" } });
                                    showToast(`${h.name} suspended.`, "info");
                                    renderSubTab();
                                  },
                                }),
                            el("button", {
                              type: "button",
                              className: "btn btn-secondary btn-sm",
                              text: "Commission",
                              onClick: () => openCommissionModal(h, renderSubTab),
                            })
                          )
                        )
                      )
                    )
                  )
                )
              )
            : el("div", { className: "empty-state", text: "No properties registered on the platform yet." })
        );
      } else if (adminTab === "users") {
        const [users, studentReqs] = await Promise.all([
          apiRequest("GET", "/api/v1/admin/users"),
          apiRequest("GET", "/api/v1/admin/student-verifications", { silentError: true }).catch(() => []),
        ]);
        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("h2", { className: "card-title", text: `Registered Accounts (${users.length})` }),
              el("button", {
                type: "button",
                className: "btn btn-primary btn-sm",
                text: "+ Create User",
                onClick: () => openCreateUserModal(hotels, renderSubTab),
              })
            ),
            el(
              "div",
              { className: "table-wrap" },
              el(
                "table",
                {},
                el("thead", {}, el("tr", {}, el("th", { text: "Name" }), el("th", { text: "Email" }), el("th", { text: "Role" }), el("th", { text: "Segment" }), el("th", { text: "Status" }), el("th", { text: "Action" }))),
                el(
                  "tbody",
                  {},
                  users.map((u) =>
                    el(
                      "tr",
                      {},
                      el("td", { text: u.full_name }),
                      el("td", { text: u.email }),
                      el("td", {}, badge(u.role, "info")),
                      el("td", { text: u.customer_segment ? `${u.customer_segment}${u.student_verified ? " (Verified)" : ""}` : "-" }),
                      el("td", {}, u.is_active ? badge("Active", "success") : badge("Deactivated", "danger")),
                      el(
                        "td",
                        {},
                        el("button", {
                          type: "button",
                          className: "btn btn-secondary btn-sm",
                          text: "Edit",
                          onClick: () => openEditUserModal(u, hotels, renderSubTab),
                        })
                      )
                    )
                  )
                )
              )
            )
          ),
          el(
            "div",
            { className: "card" },
            el("h2", { className: "card-title", style: "margin-bottom:10px", text: `Student Verification Requests (${studentReqs.length})` }),
            studentReqs.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Edu Email" }), el("th", { text: "Student ID" }), el("th", { text: "School" }), el("th", { text: "Status" }), el("th", { text: "Actions" }))),
                    el(
                      "tbody",
                      {},
                      studentReqs.map((r) =>
                        el(
                          "tr",
                          {},
                          el("td", { text: r.edu_email }),
                          el("td", { text: r.student_id_number || "-" }),
                          el("td", { text: r.school_name || "-" }),
                          el("td", {}, badge(r.status)),
                          el(
                            "td",
                            {},
                            r.status === "PENDING"
                              ? el(
                                  "div",
                                  { className: "row-gap-sm" },
                                  el("button", {
                                    type: "button",
                                    className: "btn btn-success btn-sm",
                                    text: "Approve",
                                    onClick: async () => {
                                      await apiRequest("PATCH", `/api/v1/admin/student-verifications/${r.request_id}`, {
                                        body: { status: "APPROVED" },
                                      });
                                      showToast("Student verification approved.", "success");
                                      renderSubTab();
                                    },
                                  }),
                                  el("button", {
                                    type: "button",
                                    className: "btn btn-danger btn-sm",
                                    text: "Reject",
                                    onClick: async () => {
                                      await apiRequest("PATCH", `/api/v1/admin/student-verifications/${r.request_id}`, {
                                        body: { status: "REJECTED", reject_reason: "Invalid student proof" },
                                      });
                                      showToast("Student verification rejected.", "info");
                                      renderSubTab();
                                    },
                                  })
                                )
                              : el("span", { className: "muted", text: "-" })
                          )
                        )
                      )
                    )
                  )
                )
              : el("p", { className: "muted", text: "No student verification requests yet." })
          )
        );
      } else {
        const [payouts, bookings, refunds] = await Promise.all([
          apiRequest("GET", "/api/v1/admin/payouts", { silentError: true }).catch(() => []),
          apiRequest("GET", "/api/v1/bookings/me", { silentError: true }).catch(() => []),
          apiRequest("GET", "/api/v1/admin/refunds", { silentError: true }).catch(() => []),
        ]);

        const bkSelect = el(
          "select",
          { style: "max-width:340px" },
          bookings.length
            ? bookings.map((b) => el("option", { value: b.booking_id, text: `${b.booking_code} — ${b.primary_guest_name} (${formatVnd(b.total_amount)})` }))
            : el("option", { value: "", text: "No bookings yet" })
        );
        const paymentsSlot = el("div", { style: "margin-top:12px" });

        async function loadSelectedBookingPayments() {
          if (!bkSelect.value) {
            paymentsSlot.replaceChildren(el("p", { className: "muted", text: "No booking selected." }));
            return;
          }
          const payments = await apiRequest("GET", `/api/v1/payments/booking/${bkSelect.value}`, { silentError: true }).catch(() => []);
          paymentsSlot.replaceChildren(
            payments.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Stage" }), el("th", { text: "Gateway" }), el("th", { text: "Gross" }), el("th", { text: "Commission" }), el("th", { text: "Payout" }), el("th", { text: "Status" }), el("th", { text: "Dispute" }))),
                    el(
                      "tbody",
                      {},
                      payments.map((p) =>
                        el(
                          "tr",
                          {},
                          el("td", { text: p.payment_stage }),
                          el("td", { text: p.gateway }),
                          el("td", { text: formatVnd(p.amount) }),
                          el("td", { text: formatVnd(p.commission_amount) }),
                          el("td", { text: formatVnd(p.hotel_payout_amount) }),
                          el("td", {}, badge(p.status)),
                          el(
                            "td",
                            {},
                            el("button", {
                              type: "button",
                              className: `btn btn-sm ${p.is_disputed ? "btn-danger" : "btn-secondary"}`,
                              text: p.is_disputed ? "Disputed (Clear)" : "Flag Dispute",
                              onClick: async () => {
                                await apiRequest("PATCH", `/api/v1/admin/payments/${p.payment_id}/dispute`, {
                                  body: { is_disputed: !p.is_disputed },
                                });
                                showToast("Dispute flag updated.", "info");
                                loadSelectedBookingPayments();
                              },
                            })
                          )
                        )
                      )
                    )
                  )
                )
              : el("p", { className: "muted", text: "No payment records for this booking." })
          );
        }
        bkSelect.addEventListener("change", loadSelectedBookingPayments);

        tabContent.replaceChildren(
          el(
            "div",
            { className: "card" },
            el(
              "div",
              { className: "card-header" },
              el("h2", { className: "card-title", text: `Partner Payout Batches (${payouts.length})` }),
              el("button", {
                type: "button",
                className: "btn btn-primary btn-sm",
                text: "Settle New Payout",
                onClick: () => openPayoutSettleModal(hotels, renderSubTab),
              })
            ),
            payouts.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Hotel" }), el("th", { text: "Period" }), el("th", { text: "Gross" }), el("th", { text: "Commission" }), el("th", { text: "Net Payout" }), el("th", { text: "Status" }), el("th", { text: "Transfer Ref" }), el("th", { text: "Settled At" }))),
                    el(
                      "tbody",
                      {},
                      payouts.map((pb) => {
                        const h = hotels.find((item) => item.hotel_id === pb.hotel_id);
                        return el(
                          "tr",
                          {},
                          el("td", { text: h ? h.name : pb.hotel_id.slice(0, 8) }),
                          el("td", { text: `${pb.period_start} -> ${pb.period_end}` }),
                          el("td", { text: formatVnd(pb.total_gross_amount) }),
                          el("td", { text: formatVnd(pb.total_commission) }),
                          el("td", { text: formatVnd(pb.net_payout_amount) }),
                          el("td", {}, badge(pb.status)),
                          el("td", { text: pb.transfer_reference || "-" }),
                          el("td", { text: formatDateTime(pb.settled_at) })
                        );
                      })
                    )
                  )
                )
              : el("div", { className: "empty-state", text: "No partner payouts settled yet." })
          ),
          el(
            "div",
            { className: "card" },
            el("h2", { className: "card-title", style: "margin-bottom:10px", text: `Refund Queue & Retries (${refunds.length})` }),
            refunds.length
              ? el(
                  "div",
                  { className: "table-wrap" },
                  el(
                    "table",
                    {},
                    el("thead", {}, el("tr", {}, el("th", { text: "Booking" }), el("th", { text: "Amount" }), el("th", { text: "Retries" }), el("th", { text: "Status" }), el("th", { text: "Gateway Ref / Error" }), el("th", { text: "Actions" }))),
                    el(
                      "tbody",
                      {},
                      refunds.map((rf) =>
                        el(
                          "tr",
                          {},
                          el("td", { text: rf.booking_id.slice(0, 8) }),
                          el("td", { text: formatVnd(rf.refund_amount) }),
                          el("td", { text: String(rf.retry_count || 0) }),
                          el("td", {}, badge(rf.status)),
                          el("td", { text: rf.gateway_refund_id || rf.last_error || "-" }),
                          el(
                            "td",
                            {},
                            rf.status !== "COMPLETED"
                              ? el(
                                  "div",
                                  { className: "row-gap-sm" },
                                  el("button", {
                                    type: "button",
                                    className: "btn btn-secondary btn-sm",
                                    text: "Retry",
                                    onClick: async () => {
                                      await apiRequest("POST", `/api/v1/admin/refunds/${rf.refund_id}/retry`);
                                      showToast("Refund retry triggered.", "info");
                                      renderSubTab();
                                    },
                                  }),
                                  el("button", {
                                    type: "button",
                                    className: "btn btn-success btn-sm",
                                    text: "Manual Complete",
                                    onClick: async () => {
                                      const refCode = window.prompt("Enter manual bank/gateway refund reference:", `MANUAL-${rf.refund_id.slice(0, 8)}`);
                                      if (!refCode) return;
                                      await apiRequest("POST", `/api/v1/admin/refunds/${rf.refund_id}/manual-complete`, {
                                        body: { gateway_refund_id: refCode.trim(), note: "Admin manual refund" },
                                      });
                                      showToast("Refund marked COMPLETED.", "success");
                                      renderSubTab();
                                    },
                                  })
                                )
                              : el("span", { className: "muted", text: "Done" })
                          )
                        )
                      )
                    )
                  )
                )
              : el("p", { className: "muted", text: "No refund transactions yet." })
          ),
          el(
            "div",
            { className: "card" },
            el("div", { className: "card-header" }, el("h2", { className: "card-title", text: "Inspect Booking Payments & Disputes" }), bkSelect),
            paymentsSlot
          )
        );
        await loadSelectedBookingPayments();
      }
    }

    await renderSubTab();
  }

  window.StayAdminViews = {
    renderAdminView,
  };
})();
