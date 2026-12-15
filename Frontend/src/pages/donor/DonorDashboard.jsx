import React from 'react';
import { Link } from 'react-router-dom';
import { ClipboardList, Package, Plus, ShieldCheck, Weight } from 'lucide-react';
import Card from '../../components/ui/Card';
import { ResourceState, useResource } from '../../components/common/ApiState';
import { apiClient } from '../../services/apiClient';
import { listDonations } from '../../services/donorService';
import { readable } from '../../utils/donationFields';
import { DonationRows } from './DonationHistory';

const loadRecent = () => listDonations({ per_page: 5 });
const loadProfile = () => apiClient.get('/donors/me');
const nextSteps = {
  CREATED: 'Generate urgency or process donation',
  PRIORITIZED: 'Review urgency and process donation',
  MATCHED: 'Review matching and allocation status',
  ALLOCATED: 'Waiting for NGO responses',
  ACCEPTED: 'Check volunteer assignment',
  DELIVERED: 'Waiting for NGO receipt confirmation',
};

function Stat({ title, value, icon: Icon }) {
  return <Card className="space-y-2"><Icon className="text-emerald-600" size={22} />
    <p className="text-sm text-slate-500">{title}</p><p className="text-2xl font-bold">{value}</p>
  </Card>;
}

export default function DonorDashboard() {
  const recent = useResource(loadRecent);
  const profile = useResource(loadProfile);
  return <div className="max-w-6xl space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-3xl font-bold">Donor Dashboard</h1>
      <Link to="/donor/donations/new" className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-3 font-bold text-white hover:bg-emerald-700">
        <Plus size={18} /> Create donation
      </Link>
    </div>
    <ResourceState resource={profile}>{data => <Card className="flex flex-wrap items-center gap-3" padding="p-4">
      <ShieldCheck className="text-emerald-600" size={23} />
      <div className="flex-1 min-w-44">
        <h2 className="font-bold">{data.organization_name || 'Donor profile'}</h2>
        <p className="text-sm">{data.is_verified ? 'Verified profile' : 'Unverified profile'}
          {!data.address ? ' · Pickup address needed' : ''}</p>
      </div>
      <Link to="/account" className="text-emerald-600 underline">Manage profile</Link>
    </Card>}</ResourceState>
    <ResourceState resource={recent}>{({ donations, pagination }) => {
      const totals = donations.reduce((sum, donation) => ({
        meals: sum.meals + donation.total_meals, kg: sum.kg + donation.total_quantity_kg,
      }), { meals: 0, kg: 0 });
      const counts = {};
      donations.forEach(donation => { counts[donation.status] = (counts[donation.status] || 0) + 1; });
      const actions = donations.filter(donation => nextSteps[donation.status]);
      return <>
        <div className="grid gap-4 sm:grid-cols-3">
          <Stat title="Total donations" value={pagination.total} icon={Package} />
          <Stat title="Meals in recent donations" value={totals.meals} icon={ClipboardList} />
          <Stat title="Kilograms in recent donations" value={Number(totals.kg.toFixed(2))} icon={Weight} />
        </div>
        <div className="grid gap-4 xl:grid-cols-3">
          <Card className="space-y-3 xl:col-span-2">
            <div className="flex flex-wrap justify-between gap-2"><h2 className="text-lg font-bold">Recent donations</h2>
              <Link to="/donor/donations" className="text-emerald-600 underline">View all</Link></div>
            <DonationRows donations={donations} />
          </Card>
          <Card className="space-y-3">
            <h2 className="text-lg font-bold">Recent status breakdown</h2>
            <p className="text-sm text-slate-500">Latest {donations.length} donations</p>
            {Object.entries(counts).map(([status, count]) => <p key={status} className="flex justify-between text-sm"><span>{readable(status)}</span><strong>{count}</strong></p>)}
          </Card>
        </div>
        <Card className="space-y-3"><h2 className="text-lg font-bold">Pending steps in recent donations</h2>
          {actions.length ? <ul className="space-y-2 text-sm">{actions.map(donation => <li key={donation.id}>
            <Link className="text-emerald-600 underline" to={'/donor/donations/' + donation.id}>{nextSteps[donation.status]}</Link>
            {' · '}{donation.total_meals} meals
          </li>)}</ul> : <p className="text-sm text-slate-500">No pending steps in your recent donations.</p>}
        </Card>
      </>;
    }}</ResourceState>
  </div>;
}
