import React, { useCallback, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowLeft, ArrowRight, Package, Plus, Trash2 } from 'lucide-react';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Field, inputClass, RequestError, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { apiClient } from '../../services/apiClient';
import { createDonation, getDonation, updateDonation } from '../../services/donorService';
import { donationPayload, istInput, itemFields, readable } from '../../utils/donationFields';

const blankItem = () => ({ key: crypto.randomUUID(), ...Object.fromEntries(itemFields.map(([name]) => [name, ''])) });
const labels = Object.fromEntries([['pickup_deadline', 'Pickup deadline'], ['notes', 'Notes'], ...itemFields]);
const loadDonor = () => apiClient.get('/donors/me');

function initialForm(donation) {
  return {
    notes: donation?.notes ?? '',
    pickup_deadline: istInput(donation?.pickup_deadline),
    items: donation ? donation.items.map(item => ({
      ...item, key: item.id, prepared_at: istInput(item.prepared_at), usable_until: istInput(item.usable_until),
    })) : [blankItem()],
  };
}

function DonationWizard({ donation, profile }) {
  const [initial] = useState(() => initialForm(donation));
  const [values, setValues] = useState(initial);
  const [step, setStep] = useState(1);
  const action = useSubmission();
  const navigate = useNavigate();
  const pickup = donation?.pickup_address ?? profile.address;
  const edit = Boolean(donation);
  const expired = edit && [donation.pickup_deadline, ...donation.items.map(item => item.usable_until)]
    .some(value => Date.parse(value) <= Date.now());

  if (!profile.is_verified || !pickup || (edit && (donation.status !== 'CREATED' || expired))) {
    return <Card className="space-y-3">
      <h1 className="text-2xl font-bold">{edit ? 'Edit donation' : 'Create donation'}</h1>
      <p>{!pickup && 'Add a pickup address in account settings.'}
        {pickup && !profile.is_verified && 'A verified donor profile is required.'}
        {pickup && profile.is_verified && edit && 'Only unexpired donations in Created status can be edited.'}</p>
      <Link to={!pickup || !profile.is_verified ? '/account' : '/donor/donations/' + donation.id} className="text-emerald-600 underline">
        {!pickup || !profile.is_verified ? 'Account settings' : 'Return to donation'}
      </Link>
    </Card>;
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (step === 1) {
      setStep(2);
      return;
    }
    void action.submit(async () => {
      const payload = donationPayload(values);
      if (edit) {
        if (values.items === initial.items) delete payload.items;
        if (values.notes.trim() === initial.notes.trim()) delete payload.notes;
        if (values.pickup_deadline === initial.pickup_deadline) delete payload.pickup_deadline;
        if (!Object.keys(payload).length) return 'No changes to save.';
      }
      const saved = edit ? await updateDonation(donation.id, payload) : await createDonation(payload);
      navigate('/donor/donations/' + saved.id, { replace: true, state: { notice: edit ? 'Donation updated.' : 'Donation created.' } });
    });
  }

  function updateItem(key, name, value) {
    setValues(current => ({ ...current, items: current.items.map(item =>
      item.key === key ? { ...item, [name]: value } : item) }));
  }

  return <motion.div initial={{ opacity: 0, y: 15 }} animate={{ opacity: 1, y: 0 }} className="max-w-4xl space-y-5">
    <Link to={edit ? '/donor/donations/' + donation.id : '/donor/donations'} className="inline-flex items-center gap-2 text-sm text-emerald-600">
      <ArrowLeft size={16} /> {edit ? 'Donation details' : 'My Donations'}
    </Link>
    <h1 className="flex items-center gap-3 text-3xl font-bold"><Package /> {edit ? 'Edit donation' : 'Create donation'}</h1>
    <p className="text-sm font-medium text-emerald-700 dark:text-emerald-400">Step {step} of 2 · {step === 1 ? 'Food items' : 'Pickup details'}</p>
    <form onSubmit={handleSubmit} className="space-y-4" aria-busy={action.busy}>
      <fieldset disabled={action.busy} className="space-y-4">
        {step === 1 ? <>
          {values.items.map((item, index) => <Card key={item.key} className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-lg font-bold">Food item {index + 1}</h2>
              {values.items.length > 1 && <Button variant="ghost" size="sm" aria-label={'Remove food item ' + (index + 1)}
                onClick={() => setValues({ ...values, items: values.items.filter(row => row.key !== item.key) })}><Trash2 size={16} /></Button>}
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              {itemFields.map(([name, label, options]) => {
                const props = Array.isArray(options)
                  ? { options: [['', 'Select ' + label.toLowerCase()], ...options.map(option => [option, readable(option)])] }
                  : { ...options, ...(options.type === 'datetime-local' ? { step: 1 } : {}) };
                return <Field key={name} name={name + '_' + index} label={label} required
                  value={item[name]} onChange={event => updateItem(item.key, name, event.target.value)} {...props} />;
              })}
            </div>
          </Card>)}
          <Button variant="secondary" disabled={values.items.length >= 50}
            onClick={() => setValues({ ...values, items: [...values.items, blankItem()] })}>
            <Plus size={16} className="mr-2" /> Add food item
          </Button>
        </> : <Card className="space-y-4">
          <div>
            <h2 className="text-lg font-bold">Pickup address</h2>
            <p>{pickup.address_line}, {pickup.city?.name} {pickup.postal_code}</p>
            <p className="text-sm text-slate-500">{edit ? 'This donation keeps its original pickup address.' : 'This donation uses your verified pickup address.'}</p>
          </div>
          <Field label="Pickup deadline (IST)" name="pickup_deadline" type="datetime-local" step={1} required
            value={values.pickup_deadline} onChange={event => setValues({ ...values, pickup_deadline: event.target.value })} />
          <label className="block space-y-1">
            <span className="block text-sm font-medium">Notes (optional)</span>
            <textarea name="notes" className={inputClass} maxLength={1000} rows={3} value={values.notes}
              onChange={event => setValues({ ...values, notes: event.target.value })} />
          </label>
          <p className="text-sm">{values.items.length} food {values.items.length === 1 ? 'item' : 'items'} · {values.items.reduce((sum, item) => sum + Number(item.meal_count), 0)} meals</p>
        </Card>}
      </fieldset>
      <RequestError error={action.error} labels={labels} />
      {action.message && <p role="status">{action.message}</p>}
      {['TIMEOUT', 'NETWORK_ERROR'].includes(action.error?.code) && <p className="text-sm">
        Check <Link to="/donor/donations" className="underline">My Donations</Link> before submitting again. The server may have saved the change.
      </p>}
      <div className="flex flex-wrap gap-3">
        {step === 2 && <Button variant="secondary" disabled={action.busy} onClick={() => setStep(1)}>Back to food items</Button>}
        <Button type="submit" disabled={action.busy}>
          {step === 1 ? 'Continue to pickup' : action.busy ? 'Saving…' : edit ? 'Save donation' : 'Create donation'}
          <ArrowRight size={16} className="ml-2" />
        </Button>
      </div>
    </form>
  </motion.div>;
}

export default function CreateDonation() {
  const { id } = useParams();
  const load = useCallback(() => Promise.all([loadDonor(), id ? getDonation(id) : null]), [id]);
  const resource = useResource(load);
  return <ResourceState resource={resource}>{([profile, donation]) =>
    <DonationWizard key={id ?? 'new'} profile={profile} donation={donation} />
  }</ResourceState>;
}
