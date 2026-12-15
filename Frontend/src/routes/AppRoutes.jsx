import React, { lazy } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import PublicLayout from '../layouts/PublicLayout';
import DashboardLayout from '../layouts/DashboardLayout';
import LandingPage from '../pages/landing/LandingPage';
import LoginPage from '../pages/auth/LoginPage';
import RegisterPage from '../pages/auth/RegisterPage';
import RoleSelectionPage from '../pages/auth/RoleSelectionPage';
import DonorDashboard from '../pages/donor/DonorDashboard';
import CreateDonation from '../pages/donor/CreateDonation';
import DonationHistory from '../pages/donor/DonationHistory';
import DonationDetail from '../pages/donor/DonationDetail';
import AccountSettings from '../pages/account/AccountSettings';
import AgentCenter from '../pages/agents/AgentCenter';
import Forbidden from '../pages/common/Forbidden';
import NotFound from '../pages/common/NotFound';
import { NotificationInbox } from '../pages/notifications/Notifications';

const NgoDashboard = lazy(() => import('../pages/ngo/NgoDashboard'));
const NgoCapacity = lazy(() => import('../pages/ngo/NgoDashboard').then(module => ({ default: module.NgoCapacity })));
const NgoAllocations = lazy(() => import('../pages/ngo/NgoAllocations'));
const NgoInventory = lazy(() => import('../pages/ngo/NgoInventory'));
const NgoDemand = lazy(() => import('../pages/ngo/NgoDemand'));
const DailyDemandRecord = lazy(() => import('../pages/ngo/NgoDemand').then(module => ({ default: module.DailyDemandRecord })));
const VolunteerDashboard = lazy(() => import('../pages/volunteer/VolunteerDashboard'));
const DeliveryPortal = lazy(() => import('../pages/operations/DeliveryPortal'));
const AdminDashboard = lazy(() => import('../pages/admin/AdminDashboard'));
const ImpactReport = lazy(() => import('../pages/admin/AdminDashboard').then(module => ({ default: module.ImpactReport })));
const LogisticsReport = lazy(() => import('../pages/admin/AdminDashboard').then(module => ({ default: module.LogisticsReport })));
const AdminAgents = lazy(() => import('../pages/admin/AdminAgents'));
const UserDirectory = lazy(() => import('../pages/admin/AdminUsers').then(module => ({ default: module.UserDirectory })));
const UserDetail = lazy(() => import('../pages/admin/AdminUsers').then(module => ({ default: module.UserDetail })));
const PendingProfiles = lazy(() => import('../pages/admin/AdminUsers').then(module => ({ default: module.PendingProfiles })));
const DonationMonitor = lazy(() => import('../pages/admin/AdminOperations').then(module => ({ default: module.DonationMonitor })));
const AdminDonationDetail = lazy(() => import('../pages/admin/AdminOperations').then(module => ({ default: module.AdminDonationDetail })));
const NgoDirectory = lazy(() => import('../pages/admin/AdminOperations').then(module => ({ default: module.NgoDirectory })));
const VolunteerDirectory = lazy(() => import('../pages/admin/AdminOperations').then(module => ({ default: module.VolunteerDirectory })));
const ExceptionMonitor = lazy(() => import('../pages/admin/AdminOperations').then(module => ({ default: module.ExceptionMonitor })));

// Route protection
const ProtectedRoute = ({ requiredRole, allowedRoles }) => {
  const { restoring, user } = useAuth();

  if (restoring) {
    return <p role="status" className="p-8 text-center text-sm">Restoring your session...</p>;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if ((requiredRole && user.role !== requiredRole) || (allowedRoles && !allowedRoles.includes(user.role))) {
    return <Forbidden />;
  }

  return <DashboardLayout />;
};

const AppRoutes = () => {
  return (
    <Routes>
      {/* Public Routes */}
      <Route element={<PublicLayout />}>
        <Route path="/" element={<LandingPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/register/:role" element={<RoleSelectionPage />} />
      </Route>

      {/* Donor Routes */}
      <Route element={<ProtectedRoute requiredRole="DONOR" />}>
        <Route path="/donor/dashboard" element={<DonorDashboard />} />
        <Route path="/donor/donations" element={<DonationHistory />} />
        <Route path="/donor/donations/new" element={<CreateDonation />} />
        <Route path="/donor/donations/:id" element={<DonationDetail />} />
        <Route path="/donor/donations/:id/edit" element={<CreateDonation />} />
        <Route path="/donor/urgency" element={<Navigate to="/donor/donations" replace />} />
        <Route path="/donor/analytics" element={<DonorDashboard />} />
      </Route>

      {/* NGO Routes */}
      <Route element={<ProtectedRoute requiredRole="NGO" />}>
        <Route path="/ngo/dashboard" element={<NgoDashboard />} />
        <Route path="/ngo/discover" element={<Navigate to="/ngo/allocations" replace />} />
        <Route path="/ngo/allocations" element={<NgoAllocations />} />
        <Route path="/ngo/allocations/:id" element={<NgoAllocations />} />
        <Route path="/ngo/demand" element={<NgoDemand />} />
        <Route path="/ngo/demand/records/new" element={<DailyDemandRecord create />} />
        <Route path="/ngo/demand/records/:date" element={<DailyDemandRecord />} />
        <Route path="/ngo/capacity" element={<NgoCapacity />} />
        <Route path="/ngo/inventory" element={<NgoInventory />} />
        <Route path="/ngo/inventory/new" element={<NgoInventory create />} />
        <Route path="/ngo/inventory/:id" element={<NgoInventory />} />
        <Route path="/ngo/deliveries" element={<DeliveryPortal />} />
        <Route path="/ngo/deliveries/:id" element={<DeliveryPortal />} />
      </Route>

      {/* Volunteer Routes */}
      <Route element={<ProtectedRoute requiredRole="VOLUNTEER" />}>
        <Route path="/volunteer/dashboard" element={<VolunteerDashboard />} />
        <Route path="/volunteer/tasks" element={<DeliveryPortal />} />
        <Route path="/volunteer/tasks/:id" element={<DeliveryPortal />} />
        <Route path="/volunteer/route" element={<DeliveryPortal mapView />} />
      </Route>

      {/* Shared authenticated routes */}
      <Route element={<ProtectedRoute />}>
        <Route path="/account" element={<AccountSettings />} />
        <Route path="/notifications" element={<NotificationInbox />} />
        <Route path="/notifications/:id" element={<NotificationInbox />} />
      </Route>
      <Route element={<ProtectedRoute allowedRoles={['DONOR', 'ADMIN']} />}>
        <Route path="/agents" element={<AgentCenter />} />
        <Route path="/agents/:id" element={<AgentCenter />} />
      </Route>

      {/* Admin Routes */}
      <Route element={<ProtectedRoute requiredRole="ADMIN" />}>
        <Route path="/admin/dashboard" element={<AdminDashboard />} />
        <Route path="/admin/users" element={<UserDirectory />} />
        <Route path="/admin/users/:id" element={<UserDetail />} />
        <Route path="/admin/profiles" element={<PendingProfiles />} />
        <Route path="/admin/donations" element={<DonationMonitor />} />
        <Route path="/admin/donations/:id" element={<AdminDonationDetail />} />
        <Route path="/admin/ngos" element={<NgoDirectory />} />
        <Route path="/admin/volunteers" element={<VolunteerDirectory />} />
        <Route path="/admin/analytics" element={<ImpactReport />} />
        <Route path="/admin/agents" element={<AdminAgents />} />
        <Route path="/admin/agents/:id" element={<AdminAgents />} />
        <Route path="/admin/logistics" element={<LogisticsReport />} />
        <Route path="/admin/exceptions" element={<ExceptionMonitor />} />
      </Route>

      {/* Catch All */}
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
};

export default AppRoutes;
