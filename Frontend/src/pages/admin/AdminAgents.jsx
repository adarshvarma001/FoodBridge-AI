import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { ResourceState, useResource } from '../../components/common/ApiState';
import Card from '../../components/ui/Card';
import { getAdmin } from '../../services/adminService';
import { readable } from '../../utils/donationFields';
import { ExecutionDetail, ExecutionHistory } from '../agents/AgentCenter';
import { adminLink, Counts, Facts, number, percent } from './AdminViews';

const report = () => getAdmin('reports/agents');

export default function AdminAgents() {
  const { id } = useParams();
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">Agent monitoring</h1>
    {id ? <>
      <Link to="/admin/agents" className={adminLink}>Back to execution history</Link>
      <ExecutionDetail id={id} platform />
    </> : <><AgentReport /><ExecutionHistory platform /></>}
  </div>;
}

function AgentReport() {
  const resource = useResource(report);
  return <ResourceState resource={resource}>{data => <>
    <Card className="space-y-3">
      <h2 className="text-lg font-bold">Recorded execution activity</h2>
      <Facts values={[
        ['Workflows', number(data.workflow_total)], ['Tool calls', number(data.tool_action_total)],
        ['Average execution duration (ms)', number(data.average_execution_ms)],
        ['Recorded input tokens', number(data.recorded_input_tokens)],
        ['Recorded output tokens', number(data.recorded_output_tokens)],
        ['Success rate', percent(data.success_rate_percent)], ['Failure rate', percent(data.failure_rate_percent)],
      ]} />
      <p className="text-sm">Rates use {data.rate_denominator}.</p>
    </Card>
    <Counts title="Workflow outcomes" values={data.workflows_by_status} />
    <Counts title="All execution outcomes" values={data.by_status} />
    {Object.keys(data.failure_categories).length > 0 && <Counts title="Recorded failure categories" values={data.failure_categories} />}
    {Object.entries(data.by_agent).map(([agent, statuses]) => <Counts key={agent} title={readable(agent) + ' outcomes'} values={statuses} />)}
  </>}</ResourceState>;
}
