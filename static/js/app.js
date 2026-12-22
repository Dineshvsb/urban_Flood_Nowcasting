/* Shared UI runtime: CSRF-aware fetch, sidebar collapse, dropdowns, modal, toasts, notifications. */
(function () {
  "use strict";

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const getCsrfToken = () => (csrfMeta ? csrfMeta.getAttribute("content") || "" : "");

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  async function apiFetch(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    if (options.body && typeof options.body === "object" && !(options.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(options.body);
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      const token = getCsrfToken();
      if (token) headers["X-CSRF-Token"] = token;
    }
    const resp = await fetch(url, Object.assign({ credentials: "same-origin" }, options, { method, headers }));
    let payload = null;
    try {
      payload = await resp.json();
    } catch (_) {
      payload = null;
    }
    if (!resp.ok) {
      const msg = (payload && payload.error && payload.error.message) || `Request failed (${resp.status})`;
      const err = new Error(msg);
      err.status = resp.status;
      err.code = payload && payload.error ? payload.error.code : "HTTP_ERROR";
      throw err;
    }
    return payload;
  }

  /* Toast API */
  function toast(message, type = "info", title = null, timeoutMs = 4200) {
    const container = document.getElementById("scToastContainer");
    if (!container) return;
    const icons = {
      success: "bi-check-circle-fill text-green",
      error: "bi-exclamation-octagon-fill text-red",
      warning: "bi-exclamation-triangle-fill text-orange",
      info: "bi-info-circle-fill text-cyan",
    };
    const defaultTitles = { success: "Success", error: "Error", warning: "Warning", info: "Notice" };
    const el = document.createElement("div");
    el.className = `sc-toast ${type}`;
    el.setAttribute("role", "status");
    el.innerHTML = `
      <div style="display:flex;gap:0.6rem;align-items:flex-start;">
        <i class="bi ${icons[type] || icons.info}" style="font-size:1.05rem;margin-top:1px;"></i>
        <div>
          <div style="font-weight:700;font-size:0.84rem;">${escapeHtml(title || defaultTitles[type] || "Notice")}</div>
          <div style="font-size:0.82rem;color:#cbd5e1;">${escapeHtml(message)}</div>
        </div>
      </div>
      <button type="button" class="pw-toggle-btn" style="position:static;padding:0 0.25rem;" aria-label="Dismiss">&times;</button>
    `;
    const closeBtn = el.querySelector("button");
    const dismiss = () => el.remove();
    closeBtn.addEventListener("click", dismiss);
    container.appendChild(el);
    if (timeoutMs > 0) setTimeout(dismiss, timeoutMs);
  }

  /* Reusable Modal API */
  const modalApi = {
    open({ title = "Notice", bodyHtml = "", confirmText = "Confirm", cancelText = "Cancel", confirmClass = "btn-cyan", onConfirm = null, hideCancel = false }) {
      const overlay = document.getElementById("scModalOverlay");
      if (!overlay) return;
      document.getElementById("scModalTitle").textContent = title;
      document.getElementById("scModalBody").innerHTML = bodyHtml;
      const confirmBtn = document.getElementById("scModalConfirmBtn");
      const cancelBtn = document.getElementById("scModalCancelBtn");
      confirmBtn.className = confirmClass;
      confirmBtn.textContent = confirmText;
      cancelBtn.textContent = cancelText;
      cancelBtn.style.display = hideCancel ? "none" : "inline-flex";

      const newConfirm = confirmBtn.cloneNode(true);
      confirmBtn.replaceWith(newConfirm);
      newConfirm.addEventListener("click", async () => {
        if (typeof onConfirm === "function") {
          newConfirm.disabled = true;
          try {
            const shouldClose = await onConfirm(document.getElementById("scModalBody"));
            if (shouldClose !== false) modalApi.close();
          } finally {
            newConfirm.disabled = false;
          }
        } else {
          modalApi.close();
        }
      });
      overlay.classList.add("open");
      overlay.setAttribute("aria-hidden", "false");
    },
    close() {
      const overlay = document.getElementById("scModalOverlay");
      if (!overlay) return;
      overlay.classList.remove("open");
      overlay.setAttribute("aria-hidden", "true");
    },
  };

  function badgeForRisk(level) {
    const map = {
      critical: "sc-badge-red",
      emergency: "sc-badge-red",
      high: "sc-badge-orange",
      warning: "sc-badge-orange",
      moderate: "sc-badge-blue",
      watch: "sc-badge-blue",
      low: "sc-badge-green",
      advisory: "sc-badge-cyan",
      active: "sc-badge-red",
      acknowledged: "sc-badge-orange",
      resolved: "sc-badge-green",
      dismissed: "sc-badge-muted",
      online: "sc-badge-green",
      offline: "sc-badge-red",
      fault: "sc-badge-red",
    };
    const key = String(level || "unknown").toLowerCase();
    return `<span class="sc-badge ${map[key] || "sc-badge-muted"}">${escapeHtml(key)}</span>`;
  }

  function formatTime(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? escapeHtml(iso) : d.toLocaleString();
  }

  /* Notifications loader (uses /api/v1/alerts/notifications with unread count, mark read, deep links) */
  async function loadNotifications() {
    const listEl = document.getElementById("notifList");
    const badgeEl = document.getElementById("notifBadge");
    if (!listEl || !badgeEl) return;
    try {
      const res = await apiFetch("/api/v1/alerts/notifications?limit=15");
      const data = (res && res.data) || {};
      const items = data.items || [];
      const unread = Number(data.unread_count || 0);
      badgeEl.textContent = unread > 99 ? "99+" : String(unread);
      badgeEl.classList.toggle("is-hidden", unread === 0);
      if (!items.length) {
        listEl.innerHTML = `<div class="p-3 text-center text-muted-sc" style="font-size:0.84rem;">No flood alert notifications yet.</div>`;
        return;
      }
      listEl.innerHTML = items.map((n) => `
        <div class="notif-item" style="${n.is_read ? "opacity:0.72;" : "background:rgba(34,199,217,0.06);"}">
          <div style="flex:1;min-width:0;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:0.4rem;">
              ${badgeForRisk(n.severity)}
              ${n.is_read ? `<span class="text-muted-sc" style="font-size:0.68rem;">Read</span>` : `<span class="sc-badge sc-badge-cyan" style="font-size:0.62rem;">Unread</span>`}
            </div>
            <a href="/alerts?alert_id=${encodeURIComponent(n.alert_id)}" style="display:block;font-weight:600;font-size:0.82rem;color:#F8FAFC;margin-top:0.3rem;">
              ${escapeHtml(n.title)}
            </a>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:0.25rem;gap:0.4rem;">
              <span class="text-muted-sc" style="font-size:0.72rem;">${escapeHtml(n.location_code || "")} · ${formatTime(n.created_at)}</span>
              ${!n.is_read ? `<button type="button" class="btn-outline-sc" style="padding:0.12rem 0.42rem;font-size:0.68rem;" data-mark-read="${n.id}">Mark read</button>` : ""}
            </div>
          </div>
        </div>
      `).join("");

      listEl.querySelectorAll("[data-mark-read]").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.preventDefault();
          e.stopPropagation();
          try {
            await apiFetch(`/api/v1/alerts/notifications/${btn.getAttribute("data-mark-read")}/read`, { method: "PATCH" });
            await loadNotifications();
          } catch (err) {
            toast(err.message, "error", "Notification Error");
          }
        });
      });
    } catch (err) {
      badgeEl.classList.add("is-hidden");
      listEl.innerHTML = `<div class="p-3 text-muted-sc" style="font-size:0.82rem;"><i class="bi bi-database-exclamation text-orange"></i> ${escapeHtml(err.message)}</div>`;
    }
  }

  function initShell() {
    // Restore collapsed sidebar preference on desktop
    if (localStorage.getItem("ufi_sidebar_collapsed") === "1") {
      document.body.classList.add("sidebar-collapsed");
    }

    const collapseBtn = document.getElementById("sidebarCollapseBtn");
    if (collapseBtn) {
      collapseBtn.addEventListener("click", () => {
        document.body.classList.toggle("sidebar-collapsed");
        localStorage.setItem("ufi_sidebar_collapsed", document.body.classList.contains("sidebar-collapsed") ? "1" : "0");
      });
    }

    const mobileBtn = document.getElementById("mobileMenuBtn");
    const backdrop = document.getElementById("sidebarBackdrop");
    if (mobileBtn) {
      mobileBtn.addEventListener("click", () => document.body.classList.toggle("mobile-nav-open"));
    }
    if (backdrop) {
      backdrop.addEventListener("click", () => document.body.classList.remove("mobile-nav-open"));
    }

    // Close mobile drawer when clicking sidebar nav link
    document.querySelectorAll(".sc-sidebar .sidebar-link").forEach((link) => {
      link.addEventListener("click", () => document.body.classList.remove("mobile-nav-open"));
    });

    // Dropdown toggles
    document.querySelectorAll("[data-dropdown-toggle]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const wrapper = btn.closest(".sc-dropdown");
        const isOpen = wrapper.classList.contains("open");
        document.querySelectorAll(".sc-dropdown.open").forEach((el) => el.classList.remove("open"));
        if (!isOpen) wrapper.classList.add("open");
      });
    });
    document.addEventListener("click", () => {
      document.querySelectorAll(".sc-dropdown.open").forEach((el) => el.classList.remove("open"));
    });
    document.querySelectorAll(".sc-dropdown-panel").forEach((panel) => {
      panel.addEventListener("click", (e) => e.stopPropagation());
    });

    // Modal close hooks
    const overlay = document.getElementById("scModalOverlay");
    if (overlay) {
      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) modalApi.close();
      });
      document.querySelectorAll("[data-modal-close]").forEach((b) => b.addEventListener("click", modalApi.close));
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        modalApi.close();
        document.querySelectorAll(".sc-dropdown.open").forEach((el) => el.classList.remove("open"));
        document.body.classList.remove("mobile-nav-open");
      }
    });

    // Render flashed server messages as toasts
    document.querySelectorAll("[data-flash-message]").forEach((node) => {
      const cat = node.getAttribute("data-flash-category") || "info";
      const mapped = cat === "danger" ? "error" : cat;
      toast(node.getAttribute("data-flash-message"), mapped);
    });

    // Notification refresh / mark-all-read buttons + 20s polling
    const notifRefresh = document.getElementById("notifRefreshBtn");
    if (notifRefresh) notifRefresh.addEventListener("click", loadNotifications);
    const notifMarkAll = document.getElementById("notifMarkAllBtn");
    if (notifMarkAll) {
      notifMarkAll.addEventListener("click", async () => {
        try {
          await apiFetch("/api/v1/alerts/notifications/read-all", { method: "PATCH" });
          toast("All notifications marked as read.", "success");
          loadNotifications();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
    if (document.getElementById("notifList")) {
      loadNotifications();
      setInterval(() => {
        if (document.visibilityState === "visible") loadNotifications();
      }, 20000);
    }

    // Header global system status check
    const statusPill = document.getElementById("headerHealthPill");
    if (statusPill) {
      apiFetch("/api/v1/health")
        .then(() => {
          statusPill.innerHTML = `<span class="pulse-dot"></span><span>API Online</span>`;
          statusPill.className = "sc-badge sc-badge-green";
        })
        .catch(() => {
          statusPill.innerHTML = `<span class="pulse-dot orange"></span><span>DB Pending</span>`;
          statusPill.className = "sc-badge sc-badge-orange";
        });
    }
  }

  window.UFI = {
    apiFetch,
    escapeHtml,
    toast,
    modal: modalApi,
    badgeForRisk,
    formatTime,
    loadNotifications,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initShell);
  } else {
    initShell();
  }
})();
