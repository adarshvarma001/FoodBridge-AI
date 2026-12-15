export const deliveryStatuses = ['ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'CONFIRMED', 'CANCELLED', 'FAILED'];
export const activeDeliveryStatuses = deliveryStatuses.slice(0, 4);
export const allocationStatuses = ['PENDING', 'ACCEPTED', 'REJECTED', 'CANCELLED', 'EXPIRED', 'IN_DELIVERY', 'COMPLETED', 'FAILED'];
export const vehicleTypes = ['bicycle', 'two_wheeler', 'three_wheeler', 'car', 'van', 'truck'];

export function allocationDecisions(allocation, profile, now = Date.now()) {
  if (allocation.ngo_id !== profile.id || !profile.is_verified || !profile.is_active ||
      allocation.status !== 'PENDING' || !['ALLOCATED', 'EXPIRED'].includes(allocation.donation_status)) return [];
  const validFood = allocation.items.length && allocation.items.every(item =>
    Date.parse(item.usable_until) > now && profile.accepted_food_categories.includes(item.food_category));
  return allocation.donation_status === 'ALLOCATED' && Date.parse(allocation.pickup_deadline) > now && validFood
    ? ['accept', 'reject'] : ['reject'];
}

export function deliveryActions(task, role, profile, now = Date.now()) {
  const validFood = task.allocation.items.length && task.allocation.items.every(item => Date.parse(item.usable_until) > now);
  if (role === 'NGO') {
    return task.status === 'DELIVERED' && task.allocation_status === 'IN_DELIVERY' && validFood &&
      profile.is_active && profile.is_verified ? ['confirm'] : [];
  }
  if (role !== 'VOLUNTEER' || !activeDeliveryStatuses.includes(task.status)) return [];
  if (!validFood) return ['fail'];
  if (task.status === 'ASSIGNED' && task.allocation_status === 'ACCEPTED' && profile.is_verified &&
      profile.is_available && Date.parse(task.pickup_deadline) > now) return ['pickup', 'fail'];
  if (task.allocation_status === 'IN_DELIVERY' && task.status === 'PICKED_UP') return ['transit', 'fail'];
  if (task.allocation_status === 'IN_DELIVERY' && task.status === 'IN_TRANSIT') return ['deliver', 'fail'];
  return ['fail'];
}

export function dispatchAction(donation, allocation, delivery, now = Date.now()) {
  if (allocation.status !== 'ACCEPTED' ||
      !['ACCEPTED', 'VOLUNTEER_ASSIGNED', 'PICKED_UP', 'IN_TRANSIT'].includes(donation.status) ||
      Date.parse(donation.pickup_deadline) <= now ||
      donation.items.some(item => Date.parse(item.usable_until) <= now)) return null;
  if (!delivery) return 'assign';
  return delivery.status === 'ASSIGNED' ? 'reassign' : null;
}
