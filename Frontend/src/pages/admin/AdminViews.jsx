import React, { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import { Field, Pagination, ResourceState, useResource } from '../../components/common/ApiState';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { getAdmin } from '../../services/adminService';
import { readable } from '../../utils/donationFields';

export const number = value => value == null ? 'Unavailable' : Number(value).toLocaleString('en-IN');
export const percent = value => value == null ? 'Unavailable' : number(value) + '%';
export const options = (label, values) => [['', label], ...values.map(value => [value, readable(value)])];
export const choice = (all, yes, no) => [['', all], ['true', yes], ['false', no]];
export const adminLink = 'break-words text-sm font-medium text-emerald-700 underline dark:text-emerald-400';

export function Facts({ values }) {
  return <dl className="grid gap-x-5 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
    {values.map(([label, value]) => <div key={label} className="min-w-0">
      <dt className="text-sm text-slate-600 dark:text-slate-400">{label}</dt>
      <dd className="break-words font-semibold">{value ?? 'Unavailable'}</dd>
    </div>)}
  </dl>;
}

export function Counts({ title, values }) {
  return <Card className="space-y-3"><h2 className="text-lg font-bold">{title}</h2>
    <Facts values={Object.entries(values).map(([label, count]) => [readable(label), number(count)])} />
  </Card>;
}

export function FoodTotals({ data }) {
  return <Facts values={[
    ['Donated', food(data, 'donated')],
    ['Allocated', food(data, 'allocated')],
    ['Confirmed redistributed', food(data, 'confirmed')],
    ['Remaining unallocated', food(data, 'unallocated')],
  ]} />;
}

function food(data, key) {
  return number(data[key + '_meals']) + ' meals · ' + data[key + '_kg'] + ' kg';
}

export function AdminList({ title, endpoint, resultKey = endpoint, filters = [], children }) {
  const [page, setPage] = useState(1);
  const [params, setParams] = useState({});
  const load = useCallback(() => getAdmin(endpoint, { ...params, page }), [endpoint, page, params]);
  const resource = useResource(load);
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">{title}</h1>
    {filters.length > 0 && <Card>
      <form className="grid items-end gap-3 sm:grid-cols-2 xl:grid-cols-4" onSubmit={event => {
        event.preventDefault();
        const entries = [...new FormData(event.currentTarget)].map(([key, value]) => [key, value.trim()]);
        setParams(Object.fromEntries(entries.filter(([, value]) => value !== '')));
        setPage(1);
      }}>
        {filters.map(filter => <Field key={filter.name} {...filter} />)}
        <Button type="submit">Apply filters</Button>
      </form>
    </Card>}
    <Card className="space-y-4">
      <ResourceState resource={resource}>{data => <>
        <p className="text-sm text-slate-600 dark:text-slate-400">{number(data.pagination.total)} results</p>
        {data[resultKey].length > 0 ? <ul className="divide-y divide-slate-200 dark:divide-slate-800">
          {data[resultKey].map(item => <li key={item.id ?? item.category + item.resource_id} className="space-y-2 py-3">{children(item)}</li>)}
        </ul> : <p>No records match these filters.</p>}
        <Pagination meta={data.pagination} onPage={setPage} />
      </>}</ResourceState>
    </Card>
  </div>;
}

export function AdminDetail({ title, endpoint, back, children }) {
  const load = useCallback(() => getAdmin(endpoint), [endpoint]);
  const resource = useResource(load);
  return <div className="space-y-4">
    <Link to={back} className={adminLink}>Back to list</Link>
    <h1 className="text-3xl font-bold">{title}</h1>
    <ResourceState resource={resource}>{data => children(data, resource.refresh)}</ResourceState>
  </div>;
}
