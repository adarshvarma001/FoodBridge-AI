export const donationStatuses = [
  'CREATED', 'PRIORITIZED', 'MATCHED', 'ALLOCATED', 'ACCEPTED', 'VOLUNTEER_ASSIGNED',
  'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'REJECTED', 'FAILED',
];
export const foodCategories = ['bakery', 'fruit', 'non_vegetarian', 'packaged', 'vegan', 'vegetarian'];

export const itemFields = [
  ['food_type', 'Food type', ['bread_bakery', 'cooked_meal', 'dairy_based', 'fruits', 'mixed_meal', 'packaged_food', 'rice_based', 'vegetables']],
  ['food_category', 'Food category', foodCategories],
  ['quantity_kg', 'Quantity (kg)', { type: 'number', min: 0.01, max: 99999999.99, step: 0.01 }],
  ['meal_count', 'Meal count', { type: 'number', min: 1, max: 2147483647, step: 1 }],
  ['prepared_at', 'Prepared at (IST)', { type: 'datetime-local' }],
  ['usable_until', 'Usable until (IST)', { type: 'datetime-local' }],
  ['storage_condition', 'Storage condition', ['ambient', 'frozen', 'insulated', 'refrigerated']],
  ['packaging_type', 'Packaging type', ['covered_container', 'open_container', 'sealed', 'vacuum_packed']],
];

const istOffset = 330 * 60 * 1000;
const istFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
});

export function formatIST(value) {
  return value ? istFormatter.format(new Date(value)) + ' IST' : '—';
}

export function istInput(value) {
  return value ? new Date(Date.parse(value) + istOffset).toISOString().slice(0, 19) : '';
}

export function readable(value) {
  return String(value ?? '—').toLowerCase().replaceAll('_', ' ').replace(/^./, first => first.toUpperCase());
}

export function donationPayload(values, now = Date.now()) {
  const details = {};
  const deadline = Date.parse(values.pickup_deadline + '+05:30');
  if (!Number.isFinite(deadline) || deadline <= now) details.pickup_deadline = ['Choose a future pickup deadline.'];
  if (!values.items.length || values.items.length > 50) details.items = ['Add 1 to 50 food items.'];

  const errors = {};
  const items = values.items.map((item, index) => {
    const fields = {};
    const prepared = Date.parse(item.prepared_at + '+05:30');
    const usable = Date.parse(item.usable_until + '+05:30');
    const quantity = Number(item.quantity_kg);
    const meals = Number(item.meal_count);

    if (!Number.isFinite(prepared) || prepared > now) fields.prepared_at = ['Enter a preparation time at or before now.'];
    if (!Number.isFinite(usable) || usable <= Math.max(now, prepared, deadline)) {
      fields.usable_until = ['Usable-until time must follow preparation, pickup deadline and the current time.'];
    }
    if (!Number.isFinite(quantity) || quantity < 0.01 || quantity > 99999999.99 || Math.round(quantity * 100) / 100 !== quantity) {
      fields.quantity_kg = ['Enter 0.01 to 99,999,999.99 kg with up to two decimal places.'];
    }
    if (!Number.isInteger(meals) || meals < 1 || meals > 2147483647) fields.meal_count = ['Enter a positive whole meal count within the allowed range.'];
    for (const [name, , options] of itemFields) {
      if (Array.isArray(options) && !options.includes(item[name])) fields[name] = ['Select a supported value.'];
    }
    if (Object.keys(fields).length) errors[index] = fields;

    return {
      food_type: item.food_type, food_category: item.food_category, quantity_kg: quantity.toFixed(2),
      meal_count: meals, prepared_at: item.prepared_at + '+05:30', usable_until: item.usable_until + '+05:30',
      storage_condition: item.storage_condition, packaging_type: item.packaging_type,
    };
  });
  if (Object.keys(errors).length) details.items = errors;
  if (Object.keys(details).length) {
    const error = new Error('Check the donation details.');
    error.details = details;
    throw error;
  }
  return { pickup_deadline: values.pickup_deadline + '+05:30', notes: values.notes.trim() || null, items };
}
