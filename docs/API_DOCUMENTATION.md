# API Documentation

All JSON endpoints follow a uniform envelope:

```json
{ "success": true, "message": "OK", "data": {}, "meta": { "timestamp": "..." } }
```

Errors return:

```json
{ "success": false, "error": { "code": "VALIDATION_ERROR", "message": "...", "details": {} }, "meta": { "timestamp": "..." } }
```

**Authentication:** Supports `Authorization: Bearer <token>` (stateless API) and `ufn_session` HTTP-only cookies (browser). State-changing cookie-authenticated requests require `X-CSRF-Token`.

## Health & Index

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1` | Public | API metadata |
| `GET` | `/api/v1/health` | Public | App status + live MySQL ping (`200` / `503`) |

## Dashboard (Phase 4 & v1)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/dashboard` | Optional | 6 KPIs, filters (`location_id`, `hours`, `start`, `end`), zones, unresolved alerts, activity |
| `GET` | `/api/chart-data` | Optional | Live SQL series for all 4 dashboard charts |
| `GET` | `/api/dashboard/export` | Optional | Formula-safe CSV export |
| `GET` | `/api/v1/dashboard/summary` | Optional | Summary counts & telemetry averages |
| `GET` | `/api/v1/dashboard/map` | Optional | GIS markers (`?risk=low\|medium\|high\|none&q=`) |
| `GET` | `/api/v1/dashboard/trends` | Optional | Hourly rainfall, drainage & prediction trends |

## Locations

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/locations` | Optional | Paginated list (`district`, `is_active`, `q`) |
| `GET` | `/api/v1/locations/<id>` | Optional | Detail + latest rainfall, drainage, prediction & related alerts |
| `POST` | `/api/v1/locations` | `admin`/`operator` | Create location |
| `PUT` | `/api/v1/locations/<id>` | `admin`/`operator` | Update location / coordinates / thresholds |
| `DELETE` | `/api/v1/locations/<id>` | `admin` | Soft-deactivate (`is_active=0`, records preserved) |

## Rainfall Monitoring

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/rainfall` | Optional | Search, filter (`location_id`, `source`, `start`, `end`, `q`), sort, paginate |
| `GET` | `/api/v1/rainfall/latest` | Optional | Latest per active location |
| `GET` | `/api/v1/rainfall/summary` | Optional | Aggregated window stats |
| `GET` | `/api/v1/rainfall/charts` | Optional | `hourly`, `daily`, `weekly`, `location_comparison` |
| `GET` | `/api/v1/rainfall/export` | Optional | CSV export |
| `GET` | `/api/v1/rainfall/<id>` | Optional | Single record |
| `POST` | `/api/v1/rainfall` | `admin`/`operator` | Create (`rainfall_mm_hr` or `rainfall_mm`, `source`, `remarks`) |
| `POST` | `/api/v1/rainfall/bulk` | `admin`/`operator` | Transactional batch insert (max 500) |
| `POST` | `/api/v1/rainfall/sync-open-meteo` | `admin`/`operator` | Sync live Open-Meteo precipitation (`source='api'`) |
| `PUT` | `/api/v1/rainfall/<id>` | `admin`/`operator` | Edit record |
| `DELETE` | `/api/v1/rainfall/<id>` | `admin` | Delete record |

## Drainage Monitoring

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/drainage` | Optional | Search, filter (`condition`, `blockage_status`, `pump_status`, `sensor_status`, `q`), sort, paginate |
| `GET` | `/api/v1/drainage/latest` | Optional | Latest per active location with `condition` |
| `GET` | `/api/v1/drainage/critical` | Optional | Threshold-exceeding locations |
| `GET` | `/api/v1/drainage/charts` | Optional | `thresholds`, `history`, `location_comparison`, `condition_counts` |
| `GET` | `/api/v1/drainage/export` | Optional | CSV export |
| `GET` | `/api/v1/drainage/<id>` | Optional | Single record |
| `POST` | `/api/v1/drainage` | `admin`/`operator` | Create (auto-computes utilization % + triggers alert evaluation) |
| `POST` | `/api/v1/drainage/bulk` | `admin`/`operator` | Transactional batch insert |
| `PUT` | `/api/v1/drainage/<id>` | `admin`/`operator` | Update record |
| `DELETE` | `/api/v1/drainage/<id>` | `admin` | Delete record |

## Predictions & ML Engine

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/predictions` | Optional | Paginated prediction history |
| `GET` | `/api/v1/predictions/latest` | Optional | Latest per active location |
| `GET` | `/api/v1/predictions/model-info` | Optional | Active mode, version, real metrics (`null` in prototype), warnings, thresholds |
| `GET` | `/api/v1/predictions/export` | Optional | CSV prediction report |
| `GET` | `/api/v1/predictions/<id>` | Optional | Single prediction |
| `POST` | `/api/v1/predictions/predict` | Public preview / `admin`/`operator` to save | Interactive prediction from custom inputs |
| `POST` | `/api/v1/predictions/save` | `admin`/`operator` | Recompute server-side & save to MySQL + evaluate alerts |
| `POST` | `/api/v1/predictions/run` | `admin`/`operator` | Batch coupled nowcast across one/all zones |

## Alerts & Notifications

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/alerts` | Optional | Filter (`status=unresolved\|active\|acknowledged\|resolved\|dismissed`, `severity`, `alert_type`, `q`), sort, paginate |
| `GET` | `/api/v1/alerts/active` | Optional | Active alerts ordered by severity |
| `GET` | `/api/v1/alerts/<id>` | Optional | Full detail + `related_rainfall`, `related_drainage`, `related_prediction`, `notifications` |
| `GET` | `/api/v1/alerts/export` | Optional | CSV alert history export |
| `POST` | `/api/v1/alerts/evaluate` | `admin`/`operator` | Run deduplicated real-data condition sweep |
| `POST` | `/api/v1/alerts` | `admin`/`operator` | Manual alert creation |
| `PATCH` | `/api/v1/alerts/<id>/acknowledge` | `admin`/`operator` | `active` → `acknowledged` |
| `PATCH` | `/api/v1/alerts/<id>/resolve` | `admin`/`operator` | `active\|acknowledged` → `resolved` |
| `PATCH` | `/api/v1/alerts/<id>/dismiss` | `admin` | `active\|acknowledged` → `dismissed` |
| `GET` | `/api/v1/alerts/notifications` | Optional | Unread count + dashboard notification feed |
| `PATCH` | `/api/v1/alerts/notifications/<id>/read` | Logged in | Mark single notification read |
| `PATCH` | `/api/v1/alerts/notifications/read-all` | Logged in | Mark all dashboard notifications read |

## Weather

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/weather` | Optional | Paginated weather observations |
| `GET` | `/api/v1/weather/latest` | Optional | Latest per active location |
| `GET` | `/api/v1/weather/live/<location_id>` | Optional | Live Open-Meteo fetch with DB fallback |
| `POST` | `/api/v1/weather` | `admin`/`operator` | Record weather observation |

## Administration & Reporting

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/admin/auth/login` | Public | Verify credentials, establish session & signed Bearer token |
| `POST` | `/api/v1/admin/auth/logout` | Logged in | Clear session |
| `GET` | `/api/v1/admin/auth/me` | Logged in | Current user profile |
| `GET` | `/api/v1/admin/stats` | `admin` | 6 admin KPIs + model version |
| `GET` | `/api/v1/admin/users` | `admin` | Search (`q`), filter (`role`), paginate |
| `GET` | `/api/v1/admin/users/<id>` | `admin` | Safe user detail (no `password_hash`) |
| `POST` | `/api/v1/admin/users` | `admin` | Create user |
| `PATCH` | `/api/v1/admin/users/<id>` | `admin` | Role / active toggle (protects last admin) |
| `DELETE` | `/api/v1/admin/users/<id>` | `admin` | Delete user (blocks self / last admin) |
| `GET` | `/api/v1/admin/records/<table>` | `admin` | Allowlisted read-only browser over 8 core tables |
| `GET` | `/api/v1/admin/reports/<type>?format=csv\|pdf` | `admin` | Export `rainfall`, `drainage`, `predictions`, `alerts`, or `locations` |
| `GET` | `/api/v1/admin/config` | `admin` | List `system_config` |
| `PUT` | `/api/v1/admin/config/<key>` | `admin` | Type-validated threshold update |
| `GET` | `/api/v1/admin/logs` | `admin` | Paginated `admin_logs` |
| `GET` | `/api/v1/admin/history` | Logged in | Paginated `flood_history` |
| `POST` | `/api/v1/admin/history` | `admin`/`operator` | Add historical flood event |
| `GET` | `/api/v1/admin/db-status` | `admin` | Non-destructive table, FK, index & migration report |
