/* Phase 9 Admin Command Center: stats, DB record browser, users CRUD+search+delete,
   locations CRUD+coordinates, alerts/predictions mgmt, thresholds, CSV/PDF reports, audit logs. */
(function () {
  "use strict";

  const state = { locations: [] };

  function switchTab(tabKey) {
    document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-admin-tab") === tabKey);
    });
    document.querySelectorAll("[data-admin-panel]").forEach((panel) => {
      panel.classList.toggle("active", panel.getAttribute("data-admin-panel") === tabKey);
    });
  }

  async function loadStats() {
    const { apiFetch } = window.UFI;
    try {
      const res = await apiFetch("/api/v1/admin/stats");
      const s = res.data || {};
      document.getElementById("statUsers").textContent = s.total_users ?? 0;
      document.getElementById("statUsersSub").textContent = `${s.active_users ?? 0} active accounts`;
      document.getElementById("statLocations").textContent = s.total_locations ?? 0;
      document.getElementById("statLocationsSub").textContent = `${s.active_locations ?? 0} active basins`;
      document.getElementById("statRainfall").textContent = s.rainfall_records ?? 0;
      document.getElementById("statDrainage").textContent = s.drainage_records ?? 0;
      document.getElementById("statPredictions").textContent = s.flood_predictions ?? 0;
      document.getElementById("statModelSub").textContent = s.active_model_version || "baseline";
      document.getElementById("statAlerts").textContent = s.unresolved_alerts ?? 0;
    } catch (_) {
      // Errors surfaced in overview table
    }
  }

  async function loadOverview() {
    const { apiFetch, escapeHtml } = window.UFI;
    const statusTarget = document.getElementById("adminDbStatus");
    if (!statusTarget) return;
    try {
      const res = await apiFetch("/api/v1/admin/db-status");
      const tables = (res.data && res.data.tables) || [];
      statusTarget.innerHTML = tables.length
        ? tables.map((t) => `
            <tr>
              <td style="font-weight:600;">${escapeHtml(t.table)}</td>
              <td>${escapeHtml(t.engine || "—")}</td>
              <td class="tabular-nums">${t.columns}</td>
              <td class="tabular-nums">${t.foreign_keys}</td>
              <td class="tabular-nums">${t.indexes}</td>
              <td class="tabular-nums">${t.estimated_rows ?? 0}</td>
            </tr>`).join("")
        : `<tr><td colspan="6" class="text-muted-sc text-center py-3">Database schema not yet migrated.</td></tr>`;
    } catch (err) {
      statusTarget.innerHTML = `<tr><td colspan="6" class="text-orange py-3"><i class="bi bi-exclamation-triangle"></i> ${escapeHtml(err.message)}</td></tr>`;
    }
  }

  async function loadTableBrowser() {
    const table = document.getElementById("adminTableSelect")?.value || "locations";
    const head = document.getElementById("adminBrowseHead");
    const body = document.getElementById("adminBrowseBody");
    const { apiFetch, escapeHtml } = window.UFI;
    body.innerHTML = `<tr><td class="py-3"><div class="skeleton"></div></td></tr>`;
    try {
      const res = await apiFetch(`/api/v1/admin/records/${encodeURIComponent(table)}?per_page=15`);
      const cols = (res.meta && res.meta.columns) || [];
      const rows = res.data || [];
      head.innerHTML = `<tr>${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr>`;
      body.innerHTML = rows.length
        ? rows.map((r) => `<tr>${cols.map((c) => `<td style="max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(r[c] ?? "—")}</td>`).join("")}</tr>`).join("")
        : `<tr><td colspan="${Math.max(1, cols.length)}" class="text-muted-sc text-center py-3">No rows in ${escapeHtml(table)}.</td></tr>`;
    } catch (err) {
      head.innerHTML = "";
      body.innerHTML = `<tr><td class="text-orange py-3">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  async function loadUsers() {
    const { apiFetch, escapeHtml, formatTime, toast } = window.UFI;
    const tbody = document.getElementById("adminUsersBody");
    if (!tbody) return;
    const p = new URLSearchParams({ per_page: "50" });
    const q = document.getElementById("adminUserSearch")?.value.trim();
    const role = document.getElementById("adminUserRoleFilter")?.value;
    if (q) p.set("q", q);
    if (role) p.set("role", role);
    try {
      const res = await apiFetch(`/api/v1/admin/users?${p.toString()}`);
      const users = res.data || [];
      tbody.innerHTML = users.length
        ? users.map((u) => `
            <tr>
              <td><div style="font-weight:600;">${escapeHtml(u.full_name)}</div><div class="text-muted-sc" style="font-size:0.75rem;">@${escapeHtml(u.username)} · ${escapeHtml(u.email)}</div></td>
              <td>
                <select class="sc-select" style="width:120px;padding:0.32rem 0.45rem;" data-user-role="${u.id}">
                  <option value="admin" ${u.role === "admin" ? "selected" : ""}>admin</option>
                  <option value="operator" ${u.role === "operator" ? "selected" : ""}>operator</option>
                  <option value="viewer" ${u.role === "viewer" ? "selected" : ""}>viewer</option>
                </select>
              </td>
              <td><span class="sc-badge ${u.is_active ? "sc-badge-green" : "sc-badge-red"}">${u.is_active ? "active" : "disabled"}</span></td>
              <td class="text-muted-sc" style="font-size:0.79rem;">${formatTime(u.last_login_at)}</td>
              <td style="white-space:nowrap;">
                <button class="btn-outline-sc" style="padding:0.25rem 0.55rem;font-size:0.74rem;" data-view-user="${u.id}">View</button>
                <button class="btn-outline-sc" style="padding:0.25rem 0.55rem;font-size:0.74rem;" data-toggle-user="${u.id}" data-active="${u.is_active ? 1 : 0}">${u.is_active ? "Disable" : "Enable"}</button>
                <button class="btn-danger-sc" style="padding:0.25rem 0.55rem;font-size:0.74rem;" data-del-user="${u.id}" data-username="${escapeHtml(u.username)}">Del</button>
              </td>
            </tr>`).join("")
        : `<tr><td colspan="5" class="text-muted-sc text-center py-3">No matching users found.</td></tr>`;

      tbody.querySelectorAll("[data-view-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.getAttribute("data-view-user");
          try {
            const detail = (await apiFetch(`/api/v1/admin/users/${id}`)).data;
            window.UFI.modal.open({
              title: `User Details #${detail.id}`,
              hideCancel: true,
              confirmText: "Close",
              bodyHtml: `
                <div><strong>Full Name:</strong> ${escapeHtml(detail.full_name)}</div>
                <div><strong>Username:</strong> @${escapeHtml(detail.username)}</div>
                <div><strong>Email:</strong> ${escapeHtml(detail.email)}</div>
                <div><strong>Role:</strong> ${escapeHtml(detail.role)}</div>
                <div><strong>Status:</strong> ${detail.is_active ? "Active" : "Disabled"}</div>
                <div><strong>Created:</strong> ${formatTime(detail.created_at)}</div>
                <div><strong>Last Login:</strong> ${formatTime(detail.last_login_at)}</div>
              `,
            });
          } catch (err) { toast(err.message, "error"); }
        });
      });

      tbody.querySelectorAll("[data-user-role]").forEach((sel) => {
        sel.addEventListener("change", async () => {
          try {
            await apiFetch(`/api/v1/admin/users/${sel.getAttribute("data-user-role")}`, { method: "PATCH", body: { role: sel.value } });
            toast("User role updated.", "success");
            loadUsers();
          } catch (err) { toast(err.message, "error", "Role Update Failed"); loadUsers(); }
        });
      });

      tbody.querySelectorAll("[data-toggle-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const uid = btn.getAttribute("data-toggle-user");
          const isActive = btn.getAttribute("data-active") === "1";
          try {
            await apiFetch(`/api/v1/admin/users/${uid}`, { method: "PATCH", body: { is_active: !isActive } });
            toast(`User ${isActive ? "disabled" : "enabled"}.`, "success");
            loadUsers(); loadStats();
          } catch (err) { toast(err.message, "error"); }
        });
      });

      tbody.querySelectorAll("[data-del-user]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const uid = btn.getAttribute("data-del-user");
          const uname = btn.getAttribute("data-username");
          window.UFI.modal.open({
            title: `Delete User @${uname}?`,
            confirmText: "Delete User",
            confirmClass: "btn-danger-sc",
            bodyHtml: `<p class="text-muted-sc">This permanently removes account <strong>@${escapeHtml(uname)}</strong>. Historical telemetry and audit logs are preserved (user_id set to NULL).</p>`,
            onConfirm: async () => {
              try {
                await apiFetch(`/api/v1/admin/users/${uid}`, { method: "DELETE" });
                toast(`Deleted @${uname}.`, "success");
                loadUsers(); loadStats(); loadLogs();
              } catch (err) { toast(err.message, "error"); return false; }
            },
          });
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="5" class="text-orange py-3">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  function openLocationModal(existing = null) {
    window.UFI.modal.open({
      title: existing ? `Edit Location: ${existing.code}` : "Add Monitoring Location",
      confirmText: existing ? "Save Changes" : "Create Location",
      bodyHtml: `
        <div class="grid-2" style="gap:0.7rem;">
          <div class="mb-2"><label class="sc-label">Code</label><input class="sc-input" id="locCode" value="${existing ? window.UFI.escapeHtml(existing.code) : ""}" ${existing ? "disabled" : "required"}></div>
          <div class="mb-2"><label class="sc-label">District</label><input class="sc-input" id="locDistrict" value="${existing ? window.UFI.escapeHtml(existing.district || "") : ""}"></div>
        </div>
        <div class="mb-2"><label class="sc-label">Location Name</label><input class="sc-input" id="locName" value="${existing ? window.UFI.escapeHtml(existing.name) : ""}" required></div>
        <div class="grid-2" style="gap:0.7rem;">
          <div class="mb-2"><label class="sc-label">Latitude</label><input type="number" step="0.0001" class="sc-input" id="locLat" value="${existing ? existing.latitude : ""}" required></div>
          <div class="mb-2"><label class="sc-label">Longitude</label><input type="number" step="0.0001" class="sc-input" id="locLng" value="${existing ? existing.longitude : ""}" required></div>
          <div class="mb-2"><label class="sc-label">Capacity (L/s)</label><input type="number" step="10" class="sc-input" id="locCap" value="${existing ? existing.drainage_capacity_lps : 1200}"></div>
          <div class="mb-2"><label class="sc-label">Elevation (m)</label><input type="number" step="0.1" class="sc-input" id="locElev" value="${existing ? existing.elevation_m : 400}"></div>
        </div>
      `,
      onConfirm: async () => {
        const body = {
          name: document.getElementById("locName").value.trim(),
          district: document.getElementById("locDistrict").value.trim() || null,
          latitude: Number(document.getElementById("locLat").value),
          longitude: Number(document.getElementById("locLng").value),
          drainage_capacity_lps: Number(document.getElementById("locCap").value || 1000),
          elevation_m: Number(document.getElementById("locElev").value || 0),
        };
        if (!existing) body.code = document.getElementById("locCode").value.trim();
        try {
          await window.UFI.apiFetch(existing ? `/api/v1/locations/${existing.id}` : "/api/v1/locations", {
            method: existing ? "PUT" : "POST",
            body,
          });
          window.UFI.toast(existing ? "Location updated." : "Location created.", "success");
          loadLocations(); loadStats(); loadLogs();
        } catch (err) { window.UFI.toast(err.message, "error"); return false; }
      },
    });
  }

  async function loadLocations() {
    const { apiFetch, escapeHtml, toast } = window.UFI;
    const tbody = document.getElementById("adminLocationsBody");
    const repSel = document.getElementById("repLocFilter");
    try {
      const res = await apiFetch("/api/v1/locations?per_page=100");
      const rows = res.data || [];
      state.locations = rows;
      if (repSel) {
        repSel.innerHTML = `<option value="">All Zones</option>` + rows.map((l) => `<option value="${l.id}">${escapeHtml(l.code)} — ${escapeHtml(l.name)}</option>`).join("");
      }
      tbody.innerHTML = rows.length
        ? rows.map((l) => `
            <tr>
              <td><code>${escapeHtml(l.code)}</code></td>
              <td><strong>${escapeHtml(l.name)}</strong><div class="text-muted-sc" style="font-size:0.74rem;">${escapeHtml(l.district || "—")}</div></td>
              <td class="tabular-nums" style="font-size:0.8rem;">${Number(l.latitude).toFixed(4)}, ${Number(l.longitude).toFixed(4)}</td>
              <td class="tabular-nums">${escapeHtml(l.drainage_capacity_lps)}</td>
              <td><span class="sc-badge ${l.is_active ? "sc-badge-green" : "sc-badge-muted"}">${l.is_active ? "active" : "inactive"}</span></td>
              <td style="white-space:nowrap;">
                <a href="/locations/${l.id}" class="btn-outline-sc" style="padding:0.24rem 0.5rem;font-size:0.73rem;">View</a>
                <button class="btn-outline-sc" style="padding:0.24rem 0.5rem;font-size:0.73rem;" data-edit-loc="${l.id}">Edit</button>
                ${l.is_active ? `<button class="btn-danger-sc" style="padding:0.24rem 0.5rem;font-size:0.73rem;" data-del-loc="${l.id}" data-code="${escapeHtml(l.code)}">Del</button>` : ""}
              </td>
            </tr>`).join("")
        : `<tr><td colspan="6" class="text-muted-sc text-center py-3">No locations configured.</td></tr>`;

      tbody.querySelectorAll("[data-edit-loc]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const loc = state.locations.find((x) => String(x.id) === btn.getAttribute("data-edit-loc"));
          if (loc) openLocationModal(loc);
        });
      });
      tbody.querySelectorAll("[data-del-loc]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-del-loc");
          const code = btn.getAttribute("data-code");
          window.UFI.modal.open({
            title: `Deactivate Location ${code}?`,
            confirmText: "Deactivate",
            confirmClass: "btn-danger-sc",
            bodyHtml: `<p class="text-muted-sc">Marks <strong>${escapeHtml(code)}</strong> inactive so historical rainfall, drainage, and alert records remain intact.</p>`,
            onConfirm: async () => {
              try {
                await apiFetch(`/api/v1/locations/${id}`, { method: "DELETE" });
                toast(`Deactivated ${code}.`, "success");
                loadLocations(); loadStats(); loadLogs();
              } catch (err) { toast(err.message, "error"); return false; }
            },
          });
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="6" class="text-orange py-3">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  async function loadOperations() {
    const { apiFetch, escapeHtml, badgeForRisk, toast } = window.UFI;
    const alertsWrap = document.getElementById("adminAlertsWrap");
    const predsBody = document.getElementById("adminPredsBody");
    try {
      const [aRes, pRes] = await Promise.all([
        apiFetch("/api/v1/alerts?status=unresolved&per_page=8"),
        apiFetch("/api/v1/predictions?per_page=8"),
      ]);
      const alerts = aRes.data || [];
      alertsWrap.innerHTML = alerts.length
        ? alerts.map((a) => `
            <div class="sc-card" style="padding:0.7rem;margin-bottom:0.5rem;background:var(--bg-input);">
              <div style="display:flex;justify-content:space-between;align-items:center;">${badgeForRisk(a.severity)} ${badgeForRisk(a.status)}</div>
              <div style="font-weight:600;font-size:0.84rem;margin-top:0.3rem;">${escapeHtml(a.title)}</div>
              <div style="display:flex;gap:0.4rem;margin-top:0.4rem;">
                ${a.status === "active" ? `<button class="btn-outline-sc" style="padding:0.2rem 0.5rem;font-size:0.72rem;" data-adm-ack="${a.id}">Ack</button>` : ""}
                <button class="btn-outline-sc" style="padding:0.2rem 0.5rem;font-size:0.72rem;" data-adm-res="${a.id}">Resolve</button>
              </div>
            </div>`).join("")
        : `<div class="text-muted-sc py-2">No unresolved alerts.</div>`;

      alertsWrap.querySelectorAll("[data-adm-ack]").forEach((btn) => btn.addEventListener("click", async () => {
        try { await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-adm-ack")}/acknowledge`, { method: "PATCH" }); toast("Acknowledged.", "success"); loadOperations(); loadStats(); } catch (err) { toast(err.message, "error"); }
      }));
      alertsWrap.querySelectorAll("[data-adm-res]").forEach((btn) => btn.addEventListener("click", async () => {
        try { await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-adm-res")}/resolve`, { method: "PATCH", body: { resolution_note: "Resolved in Admin Console." } }); toast("Resolved.", "success"); loadOperations(); loadStats(); } catch (err) { toast(err.message, "error"); }
      }));

      const preds = pRes.data || [];
      predsBody.innerHTML = preds.length
        ? preds.map((p) => `<tr><td>${escapeHtml(p.location_code)}</td><td class="tabular-nums">${Number(p.flood_probability_pct ?? p.overflow_probability * 100).toFixed(1)}%</td><td>${badgeForRisk(p.risk_label || p.risk_level)}</td><td><code>${escapeHtml(p.model_version)}</code></td></tr>`).join("")
        : `<tr><td colspan="4" class="text-muted-sc text-center py-3">No predictions yet.</td></tr>`;
    } catch (err) {
      alertsWrap.innerHTML = `<div class="text-orange">${escapeHtml(err.message)}</div>`;
    }
  }

  async function loadConfig() {
    const { apiFetch, escapeHtml, toast } = window.UFI;
    const tbody = document.getElementById("adminConfigBody");
    if (!tbody) return;
    try {
      const res = await apiFetch("/api/v1/admin/config");
      const rows = res.data || [];
      tbody.innerHTML = rows.length
        ? rows.map((c) => `
            <tr>
              <td><div style="font-weight:600;"><code>${escapeHtml(c.config_key)}</code></div><div class="text-muted-sc" style="font-size:0.76rem;">${escapeHtml(c.description || "")}</div></td>
              <td><span class="sc-badge sc-badge-blue">${escapeHtml(c.value_type)}</span></td>
              <td><input class="sc-input" style="max-width:200px;padding:0.4rem 0.65rem;" id="cfg-${escapeHtml(c.config_key)}" value="${escapeHtml(c.config_value)}"></td>
              <td><button class="btn-outline-sc" style="padding:0.4rem 0.75rem;font-size:0.8rem;" data-save-config="${escapeHtml(c.config_key)}">Save</button></td>
            </tr>`).join("")
        : `<tr><td colspan="4" class="text-muted-sc text-center py-3">No configuration keys found.</td></tr>`;
      tbody.querySelectorAll("[data-save-config]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const key = btn.getAttribute("data-save-config");
          try {
            await apiFetch(`/api/v1/admin/config/${encodeURIComponent(key)}`, { method: "PUT", body: { config_value: document.getElementById(`cfg-${key}`).value } });
            toast(`Updated ${key}.`, "success"); loadLogs(); loadStats();
          } catch (err) { toast(err.message, "error", "Config Error"); }
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="4" class="text-orange py-3">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  async function loadLogs() {
    const { apiFetch, escapeHtml, formatTime } = window.UFI;
    const tbody = document.getElementById("adminLogsBody");
    if (!tbody) return;
    try {
      const res = await apiFetch("/api/v1/admin/logs?per_page=35");
      const logs = res.data || [];
      tbody.innerHTML = logs.length
        ? logs.map((l) => `
            <tr>
              <td class="text-muted-sc" style="font-size:0.79rem;white-space:nowrap;">${formatTime(l.created_at)}</td>
              <td>${escapeHtml(l.username || "system")}</td>
              <td><code>${escapeHtml(l.action)}</code></td>
              <td>${escapeHtml(l.entity_type)} #${escapeHtml(l.entity_id || "—")}</td>
              <td><span class="sc-badge ${l.status === "success" ? "sc-badge-green" : "sc-badge-red"}">${escapeHtml(l.status)}</span></td>
            </tr>`).join("")
        : `<tr><td colspan="5" class="text-muted-sc text-center py-3">No audit events recorded yet.</td></tr>`;
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="5" class="text-orange py-3">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const initialTab = document.getElementById("adminRoot")?.getAttribute("data-initial-tab") || "overview";
    document.querySelectorAll("[data-admin-tab]").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.getAttribute("data-admin-tab"))));
    switchTab(initialTab);

    document.getElementById("adminBrowseBtn")?.addEventListener("click", loadTableBrowser);
    document.getElementById("adminUserFilterBtn")?.addEventListener("click", loadUsers);
    document.getElementById("openCreateLocBtn")?.addEventListener("click", () => openLocationModal(null));
    document.getElementById("openCreateUserBtn")?.addEventListener("click", () => {
      window.UFI.modal.open({
        title: "Create New User Account",
        confirmText: "Create User",
        bodyHtml: `
          <div class="mb-2"><label class="sc-label">Full Name</label><input class="sc-input" id="mFullName" required></div>
          <div class="mb-2"><label class="sc-label">Username</label><input class="sc-input" id="mUsername" required></div>
          <div class="mb-2"><label class="sc-label">Email</label><input class="sc-input" type="email" id="mEmail" required></div>
          <div class="mb-2"><label class="sc-label">Role</label><select class="sc-select" id="mRole"><option value="viewer">viewer</option><option value="operator">operator</option><option value="admin">admin</option></select></div>
          <div><label class="sc-label">Password (min 8 chars)</label><input class="sc-input" type="password" id="mPassword" minlength="8" required></div>
        `,
        onConfirm: async () => {
          try {
            await window.UFI.apiFetch("/api/v1/admin/users", {
              method: "POST",
              body: {
                full_name: document.getElementById("mFullName").value.trim(),
                username: document.getElementById("mUsername").value.trim(),
                email: document.getElementById("mEmail").value.trim(),
                role: document.getElementById("mRole").value,
                password: document.getElementById("mPassword").value,
              },
            });
            window.UFI.toast("User created.", "success");
            loadUsers(); loadStats(); loadLogs();
          } catch (err) { window.UFI.toast(err.message, "error"); return false; }
        },
      });
    });

    document.querySelectorAll("[data-export-report]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rtype = btn.getAttribute("data-export-report");
        const fmt = btn.getAttribute("data-format");
        const p = new URLSearchParams({ format: fmt });
        const loc = document.getElementById("repLocFilter")?.value;
        const start = document.getElementById("repStartFilter")?.value;
        const end = document.getElementById("repEndFilter")?.value;
        if (loc) p.set("location_id", loc);
        if (start) p.set("start", `${start}:00`);
        if (end) p.set("end", `${end}:00`);
        window.location.href = `/api/v1/admin/reports/${encodeURIComponent(rtype)}?${p.toString()}`;
        window.UFI.toast(`Generating ${rtype} ${fmt.toUpperCase()} report...`, "info");
      });
    });

    loadStats();
    loadOverview();
    loadUsers();
    loadLocations();
    loadOperations();
    loadConfig();
    loadLogs();
  });
})();
