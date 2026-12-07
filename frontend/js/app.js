(function () {
  const {
    state,
    saveSession,
    clearSession,
    setGatewayUrl,
    roleLabel,
    el,
    setChildren,
    badge,
    showToast,
    apiRequest,
    openModal,
    closeModal,
  } = window.StayApp;

  const DEMO_PASSWORD = "DemoPassword123!";
  const DEMO_ACCOUNTS = [
    {
      label: "Customer",
      email: "customer@hotel.vn",
      desc: "Search hotels, reserve & pay",
      token: "dev:cust-1:customer@hotel.vn:Minh Anh",
    },
    {
      label: "Hotel Partner",
      email: "partner@hotel.vn",
      desc: "Manage properties, rates & staff",
      token: "dev:partner-1:partner@hotel.vn:Saigon Partner",
    },
    {
      label: "Front Desk Staff",
      email: "staff@hotel.vn",
      desc: "Check-in, folios & VAT invoices",
      token: "dev:staff-1:staff@hotel.vn:Hoang Staff",
    },
    {
      label: "System Admin",
      email: "admin@hotel.vn",
      desc: "Approve hotels, users & payouts",
      token: "dev:admin-1:admin@hotel.vn:Platform Admin",
    },
  ];

  function defaultRouteForRole(role) {
    if (role === "ADMIN") return "admin";
    if (role === "HOTEL_PARTNER") return "partner";
    if (role === "HOTEL_STAFF") return "staff";
    return "explore";
  }

  async function signInWithToken(token, onSuccess, syncBody = {}) {
    const user = await apiRequest("POST", "/api/v1/auth/sync", {
      body: syncBody,
      tokenOverride: token,
    });
    saveSession(token, user);
    closeModal();
    renderChrome();
    showToast(`Signed in as ${user.full_name} (${roleLabel(user.role)})`, "success");
    if (typeof onSuccess === "function") {
      onSuccess(user);
    } else {
      const target = state.route === "login" ? defaultRouteForRole(user.role) : state.route;
      navigate(target);
    }
  }

  function buildAuthPanel(onSuccess, opts = {}) {
    let authMode = "signin";
    const modeBar = el("div", { className: "subtabs", style: "margin-bottom:14px" });
    const modeHost = el("div");

    const emailIn = el("input", { type: "email", autocomplete: "email", placeholder: "you@company.vn" });
    const passwordIn = el("input", { type: "password", autocomplete: "current-password", placeholder: "Enter your password" });
    const regEmailIn = el("input", { type: "email", autocomplete: "email", placeholder: "you@company.vn" });
    const regPasswordIn = el("input", { type: "password", autocomplete: "new-password", placeholder: "At least 6 characters" });
    const regNameIn = el("input", { type: "text", autocomplete: "name", placeholder: "e.g. Nguyễn Văn A" });
    const regPhoneIn = el("input", { type: "tel", autocomplete: "tel", placeholder: "0901234567" });
    const regDobIn = el("input", { type: "date" });

    const emailSignInBtn = el("button", { type: "submit", className: "btn btn-primary", text: "Sign In with Email" });
    const forgotBtn = el("button", {
      type: "button",
      className: "link-btn",
      text: "Forgot password?",
      onClick: async () => {
        const email = emailIn.value.trim().toLowerCase();
        if (!email || !email.includes("@")) {
          showToast("Please enter a valid email address.", "error");
          return;
        }
        forgotBtn.disabled = true;
        try {
          await window.StayFirebaseAuth.sendPasswordReset(email);
          showToast("Password reset email sent. Check your inbox.", "success");
        } catch (err) {
          showToast(err.message || "Could not send reset email.", "error");
        } finally {
          forgotBtn.disabled = false;
        }
      },
    });
    const registerBtn = el("button", { type: "submit", className: "btn btn-primary", text: "Create Account" });

    const tokenIn = el("input", { type: "text", value: state.token, placeholder: "Paste Firebase JWT or dev:<uid>:<email>:<name>" });
    const rawSignInBtn = el("button", { type: "button", className: "btn btn-secondary btn-sm", text: "Authenticate Token" });

    rawSignInBtn.onclick = async () => {
      if (!tokenIn.value.trim()) return;
      rawSignInBtn.disabled = true;
      try {
        await signInWithToken(tokenIn.value.trim(), onSuccess);
      } finally {
        rawSignInBtn.disabled = false;
      }
    };

    const signInForm = el(
      "form",
      {
        onSubmit: async (e) => {
          e.preventDefault();
          const email = emailIn.value.trim().toLowerCase();
          const password = passwordIn.value;
          if (!email || !email.includes("@")) {
            showToast("Please enter a valid email address.", "error");
            return;
          }
          if (!password) {
            showToast("Please enter your password.", "error");
            return;
          }
          if (!window.StayFirebaseAuth?.isReady()) {
            showToast("Firebase Auth SDK failed to load. Check your network connection.", "error");
            return;
          }
          emailSignInBtn.disabled = true;
          try {
            const { idToken } = await window.StayFirebaseAuth.signInWithEmail(email, password);
            await signInWithToken(idToken, onSuccess);
          } catch (err) {
            if (!err?.status) showToast(err.message || "Sign in failed.", "error");
          } finally {
            emailSignInBtn.disabled = false;
          }
        },
      },
      el(
        "div",
        { className: "form-grid" },
        el("div", { className: "field" }, el("label", { text: "Email Address" }), emailIn),
        el("div", { className: "field" }, el("label", { text: "Password" }), passwordIn)
      ),
      el("div", { className: "row-between", style: "margin-top:12px" }, emailSignInBtn, forgotBtn)
    );

    const registerForm = el(
      "form",
      {
        onSubmit: async (e) => {
          e.preventDefault();
          const email = regEmailIn.value.trim().toLowerCase();
          const password = regPasswordIn.value;
          const fullName = regNameIn.value.trim();
          const phone = regPhoneIn.value.trim();
          const dob = regDobIn.value;
          if (!email || !email.includes("@")) {
            showToast("Please enter a valid email address.", "error");
            return;
          }
          if (!password || password.length < 6) {
            showToast("Password must be at least 6 characters.", "error");
            return;
          }
          if (!fullName) {
            showToast("Please enter your full name.", "error");
            return;
          }
          if (!window.StayFirebaseAuth?.isReady()) {
            showToast("Firebase Auth SDK failed to load. Check your network connection.", "error");
            return;
          }
          registerBtn.disabled = true;
          try {
            const { idToken } = await window.StayFirebaseAuth.registerWithEmail(email, password, fullName);
            const syncBody = { full_name: fullName };
            if (phone) syncBody.phone = phone;
            if (dob) syncBody.date_of_birth = dob;
            await signInWithToken(idToken, onSuccess, syncBody);
          } catch (err) {
            if (!err?.status) showToast(err.message || "Account creation failed.", "error");
          } finally {
            registerBtn.disabled = false;
          }
        },
      },
      el(
        "div",
        { className: "form-grid" },
        el("div", { className: "field" }, el("label", { text: "Email Address" }), regEmailIn),
        el("div", { className: "field" }, el("label", { text: "Password" }), regPasswordIn),
        el("div", { className: "field" }, el("label", { text: "Full Name" }), regNameIn),
        el("div", { className: "field" }, el("label", { text: "Phone Number" }), regPhoneIn),
        el("div", { className: "field" }, el("label", { text: "Date of Birth" }), regDobIn)
      ),
      el("div", { style: "margin-top:12px" }, registerBtn)
    );

    function renderMode() {
      setChildren(
        modeBar,
        [
          ["signin", "Sign In"],
          ["register", "Register"],
        ].map(([id, label]) =>
          el("button", {
            type: "button",
            className: `subtab ${authMode === id ? "active" : ""}`,
            text: label,
            onClick: () => {
              authMode = id;
              renderMode();
            },
          })
        )
      );
      setChildren(modeHost, authMode === "signin" ? signInForm : registerForm);
    }

    renderMode();

    const demoGrid = el(
      "div",
      { className: "grid-2", style: "margin-top:10px" },
      DEMO_ACCOUNTS.map((acc) => {
        const cardBtn = el(
          "button",
          {
            type: "button",
            className: "auth-demo-card",
            onClick: async () => {
              cardBtn.disabled = true;
              try {
                if (window.StayFirebaseAuth?.isReady()) {
                  const { idToken } = await window.StayFirebaseAuth.signInWithEmail(acc.email, DEMO_PASSWORD);
                  await signInWithToken(idToken, onSuccess);
                } else {
                  await signInWithToken(acc.token, onSuccess);
                }
              } catch (err) {
                if (!err?.status) showToast(err.message || "Demo sign-in failed.", "error");
              } finally {
                cardBtn.disabled = false;
              }
            },
          },
          el("div", { className: "row-between" }, el("strong", { text: acc.label }), badge("Enter", "info")),
          el("div", { className: "muted", style: "font-size:0.78rem", text: acc.email }),
          el("div", { className: "muted", style: "margin-top:2px", text: acc.desc })
        );
        return cardBtn;
      })
    );

    const advancedDetails = el(
      "details",
      { style: "margin-top:16px" },
      el("summary", { className: "muted", style: "cursor:pointer", text: "Use Firebase ID Token / Custom Bearer Token" }),
      el(
        "div",
        { className: "row-gap-sm", style: "margin-top:10px" },
        el("div", { style: "flex:1" }, tokenIn),
        rawSignInBtn
      )
    );

    const guestFooter = opts.showGuestBrowse
      ? el(
          "div",
          { style: "margin-top:18px;padding-top:14px;border-top:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px" },
          el("span", { className: "muted", text: "Just looking around?" }),
          el("button", {
            type: "button",
            className: "link-btn",
            text: "Continue as Guest to Browse Hotels ->",
            onClick: () => navigate("explore"),
          })
        )
      : null;

    const googleBtn = el("button", {
      type: "button",
      className: "btn btn-secondary",
      style: "width:100%",
      text: "Continue with Google",
      onClick: async () => {
        if (!window.StayFirebaseAuth?.isReady()) {
          showToast("Firebase Auth SDK failed to load. Check your network connection.", "error");
          return;
        }
        googleBtn.disabled = true;
        try {
          const { idToken } = await window.StayFirebaseAuth.signInWithGoogle();
          await signInWithToken(idToken, onSuccess);
        } catch (err) {
          if (!err?.status) showToast(err.message || "Google sign-in failed.", "error");
        } finally {
          googleBtn.disabled = false;
        }
      },
    });

    return el(
      "div",
      {},
      modeBar,
      modeHost,
      el("div", { style: "margin-top:12px" }, googleBtn),
      el(
        "div",
        { style: "margin-top:18px;border-top:1px solid var(--border);padding-top:14px" },
        el("strong", { text: "Quick Role Sign-In" }),
        el("div", { className: "muted", style: "font-size:0.8rem;margin-top:4px", text: "Demo accounts (Firebase Auth)" }),
        demoGrid
      ),
      advancedDetails,
      guestFooter
    );
  }

  function renderLoginView(root) {
    const loginLanguageSwitch = el(
      "div",
      { className: "language-switch", role: "group", "aria-label": "Select language" },
      ["vi", "en"].map((language) =>
        el("button", {
          type: "button",
          className: `language-option ${window.StayI18n.getLanguage() === language ? "active" : ""}`,
          dataset: { language },
          "aria-label": language === "en" ? "Switch to English" : "Switch to Vietnamese",
          "aria-pressed": String(window.StayI18n.getLanguage() === language),
          text: language.toUpperCase(),
        })
      )
    );
    const aside = el(
      "div",
      { className: "auth-aside" },
      el(
        "div",
        {},
        el(
          "div",
          { className: "row-gap-sm" },
          el("span", { className: "brand-mark", style: "background:rgba(255,255,255,0.18)", text: "S" }),
          el("strong", { style: "font-size:1.25rem", text: "luma stay" })
        ),
        el("h1", { text: "Hospitality Booking & Mini-PMS Platform" }),
        el("p", { text: "Sign in to search direct VND hotel stays, manage your properties and allotment, run front-desk check-ins, or oversee platform settlements." })
      ),
      el(
        "ul",
        { className: "auth-feature-list" },
        [
          "15-minute atomic room inventory holds & idempotent booking",
          "VND pricing with 5% service charge and 10% VAT",
          "Front-desk check-in, encrypted guest IDs, folios & e-VAT",
          "Partner revenue analytics & OTP-verified payout settlement",
        ].map((item) => el("li", {}, el("span", { className: "auth-feature-dot" }), el("span", { text: item })))
      )
    );

    const card = el(
      "div",
      { className: "auth-card" },
      el("div", { className: "row-between auth-card-heading" }, el("h2", { text: "Welcome back" }), loginLanguageSwitch),
      el("p", { className: "muted", style: "margin:0 0 18px", text: "Sign in with your account email or choose a workspace role below." }),
      buildAuthPanel(null, { showGuestBrowse: true })
    );

    setChildren(root, el("section", { className: "auth-page" }, el("div", { className: "auth-shell" }, aside, card)));
  }

  function openAuthModal(onSuccess) {
    openModal("Sign in to luma stay", buildAuthPanel(onSuccess, { showGuestBrowse: false }), { wide: true });
  }

  function openAccountMenuModal() {
    if (!state.user) {
      openAuthModal();
      return;
    }
    const u = state.user;
    openModal(
      "Your Account",
      el(
        "div",
        {},
        el(
          "div",
          { className: "summary-box", style: "margin-bottom:16px" },
          el("div", { className: "row-between" }, el("strong", { text: u.full_name }), badge(u.role, "info")),
          el("div", { className: "muted", text: u.email }),
          u.customer_segment ? el("div", { className: "muted", text: `Segment: ${u.customer_segment}${u.student_verified ? " (Verified)" : ""}` }) : null
        ),
        el(
          "div",
          { className: "row-gap-sm" },
          el("button", {
            type: "button",
            className: "btn btn-primary",
            text: "Edit Profile",
            onClick: () =>
              window.StayGuestViews.openProfileModal(() => {
                renderChrome();
                navigate(state.route);
              }),
          }),
          el("button", {
            type: "button",
            className: "btn btn-secondary",
            text: "Switch Account",
            onClick: () => openAuthModal(),
          }),
          el("button", {
            type: "button",
            className: "btn btn-ghost",
            style: "color:var(--danger)",
            text: "Sign Out",
            onClick: () => {
              window.StayFirebaseAuth?.signOut().catch(() => {});
              clearSession();
              closeModal();
              navigate("login");
              showToast("Signed out.", "info");
            },
          })
        )
      )
    );
  }

  function openGatewaySettingsModal() {
    const gwIn = el("input", { type: "text", value: state.gatewayUrl });
    const statusText = el("div", { className: "muted", style: "margin-top:8px", text: "" });
    const testBtn = el("button", { type: "button", className: "btn btn-secondary", text: "Test Connection" });
    const saveBtn = el("button", { type: "button", className: "btn btn-primary", text: "Save URL" });

    testBtn.onclick = async () => {
      setGatewayUrl(gwIn.value);
      try {
        const res = await apiRequest("GET", "/health");
        statusText.textContent = `Connected: ${res.service || "API Gateway"} (${res.status})`;
      } catch (_) {
        statusText.textContent = "Connection failed.";
      }
    };
    saveBtn.onclick = () => {
      setGatewayUrl(gwIn.value);
      closeModal();
      showToast(`Gateway set to ${state.gatewayUrl}`, "success");
    };

    openModal(
      "API Connection Settings",
      el(
        "div",
        {},
        el("div", { className: "field" }, el("label", { text: "API Gateway Base URL" }), gwIn),
        statusText,
        el("div", { className: "modal-actions" }, testBtn, saveBtn)
      )
    );
  }

  function visibleNavRoutes() {
    const role = state.user?.role;
    if (role === "ADMIN") {
      return [
        ["admin", "Admin"],
        ["partner", "Partner Portal"],
        ["staff", "Front Desk"],
        ["rack", "Room Rack & Floor Map"],
        ["explore", "Explore"],
      ];
    }
    if (role === "HOTEL_PARTNER") {
      return [
        ["partner", "Partner Portal"],
        ["staff", "Front Desk"],
        ["rack", "Room Rack & Floor Map"],
        ["explore", "Explore"],
      ];
    }
    if (role === "HOTEL_STAFF") {
      return [
        ["staff", "Front Desk"],
        ["rack", "Room Rack & Floor Map"],
        ["explore", "Explore"],
      ];
    }
    if (role === "CUSTOMER") {
      return [
        ["explore", "Explore"],
        ["trips", "My Trips"],
      ];
    }
    return [["explore", "Explore"]];
  }

  function renderChrome() {
    const navbar = document.querySelector(".navbar");
    if (navbar) {
      navbar.hidden = state.route === "login";
    }

    const navEl = document.getElementById("nav-links");
    if (navEl) {
      setChildren(
        navEl,
        visibleNavRoutes().map(([routeId, label]) =>
          el("button", {
            type: "button",
            className: `nav-link ${state.route === routeId ? "active" : ""}`,
            text: label,
            onClick: () => navigate(routeId),
          })
        )
      );
    }

    const notifBtn = document.getElementById("btn-notifications");
    if (notifBtn) {
      notifBtn.hidden = !state.user || state.route === "login";
    }

    const accountSlot = document.getElementById("account-slot");
    if (accountSlot) {
      if (!state.user) {
        setChildren(
          accountSlot,
          el("button", {
            type: "button",
            className: "btn btn-primary btn-sm",
            text: "Sign In",
            onClick: () => navigate("login"),
          })
        );
      } else {
        const initials = (state.user.full_name || state.user.email || "U")
          .split(/\s+/)
          .slice(0, 2)
          .map((p) => p[0])
          .join("")
          .toUpperCase();
        setChildren(
          accountSlot,
          el(
            "button",
            { type: "button", className: "account-pill", onClick: openAccountMenuModal },
            el("span", { className: "avatar", text: initials }),
            el("span", { className: "account-meta" }, el("strong", { text: state.user.full_name }), badge(roleLabel(state.user.role), "info"))
          )
        );
      }
    }

    const notice = document.getElementById("admin-notice-banner");
    if (notice) {
      if (state.user && state.user.email === "admin@hotel.vn" && state.user.role !== "ADMIN") {
        notice.hidden = false;
        setChildren(
          notice,
          el("span", { text: "Promote this demo Admin once via SQL, then refresh:" }),
          el("code", { text: "docker exec hotel-postgres psql -U postgres -d auth_db -c \"UPDATE users SET role='ADMIN' WHERE email='admin@hotel.vn';\"" })
        );
      } else {
        notice.hidden = true;
        setChildren(notice);
      }
    }
  }

  async function navigate(routeId) {
    const allowed = new Set(["login", "explore", "trips", "partner", "staff", "rack", "admin", "vnpay-return"]);
    const target = allowed.has(routeId) ? routeId : "login";
    state.route = target;
    if (target !== "vnpay-return") {
      if (window.location.pathname !== "/") {
        window.history.replaceState(null, "", `/#${target}`);
      } else if (window.location.hash !== `#${target}`) {
        window.location.hash = `#${target}`;
      }
    }
    renderChrome();

    const root = document.getElementById("app-view");
    if (!root) return;

    if (target === "login") {
      renderLoginView(root);
    } else if (target === "explore") {
      await window.StayGuestViews.renderExploreView(root);
    } else if (target === "trips") {
      await window.StayGuestViews.renderTripsView(root);
    } else if (target === "vnpay-return") {
      await window.StayGuestViews.renderVnpayReturnView(root);
    } else if (target === "partner") {
      await window.StayPartnerViews.renderPartnerView(root);
    } else if (target === "staff") {
      await window.StayStaffViews.renderFrontDeskView(root);
    } else if (target === "rack") {
      await window.StayRackViews.renderRackAndMapView(root);
    } else if (target === "admin") {
      await window.StayAdminViews.renderAdminView(root);
    }
  }

  async function bootstrap() {
    document.body.addEventListener("click", (event) => {
      const button = event.target.closest("[data-language]");
      if (button) window.StayI18n.setLanguage(button.dataset.language);
    });
    document.getElementById("brand-home")?.addEventListener("click", (e) => {
      e.preventDefault();
      navigate(state.user ? "explore" : "login");
    });
    document.getElementById("btn-notifications")?.addEventListener("click", () => {
      window.StayGuestViews.openNotificationsDrawer();
    });
    document.getElementById("btn-gateway-settings")?.addEventListener("click", openGatewaySettingsModal);

    const inspectorDrawer = document.getElementById("inspector-drawer");
    document.getElementById("btn-toggle-inspector")?.addEventListener("click", () => {
      if (inspectorDrawer) inspectorDrawer.hidden = !inspectorDrawer.hidden;
    });
    document.getElementById("btn-close-inspector")?.addEventListener("click", () => {
      if (inspectorDrawer) inspectorDrawer.hidden = true;
    });
    document.getElementById("btn-clear-inspector")?.addEventListener("click", () => {
      state.inspectorLogs = [];
      const logEl = document.getElementById("inspector-log");
      if (logEl) logEl.textContent = "Cleared.";
    });

    window.addEventListener("hashchange", () => {
      const hashRoute = window.location.hash.replace(/^#/, "");
      if (hashRoute && hashRoute !== state.route) {
        navigate(hashRoute);
      }
    });

    if (state.token) {
      try {
        if (!state.token.startsWith("dev:") && window.StayFirebaseAuth?.isReady()) {
          const freshToken = await window.StayFirebaseAuth.getFreshToken();
          if (freshToken) state.token = freshToken;
        }
        const refreshed = await apiRequest("POST", "/api/v1/auth/sync", { body: {}, silentError: true });
        saveSession(state.token, refreshed);
      } catch (_) {}
    }

    if (window.location.pathname === "/payment/vnpay-return" || window.location.search.includes("vnp_TxnRef=")) {
      await navigate("vnpay-return");
      return;
    }

    const rawHash = window.location.hash.replace(/^#/, "");
    let initial = rawHash;
    if (!state.user) {
      initial = rawHash === "explore" ? "explore" : "login";
    } else if (!initial || initial === "login") {
      initial = defaultRouteForRole(state.user.role);
    }
    await navigate(initial);
  }

  window.StayAppShell = {
    navigate,
    openAuthModal,
    renderChrome,
  };

  window.addEventListener("DOMContentLoaded", bootstrap);
})();
