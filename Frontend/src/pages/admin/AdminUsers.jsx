import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ResourceState, useResource, useSubmission } from '../../components/common/ApiState';
import { OperationConfirmation, OperationFeedback } from '../../components/common/OperationFeedback';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { getAdmin, setAccountStatus, setProfileVerification } from '../../services/adminService';
import { formatIST, readable } from '../../utils/donationFields';
import { AdminDetail, AdminList, adminLink, choice, Facts, options } from './AdminViews';

const verification = status => status == null ? 'Unavailable' : status ? 'Verified' : 'Unverified';
const activity = status => status ? 'Active' : 'Inactive';
const loadPending = () => getAdmin('profiles/pending');

export function UserDirectory() {
  return <AdminList title="User management" endpoint="users" filters={[
    { name: 'search', label: 'Name or email', type: 'search', maxLength: 100 },
    { name: 'role', label: 'Role', options: options('All roles', ['ADMIN', 'DONOR', 'NGO', 'VOLUNTEER']) },
    { name: 'is_active', label: 'Account status', options: choice('All accounts', 'Active', 'Inactive') },
  ]}>{user => <>
    <Link to={'/admin/users/' + user.id} className={adminLink}>{user.full_name}</Link>
    <p className="break-all text-sm">{user.email}</p>
    <Facts values={[
      ['Role', readable(user.role)], ['Account status', activity(user.is_active)],
      ['Verification', user.role === 'ADMIN' ? 'Not applicable' : verification(user.is_verified)],
    ]} />
  </>}</AdminList>;
}

export function PendingProfiles() {
  const resource = useResource(loadPending);
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">Pending profile verification</h1>
    <ResourceState resource={resource}>{data => <>
      <p>{data.counts.total} profiles awaiting review</p>
      {['donors', 'ngos', 'volunteers'].map(role => <Card key={role} className="space-y-3">
        <h2 className="text-lg font-bold">{role === 'ngos' ? 'NGOs' : readable(role)} ({data.counts[role]})</h2>
        {data[role].length ? <ul className="space-y-3">{data[role].map(profile => <li key={profile.id}>
          <Link className={adminLink} to={'/admin/users/' + profile.user_id}>{profile.organization_name || profile.user.full_name}</Link>
          <p className="text-sm">Submitted {formatIST(profile.created_at)}</p>
        </li>)}</ul> : <p className="text-sm">No pending profiles.</p>}
      </Card>)}
    </>}</ResourceState>
  </div>;
}

function requirements(user, profile) {
  const required = [['Active user account', user.is_active]];
  if (user.role === 'DONOR') return [...required,
    ['Donor type', Boolean(profile.donor_type)], ['Pickup address', Boolean(profile.address)],
  ];
  if (user.role === 'NGO') return [...required,
    ['Active NGO', profile.is_active], ['Organization name', Boolean(profile.organization_name)],
    ['NGO type', Boolean(profile.ngo_type)], ['Beneficiary group', Boolean(profile.beneficiary_group)],
    ['NGO address', Boolean(profile.address)], ['Positive daily meal capacity', profile.daily_capacity_meals > 0],
  ];
  return [...required, ['Vehicle type', Boolean(profile.vehicle_type)],
    ['Positive carrying capacity', Number(profile.vehicle_capacity_kg) > 0]];
}

function ProfileReview({ user }) {
  const profile = user.profile;
  if (!profile) return null;
  const values = [
    ['Verification', verification(profile.is_verified)],
    ['Last updated', formatIST(profile.updated_at)],
  ];
  if (user.role === 'DONOR') values.push(
    ['Donor type', profile.donor_type], ['Organization', profile.organization_name],
  );
  if (user.role === 'NGO') values.push(
    ['Organization', profile.organization_name], ['Registration number', profile.registration_number],
    ['NGO type', profile.ngo_type], ['Beneficiary group', profile.beneficiary_group],
    ['NGO activity', activity(profile.is_active)], ['Daily meal capacity', profile.daily_capacity_meals],
    ['Current beneficiaries', profile.current_beneficiaries],
    ['Accepted food categories', profile.accepted_food_categories?.join(', ') || 'None recorded'],
  );
  if (user.role === 'VOLUNTEER') values.push(
    ['Vehicle', profile.vehicle_type], ['Carrying capacity', profile.vehicle_capacity_kg + ' kg'],
    ['Availability', profile.is_available ? 'Available' : 'Unavailable'],
    ['Active delivery', profile.has_active_delivery ? 'Assigned' : 'No active delivery'],
    ['Current location', profile.current_location ? 'Recorded' : 'Missing'],
  );
  if (profile.address) values.push(['Address', [
    profile.address.address_line, profile.address.city?.name, profile.address.city?.state, profile.address.postal_code,
  ].filter(Boolean).join(', ')]);
  return <Card className="space-y-4">
    <h2 className="text-lg font-bold">{readable(user.role)} profile</h2>
    <Facts values={values} />
    <h3 className="font-semibold">Verification requirements</h3>
    <ul className="list-disc space-y-1 pl-5 text-sm">
      {requirements(user, profile).map(([label, complete]) => <li key={label}>{label} · {complete ? 'Complete' : 'Missing'}</li>)}
    </ul>
  </Card>;
}

export function UserDetail() {
  const { id } = useParams();
  return <UserReview key={id} id={id} />;
}

function UserReview({ id }) {
  const endpoint = 'users/' + encodeURIComponent(id);
  const action = useSubmission();
  const [confirmation, setConfirmation] = useState(null);
  async function apply(refresh) {
    const { operation, desired, title } = confirmation;
    try {
      const result = await operation(id, desired);
      return result.changed === false ? 'The account already has this status.' : title + ' completed.';
    } catch (error) {
      if (error.status && error.status < 500) throw error;
      let observed;
      try {
        observed = await getAdmin(endpoint);
      } catch {
        throw error;
      }
      const value = operation === setAccountStatus ? observed.is_active : observed.profile?.is_verified;
      if (value === desired) return 'The latest account record shows the requested state.';
      throw error;
    } finally {
      setConfirmation(null);
      refresh();
    }
  }
  return <div className="space-y-4">
    <OperationFeedback action={action} />
    <AdminDetail title="User details" endpoint={endpoint} back="/admin/users">{(user, refresh) => <>
      <Card className="space-y-4">
        <h2 className="break-words text-xl font-bold">{user.full_name}</h2>
        <Facts values={[
          ['Email', user.email], ['Role', readable(user.role)],
          ['Account status', activity(user.is_active)], ['Registered', formatIST(user.created_at)],
        ]} />
        <div className="flex flex-wrap gap-2">
          {user.role !== 'ADMIN' && <Button variant="secondary" disabled={action.busy} onClick={() => setConfirmation({
            operation: setAccountStatus, desired: !user.is_active, title: user.is_active ? 'Deactivate account' : 'Activate account',
            description: user.is_active ? 'Deactivation blocks sign-in and requires all operational obligations to be resolved.' : 'Activation restores access to this account.',
          })}>{user.is_active ? 'Deactivate account' : 'Activate account'}</Button>}
          {user.profile && <Button variant="secondary" disabled={action.busy || (!user.is_active && !user.profile.is_verified)}
            onClick={() => setConfirmation({
              operation: setProfileVerification, desired: !user.profile.is_verified,
              title: user.profile.is_verified ? 'Revoke verification' : 'Approve verification',
              description: user.profile.is_verified ? 'This removes the verified status for this profile.' : 'Approval requires the profile to satisfy the requirements below.',
            })}>{user.profile.is_verified ? 'Revoke verification' : 'Approve verification'}</Button>}
        </div>
      </Card>
      <ProfileReview user={user} />
      {confirmation && <OperationConfirmation title={confirmation.title} busy={action.busy}
        dismiss={() => setConfirmation(null)} submit={() => action.submit(() => apply(refresh))}>
        <p>{user.full_name}</p><p>{confirmation.description}</p>
      </OperationConfirmation>}
    </>}</AdminDetail>
  </div>;
}
