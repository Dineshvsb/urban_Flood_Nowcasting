/* Phase 4 Interactive Flood Monitoring Dashboard.
   Uses GET /api/dashboard, GET /api/chart-data, and GET /api/dashboard/export.
   Zero hardcoded chart values: empty DB renders clean empty states. */
(function () {
  "use strict";

  const AUTO_REFRESH_SECONDS = 30;
  const state = {
    locationId: "",
    hours: 24,
    start: "",
    end: "",
    autoRefresh: true,
    countdown: AUTO_REFRESH_SECONDS,
    loading: false,
    locationIdsByBar: [],
    timerId: null,
  };

  const charts = {
    rain: null,
    risk: null,
    drainage: null,
    prob: null,
  };

  const RISK_COLORS = {
    critical: "#EF4444",
    high: "#F59E0B",
    moderate: "#3B82F6",
    low: "#22C55E",
    unknown: "#64748B",
  };

  function buildFilterParams() {
    const params = new URLSearchParams();
    if (state.locationId) params.set("location_id", state.locationId);
    if (state.start) {
      params.set("start", state.start);
    }
    if (state.end) {
      params.set("end", state.end);
    }
    if (!state.start && !state.end) {
      params.set("hours", String(state.hours));
    }
    return params.toString();
  }

  function chartLibAvailable() {
    return typeof window.Chart === "function";
  }

  function shortLabel(bucketHour) {
    if (!bucketHour) return "";
    const parts = String(bucketHour).split(" ");
    if (parts.length === 2) return `${parts[0].slice(5)} ${parts[1].slice(0, 5)}`;
    return String(bucketHour);
  }

  function toggleEmpty(emptyId, isEmpty, message) {
    const el = document.getElementById(emptyId);
    if (!el) return;
    el.classList.toggle("visible", isEmpty);
    if (message) {
      const msgDiv = el.querySelector("div");
      if (msgDiv) msgDiv.textContent = message;
    }
  }

  function highlightSection(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("highlight-pulse");
    setTimeout(() => el.classList.remove("highlight-pulse"), 1600);
  }

  function applyChartDefaults() {
    if (!chartLibAvailable()) return;
    window.Chart.defaults.color = "#94A3B8";
    window.Chart.defaults.font.family = '"Inter", "Poppins", sans-serif';
    window.Chart.defaults.borderColor = "rgba(148, 163, 184, 0.12)";
  }

  function commonTooltip() {
    return {
      backgroundColor: "#0D1626",
      titleColor: "#F8FAFC",
      bodyColor: "#CBD5E1",
      borderColor: "rgba(34, 199, 217, 0.4)",
      borderWidth: 1,
      padding: 10,
      cornerRadius: 8,
    };
  }

  function updateRainChart(rows) {
    const hasRows = Array.isArray(rows) && rows.length > 0;
    if (!chartLibAvailable()) {
      toggleEmpty("rainChartEmpty", true, "Chart.js failed to load (offline mode).");
      return;
    }
    toggleEmpty("rainChartEmpty", !hasRows, "No rainfall records found for the selected location and date range.");
    const labels = hasRows ? rows.map((r) => shortLabel(r.bucket_hour)) : [];
    const avgVals = hasRows ? rows.map((r) => Number(r.avg_rainfall_mm_hr || 0)) : [];
    const maxVals = hasRows ? rows.map((r) => Number(r.max_rainfall_mm_hr || 0)) : [];

    if (!charts.rain) {
      const ctx = document.getElementById("rainfallHistoryChart");
      charts.rain = new window.Chart(ctx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "Avg Rainfall (mm/h)",
              data: avgVals,
              borderColor: "#22C7D9",
              backgroundColor: "rgba(34, 199, 217, 0.14)",
              fill: true,
              tension: 0.32,
              pointRadius: 3,
              pointHoverRadius: 6,
            },
            {
              label: "Peak Rainfall (mm/h)",
              data: maxVals,
              borderColor: "#3B82F6",
              backgroundColor: "transparent",
              borderDash: [5, 4],
              tension: 0.32,
              pointRadius: 2.5,
              pointHoverRadius: 5,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: { legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } }, tooltip: commonTooltip() },
          scales: { y: { beginAtZero: true, title: { display: true, text: "mm/h" } } },
        },
      });
    } else {
      charts.rain.data.labels = labels;
      charts.rain.data.datasets[0].data = avgVals;
      charts.rain.data.datasets[1].data = maxVals;
      charts.rain.update("active");
    }
  }

  function updateRiskChart(dist) {
    const counts = [
      Number((dist && dist.critical) || 0),
      Number((dist && dist.high) || 0),
      Number((dist && dist.moderate) || 0),
      Number((dist && dist.low) || 0),
    ];
    const total = counts.reduce((a, b) => a + b, 0);
    document.getElementById("riskChartTotal").textContent = `${total} zone${total === 1 ? "" : "s"}`;

    if (!chartLibAvailable()) {
      toggleEmpty("riskChartEmpty", true, "Chart.js failed to load (offline mode).");
      return;
    }
    toggleEmpty("riskChartEmpty", total === 0, "No flood predictions stored yet. Run a nowcast to populate risk distribution.");

    if (!charts.risk) {
      const ctx = document.getElementById("floodRiskChart");
      charts.risk = new window.Chart(ctx, {
        type: "doughnut",
        data: {
          labels: ["Critical", "High", "Moderate", "Low"],
          datasets: [{
            data: counts,
            backgroundColor: [RISK_COLORS.critical, RISK_COLORS.high, RISK_COLORS.moderate, RISK_COLORS.low],
            borderColor: "#1C3047",
            borderWidth: 2,
            hoverOffset: 8,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "62%",
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } },
            tooltip: commonTooltip(),
          },
        },
      });
    } else {
      charts.risk.data.datasets[0].data = counts;
      charts.risk.update("active");
    }
  }

  function updateDrainageChart(rows) {
    const hasRows = Array.isArray(rows) && rows.length > 0;
    if (!chartLibAvailable()) {
      toggleEmpty("drainageChartEmpty", true, "Chart.js failed to load (offline mode).");
      return;
    }
    toggleEmpty("drainageChartEmpty", !hasRows, "No drainage water-level readings in the selected range.");

    const labels = hasRows ? rows.map((r) => shortLabel(r.bucket_hour)) : [];
    const avgDepth = hasRows ? rows.map((r) => Number(r.avg_water_level_cm || 0)) : [];
    const avgUtil = hasRows ? rows.map((r) => Number(r.avg_utilization_pct || 0)) : [];

    if (!charts.drainage) {
      const ctx = document.getElementById("drainageLevelChart");
      charts.drainage = new window.Chart(ctx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "Water Level (cm)",
              data: avgDepth,
              borderColor: "#3B82F6",
              backgroundColor: "rgba(59, 130, 246, 0.16)",
              fill: true,
              tension: 0.3,
              yAxisID: "y",
            },
            {
              label: "Capacity Utilization (%)",
              data: avgUtil,
              borderColor: "#F59E0B",
              backgroundColor: "transparent",
              tension: 0.3,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: { legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } }, tooltip: commonTooltip() },
          scales: {
            y: { beginAtZero: true, position: "left", title: { display: true, text: "cm" } },
            y1: { beginAtZero: true, suggestedMax: 100, position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "%" } },
          },
        },
      });
    } else {
      charts.drainage.data.labels = labels;
      charts.drainage.data.datasets[0].data = avgDepth;
      charts.drainage.data.datasets[1].data = avgUtil;
      charts.drainage.update("active");
    }
  }

  function updateProbabilityChart(rows) {
    const valid = Array.isArray(rows) ? rows.filter((r) => r.has_prediction !== false) : [];
    if (!chartLibAvailable()) {
      toggleEmpty("probChartEmpty", true, "Chart.js failed to load (offline mode).");
      return;
    }
    toggleEmpty("probChartEmpty", valid.length === 0, "No location prediction probabilities available yet.");

    state.locationIdsByBar = valid.map((r) => String(r.location_id));
    const labels = valid.map((r) => r.code);
    const values = valid.map((r) => Number((Number(r.overflow_probability || 0) * 100).toFixed(1)));
    const colors = valid.map((r) => RISK_COLORS[String(r.risk_level || "unknown").toLowerCase()] || RISK_COLORS.unknown);

    if (!charts.prob) {
      const ctx = document.getElementById("locationProbChart");
      charts.prob = new window.Chart(ctx, {
        type: "bar",
        data: {
          labels,
          datasets: [{
            label: "Overflow Probability (%)",
            data: values,
            backgroundColor: colors,
            borderRadius: 6,
            maxBarThickness: 48,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          onClick: (_evt, elements) => {
            if (!elements.length) return;
            const clickedId = state.locationIdsByBar[elements[0].index];
            if (!clickedId) return;
            state.locationId = state.locationId === clickedId ? "" : clickedId;
            const sel = document.getElementById("dashLocationFilter");
            if (sel) sel.value = state.locationId;
            refreshAll(false);
          },
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12 } },
            tooltip: Object.assign(commonTooltip(), {
              callbacks: {
                label: (ctxItem) => ` ${ctxItem.parsed.y}% overflow chance (click to filter)`,
              },
            }),
          },
          scales: { y: { beginAtZero: true, max: 100, title: { display: true, text: "%" } } },
        },
      });
    } else {
      charts.prob.data.labels = labels;
      charts.prob.data.datasets[0].data = values;
      charts.prob.data.datasets[0].backgroundColor = colors;
      charts.prob.update("active");
    }
  }

  function syncLocationDropdown(locations) {
    const sel = document.getElementById("dashLocationFilter");
    if (!sel) return;
    const prevValue = state.locationId || sel.value;
    const optionsHtml = [`<option value="">All Active Zones</option>`]
      .concat((locations || []).map((loc) => `<option value="${loc.id}">${window.UFI.escapeHtml(loc.code)} — ${window.UFI.escapeHtml(loc.name)}</option>`))
      .join("");
    sel.innerHTML = optionsHtml;
    sel.value = prevValue; // Preserve active selection across auto-refresh ticks.
  }

  function updateKpis(kpis) {
    document.getElementById("kpiRainfall").textContent = kpis.has_rainfall_data
      ? `${Number(kpis.current_rainfall_mm_hr || 0).toFixed(1)} mm/h`
      : "—";
    document.getElementById("kpiRainfallSub").textContent = kpis.has_rainfall_data
      ? `Peak ${Number(kpis.peak_rainfall_mm_hr || 0).toFixed(1)} mm/h`
      : "No rainfall readings yet";

    document.getElementById("kpiDrainage").textContent = kpis.has_drainage_data
      ? `${Number(kpis.drainage_water_level_cm || 0).toFixed(1)} cm`
      : "—";
    document.getElementById("kpiDrainageSub").textContent = kpis.has_drainage_data
      ? `Avg utilization ${Number(kpis.drainage_utilization_pct || 0).toFixed(1)}%`
      : "No drainage readings yet";

    document.getElementById("kpiProbability").textContent = kpis.has_prediction_data
      ? `${(Number(kpis.flood_probability || 0) * 100).toFixed(1)}%`
      : "—";
    document.getElementById("kpiProbabilitySub").textContent = kpis.has_prediction_data
      ? "Peak predicted overflow probability"
      : "Run nowcast to score zones";

    const risk = String(kpis.flood_risk_level || "unknown").toLowerCase();
    const riskColor = RISK_COLORS[risk] || RISK_COLORS.unknown;
    document.getElementById("kpiRiskLevel").textContent = risk === "unknown" ? "NO DATA" : risk.toUpperCase();
    document.getElementById("kpiRiskLevel").style.color = riskColor;
    document.getElementById("kpiRiskCard").style.setProperty("--kpi-accent", riskColor);
    const riskIcon = document.getElementById("kpiRiskIcon");
    riskIcon.style.color = riskColor;
    riskIcon.style.background = `${riskColor}24`;

    document.getElementById("kpiLocations").textContent = String(kpis.monitoring_locations ?? 0);
    document.getElementById("kpiAlerts").textContent = String(kpis.unresolved_alerts ?? 0);
    document.getElementById("kpiAlertsSub").textContent = `${kpis.emergency_alerts ?? 0} emergency · ${kpis.warning_alerts ?? 0} warning`;
  }

  function renderZonesTable(zones) {
    const tbody = document.getElementById("dashZonesBody");
    const { escapeHtml, badgeForRisk } = window.UFI;
    if (!zones || !zones.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="text-muted-sc text-center py-4">No active monitoring zones found.</td></tr>`;
      return;
    }
    tbody.innerHTML = zones.map((z) => {
      const selected = state.locationId && String(z.id) === state.locationId ? "selected" : "";
      return `
        <tr class="zone-row-clickable ${selected}" data-select-zone="${z.id}">
          <td><div style="font-weight:600;">${escapeHtml(z.name)}</div><div class="text-muted-sc" style="font-size:0.75rem;">${escapeHtml(z.code)}</div></td>
          <td class="tabular-nums">${z.rainfall_mm_hr != null ? `${Number(z.rainfall_mm_hr).toFixed(1)} mm/h` : "—"}</td>
          <td class="tabular-nums">${z.water_level_cm != null ? `${Number(z.water_level_cm).toFixed(1)} cm` : "—"}</td>
          <td class="tabular-nums">${z.capacity_utilization_pct != null ? `${Number(z.capacity_utilization_pct).toFixed(0)}%` : "—"}</td>
          <td>${badgeForRisk(z.risk_level || "unknown")}</td>
          <td class="tabular-nums">${z.overflow_probability != null ? `${(Number(z.overflow_probability) * 100).toFixed(1)}%` : "—"}</td>
        </tr>`;
    }).join("");

    tbody.querySelectorAll("[data-select-zone]").forEach((row) => {
      row.addEventListener("click", () => {
        const zid = row.getAttribute("data-select-zone");
        state.locationId = state.locationId === zid ? "" : zid;
        const sel = document.getElementById("dashLocationFilter");
        if (sel) sel.value = state.locationId;
        refreshAll(false);
      });
    });
  }

  function renderAlerts(alerts) {
    const wrap = document.getElementById("dashAlertsList");
    const { escapeHtml, badgeForRisk, formatTime, apiFetch, toast, loadNotifications } = window.UFI;
    const role = document.getElementById("interactiveDashboardRoot")?.getAttribute("data-user-role") || "viewer";
    const canAct = role === "admin" || role === "operator";
    if (!alerts || !alerts.length) {
      wrap.innerHTML = `<div class="text-muted-sc text-center py-4"><i class="bi bi-shield-check text-green" style="font-size:1.5rem;"></i><div class="mt-2">No unresolved alerts for current filter.</div></div>`;
      return;
    }
    wrap.innerHTML = alerts.map((a) => `
      <div class="sc-card" style="padding:0.85rem;margin-bottom:0.65rem;background:var(--bg-input);">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
          <div style="display:flex;gap:0.35rem;align-items:center;">${badgeForRisk(a.severity)} ${badgeForRisk(a.status)}</div>
          <span class="text-muted-sc" style="font-size:0.72rem;">${formatTime(a.triggered_at)}</span>
        </div>
        <div style="font-weight:600;margin-top:0.35rem;font-size:0.88rem;">${escapeHtml(a.title)}</div>
        <div class="text-muted-sc" style="font-size:0.79rem;margin-top:0.15rem;">${escapeHtml(a.message)}</div>
        ${canAct ? `
          <div style="display:flex;gap:0.45rem;margin-top:0.55rem;">
            ${a.status === "active" ? `<button type="button" class="btn-outline-sc" style="padding:0.22rem 0.6rem;font-size:0.74rem;" data-dash-ack="${a.id}">Acknowledge</button>` : ""}
            <button type="button" class="btn-outline-sc" style="padding:0.22rem 0.6rem;font-size:0.74rem;" data-dash-res="${a.id}">Resolve</button>
          </div>` : ""}
      </div>
    `).join("");

    wrap.querySelectorAll("[data-dash-ack]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-dash-ack")}/acknowledge`, { method: "PATCH" });
          toast("Alert acknowledged.", "success");
          await refreshAll(true);
          loadNotifications();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
    wrap.querySelectorAll("[data-dash-res]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/alerts/${btn.getAttribute("data-dash-res")}/resolve`, {
            method: "PATCH",
            body: { resolution_note: "Resolved from Interactive Dashboard." },
          });
          toast("Alert resolved.", "success");
          await refreshAll(true);
          loadNotifications();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  function renderActivity(items) {
    const wrap = document.getElementById("dashActivityList");
    const { escapeHtml, formatTime } = window.UFI;
    if (!items || !items.length) {
      wrap.innerHTML = `<div class="text-muted-sc text-center py-3">No recent operational events recorded yet.</div>`;
      return;
    }
    wrap.innerHTML = items.map((ev) => `
      <div class="activity-item">
        <span class="activity-dot ${ev.status === "failure" ? "failure" : ""}"></span>
        <div style="flex:1;min-width:0;">
          <div><strong>${escapeHtml(ev.action)}</strong> <span class="text-muted-sc">on ${escapeHtml(ev.entity_type)} #${escapeHtml(ev.entity_id || "—")}</span></div>
          <div class="text-muted-sc" style="font-size:0.75rem;">by ${escapeHtml(ev.actor || "system")} · ${formatTime(ev.created_at)}</div>
        </div>
        <span class="sc-badge ${ev.status === "success" ? "sc-badge-green" : "sc-badge-red"}">${escapeHtml(ev.status)}</span>
      </div>
    `).join("");
  }

  async function refreshAll(isAuto = false) {
    if (state.loading) return;
    state.loading = true;
    const refreshIcon = document.getElementById("dashRefreshIcon");
    const refreshBtn = document.getElementById("dashRefreshBtn");
    if (refreshIcon) refreshIcon.classList.add("spin-active");
    if (refreshBtn && !isAuto) refreshBtn.disabled = true;

    const query = buildFilterParams();
    const banner = document.getElementById("dashErrorBanner");
    if (banner) banner.style.display = "none";

    try {
      const [dashRes, chartRes] = await Promise.all([
        window.UFI.apiFetch(`/api/dashboard?${query}`),
        window.UFI.apiFetch(`/api/chart-data?${query}`),
      ]);

      const d = dashRes.data || {};
      const c = chartRes.data || {};

      syncLocationDropdown(d.locations || []);
      updateKpis(d.kpis || {});
      renderZonesTable(d.zones || []);
      renderAlerts(d.recent_alerts || []);
      renderActivity(d.recent_activity || []);

      updateRainChart(c.rainfall_history || []);
      updateRiskChart(c.flood_risk_distribution || {});
      updateDrainageChart(c.drainage_water_levels || []);
      updateProbabilityChart(c.location_probabilities || []);

      const ts = d.last_updated ? new Date(d.last_updated).toLocaleTimeString() : new Date().toLocaleTimeString();
      document.getElementById("dashLastUpdated").innerHTML = `<i class="bi bi-clock"></i> Updated: ${ts}`;
      state.countdown = AUTO_REFRESH_SECONDS;
    } catch (err) {
      if (banner) {
        banner.style.display = "flex";
        document.getElementById("dashErrorMessage").textContent =
          `Could not load live MySQL dashboard data: ${err.message}. Configure .env and run database migrations to populate telemetry.`;
      }
      toggleEmpty("rainChartEmpty", true, "Database unavailable — retry once MySQL is connected.");
      toggleEmpty("riskChartEmpty", true, "Database unavailable — retry once MySQL is connected.");
      toggleEmpty("drainageChartEmpty", true, "Database unavailable — retry once MySQL is connected.");
      toggleEmpty("probChartEmpty", true, "Database unavailable — retry once MySQL is connected.");
      document.getElementById("dashZonesBody").innerHTML = `<tr><td colspan="6" class="text-muted-sc text-center py-4">Database offline.</td></tr>`;
      document.getElementById("dashAlertsList").innerHTML = `<div class="text-muted-sc text-center py-3">Alert feed unavailable.</div>`;
      document.getElementById("dashActivityList").innerHTML = `<div class="text-muted-sc text-center py-3">Activity log unavailable.</div>`;
      if (!isAuto) window.UFI.toast(err.message, "warning", "Dashboard Offline");
    } finally {
      state.loading = false;
      if (refreshIcon) refreshIcon.classList.remove("spin-active");
      if (refreshBtn) refreshBtn.disabled = false;
    }
  }

  function startAutoRefreshTicker() {
    if (state.timerId) clearInterval(state.timerId);
    state.timerId = setInterval(() => {
      const label = document.getElementById("dashCountdownLabel");
      if (!state.autoRefresh) {
        if (label) label.textContent = "Auto Off";
        return;
      }
      if (document.visibilityState === "hidden") return;
      state.countdown -= 1;
      if (state.countdown <= 0) {
        state.countdown = AUTO_REFRESH_SECONDS;
        refreshAll(true);
      }
      if (label) label.textContent = `Auto ${state.countdown}s`;
    }, 1000);
  }

  function initControls() {
    applyChartDefaults();

    // Location selector
    document.getElementById("dashLocationFilter")?.addEventListener("change", (e) => {
      state.locationId = e.target.value;
      refreshAll(false);
    });

    // Window presets
    document.querySelectorAll(".preset-chip[data-hours]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".preset-chip").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.hours = Number(btn.getAttribute("data-hours") || 24);
        state.start = "";
        state.end = "";
        document.getElementById("dashStartFilter").value = "";
        document.getElementById("dashEndFilter").value = "";
        refreshAll(false);
      });
    });

    // Apply custom date range
    document.getElementById("dashApplyFiltersBtn")?.addEventListener("click", () => {
      const s = document.getElementById("dashStartFilter").value;
      const e = document.getElementById("dashEndFilter").value;
      if (s && e && new Date(s) > new Date(e)) {
        window.UFI.toast("Start date must be before or equal to end date.", "error", "Invalid Range");
        return;
      }
      state.start = s ? `${s}:00` : "";
      state.end = e ? `${e}:00` : "";
      if (state.start || state.end) {
        document.querySelectorAll(".preset-chip").forEach((b) => b.classList.remove("active"));
      }
      refreshAll(false);
    });

    // Clear filters
    document.getElementById("dashClearFiltersBtn")?.addEventListener("click", () => {
      state.locationId = "";
      state.hours = 24;
      state.start = "";
      state.end = "";
      document.getElementById("dashLocationFilter").value = "";
      document.getElementById("dashStartFilter").value = "";
      document.getElementById("dashEndFilter").value = "";
      document.querySelectorAll(".preset-chip").forEach((b) => b.classList.toggle("active", b.getAttribute("data-hours") === "24"));
      refreshAll(false);
    });

    // Manual refresh & retry
    document.getElementById("dashRefreshBtn")?.addEventListener("click", () => refreshAll(false));
    document.getElementById("dashRetryBtn")?.addEventListener("click", () => refreshAll(false));

    // Auto-refresh toggle (30s)
    document.getElementById("dashAutoRefreshToggle")?.addEventListener("click", (e) => {
      state.autoRefresh = !state.autoRefresh;
      const btn = e.currentTarget;
      btn.classList.toggle("active", state.autoRefresh);
      btn.setAttribute("aria-pressed", String(state.autoRefresh));
      state.countdown = AUTO_REFRESH_SECONDS;
      document.getElementById("dashCountdownLabel").textContent = state.autoRefresh ? `Auto ${state.countdown}s` : "Auto Off";
    });

    // CSV export
    document.getElementById("dashExportCsvBtn")?.addEventListener("click", () => {
      const query = buildFilterParams();
      window.location.href = `/api/dashboard/export?${query}`;
      window.UFI.toast("Downloading filtered CSV snapshot...", "info", "Export CSV");
    });

    // Clickable KPI cards
    document.querySelectorAll(".kpi-card-btn").forEach((card) => {
      card.addEventListener("click", () => {
        const nav = card.getAttribute("data-kpi-nav");
        const target = card.getAttribute("data-kpi-target");
        if (nav) {
          window.location.href = nav;
          return;
        }
        if (target) highlightSection(target);
      });
    });

    // Run Nowcast modal
    document.getElementById("dashRunNowcastBtn")?.addEventListener("click", () => {
      window.UFI.modal.open({
        title: "Trigger Flood Nowcast",
        bodyHtml: `
          <p class="text-muted-sc" style="margin-top:0;">Run rainfall-drainage coupling across ${state.locationId ? "the selected monitoring zone" : "all active zones"}.</p>
          <label class="sc-label" for="modalHorizon">Forecast Horizon (minutes)</label>
          <select class="sc-select" id="modalHorizon">
            <option value="30">30 minutes</option>
            <option value="60" selected>60 minutes</option>
            <option value="120">120 minutes</option>
          </select>
        `,
        confirmText: "Run Nowcast",
        onConfirm: async () => {
          const body = { horizon_minutes: Number(document.getElementById("modalHorizon").value || 60) };
          if (state.locationId) body.location_id = Number(state.locationId);
          try {
            const res = await window.UFI.apiFetch("/api/v1/predictions/run", { method: "POST", body });
            window.UFI.toast(
              `Created ${res.data.summary.predictions_created} predictions (${res.data.summary.alerts_triggered} alerts triggered).`,
              "success"
            );
            await refreshAll(true);
            window.UFI.loadNotifications();
          } catch (err) {
            window.UFI.toast(err.message, "error", "Nowcast Failed");
            return false;
          }
        },
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (!document.getElementById("interactiveDashboardRoot")) return;
    initControls();
    refreshAll(false);
    startAutoRefreshTicker();
  });
})();
