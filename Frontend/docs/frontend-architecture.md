# FoodBridge AI Frontend Architecture

## Architectural Overview

The FoodBridge AI frontend follows a modular, role-based architecture with clear separation of concerns. The application is structured around user roles (Donor, NGO, Volunteer, Admin) with shared components and layouts.

### Core Architectural Principles
1. **Role-Based Isolation**: Each user role has dedicated pages and services
2. **Composition Over Inheritance**: UI built from reusable, composable components
3. **Context-Driven State**: Global state managed via React Context API
4. **Route-Guarded Navigation**: Protected routes enforce role-based access
5. **Flask-backed operations**. All four role portals and the shared notification inbox use the API.

## Layered Architecture

### Presentation Layer
- **Pages**: Role-specific views organized in `src/pages/`
- **Layouts**: Wrapper components providing consistent structure (`src/layouts/`)
- **Components**: Reusable UI primitives (`src/components/ui/`) and shared components (`src/components/common/`)

### State Management Layer
- **AuthContext**: Manages authenticated identity, session restoration, sign-in and logout
- **AppContext** manages theme and command palette state.
- **NotificationContext** handles personal unread counts and read actions for the authenticated dashboard.
- **Browser storage** keeps the theme in localStorage and the refresh token in tab-scoped sessionStorage.

### Service Layer
- **Donor Service**: Uses the shared Axios client for donations, urgency, processing, allocations, and delivery reads
- **Operations Service**: Uses the shared Axios client for NGO demand, inventory, allocations, volunteer availability, dispatch, and deliveries
- **Admin and notification services** use the same Axios client and backend authorization.

### Routing Layer
- **AppRoutes.jsx**: Central route definition with protection logic
- **ProtectedRoute Component**: Wrapper for route-level authentication and authorization

### Asset Layer
- **Static Assets**: Images, videos in `public/` and referenced in components
- **Styles**: TailwindCSS configuration and global styles in `src/index.css`

## Component Architecture

### UI Component Hierarchy
```
Application
├── Layout (PublicLayout || DashboardLayout)
│   ├── Header/Navigation
│   ├── Sidebar (DashboardLayout only)
│   ├── Main Content Area (Outlet for routes)
│   └── Footer (PublicLayout only)
├── Route-Specific Pages
│   ├── Dashboard Views
│   ├── Form Pages
│   └── Informational Pages
├── Shared Components
│   ├── Button, Card, Badge (primitives)
│   └── CommandPalette (global utility)
└── Context Providers
    ├── AuthProvider
    └── AppProvider
```

### Component Responsibilities

#### Layout Components
- **PublicLayout**: Marketing site layout with animated navbar, hero sections, footer
- **DashboardLayout**: Authenticated app layout with collapsible sidebar, topnav, main content

#### UI Primitives
- **Button**: Styled button with variants (primary, secondary, accent, danger, ghost, link)
- **Card**: Container component with elevation, hover effects, and motion capabilities
- **Badge**: Status indicator with color variants (default, success, warning, danger, info, teal, premium)

#### Shared Components
- **CommandPalette**: Global search/navigation accessible via Ctrl+K

#### Page Components
- Role-specific dashboards with statistics, data tables, and action buttons
- Form components with validation and multi-step wizards
- Data visualization components using Recharts
- Interactive maps using React Leaflet

## State Management Approach

### AuthContext
Manages:
- Server-returned identity and restoration state
- Login and local logout
- Public registration through the auth service

### AppContext
Manages:
- Theme preference (light/dark/system)
- Command palette open/closed state
- Theme persistence to localStorage
- System preference detection via `window.matchMedia`

### Local Storage Patterns
- Legacy mock identity is removed at startup.
- Theme preference: `'theme'` key
- Operational records load from Flask. Browser storage preserves the theme and session data.
- A tab-scoped pending workflow marker lets a donation page check Flask's persisted state after an interrupted processing request.

## Routing Architecture

### Route Protection Strategy
1. **Public Routes**: Landing, login, register, role selection
2. **Protected Routes**: All role-specific pages requiring authentication
3. **Role-Gated Routes**: Within protected routes, additional role validation
4. **Admin-Only Routes**: Require ADMIN role specifically
5. **Fallback Routes**: 404 page for unmatched paths

### ProtectedRoute Implementation
- Checks authentication status via AuthContext
- Redirects unauthenticated users to login
- Checks role requirements against current user
- Shows Forbidden component for insufficient privileges
- Renders children for authorized access

### Route Structure
```
Public Routes:
- "/" -> LandingPage
- "/login" -> LoginPage
- "/register" -> RegisterPage
- "/register/:role" -> RoleSelectionPage

Protected Role Routes:
Donor:
- "/donor/dashboard" -> DonorDashboard
- "/donor/donations" -> DonationHistory
- "/donor/donations/new" -> CreateDonation
- "/donor/donations/:id" -> DonationDetail
- "/donor/donations/:id/edit" -> CreateDonation
- "/donor/analytics" -> DonorDashboard (alias)

NGO:
- "/ngo/dashboard" -> NgoDashboard
- "/ngo/allocations" -> NgoAllocations
- "/ngo/demand" -> NgoDemand
- "/ngo/capacity" -> NgoCapacity
- "/ngo/inventory" -> NgoInventory
- "/ngo/deliveries" -> DeliveryPortal

Volunteer:
- "/volunteer/dashboard" -> VolunteerDashboard
- "/volunteer/tasks" and "/volunteer/route" -> DeliveryPortal

Shared authenticated pages:
- "/account" -> AccountSettings
- "/notifications" and "/notifications/:id" -> NotificationInbox
- "/agents" and "/agents/:id" -> AgentCenter (donor/admin execution history)

Admin:
- "/admin/dashboard" -> AdminDashboard
- Remaining admin routes are listed in routes.md.

Fallback:
- "*" -> NotFound
```

## Styling Architecture

### TailwindCSS Configuration
- Custom color palette with brand semantics (emerald, amber, brand, cream, charcoal)
- Extended font families (Plus Jakarta Sans, Inter)
- Custom box shadows (premium, emerald-glow, amber-glow)
- Dark mode support via class strategy
- Responsive breakpoints following Tailwind defaults

### CSS Layering Approach
- `@tailwind base;` - Base styles including custom scrollbars and typography utilities
- `@tailwind components;` - Component base styles
- `@tailwind utilities;` - Utility classes
- Custom utilities in `src/index.css`:
  - Gradient text helpers
  - Glassmorphism helpers
  - Scroll reveal animations
  - Background glow effects
  - React Leaflet overrides

### Animation System
- Framer Motion for page transitions and micro-interactions
- Variant-based animations for consistency
- Viewport-based animations using `useInView` hook
- Preset motion configurations for reusable patterns
- Hover, tap, and focus animations throughout UI

## Data Flow Patterns

### User Interaction Flow
1. User interacts with UI component
2. Component state updated via React hooks (useState, useReducer)
3. Side effects triggered via useEffect (data fetching, subscriptions)
4. Service methods send requests to Flask through the shared Axios client.
5. The shared API client sends authorized operations to Flask and normalizes validation errors
6. Component state updated with new data
7. UI re-renders with updated information

### Service Interaction Pattern
- Services use the shared Axios client for Flask requests.
- Consistent error handling patterns (try/catch in components)
- Loading states managed locally in components
- Success states trigger navigation or UI updates
- Operational mutations persist in PostgreSQL. The delivery UI refreshes the stored task and events after each mutation attempt.

### Data Refresh
- The notification bell polls the personal unread count once per minute while the dashboard tab is visible. Read actions refresh the count and current results.
- Dashboard components refresh data on mount/useEffect
- Agent Center shows recorded actions, statuses, durations, and available token usage from the scoped execution endpoints.
- Donation processing has a 100-second request timeout and checks persisted donation, allocation, and execution state after an ambiguous result.

## Performance Considerations

### Code Splitting
- Vite automatic code splitting
- Dynamic imports not heavily utilized (small bundle size)
- Route-based splitting implicit in React Router

### Asset Optimization
- Images optimized and served via Vite
- The hero uses a decorative local MP4 with an existing dark fallback. See the [media provenance and release checks](../../Documentation/RELEASE_VERIFICATION.md#release-media-remediation).
- Icons sourced from Lucide React (tree-shakable)
- Fonts loaded via Google Fonts with preconnect hints

### Rendering Optimization
- React 18 concurrent rendering features not explicitly utilized
- Memoization not extensively applied (components relatively small)
- Directory, execution history, and notification lists use server pagination.
- Efficient re-renders through proper state localization

### Bundle Analysis
- Dependencies: React ecosystem, Tailwind, Framer Motion, Lucide, Sonner, etc.
- Development experience prioritized over micro-optimizations
- Production build includes minification and asset hashing

## Security Considerations

### Authentication Security
- The shared Axios client uses `VITE_API_BASE_URL`, defaults to `http://127.0.0.1:5000/api/v1`, and times out after 10 seconds.
- Access tokens live in memory. A refresh JWT in tab-scoped sessionStorage enables reload restoration and is readable by JavaScript running on the frontend origin. XSS can expose it.
- Local logout clears browser session state. Issued JWTs remain valid until expiry under the current backend contract.
- Submitted passwords are sent to Flask for authentication or registration and are kept out of application storage.
- Frontend role guards supplement Flask authorization on each protected API request.

### Data Security
- Flask scopes each notification query and read action to the signed-in recipient. In-flight notification responses are bound to their originating session.
- No sensitive data encryption
- XSS prevention through React's automatic escaping

### Dependency Security
- npm audit not performed in this environment
- Dependencies appear to be recent versions

## Accessibility Implementation

### Semantic Structure
- Proper heading hierarchy in pages
- Landmark elements (header, nav, main, footer)
- Button elements for actions
- Form elements with proper labels

### Keyboard Navigation
- Tab-order logical in forms and navigation
- Escape key closes modals/command palette
- Ctrl+K opens command palette globally
- Focus management in modals and dialogs

### Visual Accessibility
- Contrast-friendly palettes are used. Formal accessibility conformance remains unverified.
- Focus rings visible on interactive elements
- Scalable units (rem, em) used throughout
- Responsive design for various viewport sizes
- Reduced motion respects system preferences

### ARIA Attributes
- Limited use (mostly implicit through semantic HTML)
- Button labels clear and descriptive
- Icon buttons have accessible labels through context
- Form fields properly associated with labels

## Internationalization Readiness

### Current State
- No i18n framework implemented
- All text hardcoded in English
- Date formats hardcoded (ISO strings, locale-specific display)
- Number formatting not abstracted
- Right-to-left (RTL) not considered

### Potential Improvement Points
- Extract strings to translation files
- Use react-i18next or similar framework
- Implement locale-based date/number formatting
- Consider dir attribute for RTL support
