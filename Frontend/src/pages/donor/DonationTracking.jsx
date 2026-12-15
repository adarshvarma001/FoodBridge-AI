import React, { useCallback, useState } from 'react';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import { ResourceState, useResource } from '../../components/common/ApiState';
import { apiClient } from '../../services/apiClient';
import { getDonationDeliveries, getLogistics } from '../../services/donorService';
import { formatIST, readable } from '../../utils/donationFields';
import { dispatchAction } from '../../utils/deliveryState';
import DonorDispatch from './DonorDispatch';

const taskStatuses = ['ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'CONFIRMED', 'FAILED', 'CANCELLED'];

function DeliveryEvents({ id }) {
  const load = useCallback(() => apiClient.get('/deliveries/' + encodeURIComponent(id) + '/events'), [id]);
  const resource = useResource(load);
  return <ResourceState resource={resource}>{task => task.events.length ? <ol className="mt-3 space-y-1">
    {task.events.map((event, index) => <li key={index}>
      {readable(event.status)} · {formatIST(event.created_at)}
    </li>)}
  </ol> : <p>No delivery events recorded.</p>}</ResourceState>;
}

const taskMilestones = [['assigned_at', 'Assigned'], ['picked_up_at', 'Picked up'],
  ['delivered_at', 'Delivered'], ['confirmed_at', 'NGO receipt confirmed']];

function DeliveryTask({ task }) {
  const [showEvents, setShowEvents] = useState(false);
  return <div className="space-y-2 text-sm">
    <p><strong>{readable(task.status)}</strong>{' · Volunteer ID '}{task.volunteer_id}</p>
    <ul className="space-y-1">{taskMilestones.filter(([field]) => task[field]).map(([field, label]) =>
      <li key={field}>{label} · {formatIST(task[field])}</li>
    )}</ul>
    <Button variant="secondary" size="sm" aria-expanded={showEvents} onClick={() => setShowEvents(value => !value)}>
      {showEvents ? 'Hide delivery events' : 'Show delivery events'}
    </Button>
    {showEvents && <DeliveryEvents id={task.id} />}
  </div>;
}

export default function DonationTracking({ id, donation, allocations, onRefresh, dispatch, workflowBusy }) {
  const load = useCallback(async () => {
    const logistics = await getLogistics(id);
    const expected = Object.entries(logistics.allocation_and_delivery_counts)
      .filter(([status]) => taskStatuses.includes(status))
      .reduce((sum, [, count]) => sum + count, 0);
    return { logistics, tasks: await getDonationDeliveries(id, expected) };
  }, [id]);
  const resource = useResource(load);
  return <Card className="space-y-4" id="tracking">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-bold">Allocation and delivery tracking</h2>
      <Button variant="secondary" size="sm" onClick={onRefresh} disabled={resource.loading}>Refresh tracking</Button>
    </div>
    <div className="grid gap-3 sm:grid-cols-3 text-sm">
      <p>Original <strong className="block">{allocations.original_meals} meals · {allocations.original_quantity_kg} kg</strong></p>
      <p>Allocated <strong className="block">{allocations.previously_allocated_meals} meals · {allocations.previously_allocated_quantity_kg} kg</strong></p>
      <p>Unallocated <strong className="block">{allocations.remaining_meals} meals · {allocations.remaining_quantity_kg} kg</strong></p>
    </div>
    <p className="text-sm text-slate-500">Redistribution is confirmed when the NGO records receipt.</p>
    <ResourceState resource={resource}>{({ logistics, tasks }) => <>
      <p className="text-sm">Donation lifecycle · <strong>{readable(logistics.status)}</strong></p>
      {logistics.recovery_options.includes('MANUAL_CUSTODY_REVIEW') &&
        <p role="alert" className="rounded-xl bg-amber-500/10 p-3 text-sm">A delivery failed after pickup. Food custody requires manual review. Contact platform support.</p>}
      {logistics.recovery_options.includes('EXPIRE_PENDING_RESERVATIONS') &&
        <p className="text-sm">Pickup has expired and reservations remain pending. Contact platform support for follow-up.</p>}
      {logistics.next_allocation_id && <p className="text-sm">An accepted allocation is waiting for volunteer assignment.</p>}
      {!allocations.allocations.length && <p className="text-sm text-slate-500">No allocations recorded.</p>}
      <ul className="grid gap-4 lg:grid-cols-2">
        {allocations.allocations.map(allocation => {
          const task = tasks.find(row => row.allocation_id === allocation.id);
          return <li key={allocation.id} className="space-y-3 rounded-xl border border-slate-200 p-4 dark:border-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">{allocation.organization_name}</h3><Badge>{readable(allocation.status)}</Badge>
            </div>
            <p className="text-sm">{allocation.allocated_meals} meals · {allocation.allocated_quantity_kg} kg</p>
            <p className="text-sm text-slate-500">
              {allocation.matching_score != null && <>Recorded matching score {Number(allocation.matching_score).toFixed(3)} · </>}
              {allocation.distance_km != null && <>{Number(allocation.distance_km).toFixed(2)} km geographical distance</>}
            </p>
            {allocation.initial_effective_demand_meals != null &&
              <p className="text-sm">Effective demand at allocation · {allocation.initial_effective_demand_meals} meals</p>}
            <ul className="text-sm">{allocation.items.map(item => <li key={item.donation_item_id}>
              {readable(item.food_type)} · {item.allocated_meals} meals · {item.allocated_quantity_kg} kg
            </li>)}</ul>
            {task ? <DeliveryTask key={task.id} task={task} /> : <p className="text-sm text-slate-500">No delivery task returned.</p>}
            <DonorDispatch allocation={allocation} delivery={task}
              operation={dispatchAction(donation, allocation, task)} busy={dispatch.busy || workflowBusy} perform={dispatch.perform} />
          </li>;
        })}
      </ul>
    </>}</ResourceState>
  </Card>;
}
