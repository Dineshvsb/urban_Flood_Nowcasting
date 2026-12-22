/* Phase 6 Interactive ML Flood Prediction Engine UI. */
(function () {
  "use strict";

  const state = {
    locations: [],
    lastInputs: null,
    lastResult: null,
  };
  const charts = { factors: null, history: null };

  const RISK_COLOR = {
    Low: "#22C55E",
    Medium: "#F59E0B",
    High: "#EF4444",
    low: "#22C55E",
    moderate: "#F59E0B",
    high: "#EF4444",
    critical: "#EF4444",
  };

  function collectInputs() {
    const loc = document.getElementById("predLocation").value;
    const rain = document.getElementById("predRainfall").value;
    const level = document.getElementById("predWaterLevel").value;
    const flow = document.getElementById("predFlowRate").value;
    const block = document.getElementById("predBlockage").value;
    const blockPct = document.getElementById("predBlockagePct").value;
    const hist = document.getElementById("predHistCount").value;
    const horizon = document.getElementById("predHorizon").value;

    if (!loc) throw new Error("Please select a monitoring location.");
    if (rain === "" || Number(rain) < 0) throw new Error("Enter a valid non-negative rainfall intensity.");
    if (level === "" || Number(level) < 0) throw new Error("Enter a valid non-negative water level.");
    if (flow === "" || Number(flow) < 0) throw new Error("Enter a valid non-negative flow rate.");

    return {
      location_id: Number(loc),
      rainfall_intensity: Number(rain),
      water_level_cm: Number(level),
      flow_rate_lps: Number(flow),
      blockage_status: block,
      blockage_pct: blockPct === "" ? null : Number(blockPct),
      historical_flood_count: hist === "" ? null : Number(hist),
      horizon_minutes: Number(horizon || 60),
    };
  }

  function updateGauge(probPct, riskLabel) {
    const arc = document.getElementById("predGaugeArc");
    const txt = document.getElementById("predProbText");
    const badge = document.getElementById("predRiskBadge");
    const color = RISK_COLOR[riskLabel] || "#22C7D9";
    const pct = Math.max(0, Math.min(100, Number(probPct || 0)));
    const arcLen = 267;
    arc.setAttribute("stroke-dashoffset", (arcLen * (1 - pct / 100)).toFixed(1));
    arc.setAttribute("stroke", color);
    txt.textContent = `${pct.toFixed(1)}%`;
    txt.style.color = color;
    badge.textContent = `${riskLabel} Risk`;
    badge.className = `sc-badge ${riskLabel === "High" ? "sc-badge-red" : riskLabel === "Medium" ? "sc-badge-orange" : "sc-badge-green"}`;
  }

  function updateFactorsChart(factors) {
    const empty = document.getElementById("predFactorsEmpty");
    if (typeof window.Chart !== "function") return;
    if (!factors || !factors.length) {
      empty?.classList.add("visible");
      return;
    }
    empty?.classList.remove("visible");
    const labels = factors.map((f) => f.label);
    const values = factors.map((f) => Number(f.contribution_pct || 0));
    if (!charts.factors) {
      charts.factors = new window.Chart(document.getElementById("predFactorsChart"), {
        type: "bar",
        data: {
          labels,
          datasets: [{ label: "Relative Contribution (%)", data: values, backgroundColor: "#22C7D9", borderRadius: 5 }],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: { x: { beginAtZero: true, max: 100, title: { display: true, text: "%" } } },
        },
      });
    } else {
      charts.factors.data.labels = labels;
      charts.factors.data.datasets[0].data = values;
      charts.factors.update("active");
    }
  }

  function updateHistoryChart(rows) {
    const empty = document.getElementById("predHistoryEmpty");
    if (typeof window.Chart !== "function") return;
    const valid = Array.isArray(rows) ? rows.slice().reverse() : [];
    empty?.classList.toggle("visible", valid.length === 0);
    const labels = valid.map((r) => String(r.created_at || "").slice(5, 16));
    const vals = valid.map((r) => Number(r.flood_probability_pct ?? (Number(r.overflow_probability || 0) * 100)));
    if (!charts.history) {
      charts.history = new window.Chart(document.getElementById("predHistoryChart"), {
        type: "line",
        data: {
          labels,
          datasets: [{ label: "Saved Flood Probability (%)", data: vals, borderColor: "#3B82F6", backgroundColor: "rgba(59,130,246,0.16)", fill: true, tension: 0.3 }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom" } },
          scales: { y: { beginAtZero: true, max: 100, title: { display: true, text: "%" } } },
        },
      });
    } else {
      charts.history.data.labels = labels;
      charts.history.data.datasets[0].data = vals;
      charts.history.update("active");
    }
  }

  async function loadModelInfo() {
    const { apiFetch, escapeHtml } = window.UFI;
    const banner = document.getElementById("mlModeBanner");
    const bannerText = document.getElementById("mlModeBannerText");
    const verBadge = document.getElementById("mlVersionBadge");
    const panel = document.getElementById("modelInfoPanel");
    const legend = document.getElementById("predThresholdLegend");
    try {
      const res = await apiFetch("/api/v1/predictions/model-info");
      const info = res.data || {};
      const t = info.thresholds || { low_max_pct: 34, medium_max_pct: 69 };
      legend.textContent = `Low 0–${t.low_max_pct} · Med ${t.low_max_pct + 1}–${t.medium_max_pct} · High ${t.medium_max_pct + 1}–100`;
      verBadge.textContent = info.version || "unknown";

      if (info.is_prototype) {
        banner.className = "sc-alert sc-alert-warning";
        verBadge.className = "sc-badge sc-badge-orange";
        bannerText.innerHTML = `<strong>PROTOTYPE MODE (Untrained Baseline):</strong> No validated labeled ML training dataset is loaded. No accuracy score is claimed.`;
        panel.innerHTML = `
          <div class="mb-2"><span class="sc-badge sc-badge-orange">Prototype / Untrained</span></div>
          <div><strong>Algorithm:</strong> ${escapeHtml(info.algorithm)}</div>
          <div class="mt-2"><strong>Evaluation Metrics:</strong> Not available (no labeled training set loaded).</div>
          <ul style="padding-left:1.1rem;margin:0.65rem 0 0;">
            ${(info.warnings || []).map((w) => `<li class="mb-1">${escapeHtml(w)}</li>`).join("")}
          </ul>
        `;
      } else {
        banner.className = "sc-alert sc-alert-success";
        verBadge.className = "sc-badge sc-badge-green";
        const m = info.metrics || {};
        bannerText.innerHTML = `<strong>TRAINED MODEL ACTIVE:</strong> ${escapeHtml(info.algorithm)} (${escapeHtml(info.version)}) — Test Accuracy: ${m.accuracy != null ? (m.accuracy * 100).toFixed(1) + "%" : "—"}, F1: ${m.f1 ?? "—"}`;
        panel.innerHTML = `
          <div class="mb-2"><span class="sc-badge sc-badge-green">Scikit-learn Trained</span></div>
          <div><strong>Version:</strong> <code>${escapeHtml(info.version)}</code></div>
          <div><strong>Dataset:</strong> ${escapeHtml(info.dataset_source || "—")}</div>
          <div><strong>Trained At:</strong> ${escapeHtml(info.trained_at || "—")}</div>
          <div class="mt-2"><strong>Test Metrics:</strong> Acc ${m.accuracy ?? "—"} · Prec ${m.precision ?? "—"} · Rec ${m.recall ?? "—"} · F1 ${m.f1 ?? "—"} · AUC ${m.roc_auc ?? "—"}</div>
          <div class="mt-2"><strong>Saved Versions:</strong> ${(info.available_versions || []).map((v) => `<code>${escapeHtml(v)}</code>`).join(", ") || "—"}</div>
        `;
      }
    } catch (err) {
      bannerText.textContent = `Model metadata unavailable: ${err.message}`;
    }
  }

  async function loadLocations() {
    try {
      const res = await window.UFI.apiFetch("/api/v1/locations?per_page=100");
      state.locations = res.data || [];
      const sel = document.getElementById("predLocation");
      sel.innerHTML = `<option value="">Select zone...</option>` + state.locations.map(
        (l) => `<option value="${l.id}">${window.UFI.escapeHtml(l.code)} — ${window.UFI.escapeHtml(l.name)}</option>`
      ).join("");
    } catch (_) {
      state.locations = [];
    }
  }

  async function autofillFromLocation(locId) {
    if (!locId) return;
    try {
      const res = await window.UFI.apiFetch(`/api/v1/locations/${locId}`);
      const d = res.data || {};
      if (d.latest_rainfall) document.getElementById("predRainfall").value = d.latest_rainfall.rainfall_mm_hr;
      if (d.latest_drainage) {
        document.getElementById("predWaterLevel").value = d.latest_drainage.water_level_cm;
        document.getElementById("predFlowRate").value = d.latest_drainage.flow_rate_lps;
        document.getElementById("predBlockagePct").value = d.latest_drainage.blockage_pct ?? 0;
        if (d.latest_drainage.blockage_status) document.getElementById("predBlockage").value = d.latest_drainage.blockage_status;
      }
    } catch (_) {
      // Keep manual fields untouched if offline
    }
    loadHistory(locId);
  }

  async function loadHistory(locationId = "") {
    const { apiFetch, escapeHtml, formatTime } = window.UFI;
    const tbody = document.getElementById("predHistoryBody");
    const qs = locationId ? `?location_id=${encodeURIComponent(locationId)}&per_page=15` : "?per_page=15";
    try {
      const res = await apiFetch(`/api/v1/predictions${qs}`);
      const rows = res.data || [];
      document.getElementById("predHistCountBadge").textContent = `${rows.length} record(s)`;
      updateHistoryChart(rows);
      tbody.innerHTML = rows.length
        ? rows.map((r) => `
            <tr>
              <td class="text-muted-sc" style="white-space:nowrap;">${formatTime(r.created_at)}</td>
              <td><strong>${escapeHtml(r.location_code)}</strong></td>
              <td class="tabular-nums">${Number(r.flood_probability_pct ?? r.overflow_probability * 100).toFixed(1)}%</td>
              <td><span class="sc-badge ${r.risk_label === "High" ? "sc-badge-red" : r.risk_label === "Medium" ? "sc-badge-orange" : "sc-badge-green"}">${escapeHtml(r.risk_label || r.risk_level)}</span></td>
              <td class="tabular-nums">${Number(r.predicted_water_depth_cm || 0).toFixed(1)} cm</td>
              <td><code>${escapeHtml(r.model_version)}</code></td>
            </tr>`).join("")
        : `<tr><td colspan="6" class="text-muted-sc text-center py-4">No saved predictions found yet.</td></tr>`;
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="6" class="text-orange py-4">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  function renderPredictionResult(res) {
    state.lastResult = res;
    updateGauge(res.flood_probability_pct, res.risk_label);
    document.getElementById("predExplanation").textContent = res.explanation || "";
    document.getElementById("predTimestamp").textContent = `Timestamp: ${window.UFI.formatTime(res.timestamp)} · Model: ${res.model_version}`;
    document.getElementById("predLimitationsBox").innerHTML = (res.limitations || [])
      .map((l) => `<div><i class="bi bi-exclamation-circle text-orange"></i> ${window.UFI.escapeHtml(l)}</div>`).join("");
    updateFactorsChart(res.contributing_factors || []);
    const saveBtn = document.getElementById("savePredictionBtn");
    if (saveBtn) saveBtn.disabled = false;
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await Promise.all([loadModelInfo(), loadLocations()]);
    loadHistory();

    document.getElementById("predLocation")?.addEventListener("change", (e) => autofillFromLocation(e.target.value));

    document.getElementById("predictionForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("runPredictionBtn");
      try {
        const inputs = collectInputs();
        state.lastInputs = inputs;
        btn.disabled = true;
        btn.innerHTML = `<span class="sc-spinner"></span><span>Predicting...</span>`;
        const res = await window.UFI.apiFetch("/api/v1/predictions/predict", { method: "POST", body: { ...inputs, save: false } });
        renderPredictionResult(res.data);
        window.UFI.toast(`Flood probability: ${res.data.flood_probability_pct}% (${res.data.risk_label})`, "info");
      } catch (err) {
        window.UFI.toast(err.message, "error", "Prediction Error");
      } finally {
        btn.disabled = false;
        btn.innerHTML = `<i class="bi bi-lightning-charge-fill"></i><span>Run Prediction</span>`;
      }
    });

    document.getElementById("savePredictionBtn")?.addEventListener("click", async () => {
      if (!state.lastInputs) return;
      const btn = document.getElementById("savePredictionBtn");
      btn.disabled = true;
      try {
        const res = await window.UFI.apiFetch("/api/v1/predictions/save", { method: "POST", body: state.lastInputs });
        renderPredictionResult(res.data);
        window.UFI.toast(`Saved prediction #${res.data.prediction_id} to MySQL.`, "success");
        loadHistory(String(state.lastInputs.location_id));
      } catch (err) {
        window.UFI.toast(err.message, "error", "Save Failed");
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("exportPredictionsBtn")?.addEventListener("click", () => {
      const loc = document.getElementById("predLocation").value;
      const qs = loc ? `?location_id=${encodeURIComponent(loc)}` : "";
      window.location.href = `/api/v1/predictions/export${qs}`;
    });
  });
})();
