import assert from 'node:assert/strict';
import test from 'node:test';
import { donationPayload, istInput } from '../src/utils/donationFields.js';
import { isAmbiguousProcessError, reconciliationWindow, workflowRecovery } from '../src/utils/workflowState.js';

const now = Date.parse('2026-12-14T08:00:00Z');
const meal = {
  food_type: 'cooked_meal', food_category: 'vegetarian', quantity_kg: '15', meal_count: '60',
  prepared_at: '2026-12-14T12:30', usable_until: '2026-12-14T17:30',
  storage_condition: 'refrigerated', packaging_type: 'sealed',
};
const form = {
  pickup_deadline: '2026-12-14T15:30', notes: '  Fixture  ',
  items: [meal, { ...meal, food_category: 'vegan', quantity_kg: '10.00', meal_count: '40' }],
};

test('converts multi-item wizard quantities and timestamps independently of browser time zone', () => {
  const result = donationPayload(form, now);
  assert.equal(result.pickup_deadline, '2026-12-14T15:30+05:30');
  assert.equal(result.items[0].prepared_at, '2026-12-14T12:30+05:30');
  assert.equal(istInput(new Date(result.items[0].prepared_at).toISOString()), '2026-12-14T12:30:00');
  assert.deepEqual(result.items.map(item => [item.meal_count, item.quantity_kg]), [[60, '15.00'], [40, '10.00']]);
  assert.equal(result.notes, 'Fixture');
});

test('reports nested errors for invalid quantities, meal counts, and usable-until timestamps', () => {
  assert.throws(() => donationPayload({
    ...form, items: [meal, { ...meal, quantity_kg: '0.015', meal_count: '1.5', usable_until: form.pickup_deadline }],
  }, now), error => {
    assert.deepEqual(Object.keys(error.details.items[1]).sort(), ['meal_count', 'quantity_kg', 'usable_until']);
    return true;
  });
});

test('holds an ambiguous workflow until persisted checks find an outcome or the reconciliation window elapses', () => {
  const attempt = { executionId: 'before-request', startedAt: now };
  assert.equal(isAmbiguousProcessError({ code: 'TIMEOUT' }), true);
  assert.equal(isAmbiguousProcessError({ status: 409 }), true);
  assert.equal(isAmbiguousProcessError({ status: 422 }), false);
  assert.equal(workflowRecovery(attempt, null, now + reconciliationWindow - 1), 'checking');
  assert.equal(workflowRecovery(attempt, { id: 'before-request', status: 'FAILED' }, now + 1), 'checking');
  assert.equal(workflowRecovery(attempt, { id: 'new', status: 'RUNNING' }, now + reconciliationWindow), 'running');
  assert.equal(workflowRecovery(attempt, { id: 'new', status: 'COMPLETED' }, now + 50), 'ready');
  assert.equal(workflowRecovery(attempt, null, now + reconciliationWindow), 'ready');
});
