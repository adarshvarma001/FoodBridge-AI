import { BarChart3, Bot, Building2, CircleAlert, ClipboardList, LayoutDashboard, Package, Truck, Users, UserCheck } from 'lucide-react';

export const adminLinks = [
  { name: 'Dashboard', href: '/admin/dashboard', icon: LayoutDashboard },
  { name: 'User management', href: '/admin/users', icon: Users },
  { name: 'Profile verification', href: '/admin/profiles', icon: UserCheck },
  { name: 'Donation monitoring', href: '/admin/donations', icon: Package },
  { name: 'NGO management', href: '/admin/ngos', icon: Building2 },
  { name: 'Volunteer management', href: '/admin/volunteers', icon: ClipboardList },
  { name: 'Impact analytics', href: '/admin/analytics', icon: BarChart3 },
  { name: 'Agent monitoring', href: '/admin/agents', icon: Bot },
  { name: 'Logistics reporting', href: '/admin/logistics', icon: Truck },
  { name: 'Operational exceptions', href: '/admin/exceptions', icon: CircleAlert },
];
