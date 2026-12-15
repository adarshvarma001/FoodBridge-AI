import React, { useCallback, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Badge from '../../components/ui/Badge';
import { RequestError, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationFeedback } from '../../components/common/OperationFeedback';
import { apiClient } from '../../services/apiClient';
import { cancelDonation, getAllocations, getDonation, getExecutions, getUrgency, optionalResource, processDonation } from '../../services/donorService';
import { formatIST, readable } from '../../utils/donationFields';
import { isAmbiguousProcessError, processableStatuses, workflowRecovery } from '../../utils/workflowState';
import { dispatchDelivery } from '../../services/operationsService';
import DonationTracking from './DonationTracking';
import DonationUrgency from './DonationUrgency';

const cancellable = ['CREATED', 'PRIORITIZED', 'MATCHED'];
const recordKey = id => 'foodbridge_pending_workflow_' + id;

function getPending(id) {
  try {
    return JSON.parse(sessionStorage.getItem(recordKey(id)));
  } catch {
    return null;
  }
}

function storePending(id, value) {
  try {
    if (value) sessionStorage.setItem(recordKey(id), JSON.stringify(value));
    else sessionStorage.removeItem(recordKey(id));
  } catch {
    // Persisting a pending marker is optional when storage is restricted.
  }
}

function WorkflowNotice({ latest, recovery, result }) {
  if (recovery === 'running') return <p role="status" className="text-sm">The latest workflow is still recorded as running. Check persisted status before trying again.</p>;
  if (recovery === 'checking') return <p role="status" className="text-sm">The request may have reached the server. Check persisted status before retrying. If no new execution appears, recheck after the workflow window has elapsed.</p>;
  if (result?.status === 'COMPLETED') return <p role="status" className="text-sm">Processing completed. Review the stored allocation and delivery results below.</p>;
  if (latest?.error_category === 'LLM_UNAVAILABLE') return <p className="text-sm">The workflow provider was unavailable. Review stored results before trying again.</p>;
  if (latest?.status === 'BLOCKED' || latest?.status === 'FAILED') return <p className="text-sm">
    Last workflow {readable(latest.status).toLowerCase()}. {latest.outcome.reason ? readable(latest.outcome.reason) + '.' : 'Review urgency, allocations and execution history.'}
  </p>;
  return null;
}

function DonationPage({ id }) {
  const location = useLocation();
  const loadDonation = useCallback(async () => {
    const donation = await getDonation(id);
    const [allocations, history, profile] = await Promise.all([
      getAllocations(id), getExecutions(id, { agent_name: 'orchestrator', per_page: 1 }), apiClient.get('/donors/me'),
    ]);
    return { donation, allocations, latest: history.executions[0], profile, checkedAt: Date.now() };
  }, [id]);
  const state = useResource(loadDonation);
  const loadUrgency = useCallback(() => optionalResource(getUrgency(id)), [id]);
  const urgency = useResource(loadUrgency);
  const [pending, setPending] = useState(() => getPending(id));
  const [result, setResult] = useState(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [detailVersion, setDetailVersion] = useState(0);
  const action = useSubmission();
  const dispatch = useSubmission();

  function refresh() {
    setDetailVersion(value => value + 1);
    state.refresh();
    urgency.refresh();
  }

  function mark(value) {
    setPending(value);
    storePending(id, value);
  }

  function performDispatch(allocationId, operation, volunteerId) {
    void dispatch.submit(async () => {
      try {
        const result = await dispatchDelivery(allocationId, operation, volunteerId);
        if (result.outcome === 'BLOCKED') {
          throw new Error(result.reason === 'NO_ELIGIBLE_VOLUNTEER' ? 'No eligible volunteer is available.' :
            'The selected volunteer is unavailable or no longer has enough carrying capacity.');
        }
        return operation === 'reassign' ? 'Volunteer reassigned.' : 'Volunteer assigned.';
      } finally {
        refresh();
      }
    });
  }

  return <div className="max-w-6xl space-y-5">
    <Link to="/donor/donations" className="text-sm text-emerald-600 underline">My Donations</Link>
    <ResourceState resource={state}>{({ donation, allocations, latest, profile, checkedAt }) => {
      const recovery = workflowRecovery(pending, latest, checkedAt);
      const locked = recovery !== 'ready' || action.busy || dispatch.busy;
      const freshFood = [donation.pickup_deadline, ...donation.items.map(item => item.usable_until)]
        .every(value => Date.parse(value) > Date.now());
      const canProcess = profile.is_verified && freshFood && processableStatuses.includes(donation.status);
      const requiresUrgency = donation.status === 'PRIORITIZED' && (!urgency.data || urgency.data.is_stale || urgency.data.complete_batch === false);
      const ineligible = ['REVIEW', 'REJECTED'].includes(urgency.data?.summary.eligibility_status);
      const canEdit = profile.is_verified && freshFood && donation.status === 'CREATED';

      function trigger() {
        void action.submit(async () => {
          const attempt = { startedAt: Date.now(), executionId: latest?.id ?? null };
          mark(attempt);
          setResult(null);
          try {
            const response = await processDonation(id);
            setResult(response);
            mark(null);
          } catch (error) {
            if (!isAmbiguousProcessError(error)) mark(null);
            throw error;
          } finally {
            refresh();
          }
        });
      }

      return <>
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="text-3xl font-bold">Donation details</h1>
            <Badge>{readable(donation.status)}</Badge>
          </div>
          {location.state?.notice && <p role="status" className="text-sm text-emerald-600">{location.state.notice}</p>}
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div><dt className="font-semibold">Created</dt><dd>{formatIST(donation.created_at)}</dd></div>
            <div><dt className="font-semibold">Updated</dt><dd>{formatIST(donation.updated_at)}</dd></div>
            <div><dt className="font-semibold">Pickup deadline</dt><dd>{formatIST(donation.pickup_deadline)}</dd></div>
            <div><dt className="font-semibold">Pickup address</dt><dd>{donation.pickup_address?.address_line}, {donation.pickup_address?.city?.name}</dd></div>
          </dl>
          {donation.notes && <p className="whitespace-pre-wrap break-words text-sm">{donation.notes}</p>}
          <div className="flex flex-wrap items-center gap-3">
            {canEdit && !locked && <Link className="text-emerald-600 underline" to={'/donor/donations/' + id + '/edit'}>Edit donation</Link>}
            {cancellable.includes(donation.status) && <Button size="sm" variant="danger" disabled={locked}
              onClick={() => setConfirmCancel(true)}>Cancel donation</Button>}
          </div>
          {confirmCancel && <div className="space-y-3 rounded-xl border border-rose-500/30 p-3">
            <p className="text-sm">Cancel this donation? The backend will mark it cancelled.</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" disabled={action.busy} onClick={() => setConfirmCancel(false)}>Keep donation</Button>
              <Button size="sm" variant="danger" disabled={locked} onClick={() => action.submit(async () => {
                await cancelDonation(id);
                setConfirmCancel(false);
                refresh();
              })}>Confirm cancellation</Button>
            </div>
          </div>}
        </Card>
        <Card className="space-y-3">
          <h2 className="text-lg font-bold">Food items · {donation.total_meals} meals · {donation.total_quantity_kg} kg</h2>
          <ul className="grid gap-3 sm:grid-cols-2">
            {donation.items.map(item => <li key={item.id} className="space-y-1 rounded-xl border border-slate-200 p-4 text-sm dark:border-slate-800">
              <h3 className="font-semibold">{readable(item.food_type)} · {readable(item.food_category)}</h3>
              <p>{item.meal_count} meals · {item.quantity_kg} kg</p>
              <p>{readable(item.storage_condition)} · {readable(item.packaging_type)}</p>
              <p>Prepared {formatIST(item.prepared_at)}</p><p>Usable until {formatIST(item.usable_until)}</p>
            </li>)}
          </ul>
        </Card>
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-bold">Agent processing</h2>
            <Link className="text-sm text-emerald-600 underline" to={'/agents/' + id}>Execution history</Link>
          </div>
          {latest && <p className="text-sm">Latest recorded workflow · {readable(latest.status)} · {formatIST(latest.updated_at)}</p>}
          <WorkflowNotice latest={latest} recovery={recovery} result={result} />
          <RequestError error={action.error} />
          <div className="flex flex-wrap gap-3">
            {canProcess && <Button size="sm" disabled={locked || confirmCancel || urgency.loading || Boolean(urgency.error) || requiresUrgency || ineligible} onClick={trigger}>
              {action.busy ? 'Working…' : 'Process donation'}
            </Button>}
            <Button size="sm" variant="secondary" disabled={action.busy} onClick={refresh}>Check persisted status</Button>
          </div>
          {canProcess && !urgency.loading && !urgency.error && (requiresUrgency || ineligible) &&
            <p className="text-sm">Review or regenerate urgency below before processing this donation.</p>}
          {!canProcess && !profile.is_verified && <p className="text-sm">A verified donor profile is required to run processing.</p>}
        </Card>
        <DonationUrgency donation={donation} resource={urgency} verified={profile.is_verified} locked={locked} onChange={refresh} />
        <OperationFeedback action={dispatch} />
        <DonationTracking key={'tracking' + detailVersion} id={id} donation={donation} allocations={allocations} onRefresh={refresh}
          dispatch={{ busy: dispatch.busy, perform: performDispatch }} workflowBusy={!profile.is_verified || action.busy || recovery !== 'ready'} />
      </>;
    }}</ResourceState>
  </div>;
}

export default function DonationDetail() {
  const { id } = useParams();
  return <DonationPage key={id} id={id} />;
}
