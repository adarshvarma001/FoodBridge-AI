import React, { useCallback } from 'react';
import { Link } from 'react-router-dom';
import { Building2, ClipboardList, Package, Truck } from 'lucide-react';
import Card from '../../components/ui/Card';
import { ResourceState, useResource } from '../../components/common/ApiState';
import { forecastHistory, inventorySummary, listAllocations, listDeliveries, ngoCapacity, ngoProfile } from '../../services/operationsService';
import { formatIST, readable } from '../../utils/donationFields';

const loadQueues = () => Promise.all([
  listAllocations({ per_page: 1 }),
  listAllocations({ status: 'PENDING', per_page: 1 }),
  listDeliveries({ active: true, per_page: 3 }),
  listDeliveries({ status: 'CONFIRMED', per_page: 1 }),
]);
const loadForecast = () => forecastHistory({ per_page: 1 });

export function CapacityStats({ data }) {
  const labels = {
    gross_demand_meals: 'Gross demand', available_inventory_meals: 'Available inventory',
    incoming_reserved_meals: 'Incoming reservations', unmet_demand_after_reservations: 'Unmet demand',
    remaining_capacity_meals: 'Remaining capacity', effective_demand_meals: 'Effective demand',
  };
  return <div className="space-y-3">
    <p className="text-sm text-slate-500">Operational date {data.operational_date} (IST) · {readable(data.demand_source)}</p>
    <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {Object.entries(labels).map(([field, label]) => <div key={field} className="rounded-xl bg-slate-100 p-3 dark:bg-slate-800">
        <dt className="text-sm">{label}</dt><dd className="font-bold">{data[field]} meals</dd>
      </div>)}
    </dl>
  </div>;
}

export function NgoCapacity() {
  const profile = useResource(ngoProfile);
  return <div className="max-w-5xl space-y-4">
    <h1 className="text-3xl font-bold">Receiving capacity</h1>
    <Card className="space-y-3">
      <ResourceState resource={profile}>{data => <>
        <p><strong>{data.daily_capacity_meals}</strong> meals per day · <strong>{data.current_beneficiaries}</strong> current beneficiaries</p>
        <p>{data.is_verified ? 'Verified profile' : 'Unverified profile'}</p>
        <p>Accepted categories · {data.accepted_food_categories?.length ? data.accepted_food_categories.map(readable).join(', ') : 'None configured'}</p>
        <Link to="/account" className="text-emerald-600 underline">Edit NGO profile and capacity</Link>
      </>}</ResourceState>
    </Card>
    <EffectiveDemand />
  </div>;
}

function EffectiveDemand() {
  const demand = useResource(ngoCapacity);
  return <Card className="space-y-3">
    <h2 className="text-lg font-bold">Demand after inventory and reservations</h2>
    <ResourceState resource={demand}>{data => <CapacityStats data={data.effective_demand} />}</ResourceState>
  </Card>;
}

function Metric({ title, value, href, icon: Icon }) {
  return <Card className="space-y-2">
    <Icon size={22} className="text-emerald-600" />
    <Link to={href} className="block text-sm hover:underline">{title}</Link>
    <p className="text-2xl font-bold">{value}</p>
  </Card>;
}

export default function NgoDashboard() {
  const profile = useResource(ngoProfile);
  const canReceive = Boolean(profile.data?.is_verified && profile.data?.is_active);
  const loadStock = useCallback(() => canReceive ? inventorySummary() : null, [canReceive]);
  const loadReceiving = useCallback(() => canReceive ? loadQueues() : null, [canReceive]);
  const loadReceivingForecast = useCallback(() => canReceive ? loadForecast() : null, [canReceive]);
  const stock = useResource(loadStock);
  const queues = useResource(loadReceiving);
  const forecast = useResource(loadReceivingForecast);
  return <div className="max-w-6xl space-y-5">
    <h1 className="text-3xl font-bold">NGO Dashboard</h1>
    <Card className="space-y-3"><h2 className="flex items-center gap-2 text-lg font-bold"><Building2 size={20} /> Receiving profile</h2>
      <ResourceState resource={profile}>{data => <>
        <p>{data.organization_name} · {data.is_verified ? 'Verified' : 'Unverified'}</p>
        <p>{data.daily_capacity_meals} meals daily capacity · {data.current_beneficiaries} current beneficiaries</p>
        {canReceive && <Link to="/ngo/capacity" className="text-emerald-600 underline">Capacity and effective demand</Link>}
      </>}</ResourceState>
    </Card>
    {profile.data && !canReceive && <Card>
      <p className="text-sm">An active, verified NGO profile is required to view incoming allocations, inventory, and forecasts.</p>
    </Card>}
    {canReceive && <ResourceState resource={queues}>{([allocations, pending, deliveries, receipts]) => <>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric title="Allocation records" value={allocations.pagination.total} href="/ngo/allocations" icon={ClipboardList} />
        <Metric title="Pending allocation decisions" value={pending.pagination.total} href="/ngo/allocations?status=PENDING" icon={ClipboardList} />
        <Metric title="Active incoming deliveries" value={deliveries.pagination.total} href="/ngo/deliveries" icon={Truck} />
        <Metric title="Confirmed receipts" value={receipts.pagination.total} href="/ngo/deliveries?status=CONFIRMED" icon={Package} />
      </div>
      <Card className="space-y-3"><h2 className="text-lg font-bold">Recent active deliveries</h2>
        {deliveries.deliveries.length ? <ul className="space-y-2">{deliveries.deliveries.map(task =>
          <li key={task.id}><Link className="text-emerald-600 underline" to={'/ngo/deliveries/' + task.id}>
            {readable(task.status)} · {formatIST(task.assigned_at)}
          </Link></li>)}</ul> : <p>No deliveries in progress.</p>}
      </Card>
    </>}</ResourceState>}
    {canReceive && <div className="grid gap-4 md:grid-cols-2">
      <Card className="space-y-3"><h2 className="text-lg font-bold">Available inventory</h2>
        <ResourceState resource={stock}>{data => <p>{data.available_meals} meals · {data.quantity_kg} kg · {data.available_batches} batches</p>}</ResourceState>
        <Link to="/ngo/inventory" className="text-emerald-600 underline">Manage inventory</Link>
      </Card>
      <Card className="space-y-3"><h2 className="text-lg font-bold">Latest recorded forecast</h2>
        <ResourceState resource={forecast}>{data => {
          const last = data.predictions[0];
          return last ? <p>{last.predicted_meal_demand} meals for {last.forecast_date} · {formatIST(last.predicted_at)}</p> : <p>No forecast recorded.</p>;
        }}</ResourceState>
        <Link to="/ngo/demand" className="text-emerald-600 underline">Demand history and forecasting</Link>
      </Card>
    </div>}
  </div>;
}
