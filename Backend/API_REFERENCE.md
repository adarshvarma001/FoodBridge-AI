# FoodBridge AI API reference for Stage 10

The local default is **http://127.0.0.1:5000/api/v1**. Paths below are relative to /api/v1. The React development server uses port 3000; Flask CORS_ORIGINS must include the frontend's exact origin.

**HTTP contract.** Use Authorization: Bearer &lt;access_token&gt; and application/json for request bodies. Login returns access_token, refresh_token, token_type and user. Refresh uses the refresh token as the bearer credential without a body and returns a new access token, without rotating the refresh token. Defaults are 30 minutes for access and 7 days for refresh. Inactive accounts cannot use protected routes or refresh.

Success: {success: true, message, data, timestamp, request_id}. Error: {success: false, message, error: {code, details}, timestamp, request_id}. Handle 401 for missing, invalid or expired credentials, 403 for role/account/profile restrictions, 404 for absent or out-of-scope resources, 409 for business conflicts, 422 for validation, 429 for throttling and 503 for unavailable services. Preserve request_id for support.

Path IDs are UUIDs except :demand_date (YYYY-MM-DD). Send timestamps with offsets. **Page** means page and per_page query parameters, typically defaulting to 1 and 20 (max 100), with pagination containing page, per_page, total and total_pages. Body fields marked * are required. Empty actions accept {}. D = donor, N = NGO, V = volunteer, A = admin. **Any** requires an active authenticated account. Profile verification and ownership still apply.

## Public, accounts, and profiles

| Method and path | Roles | Inputs and important data |
|---|---|---|
| GET /health, /health/live, /health/ready, /health/version | Public | Health components, process liveness, readiness and version respectively. Readiness can return 503. |
| POST /auth/register | Public | full_name*, email*, password*, role*, phone. D requires donor_type and accepts organization_name. N requires organization_name, ngo_type, beneficiary_group, daily_capacity_meals, current_beneficiaries and accepts registration_number and accepted_food_categories. V accepts vehicle_type, vehicle_capacity_kg. Returns user. |
| POST /auth/login; POST /auth/refresh | Public; refresh JWT | Login body email*, password*. Token behavior above. |
| GET /auth/me; PATCH /users/me | Any | Account; patch full_name, phone. |
| POST /users/change-password | Any | current_password*, new_password*, confirm_password*. |
| GET, PATCH /donors/me | D | Own profile and verification; patch donor_type, organization_name. |
| GET, PATCH /ngos/me | N | Own profile, capacity and verification. GET optionally accepts `include_demand=true` to return the verified NGO's operational effective-demand calculation. PATCH accepts organization_name, registration_number, ngo_type, beneficiary_group, daily_capacity_meals, current_beneficiaries, accepted_food_categories. |
| GET, PATCH /volunteers/me | V | Own profile, availability and verification; patch vehicle_type, vehicle_capacity_kg. |
| PATCH /volunteers/availability; PATCH /volunteers/location | V | is_available*; latitude*, longitude* respectively. |
| GET /locations/cities | Any | City IDs and locations. |
| POST /locations/addresses; GET, PATCH /locations/addresses/me | D, N | Create: city_id*, address_line*, latitude*, longitude*, postal_code. Patch accepts the same fields and requires both coordinates when changing either. |

## Donations, predictions, and inventory

| Method and path | Roles | Inputs and important data |
|---|---|---|
| GET, POST /donations | D | GET page, status, sort_order. POST pickup_deadline*, items*, notes. Returns donation and item data, status, pickup and totals. |
| GET, PATCH /donations/:donation_id; POST /donations/:donation_id/cancel | D | Own donation. Patch pickup_deadline, notes, items subject to lifecycle. Cancel has no fields. |
| GET, POST /predictions/urgency/:donation_id; GET /predictions/urgency/:donation_id/history | D, A | POST no input fields. Outputs item eligibility, urgency, run and model metadata. History supports page. |
| GET, POST /predictions/demand/daily | N, A for GET; N for POST | GET page, ngo_id, start_date, end_date. POST query ngo_id; body demand_date*, actual_meal_demand*, planned_beneficiaries*, daily_capacity_meals*, is_holiday*. |
| GET, PATCH /predictions/demand/daily/:demand_date | N, A for GET; N for PATCH | Query ngo_id. Patch actual_meal_demand, planned_beneficiaries, daily_capacity_meals, is_holiday. |
| POST /predictions/demand/generate | N, A | Query ngo_id; body forecast_date, is_holiday*. Returns forecast. |
| GET /predictions/demand/readiness, /predictions/demand/latest, /predictions/demand/history | N, A | ngo_id, forecast_date; page only for history. Readiness or predictions with forecast/model metadata. |
| GET, POST /inventory | N, A for GET; N for POST | GET page, ngo_id, food_category, status. POST query ngo_id; body food_category*, available_meals*, quantity_kg*, expires_at*. |
| GET, PATCH /inventory/:inventory_id | N, A for GET; N for PATCH | Query ngo_id. Patch accepts create fields individually. Returns batch and status. |
| POST /inventory/:inventory_id/consume; GET /inventory/summary | N for consume; N, A for summary | Query ngo_id. Consume requires consumed_meals*, consumed_quantity_kg*. Summary returns stock totals and breakdowns. |

Donation items require food_type, food_category, quantity_kg, meal_count, prepared_at, usable_until, storage_condition, and packaging_type. Categories: bakery, fruit, non_vegetarian, packaged, vegan, vegetarian. Admin demand requests specify ngo_id; NGO access is scoped to its own profile. Kilograms may be decimal strings or JSON numbers, depending on endpoint.

## Agents, allocations, and delivery

| Method and path | Roles | Inputs and important data |
|---|---|---|
| POST /agents/donations/:donation_id/process | D | Empty body. Returns workflow ID, status, actions, donation status and any allocation summary. |
| GET /agents/donations/:donation_id/executions | D, A | Page, agent_name, status, action. |
| GET /agents/executions; GET /agents/executions/:execution_id | A for list; D, A for detail | List page, agent_name, status, action. Action takes `workflow` or a supported tool action. Records expose workflow correlation, action, outcome, duration, timestamps, recorded tokens and sanitized failure category. |
| GET /allocations; GET /allocations/:allocation_id | D, N, A | Scoped records and items. List page, donation_id, ngo_id, status. Detail includes donation_status and pickup_deadline. |
| GET, POST /allocations/donations/:donation_id | D, N, A for GET; D for POST | POST optional radius_km and candidate_limit. Returns allocation batch and remaining food. NGO reads return their own allocations. |
| POST /allocations/:allocation_id/accept, /allocations/:allocation_id/reject | N | Empty body, assigned NGO only. |
| GET /deliveries/allocations/:allocation_id/candidates | D, A | Volunteers, capacity and straight-line distances for both legs. |
| POST /deliveries/allocations/:allocation_id/assign, /deliveries/allocations/:allocation_id/reassign | D, A | Optional volunteer_id. Omission selects nearest eligible volunteer. Returns task or blocked outcome. Reassignment is pre-pickup only. |
| GET /deliveries; GET /deliveries/:task_id; GET /deliveries/:task_id/events | D, N, V, A | Scoped list (page, status, active, donation_id, allocation_id). Detail includes allocation items, pickup deadline, custody review flag, and authorized locations. Active NGO and volunteer tasks expose pickup. A receiving NGO or assigned active volunteer can see the current destination. The events endpoint also returns recorded events. |
| POST /deliveries/:task_id/pickup, /deliveries/:task_id/transit, /deliveries/:task_id/deliver | V | Empty body, assigned volunteer only. |
| POST /deliveries/:task_id/confirm; POST /deliveries/:task_id/fail | N for confirm; V, A for fail | Empty body. Assigned NGO confirms receipt and inventory transfer. Assigned volunteer or admin records failure. |
| GET /deliveries/donations/:donation_id/status; POST /deliveries/donations/:donation_id/expire-pending | D, A | Logistics and residual supply, or explicit pending acceptance expiry. POST empty body. |

## Notifications and administration

| Method and path | Roles | Inputs and important data |
|---|---|---|
| GET /notifications; GET /notifications/:notification_id | Any | Personal list (page, is_read, notification_type) or detail. Item: id, title, message, notification_type, is_read, created_at. |
| GET /notifications/unread-count | Any | unread_count. |
| PATCH /notifications/:notification_id/read; PATCH /notifications/read-all | Any | Empty body. Updated item or updated_count; both idempotent. |
| GET /admin/profiles/pending; PATCH /admin/profiles/:user_id/verify | A | Pending role profiles; patch is_verified*. |
| GET /admin/dashboard/summary; GET /admin/dashboard/trends | A | All-time counts (including active profiles awaiting verification) and quantities. Trends accept inclusive IST start_date and end_date, from 1 to 366 days. |
| GET /admin/users; GET /admin/users/:user_id; PATCH /admin/users/:user_id/status | A | List page, search, role, is_active and role profile verification status; detail includes profile fields used for verification review. Status requires JSON boolean is_active*. Obligations can block deactivation. |
| GET /admin/donations; GET /admin/donations/:donation_id | A | List page, status, donor_id. Detail includes the donor name and organization, food items and totals, allocations, delivery milestones and custody review flag. |
| GET /admin/ngos; GET /admin/volunteers | A | Page, is_verified, is_active; volunteers also accept is_available. Both lists include account name and activity. |
| GET /admin/reports/impact, /admin/reports/agents, /admin/reports/logistics | A | Impact start_date and end_date select an inclusive IST donation cohort; receipt-event trends are separate. Agents and logistics use recorded outcomes. Logistics includes average assignment-to-pickup and pickup-to-delivery seconds for confirmed deliveries with valid timestamps. |
| GET /admin/monitoring/exceptions | A | Page, category. Read-only expiry, unassigned delivery, failure, custody and agent exceptions. |

## Status values

- **Donation:** CREATED, PRIORITIZED, MATCHED, ALLOCATED, ACCEPTED, VOLUNTEER_ASSIGNED, PICKED_UP, IN_TRANSIT, DELIVERED, COMPLETED, CANCELLED, EXPIRED, REJECTED, FAILED.
- **Allocation:** PENDING, ACCEPTED, REJECTED, CANCELLED, EXPIRED, IN_DELIVERY, COMPLETED, FAILED.
- **Delivery:** ASSIGNED, PICKED_UP, IN_TRANSIT, DELIVERED, CONFIRMED, CANCELLED, FAILED.
- **Agent execution:** RUNNING, COMPLETED, BLOCKED, FAILED.
- **Notifications:** ACCOUNT_ACTIVATED, ACCOUNT_DEACTIVATED, PROFILE_VERIFIED, PROFILE_VERIFICATION_REVOKED, DONATION_PRIORITIZED, DONATION_REJECTED, DONATION_EXPIRED, DONATION_COMPLETED, ALLOCATION_CREATED, ALLOCATION_ACCEPTED, ALLOCATION_REJECTED, ALLOCATION_EXPIRED, VOLUNTEER_ASSIGNED, VOLUNTEER_REASSIGNED, ASSIGNMENT_REMOVED, DELIVERY_PICKED_UP, DELIVERY_IN_TRANSIT, DELIVERY_DELIVERED, DELIVERY_CONFIRMED, DELIVERY_FAILED, DELIVERY_EXPIRED.

Only confirmed NGO receipts count as redistributed food. Residual food stays separate from delivered quantities. Post-pickup failure may require manual custody review.
