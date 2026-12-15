import { apiClient } from './apiClient.js';

const donationPath = id => '/donations/' + encodeURIComponent(id);
const executionPath = id => '/agents' + donationPath(id) + '/executions';
const urgencyPath = id => '/predictions/urgency/' + encodeURIComponent(id);

export const listDonations = params => apiClient.get('/donations', { params });
export const getDonation = id => apiClient.get(donationPath(id));
export const createDonation = data => apiClient.post('/donations', data);
export const updateDonation = (id, data) => apiClient.patch(donationPath(id), data);
export const cancelDonation = id => apiClient.post(donationPath(id) + '/cancel', {});
export const getUrgency = id => apiClient.get(urgencyPath(id));
export const generateUrgency = id => apiClient.post(urgencyPath(id), {});
export const getAllocations = id => apiClient.get('/allocations' + donationPath(id));
export const getLogistics = id => apiClient.get('/deliveries' + donationPath(id) + '/status');
export const getExecutions = (id, params) => apiClient.get(executionPath(id), { params });
export const getPlatformExecutions = params => apiClient.get('/agents/executions', { params });
export const getExecution = id => apiClient.get('/agents/executions/' + encodeURIComponent(id));

// The synchronous backend workflow has a 90-second execution budget.
export const processDonation = id => apiClient.post('/agents' + donationPath(id) + '/process', {}, { timeout: 100000 });

export async function getDonationDeliveries(id, expected) {
  if (!expected) return [];
  const tasks = [];
  for (let page = 1; ; page++) {
    const result = await apiClient.get('/deliveries', { params: { page, per_page: 100, donation_id: id } });
    tasks.push(...result.deliveries);
    if (tasks.length >= expected || page >= result.pagination.total_pages) break;
  }
  return tasks;
}

export async function optionalResource(request) {
  try {
    return await request;
  } catch (error) {
    if (error.status === 404) return null;
    throw error;
  }
}
