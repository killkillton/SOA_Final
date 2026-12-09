(function () {
  const STORAGE_TOKEN = "stayvn_token";
  const STORAGE_USER = "stayvn_user";
  const STORAGE_GW = "stayvn_gateway";

  function loadStoredJson(key) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (_) {
      return null;
    }
  }

  const state = {
    token: localStorage.getItem(STORAGE_TOKEN) || "",
    user: loadStoredJson(STORAGE_USER),
    gatewayUrl: (localStorage.getItem(STORAGE_GW) || "http://localhost:8000").replace(/\/+$/, ""),
    route: "explore",
    inspectorLogs: [],
  };

  function saveSession(token, user) {
    state.token = token;
    state.user = user;
    localStorage.setItem(STORAGE_TOKEN, token);
    localStorage.setItem(STORAGE_USER, JSON.stringify(user));
  }

  function clearSession() {
    state.token = "";
    state.user = null;
    localStorage.removeItem(STORAGE_TOKEN);
    localStorage.removeItem(STORAGE_USER);
  }

  function setGatewayUrl(url) {
    const clean = (url || "http://localhost:8000").trim().replace(/\/+$/, "");
    state.gatewayUrl = clean;
    localStorage.setItem(STORAGE_GW, clean);
  }

  function formatVnd(amount) {
    if (amount === null || amount === undefined || Number.isNaN(Number(amount))) return "-";
    const locale = window.StayI18n?.getLanguage() === "en" ? "en-US" : "vi-VN";
    return `${new Intl.NumberFormat(locale).format(Number(amount))} VND`;
  }

  function isoDateOffset(days) {
    const d = new Date();
    d.setDate(d.getDate() + days);
    return d.toISOString().slice(0, 10);
  }

  function formatDateTime(iso) {
    if (!iso) return "-";
    try {
      return new Date(iso).toLocaleString();
    } catch (_) {
      return String(iso);
    }
  }

  function roleLabel(role) {
    const labels = {
      CUSTOMER: "Guest",
      HOTEL_PARTNER: "Partner",
      HOTEL_STAFF: "Front Desk",
      ADMIN: "Admin",
    };
    return labels[role] || role || "Guest";
  }

  function statusTone(status) {
    const s = String(status || "").toUpperCase();
    if (["ACTIVE", "CONFIRMED", "PAID", "COMPLETED", "CHECKED_OUT", "ISSUED", "SENT", "SETTLED", "AVAILABLE"].includes(s)) {
      return "success";
    }
    if (["PENDING", "PENDING_PAYMENT", "PARTIALLY_PAID", "WAITING", "REGISTERED", "CLEANING", "HELD", "PROCESSING"].includes(s)) {
      return "warning";
    }
    if (["CHECKED_IN", "OCCUPIED", "REFUNDED", "DEDUCTED", "OTA", "APPROVED"].includes(s)) {
      return "info";
    }
    if (["CANCELLED", "EXPIRED", "SUSPENDED", "FAILED", "MAINTENANCE", "NO_SHOW", "OVERPAID_CONFLICT", "VOID", "REJECTED"].includes(s)) {
      return "danger";
    }
    return "neutral";
  }

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    if (attrs && typeof attrs === "object") {
      Object.entries(attrs).forEach(([key, val]) => {
        if (val === undefined || val === null || val === false) return;
        if (key === "className") {
          node.className = val;
        } else if (key === "text") {
          node.textContent = String(val);
        } else if (key === "dataset" && typeof val === "object") {
          Object.entries(val).forEach(([dk, dv]) => {
            node.dataset[dk] = String(dv);
          });
        } else if (key.startsWith("on") && typeof val === "function") {
          node.addEventListener(key.slice(2).toLowerCase(), val);
        } else if (key === "value" || key === "checked" || key === "disabled" || key === "selected") {
          node[key] = val;
        } else if (val === true) {
          node.setAttribute(key, "");
        } else {
          node.setAttribute(key, String(val));
        }
      });
    }
    children.flat(Infinity).forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      if (child instanceof Node) {
        node.appendChild(child);
      } else {
        node.appendChild(document.createTextNode(String(child)));
      }
    });
    window.StayI18n?.translateNode(node);
    return node;
  }

  function setChildren(parent, ...items) {
    if (!parent) return;
    const flat = items.flat(Infinity).filter((item) => item !== null && item !== undefined && item !== false);
    parent.replaceChildren(...flat);
  }

  function badge(text, tone) {
    return el("span", { className: `badge badge-${tone || statusTone(text)}`, text: String(text).replace(/_/g, " ") });
  }

  function hotelCoverSvg(name, city) {
    let hash = 0;
    const seed = `${name}-${city}`;
    for (let i = 0; i < seed.length; i += 1) {
      hash = (hash * 31 + seed.charCodeAt(i)) % 360;
    }
    const c1 = `hsl(${(hash + 185) % 360}, 62%, 24%)`;
    const c2 = `hsl(${(hash + 215) % 360}, 52%, 40%)`;
    const svg =
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 220">` +
      `<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c1}"/><stop offset="100%" stop-color="${c2}"/></linearGradient></defs>` +
      `<rect width="420" height="220" fill="url(#g)"/>` +
      `<circle cx="345" cy="52" r="28" fill="rgba(255,255,255,0.16)"/>` +
      `<rect x="42" y="92" width="70" height="128" rx="4" fill="rgba(255,255,255,0.14)"/>` +
      `<rect x="122" y="62" width="96" height="158" rx="4" fill="rgba(255,255,255,0.2)"/>` +
      `<rect x="228" y="106" width="84" height="114" rx="4" fill="rgba(255,255,255,0.12)"/>` +
      `</svg>`;
    return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
  }

  function resolveHotelImageUrl(url) {
    if (!url) return "";
    const raw = String(url).trim();
    if (raw.startsWith("/api/")) return `${state.gatewayUrl}${raw}`;
    return raw;
  }

  function hotelPrimaryImage(hotel) {
    const urls = Array.isArray(hotel?.image_urls) ? hotel.image_urls.filter(Boolean) : [];
    if (urls.length) return resolveHotelImageUrl(urls[0]);
    return hotelCoverSvg(hotel?.name || "Hotel", hotel?.city || "");
  }

  function showToast(message, tone = "info") {
    const root = document.getElementById("toast-root");
    if (!root) return;
    const item = el("div", { className: `toast toast-${tone}`, text: message });
    root.appendChild(item);
    setTimeout(() => {
      item.remove();
    }, 4200);
  }

  function extractErrorMessage(data, statusCode) {
    if (!data) return `Request failed (HTTP ${statusCode})`;
    if (typeof data === "string") return data;
    if (Array.isArray(data.detail)) {
      return data.detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    }
    if (data.detail) return String(data.detail);
    return `Request failed (HTTP ${statusCode})`;
  }

  function appendInspectorLog(method, path, status, payload) {
    const entry = `[${new Date().toLocaleTimeString()}] ${method} ${path} -> HTTP ${status}\n${JSON.stringify(payload, null, 2)}`;
    state.inspectorLogs.unshift(entry);
    if (state.inspectorLogs.length > 25) state.inspectorLogs.pop();
    const logEl = document.getElementById("inspector-log");
    if (logEl) {
      logEl.textContent = state.inspectorLogs.join("\n\n----------------------------------------\n\n");
    }
  }

  async function apiRequest(method, path, options = {}) {
    const { body = null, headers = {}, silentError = false, tokenOverride = null, _retried = false } = options;
    const reqHeaders = { ...headers };
    const authToken = tokenOverride !== null ? tokenOverride : state.token;
    if (authToken) {
      reqHeaders.Authorization = authToken.startsWith("Bearer ") ? authToken : `Bearer ${authToken}`;
    }
    const fetchOpts = { method, headers: reqHeaders };
    if (body !== null && body !== undefined) {
      if (typeof FormData !== "undefined" && body instanceof FormData) {
        fetchOpts.body = body;
      } else {
        reqHeaders["Content-Type"] = "application/json";
        fetchOpts.body = JSON.stringify(body);
      }
    }

    let resp;
    try {
      resp = await fetch(`${state.gatewayUrl}${path}`, fetchOpts);
    } catch (err) {
      const msg = `Cannot reach API Gateway (${state.gatewayUrl})`;
      appendInspectorLog(method, path, 0, { error: err.message });
      if (!silentError) showToast(msg, "error");
      throw new Error(msg);
    }

    if (
      resp.status === 401 &&
      !_retried &&
      !tokenOverride &&
      authToken &&
      !authToken.startsWith("dev:") &&
      window.StayFirebaseAuth?.isReady()
    ) {
      try {
        const freshToken = await window.StayFirebaseAuth.getFreshToken(true);
        if (freshToken) {
          state.token = freshToken;
          localStorage.setItem(STORAGE_TOKEN, freshToken);
          return apiRequest(method, path, { ...options, _retried: true });
        }
      } catch (_) {}
    }

    const raw = await resp.text();
    let parsed = raw;
    try {
      parsed = raw ? JSON.parse(raw) : {};
    } catch (_) {}

    appendInspectorLog(method, path, resp.status, parsed);
    if (!resp.ok) {
      const message = extractErrorMessage(parsed, resp.status);
      if (!silentError) showToast(message, "error");
      const error = new Error(message);
      error.status = resp.status;
      error.data = parsed;
      throw error;
    }
    return parsed;
  }

  async function apiDownload(path, options = {}) {
    const { fallbackFilename = "export.csv", silentError = false, _retried = false } = options;
    const reqHeaders = {};
    if (state.token) {
      reqHeaders.Authorization = state.token.startsWith("Bearer ") ? state.token : `Bearer ${state.token}`;
    }

    let resp;
    try {
      resp = await fetch(`${state.gatewayUrl}${path}`, { method: "GET", headers: reqHeaders });
    } catch (err) {
      const msg = `Cannot reach API Gateway (${state.gatewayUrl})`;
      if (!silentError) showToast(msg, "error");
      throw new Error(msg);
    }

    if (
      resp.status === 401 &&
      !_retried &&
      state.token &&
      !state.token.startsWith("dev:") &&
      window.StayFirebaseAuth?.isReady()
    ) {
      try {
        const freshToken = await window.StayFirebaseAuth.getFreshToken(true);
        if (freshToken) {
          state.token = freshToken;
          localStorage.setItem(STORAGE_TOKEN, freshToken);
          return apiDownload(path, { ...options, _retried: true });
        }
      } catch (_) {}
    }

    if (!resp.ok) {
      const raw = await resp.text();
      let parsed = raw;
      try {
        parsed = raw ? JSON.parse(raw) : {};
      } catch (_) {}
      const message = extractErrorMessage(parsed, resp.status);
      if (!silentError) showToast(message, "error");
      throw new Error(message);
    }

    const disp = resp.headers.get("Content-Disposition") || "";
    const match = disp.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : fallbackFilename;

    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return filename;
  }

  function closeModal() {
    const root = document.getElementById("modal-root");
    if (!root) return;
    root.hidden = true;
    root.replaceChildren();
  }

  function openModal(title, bodyContent, opts = {}) {
    const root = document.getElementById("modal-root");
    if (!root) return;
    root.replaceChildren();
    const closeBtn = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "Close", onClick: closeModal });
    const panel = el(
      "div",
      { className: `modal-panel ${opts.wide ? "wide" : ""}` },
      el("div", { className: "modal-head" }, el("h3", { text: title }), closeBtn),
      bodyContent
    );
    root.appendChild(panel);
    root.onclick = (e) => {
      if (e.target === root) closeModal();
    };
    root.hidden = false;
  }

  function closeDrawer() {
    const root = document.getElementById("drawer-root");
    if (!root) return;
    root.hidden = true;
    root.replaceChildren();
  }

  function openDrawer(title, bodyContent) {
    const root = document.getElementById("drawer-root");
    if (!root) return;
    root.replaceChildren();
    const closeBtn = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "Close", onClick: closeDrawer });
    const panel = el(
      "div",
      { className: "drawer-panel" },
      el("div", { className: "modal-head" }, el("h3", { text: title }), closeBtn),
      bodyContent
    );
    root.appendChild(panel);
    root.onclick = (e) => {
      if (e.target === root) closeDrawer();
    };
    root.hidden = false;
  }

  window.StayApp = {
    state,
    saveSession,
    clearSession,
    setGatewayUrl,
    formatVnd,
    isoDateOffset,
    formatDateTime,
    roleLabel,
    statusTone,
    el,
    setChildren,
    badge,
    hotelCoverSvg,
    resolveHotelImageUrl,
    hotelPrimaryImage,
    showToast,
    apiRequest,
    apiDownload,
    openModal,
    closeModal,
    openDrawer,
    closeDrawer,
  };
})();
