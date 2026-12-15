import assert from 'node:assert/strict';
import test from 'node:test';
import { allocationDecisions, deliveryActions, dispatchAction } from '../src/utils/deliveryState.js';

const now = Date.parse('2026-12-14T08:00:00Z');
const deadline = '2026-12-14T09:00:00Z';
const food = { food_category: 'vegan', usable_until: '2026-12-14T10:00:00Z' };
const allocation = { ngo_id: 'owner', donation_status: 'ALLOCATED', status: 'PENDING', pickup_deadline: deadline, items: [food] };
const ngo = { id: 'owner', is_verified: true, is_active: true, accepted_food_categories: ['vegan'] };
const volunteer = { is_verified: true, is_available: true };

test('allocation decisions require the verified receiving NGO and stop acceptance after expiration', () => {
  assert.deepEqual(allocationDecisions(allocation, ngo, now), ['accept', 'reject']);
  assert.deepEqual(allocationDecisions(allocation, { ...ngo, id: 'other' }, now), []);
  assert.deepEqual(allocationDecisions(allocation, { ...ngo, is_verified: false }, now), []);
  assert.deepEqual(allocationDecisions({ ...allocation, status: 'ACCEPTED' }, ngo, now), []);
  assert.deepEqual(allocationDecisions(allocation, ngo, Date.parse(deadline)), ['reject']);
  assert.deepEqual(allocationDecisions(allocation, { ...ngo, accepted_food_categories: [] }, now), ['reject']);
});

test('assigned volunteers advance each permitted delivery phase and cannot confirm NGO receipt', () => {
  const task = { status: 'ASSIGNED', allocation_status: 'ACCEPTED', pickup_deadline: deadline, allocation };
  assert.deepEqual(deliveryActions(task, 'VOLUNTEER', volunteer, now), ['pickup', 'fail']);
  assert.deepEqual(deliveryActions(task, 'VOLUNTEER', { ...volunteer, is_available: false }, now), ['fail']);
  assert.deepEqual(deliveryActions({ ...task, status: 'PICKED_UP', allocation_status: 'IN_DELIVERY' }, 'VOLUNTEER', volunteer, now), ['transit', 'fail']);
  assert.deepEqual(deliveryActions({ ...task, status: 'IN_TRANSIT', allocation_status: 'IN_DELIVERY' }, 'VOLUNTEER', volunteer, now), ['deliver', 'fail']);
  const delivered = { ...task, status: 'DELIVERED', allocation_status: 'IN_DELIVERY' };
  assert.deepEqual(deliveryActions(delivered, 'VOLUNTEER', volunteer, now), ['fail']);
  assert.deepEqual(deliveryActions(delivered, 'NGO', ngo, now), ['confirm']);
  assert.deepEqual(deliveryActions(delivered, 'NGO', { ...ngo, is_active: false }, now), []);
  assert.deepEqual(deliveryActions(delivered, 'NGO', ngo, Date.parse(food.usable_until)), []);
  assert.deepEqual(deliveryActions({ ...delivered, status: 'CONFIRMED' }, 'NGO', ngo, now), []);
});

test('dispatch waits for acceptance and limits reassignment to before pickup', () => {
  const donation = { status: 'ACCEPTED', pickup_deadline: deadline, items: [food] };
  const accepted = { ...allocation, status: 'ACCEPTED' };
  assert.equal(dispatchAction(donation, allocation, null, now), null);
  assert.equal(dispatchAction(donation, accepted, null, now), 'assign');
  assert.equal(dispatchAction(donation, accepted, { status: 'ASSIGNED' }, now), 'reassign');
  assert.equal(dispatchAction(donation, accepted, { status: 'PICKED_UP' }, now), null);
  assert.equal(dispatchAction(donation, accepted, null, Date.parse(deadline)), null);
});
