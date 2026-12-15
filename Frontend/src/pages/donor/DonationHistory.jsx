import React, { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Package, Plus } from 'lucide-react';
import Card from '../../components/ui/Card';
import Badge from '../../components/ui/Badge';
import { Field, Pagination, ResourceState, useResource } from '../../components/common/ApiState';
import { listDonations } from '../../services/donorService';
import { donationStatuses, formatIST, readable } from '../../utils/donationFields';

export function DonationRows({ donations }) {
  if (!donations.length) return <p className="text-sm text-slate-500">No donations found.</p>;
  return <ul className="divide-y divide-slate-200 dark:divide-slate-800">
    {donations.map(donation => <li key={donation.id}>
      <Link to={'/donor/donations/' + donation.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg py-3 hover:text-emerald-600 focus-visible:outline-emerald-500">
        <div className="min-w-0">
          <p className="font-semibold">{donation.items.map(item => readable(item.food_type)).slice(0, 3).join(', ')}
            {donation.total_items > 3 ? ' +' + (donation.total_items - 3) : ''}</p>
          <p className="text-xs text-slate-500">{donation.total_meals} meals · {donation.total_quantity_kg} kg · {formatIST(donation.created_at)}</p>
        </div>
        <div className="flex items-center gap-2"><Badge>{readable(donation.status)}</Badge><ArrowRight size={16} /></div>
      </Link>
    </li>)}
  </ul>;
}

export default function DonationHistory() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('');
  const load = useCallback(() => listDonations({ page, per_page: 10, ...(status ? { status } : {}) }), [page, status]);
  const resource = useResource(load);
  return <div className="max-w-5xl space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="flex items-center gap-2 text-3xl font-bold"><Package /> My Donations</h1>
      <Link className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-3 font-bold text-white hover:bg-emerald-700"
        to="/donor/donations/new"><Plus size={17} /> Create donation</Link>
    </div>
    <Card className="space-y-4">
      <div className="max-w-xs"><Field name="status" label="Filter by status" value={status}
        onChange={event => { setStatus(event.target.value); setPage(1); }}
        options={[[ '', 'All statuses' ], ...donationStatuses.map(value => [value, readable(value)])]} /></div>
      <ResourceState resource={resource}>{data => <>
        <p className="text-sm text-slate-500">{data.pagination.total} {data.pagination.total === 1 ? 'donation' : 'donations'}</p>
        <DonationRows donations={data.donations} />
        <Pagination meta={data.pagination} onPage={setPage} />
      </>}</ResourceState>
    </Card>
  </div>;
}
