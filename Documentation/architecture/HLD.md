# FoodBridge AI — High-level design

## Objective
Redistribute surplus food through coordinated donors, NGOs and volunteers, supported by urgency classification, NGO demand forecasting and auditable allocation decisions. Admins oversee verification and operations.

```text
React.js (JavaScript): Donor | NGO | Volunteer | Admin
                         |
                 Flask REST /api/v1
                         |
                 Authentication / RBAC
                         |
     Donation intake --- NGO demand --- Volunteer availability
            |                |                 |
      Eligibility + ML       ML forecast       |
            +----------------+                 |
                         |                     |
                 Matching / Allocation --------+
                         |
                 Agent orchestration
                         |
                 Pickup / Delivery / Tracking
                         |
                 Notifications / Analytics
                         |
                  PostgreSQL + PostGIS
```

All four React portals use these Flask services in the verified academic MVP. PostgreSQL/PostGIS carries the operational state across roles.

## Functional modules
User management/authentication; RBAC; donor management; NGO management; volunteer management; donation urgency prediction; NGO demand prediction; intelligent NGO matching; food allocation; agent orchestration; volunteer assignment/routing; donation tracking; notifications; admin monitoring; analytics/reporting.

## Workflow
Validate donation and eligibility before urgency prediction. Independently forecast next-day gross NGO demand. Match eligible donations using location, demand, capacity and operational constraints. Reserve allocations transactionally, obtain NGO acceptance, assign a volunteer, record pickup and delivery, and update inventory on confirmed receipt. A donor can ask the central Groq orchestrator to invoke authorized tools from six logical agent groups. Deterministic allocation is implemented in the Flask services. Separate allocation and delivery state machines support split donations.

## Roles
Donor manages own donations; NGO manages own demand/inventory and accepts allocations; volunteer handles assigned delivery tasks; admin verifies organizations and monitors operations. All permissions require backend enforcement and ownership checks.

## Models
Urgency: scaled logistic regression, synthetic 10,000 records, reported test accuracy 90.9%. Demand: LightGBM next-day gross demand, synthetic data, reported test MAE 42.65 meals and WAPE 5.68%. Neither model is validated on real-world operations. Food eligibility rules are not a guarantee of food safety.

## Deployment plan
Windows-host Flask and React for development; Docker PostgreSQL/PostGIS and pgAdmin with persistent volumes. Later background workers, shared rate storage and deployment hardening as required. Security, auditability, transaction integrity, reproducibility and recoverability are design goals, not verified production guarantees.
