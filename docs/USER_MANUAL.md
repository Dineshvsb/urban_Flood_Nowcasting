# User Manual

## Roles

- **Viewer** (default for self-registration): Read-only access to Dashboard, GIS Map, Rainfall, Drainage, Predictions preview, Alert Center, Weather, and Profile. Can mark notifications read.
- **Operator**: All Viewer features plus adding/editing Rainfall & Drainage measurements, syncing Open-Meteo precipitation, running/saving Predictions, acknowledging/resolving Alerts, and recording Flood History.
- **Admin**: Full system governance including deleting telemetry records, user/role/delete management, location CRUD, threshold tuning, database record browsing, audit logs, and CSV/PDF reporting.

## Workflows

1. **Register & Sign In:** Visit `/register` to create a Viewer account (live password strength meter checks 4 rules). Sign in at `/login`; check *Keep me signed in* for a 14-day persistent session.
2. **Interactive Dashboard (`/dashboard`):** Filter by location, quick windows (`6h`/`24h`/`72h`/`7d`), or custom dates. Click any KPI card to jump to its linked chart/page, or click a bar in the *Location-Wise Flood Probability* chart to filter the entire dashboard. Auto-refreshes every 30 seconds without clearing filters.
3. **GIS Flood Map (`/map`):** Search or filter by risk level (`Low` green, `Medium` orange, `High` pulsing red, `No prediction` grey). Click any Coimbatore marker to inspect rainfall, water level, flow rate, probability, latest prediction time, and related alerts, then click *Open Complete Location Details*.
4. **Rainfall Monitoring (`/rainfall`):** Distinguish Live Open-Meteo API (`api`), Sensor/Radar, Manual, and Simulated rows via origin badges. Add/edit records with remarks, inspect hourly/daily/weekly/comparison charts, or export CSV.
5. **Drainage Monitoring (`/drainage`):** Inspect per-zone water-level SVG gauges, flow-rate utilization bars, and condition badges (`Normal`, `Warning`, `Critical`, `Blocked`) computed from configurable thresholds.
6. **Flood Prediction Engine (`/predictions`):** Pick a location (auto-fills latest telemetry), adjust parameters, click *Run Prediction* to inspect the 0–100% probability gauge and contributing factor chart, then *Save Prediction* (operators/admins) or *Export Report*.
7. **Alert Center (`/alerts`) & Bell:** Switch between *All*, *Unresolved*, and *Resolved* tabs, click *Details* to see linked rainfall/drainage/prediction records, acknowledge/resolve alerts, and mark notifications read from the header bell dropdown.
8. **Admin Console (`/admin`):** Review 6 KPIs, browse safe DB records, manage users/roles/deletions, manage locations & coordinates, tune thresholds, inspect audit logs, and download all 5 reports in **CSV** or **PDF**.
