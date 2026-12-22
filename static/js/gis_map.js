/* Phase 7 Interactive GIS Flood Monitoring Map (Leaflet.js + OpenStreetMap).
   All location coordinates and risk values come strictly from GET /api/v1/dashboard/map. */
(function () {
  "use strict";

  const COLOR_HEX = {
    green: "#22C55E",
    orange: "#F59E0B",
    red: "#EF4444",
    grey: "#94A3B8",
  };

  const state = {
    map: null,
    markerLayer: null,
    allLocations: [],
    selectedId: null,
    fittedOnce: false,
    markersById: {},
  };

  function riskBadgeClass(riskKey) {
    if (riskKey === "high") return "sc-badge-red";
    if (riskKey === "medium") return "sc-badge-orange";
    if (riskKey === "low") return "sc-badge-green";
    return "sc-badge-muted";
  }

  function initMap() {
    if (typeof window.L !== "object") {
      const banner = document.getElementById("gisErrorBanner");
      if (banner) {
        banner.style.display = "flex";
        document.getElementById("gisErrorMessage").textContent = "Leaflet.js failed to load (offline environment).";
      }
      return false;
    }
    state.map = window.L.map("floodGisMap", { zoomControl: true }).setView([11.0168, 76.965], 12);
    window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(state.map);
    state.markerLayer = window.L.layerGroup().addTo(state.map);
    return true;
  }

  function showLocationDetails(loc) {
    state.selectedId = String(loc.id);
    const { escapeHtml, formatTime, badgeForRisk } = window.UFI;
    document.getElementById("gisDetailEmpty").style.display = "none";
    document.getElementById("gisDetailContent").style.display = "block";

    document.getElementById("gisDetailName").textContent = loc.name || loc.code;
    document.getElementById("gisDetailMeta").textContent = `${loc.code} · ${loc.district || "Coimbatore"} · (${Number(loc.latitude).toFixed(4)}, ${Number(loc.longitude).toFixed(4)})`;

    const badge = document.getElementById("gisDetailRiskBadge");
    badge.textContent = loc.risk_label || "No prediction";
    badge.className = `sc-badge ${riskBadgeClass(loc.risk_key)}`;

    document.getElementById("gisDetailRainfall").textContent = loc.rainfall_mm_hr != null ? `${Number(loc.rainfall_mm_hr).toFixed(1)} mm/h` : "—";
    document.getElementById("gisDetailWaterLevel").textContent = loc.water_level_cm != null ? `${Number(loc.water_level_cm).toFixed(1)} cm` : "—";
    document.getElementById("gisDetailFlowRate").textContent = loc.flow_rate_lps != null ? `${Number(loc.flow_rate_lps).toFixed(0)} L/s` : "—";
    document.getElementById("gisDetailProbability").textContent = loc.flood_probability_pct != null ? `${Number(loc.flood_probability_pct).toFixed(1)}%` : "No prediction";
    document.getElementById("gisDetailPredTime").textContent = loc.latest_prediction_time ? formatTime(loc.latest_prediction_time) : "No prediction recorded";

    const alertsEl = document.getElementById("gisDetailAlerts");
    const alerts = loc.related_alerts || [];
    alertsEl.innerHTML = alerts.length
      ? alerts.map((a) => `
          <div style="background:var(--bg-input);border:1px solid var(--border-subtle);border-radius:8px;padding:0.55rem 0.7rem;margin-bottom:0.45rem;">
            <div style="display:flex;justify-content:space-between;align-items:center;">${badgeForRisk(a.severity)} <span style="font-size:0.72rem;" class="text-muted-sc">${formatTime(a.triggered_at)}</span></div>
            <div style="font-weight:600;margin-top:0.25rem;">${escapeHtml(a.title)}</div>
          </div>`).join("")
      : `<div class="text-muted-sc">No active alerts for this zone.</div>`;

    const fullBtn = document.getElementById("gisOpenFullDetailBtn");
    fullBtn.href = `/locations/${loc.id}`;
    fullBtn.style.display = "inline-flex";

    const sel = document.getElementById("gisLocationSelect");
    if (sel) sel.value = String(loc.id);
  }

  function makeIcon(loc) {
    const hex = COLOR_HEX[loc.marker_color] || COLOR_HEX.grey;
    const cls = loc.risk_key === "high" ? "gis-marker-pin high-risk" : "gis-marker-pin";
    return window.L.divIcon({
      className: "gis-div-icon-wrap",
      html: `<div class="${cls}" style="background:${hex};"></div>`,
      iconSize: [22, 22],
      iconAnchor: [11, 11],
      popupAnchor: [0, -14],
    });
  }

  function getFilteredLocations() {
    const q = (document.getElementById("gisSearchInput")?.value || "").trim().toLowerCase();
    const risk = (document.getElementById("gisRiskFilter")?.value || "").trim().toLowerCase();
    return state.allLocations.filter((loc) => {
      if (risk && String(loc.risk_key || "none").toLowerCase() !== risk) return false;
      if (q) {
        const hay = `${loc.name || ""} ${loc.code || ""} ${loc.district || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderMarkers(fitBounds = false) {
    if (!state.map || !state.markerLayer) return;
    state.markerLayer.clearLayers();
    state.markersById = {};
    const rows = getFilteredLocations();
    document.getElementById("gisMarkerCount").textContent = `${rows.length} location${rows.length === 1 ? "" : "s"}`;

    const coords = [];
    rows.forEach((loc) => {
      const lat = Number(loc.latitude);
      const lng = Number(loc.longitude);
      if (Number.isNaN(lat) || Number.isNaN(lng)) return;
      coords.push([lat, lng]);

      // Highlight high-risk areas with a translucent danger radius circle.
      if (loc.risk_key === "high") {
        window.L.circle([lat, lng], {
          radius: 750,
          color: "#EF4444",
          fillColor: "#EF4444",
          fillOpacity: 0.16,
          weight: 2,
          dashArray: "6 4",
        }).addTo(state.markerLayer);
      }

      const marker = window.L.marker([lat, lng], { icon: makeIcon(loc) }).addTo(state.markerLayer);
      const { escapeHtml } = window.UFI;
      marker.bindPopup(`
        <div style="min-width:190px;color:#0f172a;">
          <strong>${escapeHtml(loc.name)}</strong><br/>
          <small>${escapeHtml(loc.code)} · Risk: <strong>${escapeHtml(loc.risk_label)}</strong></small><br/>
          <small>Rain: ${loc.rainfall_mm_hr != null ? Number(loc.rainfall_mm_hr).toFixed(1) + " mm/h" : "—"}</small><br/>
          <small>Level: ${loc.water_level_cm != null ? Number(loc.water_level_cm).toFixed(1) + " cm" : "—"}</small><br/>
          <small>Probability: ${loc.flood_probability_pct != null ? Number(loc.flood_probability_pct).toFixed(1) + "%" : "No prediction"}</small>
        </div>
      `);
      marker.on("click", () => showLocationDetails(loc));
      state.markersById[String(loc.id)] = { marker, loc };
    });

    if (fitBounds && coords.length > 0) {
      state.map.fitBounds(coords, { padding: [45, 45], maxZoom: 14 });
    }
  }

  function syncDropdown() {
    const sel = document.getElementById("gisLocationSelect");
    if (!sel) return;
    const prev = state.selectedId || sel.value;
    sel.innerHTML = `<option value="">Choose station...</option>` + state.allLocations.map(
      (l) => `<option value="${l.id}">${window.UFI.escapeHtml(l.name)} (${window.UFI.escapeHtml(l.risk_label)})</option>`
    ).join("");
    sel.value = prev;
  }

  async function fetchMapData(fitOnFirst = false) {
    const icon = document.getElementById("gisRefreshIcon");
    const banner = document.getElementById("gisErrorBanner");
    if (icon) icon.classList.add("spin-active");
    if (banner) banner.style.display = "none";
    try {
      const res = await window.UFI.apiFetch("/api/v1/dashboard/map");
      state.allLocations = res.data || [];
      syncDropdown();
      const shouldFit = fitOnFirst && !state.fittedOnce && state.allLocations.length > 0;
      renderMarkers(shouldFit);
      if (shouldFit) state.fittedOnce = true;

      // Refresh open details panel if selected marker received updated predictions.
      if (state.selectedId) {
        const updated = state.allLocations.find((x) => String(x.id) === state.selectedId);
        if (updated) showLocationDetails(updated);
      }
      document.getElementById("gisLastUpdated").textContent = `Updated: ${new Date().toLocaleTimeString()}`;
    } catch (err) {
      if (banner) {
        banner.style.display = "flex";
        document.getElementById("gisErrorMessage").textContent = `Could not load GIS locations: ${err.message}. Configure .env and apply migrations (including Coimbatore locations 005).`;
      }
    } finally {
      if (icon) icon.classList.remove("spin-active");
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    if (!document.getElementById("gisMapRoot")) return;
    if (!initMap()) return;

    document.getElementById("gisSearchInput")?.addEventListener("input", () => renderMarkers(false));
    document.getElementById("gisRiskFilter")?.addEventListener("change", () => renderMarkers(true));
    document.getElementById("gisRefreshBtn")?.addEventListener("click", () => fetchMapData(false));
    document.getElementById("gisShowAllBtn")?.addEventListener("click", () => {
      document.getElementById("gisSearchInput").value = "";
      document.getElementById("gisRiskFilter").value = "";
      document.getElementById("gisLocationSelect").value = "";
      state.selectedId = null;
      renderMarkers(true);
    });
    document.getElementById("gisLocationSelect")?.addEventListener("change", (e) => {
      const id = e.target.value;
      if (!id) return;
      const entry = state.markersById[id];
      const loc = entry ? entry.loc : state.allLocations.find((x) => String(x.id) === id);
      if (loc) {
        state.map.flyTo([Number(loc.latitude), Number(loc.longitude)], 14, { duration: 0.6 });
        showLocationDetails(loc);
        if (entry) entry.marker.openPopup();
      }
    });

    await fetchMapData(true);
    setInterval(() => {
      if (document.visibilityState === "visible") fetchMapData(false);
    }, 30000);
  });
})();
