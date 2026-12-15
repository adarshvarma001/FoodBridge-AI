import React, { lazy, Suspense, useCallback, useState } from 'react';
import { apiClient } from '../../services/apiClient';
import { getCurrentUser } from '../../services/authService';
import { optionalResource } from '../../services/donorService';
import { useAuth } from '../../context/AuthContext';
import { Field, RequestError, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import { foodCategories, readable } from '../../utils/donationFields';
import { vehicleTypes } from '../../utils/deliveryState';

const roleRoutes = { DONOR: '/donors/me', NGO: '/ngos/me', VOLUNTEER: '/volunteers/me' };
const AddressMap = lazy(() => import('./AddressMap'));
const requiredText = maxLength => ({ required: true, maxLength });
const people = { type: 'number', required: true, min: 0, max: 2147483647, step: 1 };
const roleFields = {
  DONOR: [
    ['donor_type', 'Donor type', requiredText(30)],
    ['organization_name', 'Organization name', { maxLength: 150 }],
  ],
  NGO: [
    ['organization_name', 'Organization name', { ...requiredText(150), minLength: 2 }],
    ['registration_number', 'Registration number', { maxLength: 100 }],
    ['ngo_type', 'NGO type', requiredText(50)],
    ['beneficiary_group', 'Beneficiary group', requiredText(50)],
    ['daily_capacity_meals', 'Daily capacity (meals)', people],
    ['current_beneficiaries', 'Current beneficiaries', people],
  ],
  VOLUNTEER: [
    ['vehicle_type', 'Vehicle type', { maxLength: 30 }],
    ['vehicle_capacity_kg', 'Vehicle capacity (kg)', { type: 'number', required: true, min: 0, max: 99999999.99, step: 0.01 }],
  ],
};

const personalFields = [
  ['full_name', 'Full name', { required: true, minLength: 2, maxLength: 150, autoComplete: 'name' }],
  ['phone', 'Phone', { type: 'tel', maxLength: 20, autoComplete: 'tel' }],
];
const addressFields = [
  ['address_line', 'Address line', { required: true, minLength: 5, maxLength: 500, autoComplete: 'street-address' }],
  ['postal_code', 'Postal code', { maxLength: 10, autoComplete: 'postal-code' }],
  ['latitude', 'Latitude', { required: true, type: 'number', min: -90, max: 90, step: 'any' }],
  ['longitude', 'Longitude', { required: true, type: 'number', min: -180, max: 180, step: 'any' }],
];

function SubmitFeedback({ action, fields }) {
  return <>
    <RequestError error={action.error} labels={Object.fromEntries(fields.map(([name, label]) => [name, label]))} />
    {action.message && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-400">{action.message}</p>}
  </>;
}

function SettingsForm({ data, fields, save, categories = false, children }) {
  const action = useSubmission();
  function handleSubmit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void action.submit(async () => {
      const changes = {};
      for (const [name, , options] of fields) {
        const input = form.get(name).trim();
        const value = options.type === 'number' ? Number(input) : input || null;
        const previous = options.type === 'number' ? Number(data[name]) : data[name] ?? null;
        if (value !== previous) changes[name] = value;
      }
      if (categories) {
        const selected = form.getAll('accepted_food_categories');
        const previous = data.accepted_food_categories ?? [];
        if (selected.length !== previous.length || selected.some(category => !previous.includes(category))) {
          changes.accepted_food_categories = selected;
        }
      }
      if (!Object.keys(changes).length) return 'No changes to save.';
      return save(changes);
    });
  }
  return <form className="space-y-4" onSubmit={handleSubmit} aria-busy={action.busy}>
    {children}
    <fieldset disabled={action.busy} className="grid gap-4 sm:grid-cols-2">
      {fields.map(([name, label, attributes]) => {
        const options = name === 'vehicle_type' ? [
          ['', 'Select a vehicle'],
          ...vehicleTypes.map(value => [value, readable(value)]),
          ...(data[name] && !vehicleTypes.includes(data[name]) ? [[data[name], readable(data[name]) + ' (select a dispatch vehicle)']] : []),
        ] : undefined;
        return <Field key={name} name={name} label={label} defaultValue={data[name] ?? ''} options={options} {...attributes} />;
      })}
      {categories && <fieldset className="space-y-2 sm:col-span-2">
        <legend className="text-sm font-medium">Accepted food categories</legend>
        <div className="flex flex-wrap gap-4">
          {foodCategories.map(category => <label key={category} className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="accepted_food_categories" value={category}
              defaultChecked={data.accepted_food_categories?.includes(category)} />
            {readable(category)}
          </label>)}
        </div>
      </fieldset>}
    </fieldset>
    <SubmitFeedback action={action} fields={fields} />
    <Button disabled={action.busy} type="submit">{action.busy ? 'Saving…' : 'Save changes'}</Button>
  </form>;
}

function PasswordForm() {
  const action = useSubmission();
  const fields = [['current_password', 'Current password'], ['new_password', 'New password'], ['confirm_password', 'Confirm new password']];
  return <form className="space-y-4" aria-busy={action.busy} onSubmit={event => {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = Object.fromEntries(new FormData(form));
    void action.submit(async () => {
      try {
        if (payload.new_password !== payload.confirm_password) throw new Error('New passwords do not match.');
        await apiClient.post('/users/change-password', payload);
        return 'Password changed.';
      } finally {
        form.reset();
      }
    });
  }}>
    <fieldset disabled={action.busy} className="space-y-4">
      {fields.map(([name, label], index) => <Field key={name} name={name} label={label}
        type="password" required minLength={index === 0 ? 1 : 8} maxLength={128}
        autoComplete={index === 0 ? 'current-password' : 'new-password'} />)}
    </fieldset>
    <SubmitFeedback fields={fields} action={action} />
    <Button disabled={action.busy} type="submit">{action.busy ? 'Changing password…' : 'Change password'}</Button>
  </form>;
}

function AddressForm({ address, cities, onSaved }) {
  const action = useSubmission();
  const [cityId, setCityId] = useState(address?.city_id ?? '');
  const [coordinates, setCoordinates] = useState({
    latitude: address ? String(address.latitude) : '', longitude: address ? String(address.longitude) : '',
  });
  const [mapOpen, setMapOpen] = useState(false);
  const city = cities.find(row => row.id === cityId);
  const canShowMap = Number.isFinite(city?.latitude) && Number.isFinite(city?.longitude);
  const fields = [['city_id', 'City'], ...addressFields];
  if (!cities.length) return <p>No cities are available. Contact support before setting an address.</p>;
  return <form className="space-y-4" onSubmit={event => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void action.submit(async () => {
      const payload = {
        city_id: form.get('city_id'), address_line: form.get('address_line').trim(),
        postal_code: form.get('postal_code').trim() || null,
        latitude: Number(form.get('latitude')), longitude: Number(form.get('longitude')),
      };
      if (address && Object.keys(payload).every(key => payload[key] === address[key])) return 'No changes to save.';
      const saved = address ? await apiClient.patch('/locations/addresses/me', payload)
        : await apiClient.post('/locations/addresses', payload);
      onSaved(saved);
      return 'Address saved. Your profile requires verification.';
    });
  }} aria-busy={action.busy}>
    <p className="text-sm text-slate-500">Enter the coordinates of your actual address. Changes require verification and preserve the pickup address on earlier donations.</p>
    <fieldset disabled={action.busy} className="grid gap-4 sm:grid-cols-2">
      <Field name="city_id" label="City" required value={cityId}
        onChange={event => { setCityId(event.target.value); setCoordinates({ latitude: '', longitude: '' }); }}
        options={[[ '', 'Select a city' ], ...cities.map(city => [city.id, city.name + ', ' + city.state])]} />
      {canShowMap && <div className="sm:col-span-2 space-y-2">
        <Button size="sm" variant="secondary" disabled={action.busy} aria-expanded={mapOpen}
          onClick={() => setMapOpen(open => !open)}>{mapOpen ? 'Hide coordinate map' : 'Choose coordinates on map'}</Button>
        {mapOpen && <Suspense fallback={<p role="status">Loading map…</p>}>
          <AddressMap key={city.id} city={city} coordinates={coordinates} onSelect={setCoordinates} />
        </Suspense>}
      </div>}
      {addressFields.map(([name, label, props]) =>
        <Field key={name} name={name} label={label} {...props}
          {...(name in coordinates ? { value: coordinates[name], onChange: event => {
            const value = event.target.value;
            setCoordinates(current => ({ ...current, [name]: value }));
          } } : { defaultValue: address?.[name] ?? '' })} />)}
    </fieldset>
    <SubmitFeedback fields={fields} action={action} />
    <Button disabled={action.busy} type="submit">{action.busy ? 'Saving…' : 'Save address'}</Button>
  </form>;
}

const loadAddress = () => Promise.all([
  optionalResource(apiClient.get('/locations/addresses/me')), apiClient.get('/locations/cities'),
]);

function AddressSettings({ onProfileChanged }) {
  const resource = useResource(loadAddress);
  const [saved, setSaved] = useState();
  return <Card className="p-6 space-y-4">
    <h2 className="text-lg font-bold">Address</h2>
    <ResourceState resource={resource}>{([address, cities]) => <AddressForm address={saved ?? address} cities={cities}
      onSaved={value => { setSaved(value); onProfileChanged(); }} />}</ResourceState>
  </Card>;
}

export default function AccountSettings() {
  const { user, updateAccount } = useAuth();
  const personal = useResource(getCurrentUser);
  const [savedAccount, setSavedAccount] = useState(null);
  const route = roleRoutes[user.role];
  const loadProfile = useCallback(() => route ? apiClient.get(route) : Promise.resolve(null), [route]);
  const profile = useResource(loadProfile);
  const [savedProfile, setSavedProfile] = useState(null);
  return <div className="max-w-4xl space-y-5">
    <h1 className="text-3xl font-bold">Account settings</h1>
    <Card className="p-6 space-y-4">
      <h2 className="text-lg font-bold">Personal details</h2>
      <ResourceState resource={personal}>{account => <SettingsForm data={savedAccount ?? account} fields={personalFields}
        save={async changes => { setSavedAccount(await updateAccount(changes)); return 'Personal details saved.'; }}>
        <p className="text-sm text-slate-500">{account.email} · {account.role}</p>
      </SettingsForm>}</ResourceState>
    </Card>
    {route && <Card className="p-6 space-y-4">
      <h2 className="text-lg font-bold">{readable(user.role)} profile</h2>
      <ResourceState resource={profile}>{loaded => {
        const current = savedProfile ?? loaded;
        return <SettingsForm data={current} fields={roleFields[user.role]} categories={user.role === 'NGO'}
          save={async changes => {
            const updated = await apiClient.patch(route, changes);
            setSavedProfile(updated);
            return updated.is_verified ? 'Profile saved.' : 'Profile saved. Verification is required.';
          }}>
          <p className="text-sm font-medium">{current.is_verified ? 'Verified' : 'Unverified'}</p>
          <p className="text-sm text-slate-500">Changes to verification-sensitive profile details require a new review.</p>
        </SettingsForm>;
      }}</ResourceState>
    </Card>}
    {['DONOR', 'NGO'].includes(user.role) && <AddressSettings onProfileChanged={() => {
      setSavedProfile(null);
      profile.refresh();
    }} />}
    <Card className="p-6 space-y-4">
      <h2 className="text-lg font-bold">Password</h2>
      <PasswordForm />
    </Card>
  </div>;
}
