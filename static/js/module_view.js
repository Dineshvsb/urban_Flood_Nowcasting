/* Generic live table renderer for /locations, /rainfall, /drainage, /predictions, /alerts, /weather, /admin/history. */
(function () {
  "use strict";

  async function loadModuleData() {
    const root = document.getElementById("moduleViewRoot");
    if (!root) return;
    const endpoint = root.getAttribute("data-endpoint");
    const moduleKey = root.getAttribute("data-module");
    const head = document.getElementById("moduleTableHead");
    const body = document.getElementById("moduleTableBody");
    const countEl = document.getElementById("moduleRecordCount");
    const { apiFetch, escapeHtml, badgeForRisk, formatTime } = window.UFI;

    body.innerHTML = `<tr><td colspan="6" class="py-4"><div class="skeleton"></div></td></tr>`;
    try {
      const res = await apiFetch(endpoint);
      const rows = Array.isArray(res.data) ? res.data : [];
      countEl.textContent = `${rows.length} record(s)`;

      const configs = {
        locations: {
          cols: ["Code", "Name", "District", "Capacity (L/s)", "Warn / Crit (cm)", "Status"],
          render: (r) => `
            <td><code>${escapeHtml(r.code)}</code></td>
            <td style="font-weight:600;">${escapeHtml(r.name)}</td>
            <td>${escapeHtml(r.district || "—")}</td>
            <td class="tabular-nums">${escapeHtml(r.drainage_capacity_lps)}</td>
            <td class="tabular-nums">${escapeHtml(r.warning_water_level_cm)} / ${escapeHtml(r.critical_water_level_cm)}</td>
            <td><span class="sc-badge ${r.is_active ? "sc-badge-green" : "sc-badge-muted"}">${r.is_active ? "active" : "inactive"}</span></td>`,
        },
        rainfall: {
          cols: ["Zone", "Rate (mm/h)", "1h (mm)", "3h (mm)", "Source", "Recorded"],
          render: (r) => `
            <td style="font-weight:600;">${escapeHtml(r.location_code)}</td>
            <td class="tabular-nums text-cyan">${escapeHtml(r.rainfall_mm_hr)}</td>
            <td class="tabular-nums">${escapeHtml(r.rainfall_1h_mm)}</td>
            <td class="tabular-nums">${escapeHtml(r.rainfall_3h_mm)}</td>
            <td><span class="sc-badge sc-badge-blue">${escapeHtml(r.source)}</span></td>
            <td class="text-muted-sc">${formatTime(r.recorded_at)}</td>`,
        },
        drainage: {
          cols: ["Zone", "Water (cm)", "Flow (L/s)", "Utilization", "Blockage", "Pump / Sensor"],
          render: (r) => `
            <td style="font-weight:600;">${escapeHtml(r.location_code)}</td>
            <td class="tabular-nums">${escapeHtml(r.water_level_cm)}</td>
            <td class="tabular-nums">${escapeHtml(r.flow_rate_lps)}</td>
            <td class="tabular-nums">${escapeHtml(r.capacity_utilization_pct)}%</td>
            <td class="tabular-nums">${escapeHtml(r.blockage_pct)}%</td>
            <td>${badgeForRisk(r.pump_status)} ${badgeForRisk(r.sensor_status)}</td>`,
        },
        predictions: {
          cols: ["Zone", "Horizon", "Coupling", "Depth (cm)", "Overflow Prob", "Risk"],
          render: (r) => `
            <td style="font-weight:600;">${escapeHtml(r.location_code)}</td>
            <td class="tabular-nums">${escapeHtml(r.horizon_minutes)} min</td>
            <td class="tabular-nums">${Number(r.coupling_score || 0).toFixed(3)}</td>
            <td class="tabular-nums">${escapeHtml(r.predicted_water_depth_cm)}</td>
            <td class="tabular-nums">${(Number(r.overflow_probability || 0) * 100).toFixed(1)}%</td>
            <td>${badgeForRisk(r.risk_level)}</td>`,
        },
        alerts: {
          cols: ["Severity", "Zone", "Title", "Status", "Triggered", "Actions"],
          render: (r) => `
            <td>${badgeForRisk(r.severity)}</td>
            <td><code>${escapeHtml(r.location_code)}</code></td>
            <td style="font-weight:600;">${escapeHtml(r.title)}</td>
            <td>${badgeForRisk(r.status)}</td>
            <td class="text-muted-sc">${formatTime(r.triggered_at)}</td>
            <td>
              ${r.status === "active" ? `<button class="btn-outline-sc" style="padding:0.25rem 0.6rem;font-size:0.75rem;" data-ack-alert="${r.id}">Ack</button>` : ""}
              ${(r.status === "active" || r.status === "acknowledged") ? `<button class="btn-outline-sc" style="padding:0.25rem 0.6rem;font-size:0.75rem;" data-res-alert="${r.id}">Resolve</button>` : "—"}
            </td>`,
        },
        weather: {
          cols: ["Zone", "Temp (°C)", "Humidity", "Pressure (hPa)", "Wind (km/h)", "Condition"],
          render: (r) => `
            <td style="font-weight:600;">${escapeHtml(r.location_code)}</td>
            <td class="tabular-nums">${escapeHtml(r.temperature_c ?? "—")}</td>
            <td class="tabular-nums">${escapeHtml(r.humidity_pct ?? "—")}%</td>
            <td class="tabular-nums">${escapeHtml(r.pressure_hpa ?? "—")}</td>
            <td class="tabular-nums">${escapeHtml(r.wind_speed_kmh ?? "—")}</td>
            <td>${escapeHtml(r.condition_text || "—")}</td>`,
        },
        history: {
          cols: ["Date", "Zone", "Severity", "Peak Rain (mm/h)", "Max Depth (cm)", "Duration (min)"],
          render: (r) => `
            <td class="tabular-nums">${escapeHtml(r.event_date)}</td>
            <td style="font-weight:600;">${escapeHtml(r.location_code)}</td>
            <td>${badgeForRisk(r.severity)}</td>
            <td class="tabular-nums">${escapeHtml(r.peak_rainfall_mm_hr)}</td>
            <td class="tabular-nums">${escapeHtml(r.peak_water_depth_cm)}</td>
            <td class="tabular-nums">${escapeHtml(r.duration_minutes)}</td>`,
        },
      };

      const cfg = configs[moduleKey] || configs.locations;
      head.innerHTML = `<tr>${cfg.cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr>`;
      body.innerHTML = rows.length
        ? rows.map((r) => `<tr>${cfg.render(r)}</tr>`).join("")
        : `<tr><td colspan="${cfg.cols.length}" class="text-muted-sc text-center py-4">No records found for this module yet.</td></tr>`;

      body.querySelectorAll("[data-ack-alert]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-ack-alert")}/acknowledge`, { method: "PATCH" });
            window.UFI.toast("Alert acknowledged.", "success");
            loadModuleData();
            window.UFI.loadNotifications();
          } catch (err) {
            window.UFI.toast(err.message, "error");
          }
        });
      });
      body.querySelectorAll("[data-res-alert]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-res-alert")}/resolve`, {
              method: "PATCH",
              body: { resolution_note: "Resolved from Alert Center." },
            });
            window.UFI.toast("Alert resolved.", "success");
            loadModuleData();
            window.UFI.loadNotifications();
          } catch (err) {
            window.UFI.toast(err.message, "error");
          }
        });
      });
    } catch (err) {
      countEl.textContent = "Offline";
      head.innerHTML = `<tr><th>Status</th></tr>`;
      body.innerHTML = `<tr><td class="text-orange py-4"><i class="bi bi-database-exclamation"></i> ${escapeHtml(err.message)} — configure .env to connect MySQL 8.0.</td></tr>`;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("moduleRefreshBtn")?.addEventListener("click", loadModuleData);
    loadModuleData();
  });
})();
