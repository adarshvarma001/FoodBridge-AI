import React, { lazy, Suspense, useCallback, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import Badge from '../../components/ui/Badge';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Field, Pagination, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationConfirmation, OperationFeedback } from '../../components/common/OperationFeedback';
import { changeDelivery, deliveryDetail, inventorySummary, listAllocations, listDeliveries, ngoProfile, volunteerProfile } from '../../services/operationsService';
import { deliveryActions, deliveryStatuses } from '../../utils/deliveryState';
import { formatIST, readable } from '../../utils/donationFields';
import { AllocatedFood } from '../ngo/NgoAllocations';

const AddressMap = lazy(() => import('../account/AddressMap'));
const labels = { pickup: 'Confirm pickup', transit: 'Start transit', deliver: 'Report delivery', fail: 'Report failure', confirm: 'Confirm NGO receipt' };
const milestones = [['assigned_at', 'Assigned'], ['picked_up_at', 'Picked up'], ['delivered_at', 'Delivery reported'], ['confirmed_at', 'NGO receipt confirmed']];

export function DeliveryRows({ tasks, base }) {
  if (!tasks.length) return <p className="text-sm text-slate-500">No delivery tasks found.</p>;
  return <ul className="divide-y divide-slate-200 dark:divide-slate-800">
    {tasks.map(task => <li key={task.id} className="py-3">
      <Link to={base + '/' + task.id} className="flex flex-wrap items-center justify-between gap-2 text-emerald-600 hover:underline">
        <span>Assigned {formatIST(task.assigned_at)} · Task {task.id.slice(0, 8)}</span>
        <Badge>{readable(task.status)}</Badge>
      </Link>
      {task.confirmed_at && <p className="text-sm">NGO receipt confirmed {formatIST(task.confirmed_at)}</p>}
    </li>)}
  </ul>;
}

function DeliveryList({ base, role, mapView }) {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const query = params.get('status');
  const status = ['ACTIVE', 'HISTORY', 'ALL', ...deliveryStatuses].includes(query) ? query : 'ACTIVE';
  const load = useCallback(() => listDeliveries({
    page, per_page: 10,
    ...(status === 'ACTIVE' ? { active: true } : status === 'HISTORY' ? { active: false } :
      status === 'ALL' ? {} : { status }),
  }), [page, status]);
  const resource = useResource(load);
  return <div className="max-w-5xl space-y-4">
    <h1 className="text-3xl font-bold">{mapView ? 'Task locations' : role === 'NGO' ? 'Incoming deliveries' : 'My Tasks'}</h1>
    {mapView && <p className="text-sm">Open an active task to see its authorized pickup and destination locations.</p>}
    <Card className="space-y-4">
      <div className="max-w-xs"><Field name="status" label="Delivery status" value={status}
        onChange={event => { setParams({ status: event.target.value }); setPage(1); }}
        options={[[ 'ACTIVE', 'Active tasks' ], [ 'HISTORY', 'Historical tasks' ], [ 'ALL', 'All tasks' ],
          ...deliveryStatuses.map(value => [value, readable(value)])]} /></div>
      <ResourceState resource={resource}>{data => <>
        <DeliveryRows tasks={data.deliveries} base={base} />
        <Pagination meta={data.pagination} onPage={setPage} />
      </>}</ResourceState>
    </Card>
  </div>;
}

function TaskLocations({ task }) {
  const [open, setOpen] = useState(false);
  const locations = [
    ['Pickup', task.pickup_address], ['Current NGO destination', task.destination_address],
  ].filter(([, address]) => address);
  if (!locations.length) return null;
  const markers = locations.filter(([, address]) => Number.isFinite(address.latitude) && Number.isFinite(address.longitude));
  return <Card className="space-y-3" id="locations">
    <h2 className="text-lg font-bold">Task locations</h2>
    <dl className="grid gap-3 sm:grid-cols-2">{locations.map(([label, address]) => <div key={label}>
      <dt className="font-semibold">{label}</dt>
      <dd>{address.address_line}{address.city?.name ? ', ' + address.city.name : ''}{address.postal_code ? ' · ' + address.postal_code : ''}</dd>
      <dd className="text-sm">{address.latitude}, {address.longitude}</dd>
    </div>)}</dl>
    {markers.length > 0 && <Button size="sm" variant="secondary" aria-expanded={open} onClick={() => setOpen(value => !value)}>
      {open ? 'Hide map' : 'Show task locations on map'}
    </Button>}
    {open && <Suspense fallback={<p role="status">Loading map…</p>}>
      <AddressMap city={markers[0][1]} markers={markers} />
    </Suspense>}
  </Card>;
}

function DeliveryDetails({ id, role, base }) {
  const isNgo = role === 'NGO';
  const load = useCallback(() => Promise.all([
    deliveryDetail(id),
    isNgo ? ngoProfile() : volunteerProfile(),
    isNgo ? inventorySummary() : null,
    isNgo ? listAllocations({ status: 'PENDING', per_page: 1 }) : null,
  ]), [id, isNgo]);
  const resource = useResource(load);
  const action = useSubmission();
  const [confirmation, setConfirmation] = useState('');
  return <div className="max-w-5xl space-y-4">
    <Link className="text-emerald-600 underline" to={base}>{isNgo ? 'Incoming deliveries' : 'My Tasks'}</Link>
    <h1 className="text-3xl font-bold">Delivery details</h1>
    <OperationFeedback action={action} />
    <ResourceState resource={resource}>{([task, profile, stock, pending]) => {
      const actions = deliveryActions(task, role, profile);
      function perform(name) {
        void action.submit(async () => {
          try {
            const updated = await changeDelivery(id, name);
            return name === 'confirm' ? 'Receipt confirmed. Inventory was updated by FoodBridge.' :
              'Delivery status · ' + readable(updated.status) + (name === 'deliver' ? '. Waiting for NGO receipt confirmation.' : '.');
          } finally {
            setConfirmation('');
            resource.refresh();
          }
        });
      }
      return <>
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">{task.allocation.organization_name}</h2>
            <Badge>{readable(task.status)}</Badge>
          </div>
          <p>Allocation · {readable(task.allocation_status)}</p>
          <p className="break-all text-sm">Assigned volunteer ID {task.volunteer_id}</p>
          <dl className="grid gap-2 sm:grid-cols-2 text-sm">{milestones.filter(([field]) => task[field]).map(([field, label]) =>
            <div key={field}><dt className="font-semibold">{label}</dt><dd>{formatIST(task[field])}</dd></div>)}</dl>
          <AllocatedFood allocation={task.allocation} />
          {task.manual_custody_review && <p role="alert" className="rounded-xl bg-amber-500/10 p-3">
            Failure was recorded after pickup. Food custody needs manual review. Contact platform support.
          </p>}
          {task.status === 'DELIVERED' && <p>Delivery reported. NGO receipt is pending.</p>}
          {actions.length === 0 && isNgo && task.status === 'DELIVERED' && <p>Receipt requires a verified active NGO and unexpired allocated food.</p>}
          <div className="flex flex-wrap gap-2">
            {actions.map(name => <Button key={name} size="sm" disabled={action.busy}
              variant={name === 'fail' ? 'danger' : 'primary'} onClick={() => {
                if (name === 'fail' || name === 'confirm') setConfirmation(name);
                else perform(name);
              }}>{labels[name]}</Button>)}
            <Button size="sm" variant="secondary" disabled={action.busy} onClick={resource.refresh}>Refresh task and events</Button>
            {isNgo && <Link className="self-center text-sm text-emerald-600 underline" to={'/ngo/allocations/' + task.allocation_id}>Allocation details</Link>}
          </div>
          {confirmation && actions.includes(confirmation) && <OperationConfirmation title={labels[confirmation] + '?'}
            busy={action.busy} dismiss={() => setConfirmation('')} submit={() => perform(confirmation)}>
            {confirmation === 'confirm' ? 'Confirm only after receiving the allocated food. FoodBridge records the receipt and transfers stock to inventory.' :
              task.picked_up_at ? 'Failure after pickup requires manual custody review.' : 'This ends the delivery before pickup.'}
          </OperationConfirmation>}
        </Card>
        <TaskLocations task={task} />
        <Card className="space-y-3">
          <h2 className="text-lg font-bold">Delivery events</h2>
          {task.events.length ? <ol className="space-y-2">{task.events.map((event, index) =>
            <li key={index} className="text-sm">{readable(event.status)} · {formatIST(event.created_at)}{event.remarks ? ' · ' + event.remarks : ''}</li>)}</ol>
            : <p>No delivery events recorded.</p>}
        </Card>
        {stock && <Card className="space-y-3">
          <h2 className="text-lg font-bold">Receiving overview</h2>
          <p>{stock.available_meals} meals · {stock.quantity_kg} kg available in inventory</p>
          <p>{pending.pagination.total} pending allocation decisions</p>
          <div className="flex flex-wrap gap-3"><Link className="text-emerald-600 underline" to="/ngo/inventory">Inventory</Link>
            <Link className="text-emerald-600 underline" to="/ngo/dashboard">NGO dashboard</Link></div>
        </Card>}
      </>;
    }}</ResourceState>
  </div>;
}

export default function DeliveryPortal({ mapView = false }) {
  const { id } = useParams();
  const { user: { role } } = useAuth();
  const base = role === 'NGO' ? '/ngo/deliveries' : '/volunteer/tasks';
  return id ? <DeliveryDetails key={id} id={id} role={role} base={base} /> : <DeliveryList base={base} role={role} mapView={mapView} />;
}
