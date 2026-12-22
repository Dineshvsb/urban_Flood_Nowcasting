/* Phase 5 Drainage Monitoring UI: SVG water-level gauges, flow indicators, condition cards, CRUD, charts, CSV. */
(function () {
  "use strict";

  const state = { page: 1, perPage: 15, sortBy: "recorded_at", sortDir: "desc", locations: [], records: [] };
  const charts = { history: null, compare: null };

  const COND_COLOR = {
    normal: "#22C55E",
    warning: "#F59E0B",
    critical: "#EF4444",
    blocked: "#DC2626",
  };

  function role() {
    return document.getElementById("drainageRoot")?.getAttribute("data-user-role") || "viewer";
  }

  function conditionBadge(cond) {
    const c = String(cond || "normal").toLowerCase();
    const cls = c === "blocked" ? "sc-badge-blocked" : c === "critical" ? "sc-badge-red" : c === "warning" ? "sc-badge-orange" : "sc-badge-green";
    return `<span class="sc-badge ${cls}">${window.UFI.escapeHtml(c)}</span>`;
  }

  function gaugeSvg(value, maxVal, color) {
    const pct = Math.max(0, Math.min(1, maxVal > 0 ? value / maxVal : 0));
    const arcLen = 188.5;
    const dashOffset = (arcLen * (1 - pct)).toFixed(1);
    return `
      <div class="gauge-svg-wrap">
        <svg viewBox="0 0 150 86" width="150" height="86" aria-hidden="true">
          <path d="M 15 76 A 60 60 0 0 1 135 76" fill="none" stroke="rgba(148,163,184,0.18)" stroke-width="12" stroke-linecap="round"/>
          <path d="M 15 76 A 60 60 0 0 1 135 76" fill="none" stroke="${color}" stroke-width="12" stroke-linecap="round"
                stroke-dasharray="${arcLen}" stroke-dashoffset="${dashOffset}"/>
        </svg>
        <div class="gauge-center-value" style="color:${color};">${Number(value).toFixed(1)} cm</div>
      </div>
    `;
  }

  function queryParams(includePaging = true) {
    const p = new URLSearchParams();
    const q = document.getElementById("drainSearch")?.value.trim();
    const loc = document.getElementById("drainLocFilter")?.value;
    const cond = document.getElementById("drainCondFilter")?.value;
    const block = document.getElementById("drainBlockFilter")?.value;
    const start = document.getElementById("drainStartFilter")?.value;
    const end = document.getElementById("drainEndFilter")?.value;
    if (q) p.set("q", q);
    if (loc) p.set("location_id", loc);
    if (cond) p.set("condition", cond);
    if (block) p.set("blockage_status", block);
    if (start) p.set("start", `${start}:00`);
    if (end) p.set("end", `${end}:00`);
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
      state.locations = res.data || [];
      const sel = document.getElementById("drainLocFilter");
      const prev = sel.value;
      sel.innerHTML = `<option value="">All Zones</option>` + state.locations.map(
        (l) => `<option value="${l.id}">${window.UFI.escapeHtml(l.code)} — ${window.UFI.escapeHtml(l.name)}</option>`
      ).join("");
      sel.value = prev;
    } catch (_) {
      state.locations = [];
    }
  }

  function openDrainageModal(existing = null) {
    const opts = state.locations.map((l) =>
      `<option value="${l.id}" ${existing && existing.location_id === l.id ? "selected" : ""}>${window.UFI.escapeHtml(l.code)} — ${window.UFI.escapeHtml(l.name)}</option>`
    ).join("");
    const dtVal = existing && existing.recorded_at ? String(existing.recorded_at).slice(0, 16) : new Date().toISOString().slice(0, 16);
    window.UFI.modal.open({
      title: existing ? `Edit Drainage Record #${existing.id}` : "Add Drainage Measurement",
      bodyHtml: `
        <div class="mb-3"><label class="sc-label">Location</label><select class="sc-select" id="dmLoc">${opts}</select></div>
        <div class="grid-2" style="gap:0.75rem;">
          <div class="mb-3"><label class="sc-label">Water Level (cm)</label><input type="number" step="0.1" min="0" class="sc-input" id="dmLevel" value="${existing ? existing.water_level_cm : ""}" required></div>
          <div class="mb-3"><label class="sc-label">Flow Rate (L/s)</label><input type="number" step="0.1" min="0" class="sc-input" id="dmFlow" value="${existing ? existing.flow_rate_lps : ""}" required></div>
          <div class="mb-3"><label class="sc-label">Blockage %</label><input type="number" step="0.5" min="0" max="100" class="sc-input" id="dmBlockPct" value="${existing ? existing.blockage_pct : 0}"></div>
          <div class="mb-3"><label class="sc-label">Blockage Status</label>
            <select class="sc-select" id="dmBlockStatus">
              ${["clear", "partial", "blocked"].map((s) => `<option value="${s}" ${existing && existing.blockage_status === s ? "selected" : ""}>${s}</option>`).join("")}
            </select>
          </div>
          <div class="mb-3"><label class="sc-label">Pump Status</label>
            <select class="sc-select" id="dmPump">
              ${["auto", "active", "off", "fault", "maintenance"].map((s) => `<option value="${s}" ${existing && existing.pump_status === s ? "selected" : ""}>${s}</option>`).join("")}
            </select>
          </div>
          <div class="mb-3"><label class="sc-label">Sensor Status</label>
            <select class="sc-select" id="dmSensor">
              ${["online", "degraded", "offline", "maintenance"].map((s) => `<option value="${s}" ${existing && existing.sensor_status === s ? "selected" : ""}>${s}</option>`).join("")}
            </select>
          </div>
        </div>
        <div class="mb-3"><label class="sc-label">Recorded At (UTC)</label><input type="datetime-local" class="sc-input" id="dmTime" value="${dtVal}"></div>
        <div><label class="sc-label">Remarks</label><textarea class="sc-textarea" id="dmRemarks" rows="2">${existing && existing.remarks ? window.UFI.escapeHtml(existing.remarks) : ""}</textarea></div>
      `,
      confirmText: existing ? "Save Changes" : "Save Measurement",
      onConfirm: async () => {
        const lvl = document.getElementById("dmLevel").value;
        const flow = document.getElementById("dmFlow").value;
        if (lvl === "" || Number(lvl) < 0 || flow === "" || Number(flow) < 0) {
          window.UFI.toast("Water level and flow rate must be non-negative numbers.", "error");
          return false;
        }
        const payload = {
          location_id: Number(document.getElementById("dmLoc").value),
          water_level_cm: Number(lvl),
          flow_rate_lps: Number(flow),
          blockage_pct: Number(document.getElementById("dmBlockPct").value || 0),
          blockage_status: document.getElementById("dmBlockStatus").value,
          pump_status: document.getElementById("dmPump").value,
          sensor_status: document.getElementById("dmSensor").value,
          remarks: document.getElementById("dmRemarks").value.trim() || null,
          recorded_at: document.getElementById("dmTime").value ? `${document.getElementById("dmTime").value}:00` : null,
        };
        try {
          const url = existing ? `/api/v1/drainage/${existing.id}` : "/api/v1/drainage";
          await window.UFI.apiFetch(url, { method: existing ? "PUT" : "POST", body: payload });
          window.UFI.toast(existing ? "Drainage record updated." : "Drainage measurement saved.", "success");
          await refresh();
        } catch (err) {
          window.UFI.toast(err.message, "error");
          return false;
        }
      },
    });
  }

  function renderGauges(locations) {
    const grid = document.getElementById("drainGaugesGrid");
    const { escapeHtml } = window.UFI;
    if (!locations || !locations.length) {
      grid.innerHTML = `<div class="text-muted-sc py-4">No drainage readings recorded yet.</div>`;
      return;
    }
    grid.innerHTML = locations.map((d) => {
      const cond = String(d.condition || "normal").toLowerCase();
      const color = COND_COLOR[cond] || "#22C7D9";
      const util = Math.max(0, Math.min(100, Number(d.capacity_utilization_pct || 0)));
      const maxLevel = Math.max(Number(d.critical_water_level_cm || 60) * 1.25, Number(d.water_level_cm || 0) * 1.1, 10);
      return `
        <div class="drain-card cond-${cond}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;">
            <div>
              <div style="font-weight:700;">${escapeHtml(d.location_code)}</div>
              <div class="text-muted-sc" style="font-size:0.74rem;">${escapeHtml(d.location_name)}</div>
            </div>
            ${conditionBadge(cond)}
          </div>
          ${gaugeSvg(Number(d.water_level_cm || 0), maxLevel, color)}
          <div style="display:flex;justify-content:space-between;font-size:0.76rem;" class="text-muted-sc">
            <span>Flow: <strong style="color:#F8FAFC;">${Number(d.flow_rate_lps || 0).toFixed(0)} L/s</strong></span>
            <span>Load: <strong style="color:${color};">${util.toFixed(0)}%</strong></span>
          </div>
          <div class="flow-meter"><div class="flow-meter-fill" style="width:${util}%;background:${color};"></div></div>
          <div style="display:flex;justify-content:space-between;font-size:0.73rem;margin-top:0.6rem;" class="text-muted-sc">
            <span>Blockage: <strong>${Number(d.blockage_pct || 0).toFixed(0)}% (${escapeHtml(d.blockage_status || "clear")})</strong></span>
            <span>Pump: <strong>${escapeHtml(d.pump_status)}</strong></span>
          </div>
        </div>
      `;
    }).join("");
  }

  function renderCharts(cd) {
    if (typeof window.Chart !== "function") return;
    const h = cd.history || [];
    document.getElementById("drainHistoryEmpty")?.classList.toggle("visible", h.length === 0);
    const hLabels = h.map((x) => String(x.label).slice(5, 16));
    if (!charts.history) {
      charts.history = new window.Chart(document.getElementById("drainHistoryChart"), {
        type: "line",
        data: {
          labels: hLabels,
          datasets: [
            { label: "Water Level (cm)", data: h.map((x) => Number(x.avg_water_level_cm || 0)), borderColor: "#3B82F6", backgroundColor: "rgba(59,130,246,0.16)", fill: true, yAxisID: "y" },
            { label: "Flow Rate (L/s)", data: h.map((x) => Number(x.avg_flow_rate_lps || 0)), borderColor: "#22C7D9", yAxisID: "y1" },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { position: "bottom" } },
          scales: {
            y: { beginAtZero: true, position: "left", title: { display: true, text: "cm" } },
            y1: { beginAtZero: true, position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "L/s" } },
          },
        },
      });
    } else {
      charts.history.data.labels = hLabels;
      charts.history.data.datasets[0].data = h.map((x) => Number(x.avg_water_level_cm || 0));
      charts.history.data.datasets[1].data = h.map((x) => Number(x.avg_flow_rate_lps || 0));
      charts.history.update("active");
    }

    const comp = cd.location_comparison || [];
    document.getElementById("drainCompareEmpty")?.classList.toggle("visible", comp.length === 0);
    if (!charts.compare) {
      charts.compare = new window.Chart(document.getElementById("drainCompareChart"), {
        type: "bar",
        data: {
          labels: comp.map((x) => x.location_code),
          datasets: [{
            label: "Capacity Utilization (%)",
            data: comp.map((x) => Number(x.capacity_utilization_pct || 0)),
            backgroundColor: comp.map((x) => COND_COLOR[x.condition] || "#22C7D9"),
            borderRadius: 6,
          }],
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true, suggestedMax: 100, title: { display: true, text: "%" } } } },
      });
    } else {
      charts.compare.data.labels = comp.map((x) => x.location_code);
      charts.compare.data.datasets[0].data = comp.map((x) => Number(x.capacity_utilization_pct || 0));
      charts.compare.data.datasets[0].backgroundColor = comp.map((x) => COND_COLOR[x.condition] || "#22C7D9");
      charts.compare.update("active");
    }
  }

  async function refresh() {
    const { apiFetch, escapeHtml, formatTime, toast } = window.UFI;
    const tbody = document.getElementById("drainTableBody");
    const canEdit = ["admin", "operator"].includes(role());
    const canDelete = role() === "admin";
    try {
      const [listRes, chartRes] = await Promise.all([
        apiFetch(`/api/v1/drainage?${queryParams(true)}`),
        apiFetch(`/api/v1/drainage/charts?${queryParams(false)}`),
      ]);
      const cd = chartRes.data || {};
      const counts = cd.condition_counts || {};
      document.getElementById("condNormalCount").textContent = counts.normal ?? 0;
      document.getElementById("condWarningCount").textContent = counts.warning ?? 0;
      document.getElementById("condCriticalCount").textContent = counts.critical ?? 0;
      document.getElementById("condBlockedCount").textContent = counts.blocked ?? 0;

      const t = cd.thresholds || {};
      document.getElementById("drainThresholdText").textContent =
        `Thresholds: Warn ${t.warning_utilization_pct ?? 65}% · Crit ${t.critical_utilization_pct ?? 85}% · Blocked ≥${t.blocked_pct ?? 70}% blockage`;

      renderGauges(cd.location_comparison || []);
      renderCharts(cd);

      const rows = listRes.data || [];
      state.records = rows;
      const pag = (listRes.meta && listRes.meta.pagination) || { page: 1, total_pages: 1, total: rows.length };
      document.getElementById("drainTotalBadge").textContent = `${pag.total} record(s)`;
      document.getElementById("drainPageInfo").textContent = `Page ${pag.page} of ${Math.max(1, pag.total_pages)}`;
      document.getElementById("drainPrevBtn").disabled = !pag.has_prev;
      document.getElementById("drainNextBtn").disabled = !pag.has_next;

      tbody.innerHTML = rows.length
        ? rows.map((r) => `
            <tr>
              <td class="text-muted-sc" style="white-space:nowrap;">${formatTime(r.recorded_at)}</td>
              <td><strong>${escapeHtml(r.location_code)}</strong></td>
              <td class="tabular-nums">${Number(r.water_level_cm).toFixed(1)}</td>
              <td class="tabular-nums">${Number(r.flow_rate_lps).toFixed(0)}</td>
              <td class="tabular-nums">${Number(r.capacity_utilization_pct).toFixed(0)}%</td>
              <td class="tabular-nums">${Number(r.blockage_pct).toFixed(0)}% (${escapeHtml(r.blockage_status || "clear")})</td>
              <td>${conditionBadge(r.condition)}</td>
              <td style="white-space:nowrap;">
                ${canEdit ? `<button class="btn-outline-sc" style="padding:0.25rem 0.55rem;font-size:0.75rem;" data-edit-drain="${r.id}">Edit</button>` : "—"}
                ${canDelete ? `<button class="btn-danger-sc" style="padding:0.25rem 0.55rem;font-size:0.75rem;" data-del-drain="${r.id}">Del</button>` : ""}
              </td>
            </tr>`).join("")
        : `<tr><td colspan="8" class="text-muted-sc text-center py-4">No drainage measurements match the selected filters.</td></tr>`;

      tbody.querySelectorAll("[data-edit-drain]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rec = state.records.find((x) => String(x.id) === btn.getAttribute("data-edit-drain"));
          if (rec) openDrainageModal(rec);
        });
      });
      tbody.querySelectorAll("[data-del-drain]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-del-drain");
          window.UFI.modal.open({
            title: `Delete Drainage Record #${id}?`,
            bodyHtml: `<p class="text-muted-sc">This permanently removes measurement #${escapeHtml(id)} from <code>drainage_data</code> and writes an audit log entry.</p>`,
            confirmText: "Delete",
            confirmClass: "btn-danger-sc",
            onConfirm: async () => {
              try {
                await apiFetch(`/api/v1/drainage/${id}`, { method: "DELETE" });
                toast("Drainage record deleted.", "success");
                refresh();
              } catch (err) {
                toast(err.message, "error");
                return false;
              }
            },
          });
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="8" class="text-orange py-4"><i class="bi bi-database-exclamation"></i> ${escapeHtml(err.message)}</td></tr>`;
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await loadLocations();
    document.getElementById("drainAddBtn")?.addEventListener("click", () => openDrainageModal(null));
    document.getElementById("drainRefreshBtn")?.addEventListener("click", refresh);
    document.getElementById("drainApplyBtn")?.addEventListener("click", () => { state.page = 1; refresh(); });
    document.getElementById("drainClearBtn")?.addEventListener("click", () => {
      ["drainSearch", "drainLocFilter", "drainCondFilter", "drainBlockFilter", "drainStartFilter", "drainEndFilter"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = "";
      });
      state.page = 1;
      refresh();
    });
    document.getElementById("drainExportBtn")?.addEventListener("click", () => {
      window.location.href = `/api/v1/drainage/export?${queryParams(false)}`;
    });
    document.getElementById("drainPrevBtn")?.addEventListener("click", () => { if (state.page > 1) { state.page -= 1; refresh(); } });
    document.getElementById("drainNextBtn")?.addEventListener("click", () => { state.page += 1; refresh(); });
    document.querySelectorAll("#drainageRoot th.sortable").forEach((th) => {
      th.addEventListener("click", () => {
        const col = th.getAttribute("data-sort");
        if (state.sortBy === col) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        else { state.sortBy = col; state.sortDir = "desc"; }
        refresh();
      });
    });
    refresh();
  });
})();
