import React from 'react';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { RequestError, ResourceState, useSubmission } from '../../components/common/ApiState';
import { generateUrgency } from '../../services/donorService';
import { formatIST, readable } from '../../utils/donationFields';

const percent = value => new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 }).format(value);

export default function DonationUrgency({ donation, resource, verified, locked, onChange }) {
  const id = donation.id;
  const action = useSubmission();
  const canGenerate = verified && !locked && ['CREATED', 'PRIORITIZED'].includes(donation.status)
    && [donation.pickup_deadline, ...donation.items.map(item => item.usable_until)].every(value => Date.parse(value) > Date.now());
  return <Card className="space-y-4" id="urgency">
    <div className="flex flex-wrap justify-between gap-3">
      <h2 className="text-lg font-bold">Urgency prediction</h2>
      {canGenerate && <Button size="sm" disabled={action.busy || resource.loading} onClick={() => action.submit(async () => {
        await generateUrgency(id);
        onChange();
      })}>{action.busy ? 'Generating…' : 'Generate urgency'}</Button>}
    </div>
    <p className="text-sm text-slate-500">The model estimates urgency and eligibility. Food-safety review is still required.</p>
    <RequestError error={action.error} />
    <ResourceState resource={resource}>{prediction => {
      if (!prediction) return <p className="text-sm">No urgency prediction is recorded for the current items.</p>;
      const { summary } = prediction;
      return <>
        {(prediction.is_stale || prediction.complete_batch === false) &&
          <p role="status" className="rounded-xl bg-amber-500/10 p-3 text-sm">
            {prediction.complete_batch === false ? 'This prediction is incomplete for the current items.' : 'This prediction is stale.'}
          </p>}
        <p className="font-semibold">{summary.urgency_level ? readable(summary.urgency_level) + ' urgency · ' : ''}
          {summary.eligibility_status === 'REVIEW' ? 'Review required' : readable(summary.eligibility_status)}</p>
        {summary.eligibility_status === 'REVIEW' && <p className="text-sm">Review the food details and pickup window before processing.</p>}
        {summary.eligibility_status === 'REJECTED' && <p className="text-sm">This result prevents redistribution processing for the rejected food.</p>}
        <p className="text-sm">{formatIST(prediction.predicted_at)} · {prediction.model_version}</p>
        <ul className="space-y-3">
          {prediction.items.map((item, index) => {
            const source = donation.items.find(food => food.id === item.donation_item_id);
            return <li key={item.id || index} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-slate-800">
              <strong>{source ? readable(source.food_type) : 'Previously predicted item'}</strong>
              {' · '}{item.eligibility_status === 'REVIEW' ? 'Review required' : readable(item.eligibility_status)}
              {item.urgency_level && ' · ' + readable(item.urgency_level)}
              {item.confidence != null && ' · Confidence ' + percent(item.confidence)}
              {item.probabilities && <dl className="mt-2 flex flex-wrap gap-x-4">
                {Object.entries(item.probabilities).map(([level, value]) =>
                  <div key={level}><dt className="inline">{readable(level)} </dt><dd className="inline">{percent(value)}</dd></div>)}
              </dl>}
            </li>;
          })}
        </ul>
      </>;
    }}</ResourceState>
  </Card>;
}
