import React, { lazy, Suspense, useCallback, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import { Field, Pagination, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationFeedback } from '../../components/common/OperationFeedback';
import { optionalResource } from '../../services/donorService';
import { createDailyDemand, dailyDemand, forecastHistory, forecastReadiness, generateForecast, latestForecast, listDailyDemand, updateDailyDemand } from '../../services/operationsService';
import { formatIST, istInput } from '../../utils/donationFields';

const ForecastChart = lazy(() => import('./ForecastChart'));
const today = () => istInput(new Date().toISOString()).slice(0, 10);
const yesterday = () => istInput(new Date(Date.now() - 86400000).toISOString()).slice(0, 10);
const loadLatest = () => optionalResource(latestForecast(today()));
const countInputs = [['actual_meal_demand', 'Actual demand (meals)'], ['planned_beneficiaries', 'Planned beneficiaries'], ['daily_capacity_meals', 'Capacity on that day (meals)']];

function Prediction({ data }) {
  if (!data) return <p>No forecast recorded for this IST date.</p>;
  return <div className="space-y-1">
    <p className="text-lg font-bold">{data.predicted_meal_demand} predicted meals</p>
    <p className="text-sm">Forecast date {data.forecast_date} (IST)</p>
    <p className="text-sm">{formatIST(data.predicted_at)} · {data.model_version}</p>
  </div>;
}

function ForecastHistory({ page, setPage, resource, date, setDate }) {
  return <Card className="space-y-4">
    <h2 className="text-lg font-bold">Forecast history</h2>
    <div className="max-w-xs"><Field label="Forecast date filter (IST)" type="date" max={today()} value={date}
      onChange={event => { setDate(event.target.value); setPage(1); }} /></div>
    <ResourceState resource={resource}>{data => <>
      {!data.predictions.length && <p>No recorded forecasts match this filter.</p>}
      {new Set(data.predictions.map(prediction => prediction.forecast_date)).size > 1 &&
        <Suspense fallback={<p role="status">Loading chart…</p>}>
          <p className="text-sm text-slate-500">Latest forecast per IST date on this page</p>
          <ForecastChart predictions={data.predictions} />
        </Suspense>}
      <ul className="divide-y divide-slate-200 dark:divide-slate-800">
        {data.predictions.map(row => <li className="py-3" key={row.id}><Prediction data={row} /></li>)}
      </ul>
      <Pagination meta={data.pagination} onPage={setPage} />
    </>}</ResourceState>
  </Card>;
}

function DailyHistory() {
  const [page, setPage] = useState(1);
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const load = useCallback(() => listDailyDemand({ page, per_page: 15,
    ...(start && { start_date: start }), ...(end && { end_date: end }) }), [page, start, end]);
  const resource = useResource(load);
  return <Card className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-bold">Daily demand records</h2>
      <Link to="/ngo/demand/records/new" className="text-emerald-600 underline">Record daily demand</Link>
    </div>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="From date (IST)" type="date" max={end || yesterday()} value={start}
        onChange={event => { setStart(event.target.value); setPage(1); }} />
      <Field label="Through date (IST)" type="date" max={yesterday()} min={start || undefined} value={end}
        onChange={event => { setEnd(event.target.value); setPage(1); }} />
    </div>
    <ResourceState resource={resource}>{data => <>
      {!data.records.length && <p>No completed-day records match this range.</p>}
      <ul className="divide-y divide-slate-200 dark:divide-slate-800">
        {data.records.map(row => <li key={row.id} className="py-3">
          <Link className="text-emerald-600 underline" to={'/ngo/demand/records/' + row.demand_date}>
            {row.demand_date} · {row.actual_meal_demand} meals
          </Link>
          <p className="text-sm text-slate-500">{row.planned_beneficiaries} planned beneficiaries · {row.daily_capacity_meals} meals capacity
            {row.is_holiday ? ' · Holiday' : ''}</p>
        </li>)}
      </ul>
      <Pagination meta={data.pagination} onPage={setPage} />
    </>}</ResourceState>
  </Card>;
}

export function DailyDemandRecord({ create = false }) {
  const { date } = useParams();
  const load = useCallback(() => create ? Promise.resolve(null) : dailyDemand(date), [create, date]);
  const resource = useResource(load);
  const action = useSubmission();
  const navigate = useNavigate();
  return <div className="max-w-3xl space-y-4">
    <Link to="/ngo/demand" className="text-emerald-600 underline">Demand history</Link>
    <h1 className="text-3xl font-bold">{create ? 'Record daily demand' : 'Daily demand details'}</h1>
    <OperationFeedback action={action} />
    <ResourceState resource={resource}>{record => <Card>
      <form className="space-y-4" aria-busy={action.busy} onSubmit={event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const payload = Object.fromEntries(countInputs.map(([key]) => [key, Number(form.get(key))]));
        payload.is_holiday = form.has('is_holiday');
        const demandDate = record?.demand_date ?? form.get('demand_date');
        void action.submit(async () => {
          try {
            if (record) {
              await updateDailyDemand(demandDate, payload);
              return 'Daily demand updated.';
            }
            await createDailyDemand({ ...payload, demand_date: demandDate });
            navigate('/ngo/demand/records/' + demandDate, { replace: true });
          } catch (error) {
            if (!record && ['TIMEOUT', 'NETWORK_ERROR'].includes(error.code)) {
              const saved = await optionalResource(dailyDemand(demandDate));
              if (saved) navigate('/ngo/demand/records/' + demandDate, { replace: true });
            }
            throw error;
          } finally {
            if (record) resource.refresh();
          }
        });
      }}>
        <fieldset disabled={action.busy} className="grid gap-4 sm:grid-cols-2">
          {record ? <p className="sm:col-span-2">Operational date {record.demand_date} (IST)</p>
            : <Field label="Completed date (IST)" name="demand_date" type="date" max={yesterday()} required />}
          {countInputs.map(([name, label]) => <Field key={name} name={name} label={label} type="number" min={0} step={1} max={2147483647} required defaultValue={record?.[name]} />)}
          <label className="flex items-center gap-2"><input name="is_holiday" type="checkbox" defaultChecked={record?.is_holiday} /> Holiday</label>
        </fieldset>
        <Button type="submit" disabled={action.busy}>{action.busy ? 'Saving…' : 'Save daily demand'}</Button>
      </form>
    </Card>}</ResourceState>
  </div>;
}

export default function NgoDemand() {
  const [page, setPage] = useState(1);
  const [date, setDate] = useState('');
  const [holiday, setHoliday] = useState(false);
  const loadHistory = useCallback(() => forecastHistory({ page, per_page: 15,
    ...(date && { forecast_date: date }) }), [page, date]);
  const history = useResource(loadHistory);
  const readiness = useResource(forecastReadiness);
  const latest = useResource(loadLatest);
  const action = useSubmission();
  return <div className="max-w-5xl space-y-4">
    <h1 className="text-3xl font-bold">Demand history and forecasting</h1>
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="space-y-3"><h2 className="text-lg font-bold">Forecast readiness</h2>
        <p className="text-sm">Today’s forecast needs 30 consecutive completed days of demand history. Dates use IST.</p>
        <ResourceState resource={readiness}>{data => <>
          <p>{data.available_days} of {data.required_days} days present · {data.history_ready_for_forecast ? 'History ready' : 'History incomplete'}</p>
          <p className="text-sm">{data.history_start_date} to {data.history_end_date}</p>
          {data.missing_dates.length > 0 && <details className="text-sm"><summary>{data.missing_days} missing dates</summary>
            <p>{data.missing_dates.join(', ')}</p></details>}
          <label className="flex items-center gap-2"><input type="checkbox" checked={holiday}
            onChange={event => setHoliday(event.target.checked)} disabled={action.busy} /> Today is a holiday</label>
          <Button disabled={action.busy || !data.history_ready_for_forecast}
            onClick={() => action.submit(async () => {
              try {
                await generateForecast({ forecast_date: data.forecast_date, is_holiday: holiday });
                return 'Forecast generated.';
              } finally {
                latest.refresh();
                history.refresh();
                readiness.refresh();
              }
            })}>{action.busy ? 'Generating…' : 'Generate today’s forecast'}</Button>
        </>}</ResourceState>
        <OperationFeedback action={action} />
      </Card>
      <Card className="space-y-3">
        <h2 className="text-lg font-bold">Today’s latest forecast</h2>
        <ResourceState resource={latest}>{data => <Prediction data={data} />}</ResourceState>
      </Card>
    </div>
    <DailyHistory />
    <ForecastHistory page={page} setPage={setPage} resource={history} date={date} setDate={setDate} />
  </div>;
}
