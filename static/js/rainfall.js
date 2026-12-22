/* Phase 5 Rainfall Monitoring UI: CRUD, search/filter/sort/pagination, 4 charts, CSV, Open-Meteo sync. */
(function () {
  "use strict";

  const state = {
    page: 1,
    perPage: 15,
    sortBy: "recorded_at",
    sortDir: "desc",
    locations: [],
    records: [],
  };
  const charts = { hourly: null, daily: null, weekly: null, compare: null };

  function role() {
    return document.getElementById("rainfallRoot")?.getAttribute("data-user-role") || "viewer";
  }

  function queryParams(includePaging = true) {
    const p = new URLSearchParams();
    const q = document.getElementById("rainSearch")?.value.trim();
    const loc = document.getElementById("rainLocFilter")?.value;
    const src = document.getElementById("rainSourceFilter")?.value;
    const start = document.getElementById("rainStartFilter")?.value;
    const end = document.getElementById("rainEndFilter")?.value;
    if (q) p.set("q", q);
    if (loc) p.set("location_id", loc);
    if (src) p.set("source", src);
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

  function originBadge(source, origin) {
    const map = {
      live_api: ["sc-badge-cyan", "Live API"],
      telemetry: ["sc-badge-blue", source],
      manual: ["sc-badge-green", "Manual"],
      simulated: ["sc-badge-orange", "Simulated"],
    };
    const [cls, text] = map[origin] || ["sc-badge-muted", source || "unknown"];
    return `<span class="sc-badge ${cls}">${window.UFI.escapeHtml(text)}</span>`;
  }

  function renderChart(key, canvasId, emptyId, type, labels, datasets, unit) {
    const emptyEl = document.getElementById(emptyId);
    const hasData = labels.length > 0;
    if (typeof window.Chart !== "function") {
      if (emptyEl) { emptyEl.classList.add("visible"); emptyEl.textContent = "Chart.js unavailable offline."; }
      return;
    }
    if (emptyEl) emptyEl.classList.toggle("visible", !hasData);
    if (!charts[key]) {
      charts[key] = new window.Chart(document.getElementById(canvasId), {
        type,
        data: { labels, datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom" } },
          scales: { y: { beginAtZero: true, title: { display: true, text: unit } } },
        },
      });
    } else {
      charts[key].data.labels = labels;
      charts[key].data.datasets = datasets;
      charts[key].update("active");
    }
  }

  async function loadLocations() {
    try {
      const res = await window.UFI.apiFetch("/api/v1/locations?per_page=100");
      state.locations = res.data || [];
      const sel = document.getElementById("rainLocFilter");
      const prev = sel.value;
      sel.innerHTML = `<option value="">All Zones</option>` + state.locations.map(
        (l) => `<option value="${l.id}">${window.UFI.escapeHtml(l.code)} — ${window.UFI.escapeHtml(l.name)}</option>`
      ).join("");
      sel.value = prev;
    } catch (_) {
      state.locations = [];
    }
  }

  function openRainfallModal(existing = null) {
    const opts = state.locations.map((l) =>
      `<option value="${l.id}" ${existing && existing.location_id === l.id ? "selected" : ""}>${window.UFI.escapeHtml(l.code)} — ${window.UFI.escapeHtml(l.name)}</option>`
    ).join("");
    const dtVal = existing && existing.recorded_at ? String(existing.recorded_at).slice(0, 16) : new Date().toISOString().slice(0, 16);
    window.UFI.modal.open({
      title: existing ? `Edit Rainfall Record #${existing.id}` : "Add Rainfall Measurement",
      bodyHtml: `
        <div class="mb-3"><label class="sc-label">Location</label><select class="sc-select" id="rmLoc">${opts}</select></div>
        <div class="grid-2" style="gap:0.75rem;">
          <div class="mb-3"><label class="sc-label">Rainfall (mm / hr)</label><input type="number" step="0.1" min="0" class="sc-input" id="rmMm" value="${existing ? existing.rainfall_mm_hr : ""}" required></div>
          <div class="mb-3"><label class="sc-label">Source</label>
            <select class="sc-select" id="rmSource">
              ${["manual", "sensor", "radar", "api", "simulated"].map((s) => `<option value="${s}" ${existing && existing.source === s ? "selected" : ""}>${s}</option>`).join("")}
            </select>
          </div>
        </div>
        <div class="mb-3"><label class="sc-label">Recorded At (UTC)</label><input type="datetime-local" class="sc-input" id="rmTime" value="${dtVal}"></div>
        <div><label class="sc-label">Remarks</label><textarea class="sc-textarea" id="rmRemarks" rows="2" placeholder="Optional field notes...">${existing && existing.remarks ? window.UFI.escapeHtml(existing.remarks) : ""}</textarea></div>
      `,
      confirmText: existing ? "Save Changes" : "Save Measurement",
      onConfirm: async () => {
        const mm = document.getElementById("rmMm").value;
        if (mm === "" || Number(mm) < 0) {
          window.UFI.toast("Enter a valid non-negative rainfall value.", "error");
          return false;
        }
        const payload = {
          location_id: Number(document.getElementById("rmLoc").value),
          rainfall_mm_hr: Number(mm),
          rainfall_1h_mm: Number(mm),
          source: document.getElementById("rmSource").value,
          remarks: document.getElementById("rmRemarks").value.trim() || null,
          recorded_at: document.getElementById("rmTime").value ? `${document.getElementById("rmTime").value}:00` : null,
        };
        try {
          const url = existing ? `/api/v1/rainfall/${existing.id}` : "/api/v1/rainfall";
          await window.UFI.apiFetch(url, { method: existing ? "PUT" : "POST", body: payload });
          window.UFI.toast(existing ? "Rainfall record updated." : "Rainfall measurement recorded.", "success");
          await refresh();
        } catch (err) {
          window.UFI.toast(err.message, "error");
          return false;
        }
      },
    });
  }

  async function refresh() {
    const { apiFetch, escapeHtml, formatTime, toast } = window.UFI;
    const tbody = document.getElementById("rainTableBody");
    const canEdit = ["admin", "operator"].includes(role());
    const canDelete = role() === "admin";
    try {
      const [listRes, chartRes] = await Promise.all([
        apiFetch(`/api/v1/rainfall?${queryParams(true)}`),
        apiFetch(`/api/v1/rainfall/charts?${queryParams(false)}`),
      ]);
      const rows = listRes.data || [];
      state.records = rows;
      const pag = (listRes.meta && listRes.meta.pagination) || { page: 1, total_pages: 1, total: rows.length };
      document.getElementById("rainTotalBadge").textContent = `${pag.total} record(s)`;
      document.getElementById("rainPageInfo").textContent = `Page ${pag.page} of ${Math.max(1, pag.total_pages)}`;
      document.getElementById("rainPrevBtn").disabled = !pag.has_prev;
      document.getElementById("rainNextBtn").disabled = !pag.has_next;

      tbody.innerHTML = rows.length
        ? rows.map((r) => `
            <tr>
              <td class="text-muted-sc" style="white-space:nowrap;">${formatTime(r.recorded_at)}</td>
              <td><strong>${escapeHtml(r.location_code)}</strong><div class="text-muted-sc" style="font-size:0.74rem;">${escapeHtml(r.location_name)}</div></td>
              <td class="tabular-nums text-cyan" style="font-weight:600;">${Number(r.rainfall_mm_hr).toFixed(1)}</td>
              <td class="tabular-nums">${Number(r.rainfall_24h_mm || 0).toFixed(1)}</td>
              <td>${originBadge(r.source, r.data_origin)}</td>
              <td class="text-muted-sc" style="max-width:200px;font-size:0.8rem;">${escapeHtml(r.remarks || "—")}</td>
              <td style="white-space:nowrap;">
                ${canEdit ? `<button class="btn-outline-sc" style="padding:0.25rem 0.55rem;font-size:0.75rem;" data-edit-rain="${r.id}">Edit</button>` : "—"}
                ${canDelete ? `<button class="btn-danger-sc" style="padding:0.25rem 0.55rem;font-size:0.75rem;" data-del-rain="${r.id}">Del</button>` : ""}
              </td>
            </tr>`).join("")
        : `<tr><td colspan="7" class="text-muted-sc text-center py-4">No rainfall measurements match the selected filters.</td></tr>`;

      tbody.querySelectorAll("[data-edit-rain]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rec = state.records.find((x) => String(x.id) === btn.getAttribute("data-edit-rain"));
          if (rec) openRainfallModal(rec);
        });
      });
      tbody.querySelectorAll("[data-del-rain]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-del-rain");
          window.UFI.modal.open({
            title: `Delete Rainfall Record #${id}?`,
            bodyHtml: `<p class="text-muted-sc">This permanently removes measurement #${escapeHtml(id)} from <code>rainfall_data</code> and writes an audit log entry.</p>`,
            confirmText: "Delete",
            confirmClass: "btn-danger-sc",
            onConfirm: async () => {
              try {
                await apiFetch(`/api/v1/rainfall/${id}`, { method: "DELETE" });
                toast("Rainfall record deleted.", "success");
                refresh();
              } catch (err) {
                toast(err.message, "error");
                return false;
              }
            },
          });
        });
      });

      const cd = chartRes.data || {};
      const h = cd.hourly || [];
      renderChart("hourly", "rainHourlyChart", "rainHourlyEmpty", "line",
        h.map((x) => String(x.label).slice(5, 16)),
        [{ label: "Avg mm/h", data: h.map((x) => Number(x.avg_mm || 0)), borderColor: "#22C7D9", backgroundColor: "rgba(34,199,217,0.15)", fill: true, tension: 0.3 }],
        "mm/h"
      );
      const d = cd.daily || [];
      renderChart("daily", "rainDailyChart", "rainDailyEmpty", "bar",
        d.map((x) => x.label),
        [{ label: "Daily Total (mm)", data: d.map((x) => Number(x.total_mm || 0)), backgroundColor: "#3B82F6", borderRadius: 5 }],
        "mm"
      );
      const w = cd.weekly || [];
      renderChart("weekly", "rainWeeklyChart", "rainWeeklyEmpty", "bar",
        w.map((x) => x.label),
        [{ label: "Weekly Total (mm)", data: w.map((x) => Number(x.total_mm || 0)), backgroundColor: "#22C55E", borderRadius: 5 }],
        "mm"
      );
      const c = cd.location_comparison || [];
      renderChart("compare", "rainCompareChart", "rainCompareEmpty", "bar",
        c.map((x) => x.code),
        [{ label: "Avg (mm/h)", data: c.map((x) => Number(x.avg_mm || 0)), backgroundColor: "#F59E0B", borderRadius: 5 }],
        "mm/h"
      );
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="text-orange py-4"><i class="bi bi-database-exclamation"></i> ${escapeHtml(err.message)}</td></tr>`;
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await loadLocations();
    document.getElementById("rainAddBtn")?.addEventListener("click", () => openRainfallModal(null));
    document.getElementById("rainRefreshBtn")?.addEventListener("click", refresh);
    document.getElementById("rainApplyBtn")?.addEventListener("click", () => { state.page = 1; refresh(); });
    document.getElementById("rainClearBtn")?.addEventListener("click", () => {
      ["rainSearch", "rainLocFilter", "rainSourceFilter", "rainStartFilter", "rainEndFilter"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = "";
      });
      state.page = 1;
      refresh();
    });
    document.getElementById("rainExportBtn")?.addEventListener("click", () => {
      window.location.href = `/api/v1/rainfall/export?${queryParams(false)}`;
    });
    document.getElementById("rainSyncBtn")?.addEventListener("click", async () => {
      try {
        const loc = document.getElementById("rainLocFilter").value;
        const res = await window.UFI.apiFetch("/api/v1/rainfall/sync-open-meteo", {
          method: "POST",
          body: loc ? { location_id: Number(loc) } : {},
        });
        window.UFI.toast(res.data.mode === "disabled" ? res.data.message : `Synced ${res.data.synced} live Open-Meteo reading(s).`, res.data.mode === "disabled" ? "warning" : "success");
        refresh();
      } catch (err) {
        window.UFI.toast(err.message, "error");
      }
    });
    document.getElementById("rainPrevBtn")?.addEventListener("click", () => { if (state.page > 1) { state.page -= 1; refresh(); } });
    document.getElementById("rainNextBtn")?.addEventListener("click", () => { state.page += 1; refresh(); });
    document.querySelectorAll("#rainfallRoot th.sortable").forEach((th) => {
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
