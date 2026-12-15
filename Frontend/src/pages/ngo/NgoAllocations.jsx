import React, { useCallback, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import Badge from '../../components/ui/Badge';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Field, Pagination, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationConfirmation, OperationFeedback } from '../../components/common/OperationFeedback';
import { decideAllocation, getAllocation, listAllocations, listDeliveries, ngoProfile } from '../../services/operationsService';
import { allocationDecisions, allocationStatuses } from '../../utils/deliveryState';
import { formatIST, readable } from '../../utils/donationFields';

export function AllocatedFood({ allocation }) {
  return <div className="space-y-2">
    <p className="font-semibold">{allocation.allocated_meals} allocated meals · {allocation.allocated_quantity_kg} kg</p>
    <ul className="space-y-2">
      {allocation.items.map(item => <li key={item.donation_item_id} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-slate-800">
        <strong>{readable(item.food_type)} · {readable(item.food_category)}</strong>
        <p>{item.allocated_meals} meals · {item.allocated_quantity_kg} kg</p>
        <p>Usable until {formatIST(item.usable_until)}</p>
      </li>)}
    </ul>
  </div>;
}

function AllocationDetail({ id }) {
  const load = useCallback(() => Promise.all([getAllocation(id), ngoProfile(), listDeliveries({ allocation_id: id, per_page: 1 })]), [id]);
  const record = useResource(load);
  const action = useSubmission();
  const [choice, setChoice] = useState('');
  return <div className="max-w-4xl space-y-4">
    <Link className="text-emerald-600 underline" to="/ngo/allocations">Incoming allocations</Link>
    <h1 className="text-3xl font-bold">Allocation details</h1>
    <OperationFeedback action={action} />
    <ResourceState resource={record}>{([data, profile, deliveries]) => {
      const choices = allocationDecisions(data, profile);
      return <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold">{data.organization_name}</h2><Badge>{readable(data.status)}</Badge>
        </div>
        <p className="text-sm break-all">Donation ID {data.donation_id}</p>
        <p>Pickup deadline {formatIST(data.pickup_deadline)}</p>
        {data.accepted_at && <p>Accepted {formatIST(data.accepted_at)}</p>}
        {deliveries.deliveries[0] && <Link className="text-emerald-600 underline" to={'/ngo/deliveries/' + deliveries.deliveries[0].id}>Delivery details and pickup information</Link>}
        <AllocatedFood allocation={data} />
        <p className="text-sm text-slate-500">Food enters inventory after confirmed NGO receipt.</p>
        <div className="flex flex-wrap gap-2">
          {choices.map(value => <Button key={value} size="sm" variant={value === 'reject' ? 'danger' : 'primary'}
            disabled={action.busy} onClick={() => setChoice(value)}>{readable(value)} allocation</Button>)}
          <Button variant="secondary" size="sm" disabled={action.busy} onClick={record.refresh}>Refresh</Button>
        </div>
        {choices.length === 0 && data.status === 'PENDING' && <p className="text-sm">A verified, active receiving profile and eligible allocation are required to respond.</p>}
        {choice && choices.includes(choice) && <OperationConfirmation title={readable(choice) + ' this allocation?'}
          busy={action.busy} dismiss={() => setChoice('')} submit={() => action.submit(async () => {
            try {
              const result = await decideAllocation(id, choice);
              return 'Allocation ' + readable(result.allocation.status).toLowerCase() + '.';
            } finally {
              setChoice('');
              record.refresh();
            }
          })}>{data.allocated_meals} meals · {data.allocated_quantity_kg} kg</OperationConfirmation>}
      </Card>;
    }}</ResourceState>
  </div>;
}

function AllocationList() {
  const [params, setParams] = useSearchParams();
  const status = allocationStatuses.includes(params.get('status')) ? params.get('status') : '';
  const [page, setPage] = useState(1);
  const load = useCallback(() => listAllocations({ page, per_page: 10, ...(status ? { status } : {}) }), [page, status]);
  const list = useResource(load);
  return <div className="max-w-5xl space-y-4">
    <h1 className="text-3xl font-bold">Incoming allocations</h1>
    <Card className="space-y-4">
      <div className="max-w-xs"><Field label="Allocation status" name="status" value={status}
        onChange={event => { setParams(event.target.value ? { status: event.target.value } : {}); setPage(1); }}
        options={[[ '', 'All statuses' ], ...allocationStatuses.map(value => [value, readable(value)])]} /></div>
      <ResourceState resource={list}>{data => <>
        {!data.allocations.length && <p>No allocations match this filter.</p>}
        <ul className="divide-y divide-slate-200 dark:divide-slate-800">
          {data.allocations.map(record => <li key={record.id} className="py-3">
            <Link className="flex flex-wrap items-center justify-between gap-3 text-emerald-700 hover:underline dark:text-emerald-400"
              to={'/ngo/allocations/' + record.id}>
              <span>{record.items.map(item => readable(item.food_category)).join(', ')} · {record.allocated_meals} meals · {record.allocated_quantity_kg} kg</span>
              <Badge>{readable(record.status)}</Badge>
            </Link>
          </li>)}
        </ul>
        <Pagination meta={data.pagination} onPage={setPage} />
      </>}</ResourceState>
    </Card>
  </div>;
}

export default function NgoAllocations() {
  const { id } = useParams();
  return id ? <AllocationDetail key={id} id={id} /> : <AllocationList />;
}
