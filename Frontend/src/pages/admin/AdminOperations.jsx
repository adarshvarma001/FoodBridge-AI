import React from 'react';
import { Link, useParams } from 'react-router-dom';
import Badge from '../../components/ui/Badge';
import Card from '../../components/ui/Card';
import { donationStatuses, formatIST, readable } from '../../utils/donationFields';
import { AdminDetail, AdminList, adminLink, choice, Facts, FoodTotals, options } from './AdminViews';

const date = value => value ? formatIST(value) : 'Pending';
const accountLink = id => '/admin/users/' + id;
const donationLink = id => '/admin/donations/' + id;

export function DonationMonitor() {
  return <AdminList title="Donation monitoring" endpoint="donations" filters={[
    { name: 'status', label: 'Lifecycle status', options: options('All statuses', donationStatuses) },
    { name: 'donor_id', label: 'Donor profile ID', pattern: '[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}' },
  ]}>{item => <>
    <Link to={donationLink(item.id)} className={adminLink}>{item.id}</Link>
    <Facts values={[
      ['Status', readable(item.status)], ['Created', date(item.created_at)], ['Pickup deadline', date(item.pickup_deadline)],
    ]} />
  </>}</AdminList>;
}

export function AdminDonationDetail() {
  const { id } = useParams();
  return <AdminDetail title="Donation details" endpoint={'donations/' + encodeURIComponent(id)} back="/admin/donations">{item => <>
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center gap-3"><Badge>{readable(item.status)}</Badge><p className="break-all text-sm">{item.id}</p></div>
      <Facts values={[
        ['Donor', item.donor?.full_name], ['Organization', item.donor?.organization_name],
        ['Donor profile ID', item.donor_id], ['Created', date(item.created_at)],
        ['Updated', date(item.updated_at)], ['Pickup deadline', date(item.pickup_deadline)],
      ]} />
      <FoodTotals data={item} />
    </Card>
    <Card className="space-y-3"><h2 className="text-lg font-bold">Food items</h2>
      {item.items.map(food => <section key={food.id} className="space-y-2 border-t border-slate-200 py-3 dark:border-slate-800">
        <h3 className="font-semibold">{food.food_type}</h3>
        <Facts values={[
          ['Food category', readable(food.food_category)], ['Quantity', food.meal_count + ' meals · ' + food.quantity_kg + ' kg'],
          ['Prepared', date(food.prepared_at)], ['Usable until', date(food.usable_until)],
          ['Storage', readable(food.storage_condition)], ['Packaging', readable(food.packaging_type)],
        ]} />
      </section>)}
    </Card>
    <Card className="space-y-3"><h2 className="text-lg font-bold">Allocations and delivery</h2>
      {!item.allocations.length && <p>No allocations recorded.</p>}
      {item.allocations.map(allocation => <section key={allocation.id} className="space-y-2 border-t border-slate-200 py-3 dark:border-slate-800">
        <Facts values={[
          ['Allocation ID', allocation.id], ['NGO profile ID', allocation.ngo_id], ['Allocation status', readable(allocation.status)],
          ['Delivery status', allocation.delivery ? readable(allocation.delivery.status) : 'No delivery recorded'],
          ...(allocation.delivery ? [
            ['Assigned', date(allocation.delivery.assigned_at)], ['Picked up', date(allocation.delivery.picked_up_at)],
            ['Delivered', date(allocation.delivery.delivered_at)],
            ['NGO receipt', allocation.delivery.confirmed_at ? date(allocation.delivery.confirmed_at) : 'No confirmed receipt'],
          ] : []),
        ]} />
        {allocation.delivery?.requires_custody_review && <p className="text-sm font-semibold text-amber-700 dark:text-amber-400">
          Delivery failed after pickup. Food custody remains unresolved.
        </p>}
      </section>)}
    </Card>
  </>}</AdminDetail>;
}

const profileFilters = [
  { name: 'is_verified', label: 'Verification', options: choice('All profiles', 'Verified', 'Unverified') },
  { name: 'is_active', label: 'Account status', options: choice('All accounts', 'Active', 'Inactive') },
];

export function NgoDirectory() {
  return <AdminList title="NGO management" endpoint="ngos" filters={profileFilters}>{ngo => <>
    <Link className={adminLink} to={accountLink(ngo.user_id)}>{ngo.organization_name || 'Review NGO profile'}</Link>
    <Facts values={[
      ['Verification', ngo.is_verified ? 'Verified' : 'Unverified'],
      ['NGO activity', ngo.is_active ? 'Active' : 'Inactive'],
      ['User account', ngo.account_is_active ? 'Active' : 'Inactive'],
      ['Daily receiving capacity', ngo.daily_capacity_meals + ' meals'],
      ['Current beneficiaries', ngo.current_beneficiaries],
      ['Accepted food categories', ngo.accepted_food_categories?.join(', ') || 'None recorded'],
    ]} />
  </>}</AdminList>;
}

export function VolunteerDirectory() {
  return <AdminList title="Volunteer management" endpoint="volunteers" filters={[
    ...profileFilters,
    { name: 'is_available', label: 'Availability', options: choice('All availability', 'Available', 'Unavailable') },
  ]}>{volunteer => <>
    <Link className={adminLink} to={accountLink(volunteer.user_id)}>{volunteer.full_name}</Link>
    <Facts values={[
      ['Profile ID', volunteer.id], ['Verification', volunteer.is_verified ? 'Verified' : 'Unverified'],
      ['User account', volunteer.account_is_active ? 'Active' : 'Inactive'],
      ['Availability', volunteer.is_available ? 'Available' : 'Unavailable'],
      ['Vehicle', volunteer.vehicle_type], ['Carrying capacity', volunteer.vehicle_capacity_kg + ' kg'],
      ['Assignment', volunteer.has_active_delivery ? 'Active delivery' : 'No active delivery'],
    ]} />
  </>}</AdminList>;
}

const exceptions = {
  EXPIRED_DONATION: 'Food or pickup deadline passed while the donation still has a pre-pickup status.',
  UNASSIGNED_ACCEPTED_ALLOCATION: 'The NGO accepted this allocation and no delivery task exists.',
  EXPIRED_PENDING_ALLOCATION: 'Food or pickup deadline passed while the allocation still awaits acceptance.',
  FAILED_DELIVERY: 'The delivery has a recorded failure.',
  UNRESOLVED_CUSTODY: 'The delivery failed after pickup and the allocation still has food in delivery.',
  ABANDONED_WORKFLOW: 'The system recovered this abandoned workflow and recorded its failure.',
  POTENTIALLY_STALLED_WORKFLOW: 'The workflow exceeded its expected runtime. Review its recorded state.',
};

export function ExceptionMonitor() {
  return <AdminList title="Operational exceptions" endpoint="monitoring/exceptions" resultKey="exceptions" filters={[
    { name: 'category', label: 'Observed exception', options: options('All categories', Object.keys(exceptions)) },
  ]}>{entry => <>
    <h2 className="font-semibold">{readable(entry.category)}</h2>
    <p className="text-sm">{exceptions[entry.category]}</p>
    <Facts values={[
      ['Resource ID', entry.resource_id], ['Recorded timestamp', entry.recorded_at ? date(entry.recorded_at) : null],
      ['Donation', entry.donation_id && <Link className={adminLink} to={donationLink(entry.donation_id)}>View donation</Link>],
    ]} />
    {['ABANDONED_WORKFLOW', 'POTENTIALLY_STALLED_WORKFLOW'].includes(entry.category) &&
      <Link className={adminLink} to={'/admin/agents/' + entry.resource_id}>View workflow execution</Link>}
  </>}</AdminList>;
}
