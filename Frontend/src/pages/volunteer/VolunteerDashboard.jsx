import React, { lazy, Suspense, useState } from 'react';
import { Link } from 'react-router-dom';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import { Field, ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationFeedback } from '../../components/common/OperationFeedback';
import { apiClient } from '../../services/apiClient';
import { listDeliveries, saveAvailability, saveVolunteerLocation, volunteerProfile } from '../../services/operationsService';
import { readable } from '../../utils/donationFields';
import { vehicleTypes } from '../../utils/deliveryState';
import { DeliveryRows } from '../operations/DeliveryPortal';

const AddressMap = lazy(() => import('../account/AddressMap'));
const loadCities = () => apiClient.get('/locations/cities');
const loadTasks = () => Promise.all([
  listDeliveries({ active: true, per_page: 4 }),
  listDeliveries({ active: false, per_page: 4 }),
  listDeliveries({ status: 'CONFIRMED', per_page: 1 }),
]);

function VolunteerLocation({ profile, action, refresh }) {
  const [coordinates, setCoordinates] = useState({
    latitude: String(profile.current_location?.latitude ?? ''),
    longitude: String(profile.current_location?.longitude ?? ''),
  });
  const [cityId, setCityId] = useState('');
  const [showMap, setShowMap] = useState(false);
  const cities = useResource(loadCities);

  return <Card className="space-y-4">
    <h2 className="text-lg font-bold">Dispatch location</h2>
    {profile.current_location && <p className="text-sm">Saved coordinates · {profile.current_location.latitude}, {profile.current_location.longitude}</p>}
    <p className="text-sm text-slate-500">Save the location where you can be dispatched. Location is updated only when you save.</p>
    <form className="space-y-4" aria-busy={action.busy} onSubmit={event => {
      event.preventDefault();
      void action.submit(async () => {
        try {
          await saveVolunteerLocation({ latitude: Number(coordinates.latitude), longitude: Number(coordinates.longitude) });
          return 'Dispatch location saved.';
        } finally {
          refresh();
        }
      });
    }}>
      <fieldset className="space-y-3" disabled={action.busy}>
        <div className="grid gap-3 sm:grid-cols-2">
          {[['latitude', 'Latitude', 90], ['longitude', 'Longitude', 180]].map(([name, label, range]) =>
            <Field key={name} name={name} label={label} type="number" min={-range} max={range} step="any" required value={coordinates[name]}
              onChange={event => { const value = event.target.value; setCoordinates(current => ({ ...current, [name]: value })); }} />)}
        </div>
        <Button size="sm" variant="secondary" aria-expanded={showMap} onClick={() => setShowMap(open => !open)}>
          {showMap ? 'Hide map' : 'Choose location on map'}
        </Button>
        {showMap && <ResourceState resource={cities}>{rows => {
          const mapCities = rows.filter(city => Number.isFinite(city.latitude) && Number.isFinite(city.longitude));
          const centre = mapCities.find(city => city.id === cityId) ?? profile.current_location;
          return <>
            <Field label="Map area" name="city" value={cityId} onChange={event => setCityId(event.target.value)}
              options={[[ '', 'Select a city to centre the map' ], ...mapCities.map(city => [city.id, city.name + ', ' + city.state])]} />
            {centre && <Suspense fallback={<p role="status">Loading map…</p>}>
              <AddressMap key={cityId} city={centre} coordinates={coordinates} onSelect={setCoordinates} />
            </Suspense>}
          </>;
        }}</ResourceState>}
      </fieldset>
      <Button type="submit" disabled={action.busy}>Save location</Button>
    </form>
  </Card>;
}

export default function VolunteerDashboard() {
  const profile = useResource(volunteerProfile);
  const tasks = useResource(loadTasks);
  const action = useSubmission();
  return <div className="max-w-6xl space-y-5">
    <h1 className="text-3xl font-bold">Volunteer Dashboard</h1>
    <OperationFeedback action={action} />
    <ResourceState resource={profile}>{data => {
      const ready = data.is_verified && vehicleTypes.includes(data.vehicle_type) && data.vehicle_capacity_kg > 0 && data.current_location;
      return <>
        <Card className="space-y-3">
          <h2 className="text-lg font-bold">Volunteer profile</h2>
          <p>{data.is_verified ? 'Verified' : 'Unverified'} · {data.is_available ? 'Available for dispatch' : 'Unavailable for dispatch'}</p>
          <p>{readable(data.vehicle_type)} · {data.vehicle_capacity_kg} kg carrying capacity</p>
          {!ready && <p className="text-sm">Dispatch requires verification, a supported vehicle, positive capacity, and a saved location.</p>}
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" disabled={action.busy || (!ready && !data.is_available)} onClick={() => action.submit(async () => {
              try {
                const updated = await saveAvailability(!data.is_available);
                return updated.is_available ? 'Available for dispatch.' : 'Unavailable for new dispatch.';
              } finally {
                profile.refresh();
              }
            })}>{data.is_available ? 'Mark unavailable' : 'Mark available'}</Button>
            <Link to="/account" className="text-emerald-600 underline">Edit vehicle and profile</Link>
          </div>
        </Card>
        <VolunteerLocation profile={data} action={action} refresh={profile.refresh} />
      </>;
    }}</ResourceState>
    <ResourceState resource={tasks}>{([active, history, receipts]) => <>
      <Card className="space-y-3">
        <div className="flex flex-wrap justify-between gap-3"><h2 className="text-lg font-bold">Current assignments · {active.pagination.total}</h2>
          <Link to="/volunteer/tasks" className="text-emerald-600 underline">My Tasks</Link></div>
        <DeliveryRows tasks={active.deliveries} base="/volunteer/tasks" />
      </Card>
      <Card className="space-y-3">
        <h2 className="text-lg font-bold">Completed deliveries · {receipts.pagination.total} NGO-confirmed</h2>
        <h3 className="font-semibold">Recent historical tasks</h3>
        <DeliveryRows tasks={history.deliveries} base="/volunteer/tasks" />
        <Link to="/volunteer/tasks?status=HISTORY" className="text-emerald-600 underline">All historical tasks</Link>
      </Card>
    </>}</ResourceState>
  </div>;
}
