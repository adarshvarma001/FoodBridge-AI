import React, { useState } from 'react';
import { Field, ResourceState, useResource } from '../../components/common/ApiState';
import { OperationConfirmation } from '../../components/common/OperationFeedback';
import Button from '../../components/ui/Button';
import { volunteerCandidates } from '../../services/operationsService';
import { readable } from '../../utils/donationFields';

function CandidatePicker({ allocationId, delivery, operation, busy, perform }) {
  const [load] = useState(() => () => volunteerCandidates(allocationId));
  const candidates = useResource(load);
  const [selected, setSelected] = useState('');
  const [confirm, setConfirm] = useState(false);
  return <ResourceState resource={candidates}>{data => {
    const eligible = data.candidates.filter(candidate => candidate.volunteer_id !== delivery?.volunteer_id);
    const chosen = eligible.find(candidate => candidate.volunteer_id === selected);
    return <div className="space-y-3 border-t border-slate-200 pt-3 dark:border-slate-700">
      {!eligible.length ? <p className="text-sm">No eligible {delivery ? 'replacement volunteer' : 'volunteer'} is available.</p> :
        <>
          <Field name="volunteer_id" label="Eligible volunteer" value={selected} disabled={busy}
            options={[[ '', 'Choose a volunteer' ], ...eligible.map(candidate => [candidate.volunteer_id,
              readable(candidate.vehicle_type) + ' · ' + candidate.capacity_kg + ' kg · ' + candidate.volunteer_id.slice(0, 8)])]}
            onChange={event => setSelected(event.target.value)} />
          {chosen && <p className="text-sm">Geographical distance · {chosen.volunteer_to_pickup_km.toFixed(2)} km to pickup · {chosen.pickup_to_ngo_km.toFixed(2)} km from pickup to NGO</p>}
          <Button size="sm" disabled={!chosen || busy} onClick={() => setConfirm(true)}>{readable(operation)} volunteer</Button>
          {confirm && chosen && <OperationConfirmation title={readable(operation) + ' this volunteer?'} busy={busy}
            dismiss={() => setConfirm(false)} submit={() => perform(allocationId, operation, chosen.volunteer_id)}>
            {readable(chosen.vehicle_type)} · capacity {chosen.capacity_kg} kg
          </OperationConfirmation>}
        </>}
      <div><Button size="sm" variant="secondary" disabled={busy} onClick={candidates.refresh}>Refresh eligible volunteers</Button></div>
    </div>;
  }}</ResourceState>;
}

export default function DonorDispatch({ allocation, delivery, operation, busy, perform }) {
  const [open, setOpen] = useState(false);
  if (!operation) return null;
  return <div className="space-y-3">
    <Button size="sm" variant="secondary" disabled={busy} aria-expanded={open} onClick={() => setOpen(value => !value)}>
      {open ? 'Hide volunteers' : delivery ? 'Find a replacement volunteer' : 'Find eligible volunteers'}
    </Button>
    {open && <CandidatePicker allocationId={allocation.id} delivery={delivery} operation={operation} busy={busy} perform={perform} />}
  </div>;
}
