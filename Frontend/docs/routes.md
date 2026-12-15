# FoodBridge AI Route Architecture

## Route Definitions

All routes are defined in `src/routes/AppRoutes.jsx`.

### Route Protection Levels

| Level | Description | Access |
|-------|-------------|--------|
| Public | No authentication required | Anyone |
| Protected | Authentication required | Logged-in users |
| Role-Gated | Authentication + role check | Specific role |
| Admin-Only | Authentication + ADMIN role | Admin users |

### Route Table

| Path | Component | Layout | Protection | Notes |
|------|-----------|--------|------------|-------|
| `/` | LandingPage | PublicLayout | Public | Marketing landing page |
| `/login` | LoginPage | PublicLayout | Public | User authentication |
| `/register` | RegisterPage | PublicLayout | Public | Role selection page |
| `/register/:role` | RoleSelectionPage | PublicLayout | Public | Role-specific registration form |
| `/donor/dashboard` | DonorDashboard | DashboardLayout | DONOR | Donor main dashboard |
| `/donor/donations` | DonationHistory | DashboardLayout | DONOR | Paginated, filterable donation history |
| `/donor/donations/new` | CreateDonation | DashboardLayout | DONOR | Multi-item donation wizard |
| `/donor/donations/:id` | DonationDetail | DashboardLayout | DONOR | Details, urgency, processing, allocations, and delivery tracking |
| `/donor/donations/:id/edit` | CreateDonation | DashboardLayout | DONOR | Edit an eligible donation |
| `/donor/urgency` | Redirect | DashboardLayout | DONOR | Opens My Donations to choose the donation to inspect |
| `/donor/analytics` | DonorDashboard | DashboardLayout | DONOR | Alias for dashboard |
| `/ngo/dashboard` | NgoDashboard | DashboardLayout | NGO | NGO main dashboard |
| `/ngo/discover` | Redirect | DashboardLayout | NGO | Opens incoming allocations |
| `/ngo/allocations`, `/ngo/allocations/:id` | NgoAllocations | DashboardLayout | NGO | Scoped allocation history, details, and decisions |
| `/ngo/demand`, `/ngo/demand/records/new`, `/ngo/demand/records/:date` | NgoDemand, DailyDemandRecord | DashboardLayout | NGO | Completed-day records and model forecasting |
| `/ngo/capacity` | NgoCapacity | DashboardLayout | NGO | Backend effective demand and a link to profile settings |
| `/ngo/inventory`, `/ngo/inventory/new`, `/ngo/inventory/:id` | NgoInventory | DashboardLayout | NGO | Stock summary, batches, corrections, and consumption |
| `/ngo/deliveries`, `/ngo/deliveries/:id` | DeliveryPortal | DashboardLayout | NGO | Incoming tasks, events, and receipt confirmation |
| `/volunteer/dashboard` | VolunteerDashboard | DashboardLayout | VOLUNTEER | Volunteer main dashboard |
| `/volunteer/tasks`, `/volunteer/tasks/:id` | DeliveryPortal | DashboardLayout | VOLUNTEER | Assigned and historical tasks with delivery actions |
| `/volunteer/route` | DeliveryPortal | DashboardLayout | VOLUNTEER | Active task list with links to authorized locations |
| `/account` | AccountSettings | DashboardLayout | Protected | Account, role profile, address, and password settings |
| `/agents`, `/agents/:id` | AgentCenter | DashboardLayout | DONOR or ADMIN | Donation-scoped execution history |
| `/notifications`, `/notifications/:id` | NotificationInbox | DashboardLayout | Protected | Personal notification list and detail |
| `/admin/dashboard` | AdminDashboard | DashboardLayout | ADMIN | Platform totals and IST trends |
| `/admin/users`, `/admin/users/:id` | UserDirectory, UserDetail | DashboardLayout | ADMIN | Directory, account status and profile review |
| `/admin/profiles` | PendingProfiles | DashboardLayout | ADMIN | Active profiles awaiting verification |
| `/admin/donations`, `/admin/donations/:id` | DonationMonitor, AdminDonationDetail | DashboardLayout | ADMIN | Donation and delivery monitoring |
| `/admin/ngos`, `/admin/volunteers` | NgoDirectory, VolunteerDirectory | DashboardLayout | ADMIN | Receiving capacity and volunteer availability |
| `/admin/analytics` | ImpactReport | DashboardLayout | ADMIN | Donation-cohort impact and all-time delivery success |
| `/admin/agents`, `/admin/agents/:id` | AdminAgents | DashboardLayout | ADMIN | Platform-wide history and execution detail |
| `/admin/logistics`, `/admin/exceptions` | LogisticsReport, ExceptionMonitor | DashboardLayout | ADMIN | Delivery outcomes and read-only operational exceptions |
| `*` | NotFound | - | - | 404 fallback page |

## ProtectedRoute Implementation

### Authentication Check
```javascript
const ProtectedRoute = ({ requiredRole }) => {
  const { restoring, user } = useAuth();

  if (restoring) {
    return <p role="status">Restoring your session...</p>;
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  // ...
};
```

### Authorization Logic
- If `requiredRole` is specified, the backend identity must match that role
- Mismatched role renders `<Forbidden />` component
- The admin portal requires ADMIN

### Route Nesting Strategy
- Each portal group checks authentication and its required role before rendering the dashboard layout
- Agent Center requires a donor or admin account. The notification inbox is shared by all authenticated roles.

## Navigation Patterns

### Sidebar Navigation
- DashboardLayout provides role-specific sidebar with navigation links
- DashboardLayout defines role-specific links. The admin sidebar and command palette share `adminNavigation.js`.
- Active links use the router pathname.
- Mobile drawer navigation with slide-in animation

### Command Palette
- Global navigation accessible via Ctrl+K
- Filterable list of available actions
- Context-aware (shows role-appropriate actions)
- Escape key closes palette
- Click-outside closes palette

### Breadcrumbs
- Not currently implemented
- Could be added as a shared component for complex flows

### Direct Navigation
- Login success redirects to `/${role.toLowerCase()}/dashboard`
- Registration success redirects to `/${role.toLowerCase()}/dashboard`
- Logout redirects to `/login`
- All internal navigation uses `Link` component from React Router

## Route Edge Cases

### Unauthenticated Access
- Attempting to access protected routes redirects to `/login`
- `replace` prop used to prevent back-navigation to protected pages
- Session restoration uses a refresh JWT in sessionStorage and retrieves identity from Flask via `/auth/me`.

### Role Mismatch
- User accessing wrong role dashboard sees 403 Forbidden page
- Admin users need the role required by the route.
- Forbidden page provides link back to home

### Invalid Routes
- Unknown paths render NotFound component
- NotFound page provides link to home
- No automatic redirect from invalid routes

### Session Expiry
- Not currently implemented
- No token refresh mechanism
- User data persists until explicit logout

## Route Maintenance Notes

### Adding New Routes
1. Import component at top of AppRoutes.jsx
2. Add Route element within appropriate Route group
3. Apply ProtectedRoute wrapper as needed
4. Add requiredRole prop if role-gated
5. Update roleConfig in DashboardLayout if adding sidebar link

### Legacy links
- `/donor/urgency` opens My Donations to select a donation.
- `/donor/analytics` still renders the donor dashboard.
- `/ngo/discover` opens incoming allocations.
