import React, { useCallback, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Bot } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Field, Pagination, ResourceState, useResource } from '../../components/common/ApiState';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import { getExecution, getExecutions, getPlatformExecutions, listDonations } from '../../services/donorService';
import { formatIST, readable } from '../../utils/donationFields';

const agentNames = ['allocation', 'demand', 'logistics', 'matching', 'monitoring', 'orchestrator', 'urgency'];
const statuses = ['RUNNING', 'COMPLETED', 'BLOCKED', 'FAILED'];
const actions = ['workflow', 'inspect_logistics', 'discover_volunteers', 'assign_volunteer', 'inspect_workflow',
  'inspect_supply', 'evaluate_demand', 'inspect_donation', 'predict_urgency', 'read_urgency', 'rank_candidates',
  'allocate_donation', 'read_allocations'];
const countFields = ['requests', 'tool_executions', 'candidate_count', 'allocation_count', 'allocated_meals',
  'remaining_meals', 'original_meals', 'eligible_volunteer_count', 'item_count', 'usable_remaining_item_count'];

export function ExecutionDetail({ id, platform = false }) {
  const load = useCallback(() => getExecution(id), [id]);
  const resource = useResource(load);
  return <ResourceState resource={resource}>{record => <div className="space-y-2 rounded-xl bg-slate-100 p-4 text-sm dark:bg-slate-800">
    <p>{record.decision_summary}</p>
    <p className="break-all">Workflow {record.workflow_id}</p>
    <p>{record.action === 'workflow' ? 'Workflow execution' : 'Tool call'}</p>
    {platform && record.donation_id && <Link className="text-emerald-700 underline dark:text-emerald-400"
      to={'/admin/donations/' + record.donation_id}>View associated donation</Link>}
    <div className="grid gap-2 sm:grid-cols-2">
      <p>Recorded start · {formatIST(record.created_at)}</p>
      <p>Completion · {record.status === 'RUNNING' ? 'Pending' : formatIST(record.updated_at)}</p>
      <p>Duration · {record.status === 'RUNNING' ? 'Pending' : record.execution_time_ms == null ? 'Unavailable' : record.execution_time_ms + ' ms'}</p>
      {record.outcome?.reason && <p>Outcome · {readable(record.outcome.reason)}</p>}
      {record.outcome?.donation_status && <p>Donation status · {readable(record.outcome.donation_status)}</p>}
      {record.outcome?.eligibility_status && <p>Eligibility · {readable(record.outcome.eligibility_status)}</p>}
      {record.outcome?.urgency_level && <p>Urgency · {readable(record.outcome.urgency_level)}</p>}
      {record.outcome?.outcome && <p>Result · {readable(record.outcome.outcome)}</p>}
      {record.error_category && <p>Failure category · {readable(record.error_category)}</p>}
      {countFields.filter(field => record.outcome?.[field] != null).map(field =>
        <p key={field}>{readable(field)} · {record.outcome[field]}</p>)}
      {['prompt_tokens', 'completion_tokens', 'total_tokens'].filter(field => record.token_usage?.[field] != null)
        .map(field => <p key={field}>{readable(field)} · {record.token_usage[field]}</p>)}
    </div>
  </div>}</ResourceState>;
}

export function ExecutionHistory({ id, role, platform = false }) {
  const [filters, setFilters] = useState({ page: 1, status: '', agent_name: '', action: '' });
  const [selected, setSelected] = useState(null);
  const load = useCallback(() => {
    const params = { per_page: 10, ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== '')) };
    return platform ? getPlatformExecutions(params) : getExecutions(id, params);
  }, [id, platform, filters]);
  const resource = useResource(load);
  function pick(name, value) {
    setSelected(null);
    setFilters(current => ({ ...current, page: 1, [name]: value }));
  }
  return <Card className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-bold">{platform ? 'Platform execution history' : 'Donation execution history'}</h2>
      <div className="flex flex-wrap gap-3">
        {role === 'DONOR' && <Link to={'/donor/donations/' + id} className="text-sm text-emerald-600 underline">Donation details</Link>}
        {!platform && <Link to="/agents" className="text-sm text-emerald-600 underline">Choose another donation</Link>}
        <Button size="sm" variant="secondary" disabled={resource.loading} onClick={resource.refresh}>Refresh history</Button>
      </div>
    </div>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <Field label="Agent" name="agent_name" value={filters.agent_name} onChange={event => pick('agent_name', event.target.value)}
        options={[['', 'All agents'], ...agentNames.map(name => [name, readable(name)])]} />
      <Field label="Status" name="status" value={filters.status} onChange={event => pick('status', event.target.value)}
        options={[['', 'All statuses'], ...statuses.map(status => [status, readable(status)])]} />
      {platform && <Field label="Action" name="action" value={filters.action} onChange={event => pick('action', event.target.value)}
        options={[['', 'All actions'], ...actions.map(name => [name, readable(name)])]} />}
    </div>
    <ResourceState resource={resource}>{data => <>
      {!data.executions.length && <p className="text-sm text-slate-500">No execution records match these filters.</p>}
      <ul className="divide-y divide-slate-200 dark:divide-slate-800">
        {data.executions.map(record => <li key={record.id} className="space-y-3 py-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="font-semibold">{readable(record.agent_name)} · {readable(record.action)}</h3>
              <p className="text-sm text-slate-500">{formatIST(record.created_at)}</p>
              {platform && <p className="text-sm">{record.action === 'workflow' ? 'Workflow execution' : 'Tool call'}
                {record.execution_time_ms != null && ' · ' + record.execution_time_ms + ' ms'}
                {record.error_category && ' · ' + readable(record.error_category)}</p>}
            </div>
            <div className="flex items-center gap-3">
              <Badge>{readable(record.status)}</Badge>
              <Button size="sm" variant="secondary" aria-expanded={selected === record.id}
                onClick={() => setSelected(selected === record.id ? null : record.id)}>
                {selected === record.id ? 'Hide record' : 'View record'}
              </Button>
            </div>
          </div>
          {selected === record.id && <ExecutionDetail id={record.id} platform={platform} />}
        </li>)}
      </ul>
      <Pagination meta={data.pagination} onPage={page => { setSelected(null); setFilters({ ...filters, page }); }} />
    </>}</ResourceState>
  </Card>;
}

function DonationPicker({ role }) {
  const navigate = useNavigate();
  const [page, setPage] = useState(1);
  const load = useCallback(() => role === 'DONOR' ? listDonations({ page, per_page: 10 }) : Promise.resolve(null), [page, role]);
  const resource = useResource(load);
  if (role === 'ADMIN') return <Card className="space-y-3">
    <h2 className="text-lg font-bold">Look up a donation</h2>
    <p className="text-sm text-slate-500">Enter a donation ID to view its recorded executions.</p>
    <form className="max-w-md space-y-3" onSubmit={event => {
      event.preventDefault();
      const id = new FormData(event.currentTarget).get('donation_id').trim();
      navigate('/agents/' + encodeURIComponent(id));
    }}>
      <Field label="Donation ID" name="donation_id" required pattern="[0-9A-Fa-f-]{36}" />
      <Button type="submit">Show execution history</Button>
    </form>
  </Card>;

  return <Card className="space-y-4"><h2 className="text-lg font-bold">Choose a donation</h2>
    <ResourceState resource={resource}>{data => <>
      {!data.donations.length && <p className="text-sm text-slate-500">No donations yet.</p>}
      <ul className="space-y-2">
        {data.donations.map(donation => <li key={donation.id}>
          <Link to={'/agents/' + donation.id} className="text-emerald-600 underline">
            {formatIST(donation.created_at)} · {donation.total_meals} meals · {readable(donation.status)}
          </Link>
        </li>)}
      </ul>
      <Pagination meta={data.pagination} onPage={setPage} />
    </>}</ResourceState>
  </Card>;
}

export default function AgentCenter() {
  const { id } = useParams();
  const { user } = useAuth();
  return <div className="max-w-5xl space-y-5">
    <h1 className="flex items-center gap-3 text-3xl font-bold"><Bot /> Agent Center</h1>
    {!['ADMIN', 'DONOR'].includes(user.role)
      ? <Card>Execution records are available to the donation owner and administrators.</Card>
      : id ? <ExecutionHistory key={id} id={id} role={user.role} /> : <DonationPicker role={user.role} />}
  </div>;
}
