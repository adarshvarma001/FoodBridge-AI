import React, { useCallback, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import Badge from '../../components/ui/Badge';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Field, Pagination, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationFeedback } from '../../components/common/OperationFeedback';
import { consumeInventory, createInventory, getInventory, inventorySummary, listInventory, updateInventory } from '../../services/operationsService';
import { foodCategories, formatIST, istInput, readable } from '../../utils/donationFields';

const categories = foodCategories.map(value => [value, readable(value)]);
const statuses = ['AVAILABLE', 'CONSUMED', 'EXPIRED'].map(value => [value, readable(value)]);
const inputLimit = { type: 'number', required: true };
const meals = { ...inputLimit, step: 1, max: 2147483647 };
const weight = { ...inputLimit, step: 0.01, max: 99999999.99 };

function Summary({ resource }) {
  return <Card className="space-y-2">
    <h2 className="text-lg font-bold">Available stock</h2>
    <ResourceState resource={resource}>{data => <>
      <p>{data.available_meals} meals · {data.quantity_kg} kg · {data.available_batches} batches</p>
      {data.categories.length > 0 && <ul className="flex flex-wrap gap-3 text-sm">{data.categories.map(category =>
        <li key={category.food_category}>{readable(category.food_category)} · {category.available_meals} meals</li>)}</ul>}
    </>}</ResourceState>
  </Card>;
}

function InventoryList() {
  const [page, setPage] = useState(1);
  const [category, setCategory] = useState('');
  const [status, setStatus] = useState('');
  const load = useCallback(() => listInventory({ page, per_page: 10, ...(category && { food_category: category }),
    ...(status && { status }) }), [page, category, status]);
  const resource = useResource(load);
  const summary = useResource(inventorySummary);
  const { state } = useLocation();
  return <div className="max-w-5xl space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-3xl font-bold">Inventory</h1>
      <Link className="rounded-xl bg-emerald-600 px-4 py-2 font-bold text-white" to="/ngo/inventory/new">Add inventory</Link>
    </div>
    {state?.notice && <p role="status" className="text-sm">{state.notice}</p>}
    <Summary resource={summary} />
    <Card className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Food category" value={category} options={[[ '', 'All categories' ], ...categories]}
          onChange={event => { setCategory(event.target.value); setPage(1); }} />
        <Field label="Inventory status" value={status} options={[[ '', 'All statuses' ], ...statuses]}
          onChange={event => { setStatus(event.target.value); setPage(1); }} />
      </div>
      <ResourceState resource={resource}>{data => <>
        {!data.records.length && <p>No inventory batches match this filter.</p>}
        <ul className="divide-y divide-slate-200 dark:divide-slate-800">
          {data.records.map(batch => <li key={batch.id} className="py-3">
            <Link to={'/ngo/inventory/' + batch.id} className="flex flex-wrap justify-between gap-2 text-emerald-600 hover:underline">
              <span>{readable(batch.food_category)} · {batch.available_meals} meals · {batch.quantity_kg} kg</span>
              <Badge>{readable(batch.status)}</Badge>
            </Link>
            <p className="text-sm text-slate-500">Expires {formatIST(batch.expires_at)}</p>
          </li>)}
        </ul>
        <Pagination meta={data.pagination} onPage={setPage} />
      </>}</ResourceState>
    </Card>
  </div>;
}

function BatchForm({ batch, action, save }) {
  return <form aria-busy={action.busy} className="space-y-4" onSubmit={event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void action.submit(async () => {
      const expiry = data.get('expires_at');
      const values = { food_category: data.get('food_category'), available_meals: Number(data.get('available_meals')),
        quantity_kg: data.get('quantity_kg'), expires_at: expiry + '+05:30' };
      if ((values.available_meals === 0) !== (Number(values.quantity_kg) === 0)) throw new Error('Meals and weight must both be positive or both be zero.');
      if (!batch || expiry !== istInput(batch.expires_at)) {
        if (Date.parse(values.expires_at) <= Date.now()) throw new Error('Enter a future expiry time in IST.');
      } else delete values.expires_at;
      return save(values);
    });
  }}>
    <fieldset disabled={action.busy} className="grid gap-3 sm:grid-cols-2">
      <Field name="food_category" label="Food category" required defaultValue={batch?.food_category ?? ''}
        options={[[ '', 'Select a category' ], ...categories]} />
      <Field name="available_meals" label="Available meals" {...meals} min={batch ? 0 : 1} defaultValue={batch?.available_meals} />
      <Field name="quantity_kg" label="Weight (kg)" {...weight} min={batch ? 0 : 0.01} defaultValue={batch?.quantity_kg} />
      <Field name="expires_at" label="Expires at (IST)" type="datetime-local" step={1} required defaultValue={istInput(batch?.expires_at)} />
    </fieldset>
    <Button type="submit" disabled={action.busy}>{action.busy ? 'Saving…' : batch ? 'Save batch' : 'Create batch'}</Button>
  </form>;
}

function ConsumptionForm({ batch, action, refresh }) {
  return <form aria-busy={action.busy} className="space-y-4" onSubmit={event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void action.submit(async () => {
      try {
        await consumeInventory(batch.id, { consumed_meals: Number(data.get('consumed_meals')), consumed_quantity_kg: data.get('consumed_quantity_kg') });
        return 'Consumption recorded.';
      } finally {
        refresh();
      }
    });
  }}>
    <fieldset disabled={action.busy} className="grid gap-3 sm:grid-cols-2">
      <Field name="consumed_meals" label="Consumed meals" {...meals} min={1} max={batch.available_meals} />
      <Field name="consumed_quantity_kg" label="Consumed weight (kg)" {...weight} min={0.01} max={batch.quantity_kg} />
    </fieldset>
    <Button type="submit" disabled={action.busy}>{action.busy ? 'Recording…' : 'Record consumption'}</Button>
  </form>;
}

function BatchDetail({ id }) {
  const load = useCallback(() => id ? getInventory(id) : Promise.resolve(null), [id]);
  const resource = useResource(load);
  const summary = useResource(inventorySummary);
  const action = useSubmission();
  const navigate = useNavigate();
  const refresh = () => { resource.refresh(); summary.refresh(); };
  async function save(values) {
    if (id) {
      try {
        await updateInventory(id, values);
        return 'Inventory batch updated.';
      } finally {
        refresh();
      }
    }
    try {
      const created = await createInventory(values);
      navigate('/ngo/inventory/' + created.id, { replace: true });
    } catch (error) {
      if (['NETWORK_ERROR', 'TIMEOUT'].includes(error.code) || error.status >= 500) {
        navigate('/ngo/inventory', { replace: true, state: { notice: 'The save outcome is uncertain. Check the refreshed inventory before creating the batch again.' } });
      }
      throw error;
    }
  }

  return <div className="max-w-5xl space-y-4">
    <Link className="text-emerald-600 underline" to="/ngo/inventory">Inventory</Link>
    <h1 className="text-3xl font-bold">{id ? 'Inventory batch' : 'Add inventory'}</h1>
    <Summary resource={summary} />
    <OperationFeedback action={action} />
    <ResourceState resource={resource}>{batch => <>
      {batch && <Card className="space-y-3">
        <h2 className="text-lg font-bold">{readable(batch.food_category)} · {readable(batch.status)}</h2>
        <p>{batch.available_meals} meals · {batch.quantity_kg} kg</p>
        <p>Expires {formatIST(batch.expires_at)}</p>
      </Card>}
      {(!batch || (batch.status === 'AVAILABLE' && Date.parse(batch.expires_at) > Date.now())) && <>
        <Card className="space-y-4"><h2 className="text-lg font-bold">{batch ? 'Edit stock' : 'New stock batch'}</h2>
          <BatchForm batch={batch} action={action} save={save} />
        </Card>
        {batch && <Card className="space-y-4"><h2 className="text-lg font-bold">Consume stock</h2>
          <ConsumptionForm batch={batch} action={action} refresh={refresh} />
        </Card>}
      </>}
    </>}</ResourceState>
  </div>;
}

export default function NgoInventory({ create = false }) {
  const { id } = useParams();
  return create || id ? <BatchDetail key={id ?? 'new'} id={id} /> : <InventoryList />;
}
