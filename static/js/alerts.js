/* Phase 8 Flood Alert & Notification Management Center UI. */
(function () {
  "use strict";

  const state = { status: "", page: 1, perPage: 15, sortBy: "triggered_at", sortDir: "desc" };

  function role() {
    return document.getElementById("alertsCenterRoot")?.getAttribute("data-user-role") || "viewer";
  }

  function queryParams(includePaging = true) {
    const p = new URLSearchParams();
    if (state.status) p.set("status", state.status);
    const q = document.getElementById("alertSearch")?.value.trim();
    const sev = document.getElementById("alertSeverityFilter")?.value;
    const atype = document.getElementById("alertTypeFilter")?.value;
    const loc = document.getElementById("alertLocFilter")?.value;
    if (q) p.set("q", q);
    if (sev) p.set("severity", sev);
    if (atype) p.set("alert_type", atype);
    if (loc) p.set("location_id", loc);
    if (includePaging) {
      p.set("page", String(state.page));
      p.set("per_page", String(state.perPage));
      p.set("sort_by", state.sortBy);
      p.set("sort_dir", state.sortDir);
    }
    return p.toString();
  }

  async function loadLocations() {
    try {
      const res = await window.UFI.apiFetch("/api/v1/locations?per_page=100");
      const sel = document.getElementById("alertLocFilter");
      sel.innerHTML = `<option value="">All Zones</option>` + (res.data || []).map(
        (l) => `<option value="${l.id}">${window.UFI.escapeHtml(l.code)} — ${window.UFI.escapeHtml(l.name)}</option>`
      ).join("");
    } catch (_) {
      // leave default
    }
  }

  async function openAlertDetails(alertId) {
    const { apiFetch, escapeHtml, formatTime, badgeForRisk, toast, loadNotifications } = window.UFI;
    const canAct = ["admin", "operator"].includes(role());
    try {
      const res = await apiFetch(`/api/v1/alerts/${alertId}`);
      const a = res.data || {};
      const rain = a.related_rainfall;
      const drain = a.related_drainage;
      const pred = a.related_prediction;
      const bodyHtml = `
        <div style="display:flex;gap:0.45rem;flex-wrap:wrap;margin-bottom:0.8rem;">
          ${badgeForRisk(a.severity)} ${badgeForRisk(a.status)}
          <span class="sc-badge sc-badge-blue">${escapeHtml(a.alert_type_label || a.alert_type)}</span>
        </div>
        <h3 style="margin:0 0 0.25rem;font-size:1.08rem;">${escapeHtml(a.title)}</h3>
        <div class="text-muted-sc" style="font-size:0.8rem;margin-bottom:0.75rem;">
          Location: <strong>${escapeHtml(a.location_name)} (${escapeHtml(a.location_code)})</strong> · Created: ${formatTime(a.triggered_at)}
        </div>
        <div class="gis-detail-stat mb-2">
          <div class="gis-detail-stat-label">Trigger Reason</div>
          <div style="font-size:0.85rem;margin-top:0.2rem;">${escapeHtml(a.trigger_reason || a.message)}</div>
        </div>
        <div class="grid-3" style="gap:0.55rem;margin-bottom:0.75rem;">
          <div class="gis-detail-stat">
            <div class="gis-detail-stat-label">Related Rainfall</div>
            <div style="font-weight:700;font-size:0.9rem;">${rain ? `${Number(rain.rainfall_mm_hr).toFixed(1)} mm/h` : "—"}</div>
          </div>
          <div class="gis-detail-stat">
            <div class="gis-detail-stat-label">Related Drainage</div>
            <div style="font-weight:700;font-size:0.9rem;">${drain ? `${Number(drain.water_level_cm).toFixed(1)} cm · ${Number(drain.flow_rate_lps).toFixed(0)} L/s` : "—"}</div>
          </div>
          <div class="gis-detail-stat">
            <div class="gis-detail-stat-label">Related Prediction</div>
            <div style="font-weight:700;font-size:0.9rem;">${pred ? `${(Number(pred.overflow_probability) * 100).toFixed(1)}% (${escapeHtml(pred.risk_level)})` : "—"}</div>
          </div>
        </div>
        ${a.resolution_note ? `<div class="gis-detail-stat mb-2"><div class="gis-detail-stat-label">Resolution Note</div><div style="font-size:0.84rem;">${escapeHtml(a.resolution_note)}</div></div>` : ""}
        <div class="text-muted-sc" style="font-size:0.78rem;">Notifications dispatched: ${(a.notifications || []).length}</div>
      `;

      const confirmText = canAct && (a.status === "active" || a.status === "acknowledged")
        ? (a.status === "active" ? "Acknowledge Alert" : "Resolve Alert")
        : "Close";
      window.UFI.modal.open({
        title: `Alert Details #${a.id}`,
        bodyHtml,
        confirmText,
        hideCancel: !(canAct && (a.status === "active" || a.status === "acknowledged")),
        onConfirm: async () => {
          if (!canAct || (a.status !== "active" && a.status !== "acknowledged")) return true;
          try {
            if (a.status === "active") {
              await apiFetch(`/api/v1/alerts/${a.id}/acknowledge`, { method: "PATCH" });
              toast("Alert acknowledged.", "success");
            } else {
              await apiFetch(`/api/v1/alerts/${a.id}/resolve`, { method: "PATCH", body: { resolution_note: "Resolved from Alert Details." } });
              toast("Alert resolved.", "success");
            }
            refresh();
            loadNotifications();
          } catch (err) {
            toast(err.message, "error");
            return false;
          }
        },
      });
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function refresh() {
    const { apiFetch, escapeHtml, formatTime, badgeForRisk, toast, loadNotifications } = window.UFI;
    const tbody = document.getElementById("alertsTableBody");
    const canAct = ["admin", "operator"].includes(role());
    try {
      const res = await apiFetch(`/api/v1/alerts?${queryParams(true)}`);
      const rows = res.data || [];
      const pag = (res.meta && res.meta.pagination) || { page: 1, total_pages: 1, total: rows.length };
      document.getElementById("alertTotalBadge").textContent = `${pag.total} alert(s)`;
      document.getElementById("alertPageInfo").textContent = `Page ${pag.page} of ${Math.max(1, pag.total_pages)}`;
      document.getElementById("alertPrevBtn").disabled = !pag.has_prev;
      document.getElementById("alertNextBtn").disabled = !pag.has_next;

      tbody.innerHTML = rows.length
        ? rows.map((a) => `
            <tr>
              <td class="text-muted-sc" style="white-space:nowrap;">${formatTime(a.triggered_at)}</td>
              <td><strong>${escapeHtml(a.location_code)}</strong></td>
              <td><span class="sc-badge sc-badge-blue">${escapeHtml(a.alert_type_label || a.alert_type)}</span></td>
              <td>${badgeForRisk(a.severity)}</td>
              <td><div style="font-weight:600;">${escapeHtml(a.title)}</div><div class="text-muted-sc" style="font-size:0.75rem;">${escapeHtml(a.trigger_reason || a.message)}</div></td>
              <td>${badgeForRisk(a.status)}</td>
              <td style="white-space:nowrap;">
                <button class="btn-outline-sc" style="padding:0.24rem 0.55rem;font-size:0.74rem;" data-view-alert="${a.id}">Details</button>
                ${canAct && a.status === "active" ? `<button class="btn-outline-sc" style="padding:0.24rem 0.55rem;font-size:0.74rem;" data-ack-alert="${a.id}">Ack</button>` : ""}
                ${canAct && (a.status === "active" || a.status === "acknowledged") ? `<button class="btn-outline-sc" style="padding:0.24rem 0.55rem;font-size:0.74rem;" data-res-alert="${a.id}">Resolve</button>` : ""}
              </td>
            </tr>`).join("")
        : `<tr><td colspan="7" class="text-muted-sc text-center py-4">No flood alerts match the selected filters.</td></tr>`;

      tbody.querySelectorAll("[data-view-alert]").forEach((btn) => {
        btn.addEventListener("click", () => openAlertDetails(btn.getAttribute("data-view-alert")));
      });
      tbody.querySelectorAll("[data-ack-alert]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-ack-alert")}/acknowledge`, { method: "PATCH" });
            toast("Alert acknowledged.", "success");
            refresh();
            loadNotifications();
          } catch (err) {
            toast(err.message, "error");
          }
        });
      });
      tbody.querySelectorAll("[data-res-alert]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-res-alert")}/resolve`, {
              method: "PATCH",
              body: { resolution_note: "Resolved from Alert Center." },
            });
            toast("Alert resolved.", "success");
            refresh();
            loadNotifications();
          } catch (err) {
            toast(err.message, "error");
          }
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="text-orange py-4"><i class="bi bi-database-exclamation"></i> ${escapeHtml(err.message)}</td></tr>`;
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await loadLocations();
    document.querySelectorAll("[data-status-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-status-tab]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.status = btn.getAttribute("data-status-tab") || "";
        state.page = 1;
        refresh();
      });
    });
    document.getElementById("alertApplyBtn")?.addEventListener("click", () => { state.page = 1; refresh(); });
    document.getElementById("alertRefreshBtn")?.addEventListener("click", refresh);
    document.getElementById("alertClearBtn")?.addEventListener("click", () => {
      ["alertSearch", "alertSeverityFilter", "alertTypeFilter", "alertLocFilter"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = "";
      });
      state.page = 1;
      refresh();
    });
    document.getElementById("alertExportBtn")?.addEventListener("click", () => {
      window.location.href = `/api/v1/alerts/export?${queryParams(false)}`;
    });
    document.getElementById("alertEvaluateBtn")?.addEventListener("click", async () => {
      try {
        const loc = document.getElementById("alertLocFilter").value;
        const res = await window.UFI.apiFetch("/api/v1/alerts/evaluate", {
          method: "POST",
          body: loc ? { location_id: Number(loc) } : {},
        });
        window.UFI.toast(`Evaluated ${res.data.locations_checked} zone(s); created ${res.data.alerts_created} new alert(s).`, "info");
        refresh();
        window.UFI.loadNotifications();
      } catch (err) {
        window.UFI.toast(err.message, "error");
      }
    });
    document.getElementById("alertPrevBtn")?.addEventListener("click", () => { if (state.page > 1) { state.page -= 1; refresh(); } });
    document.getElementById("alertNextBtn")?.addEventListener("click", () => { state.page += 1; refresh(); });
    document.querySelectorAll("#alertsCenterRoot th.sortable").forEach((th) => {
      th.addEventListener("click", () => {
        const col = th.getAttribute("data-sort");
        if (state.sortBy === col) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        else { state.sortBy = col; state.sortDir = "desc"; }
        refresh();
      });
    });

    await refresh();

    // Auto-open deep-linked alert from notification bell dropdown
    const linkedId = new URLSearchParams(window.location.search).get("alert_id");
    if (linkedId) openAlertDetails(linkedId);
  });
})();
