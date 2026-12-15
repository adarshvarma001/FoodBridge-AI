import React, { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Field, ResourceState, useResource } from '../../components/common/ApiState';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { getAdmin } from '../../services/adminService';
import { readable } from '../../utils/donationFields';
import { adminLink, Counts, Facts, FoodTotals, number, percent } from './AdminViews';

const colors = ['#059669', '#d97706', '#2563eb', '#9333ea'];
const tooltip = { color: '#0f172a', borderRadius: '0.75rem' };

function DateReport({ endpoint, children }) {
  const [dates, setDates] = useState({});
  const load = useCallback(() => getAdmin(endpoint, dates), [endpoint, dates]);
  const resource = useResource(load);
  return <Card className="min-w-0 space-y-4">
    <form className="flex flex-wrap items-end gap-3" onSubmit={event => {
      event.preventDefault();
      setDates(Object.fromEntries([...new FormData(event.currentTarget)].filter(([, date]) => date)));
    }} onReset={() => setDates({})}>
      <Field label="Start date (IST)" type="date" name="start_date" min="0001-01-02" max="9999-12-30" />
      <Field label="End date (IST)" type="date" name="end_date" min="0001-01-31" max="9999-12-30" />
      <Button type="submit">Apply dates</Button>
      <Button variant="secondary" type="reset">Reset dates</Button>
    </form>
    <p className="text-sm text-slate-600 dark:text-slate-400">Choose up to 366 inclusive days. The default is the latest 30 days in Asia/Kolkata.</p>
    <ResourceState resource={resource}>{children}</ResourceState>
  </Card>;
}

function TrendChart({ trends, title, series }) {
  return <section className="min-w-0 space-y-2">
    <h3 className="font-semibold">{title}</h3>
    <div className="h-64" role="img" aria-label={title}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={trends.days} margin={{ left: -16, right: 20, top: 8 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
          <XAxis dataKey="date" tickFormatter={day => day.slice(5)} minTickGap={20} />
          <YAxis allowDecimals={false} />
          <Tooltip contentStyle={tooltip} />
          <Legend />
          {series.map(([key, label], index) => <Line key={key} dataKey={key} name={label} stroke={colors[index]}
            strokeWidth={2} dot={trends.days.length === 1} isAnimationActive={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </div>
  </section>;
}

function ReportPeriod({ trends }) {
  return <p className="text-sm">{trends.start_date} to {trends.end_date} · {trends.timezone}</p>;
}

function FoodTrends({ trends }) {
  return <TrendChart trends={trends} title="Donations and receipts by event date (meals)"
    series={[[ 'meals_donated', 'Donated meals' ], [ 'meals_confirmed', 'Confirmed meals' ]]} />;
}

export default function AdminDashboard() {
  const summary = useResource(loadSummary);
  const exceptions = useResource(loadExceptionCount);
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">Admin Dashboard</h1>
    <ResourceState resource={summary}>{({ users, donations, logistics, agents }) => <>
      <Card className="space-y-3">
        <h2 className="text-lg font-bold">Platform totals</h2>
        <Facts values={[
          ['Registered users', number(users.total)], ['Active users', number(users.active)],
          ['Donors', number(users.by_role.DONOR)], ['NGOs', number(users.by_role.NGO)],
          ['Volunteers', number(users.by_role.VOLUNTEER)], ['Donations', number(donations.total)],
          ...Object.entries(users.profiles).map(([role, value]) => [readable(role) + ' profiles pending verification', number(value.pending)]),
        ]} />
        <Link className={adminLink} to="/admin/profiles">Review pending profiles</Link>
      </Card>
      <Card className="space-y-3">
        <h2 className="text-lg font-bold">Food and delivery performance</h2>
        <FoodTotals data={donations} />
        <Facts values={[
          ['Allocation coverage (meals)', percent(mealRate(donations.allocated_meals, donations.donated_meals))],
          ['Confirmed redistribution rate (meals)', percent(mealRate(donations.confirmed_meals, donations.donated_meals))],
          ['Delivery success rate', percent(logistics.success_rate_percent)],
          ['Confirmed receipts', number(logistics.confirmed_receipts)],
          ['Failed deliveries', number(logistics.failed_deliveries)],
          ['Unresolved post-pickup failures', number(logistics.unresolved_post_pickup_failures)],
          ['Running workflows', number(agents.workflows_by_status.RUNNING)],
        ]} />
        <p className="text-sm">Delivery success is measured across {logistics.rate_denominator}.</p>
        <ResourceState resource={exceptions}>{data => <Link to="/admin/exceptions" className={adminLink}>
          Observed operational exceptions ({number(data.pagination.total)})
        </Link>}</ResourceState>
      </Card>
      <Counts title="Donations by current lifecycle status" values={donations.by_status} />
    </>}</ResourceState>
    <h2 className="text-xl font-bold">Platform trends</h2>
    <DateReport endpoint="dashboard/trends">{trends => <>
      <ReportPeriod trends={trends} />
      <FoodTrends trends={trends} />
      <TrendChart trends={trends} title="Registrations, donations and confirmed deliveries"
        series={[[ 'new_users', 'New users' ], [ 'donations_created', 'New donations' ], [ 'deliveries_confirmed', 'Confirmed deliveries' ]]} />
    </>}</DateReport>
  </div>;
}

const loadSummary = () => getAdmin('dashboard/summary');
const loadExceptionCount = () => getAdmin('monitoring/exceptions', { per_page: 1 });
const loadLogistics = () => getAdmin('reports/logistics');
const mealRate = (value, total) => total ? Math.round(value * 10000 / total) / 100 : null;

export function ImpactReport() {
  const logistics = useResource(loadLogistics);
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">Impact analytics</h1>
    <DateReport endpoint="reports/impact">{data => <>
      <ReportPeriod trends={data.trends} />
      <p className="text-sm">Cohort based on {data.cohort_basis}. Allocation counts include {data.allocation_basis}.</p>
      <FoodTotals data={data} />
      <Facts values={[
        ['Allocation coverage (meals)', percent(data.allocation_coverage_percent)],
        ['Confirmed redistribution rate (meals)', percent(data.confirmed_redistribution_percent)],
        ['Participating donors', number(data.participating_donors)],
        ['NGOs with allocations', number(data.allocated_ngos)],
        ['NGOs with confirmed receipts', number(data.receiving_ngos)],
      ]} />
      {data.food_categories.length > 0 && <section className="space-y-2">
        <h2 className="font-semibold">Meals by food category</h2>
        <div className="h-64" role="img" aria-label="Donated, allocated and confirmed meals by food category">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.food_categories} margin={{ left: -16, right: 10 }}>
              <XAxis dataKey="food_category" tickFormatter={readable} minTickGap={10} />
              <YAxis allowDecimals={false} />
              <Tooltip labelFormatter={readable} contentStyle={tooltip} />
              <Legend />
              <Bar dataKey="donated_meals" name="Donated" fill={colors[0]} />
              <Bar dataKey="allocated_meals" name="Allocated" fill={colors[1]} />
              <Bar dataKey="confirmed_meals" name="Confirmed" fill={colors[2]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>}
      <p className="text-sm">Receipt trends use {data.trend_receipt_basis}.</p>
      <FoodTrends trends={data.trends} />
    </>}</DateReport>
    <Card className="space-y-2">
      <h2 className="text-lg font-bold">Platform delivery success (all time)</h2>
      <ResourceState resource={logistics}>{data => <>
        <p className="text-xl font-bold">{percent(data.success_rate_percent)}</p>
        <p className="text-sm">Measured across {data.rate_denominator}.</p>
      </>}</ResourceState>
    </Card>
  </div>;
}

export function LogisticsReport() {
  const resource = useResource(loadLogistics);
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">Logistics reporting</h1>
    <ResourceState resource={resource}>{data => <>
      <Card className="space-y-3">
        <Facts values={[
          ['Active assignments', number(data.active_assignments)], ['Confirmed receipts', number(data.confirmed_receipts)],
          ['Failed deliveries', number(data.failed_deliveries)], ['Delivery success rate', percent(data.success_rate_percent)],
          ['Average assignment to pickup (confirmed, seconds)', number(data.average_assignment_to_pickup_seconds)],
          ['Average pickup to delivery (confirmed, seconds)', number(data.average_pickup_to_delivery_seconds)],
          ['Unresolved post-pickup failures', number(data.unresolved_post_pickup_failures)],
          ['Available volunteers', number(data.volunteers.available)], ['Assigned volunteers', number(data.volunteers.assigned)],
        ]} />
        <p className="text-sm">Delivery success is measured across {data.rate_denominator}.</p>
        <Link to="/admin/exceptions" className={adminLink}>View operational exceptions</Link>
      </Card>
      <Counts title="Delivery outcomes" values={data.by_status} />
    </>}</ResourceState>
  </div>;
}
