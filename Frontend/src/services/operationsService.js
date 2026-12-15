import { apiClient } from './apiClient.js';

const key = encodeURIComponent;
export const ngoProfile = () => apiClient.get('/ngos/me');
export const ngoCapacity = () => apiClient.get('/ngos/me', { params: { include_demand: true } });
export const volunteerProfile = () => apiClient.get('/volunteers/me');
export const saveAvailability = is_available => apiClient.patch('/volunteers/availability', { is_available });
export const saveVolunteerLocation = data => apiClient.patch('/volunteers/location', data);

export const listAllocations = params => apiClient.get('/allocations', { params });
export const getAllocation = id => apiClient.get('/allocations/' + key(id));
export const decideAllocation = (id, decision) => apiClient.post('/allocations/' + key(id) + '/' + decision, {});

export const listDeliveries = params => apiClient.get('/deliveries', { params });
export const deliveryDetail = id => apiClient.get('/deliveries/' + key(id) + '/events');
export const changeDelivery = (id, action) => apiClient.post('/deliveries/' + key(id) + '/' + action, {});
const dispatchPath = id => '/deliveries/allocations/' + key(id);
export const volunteerCandidates = id => apiClient.get(dispatchPath(id) + '/candidates');
export const dispatchDelivery = (id, action, volunteerId) => apiClient.post(
  dispatchPath(id) + '/' + action, volunteerId ? { volunteer_id: volunteerId } : {},
);

export const inventorySummary = () => apiClient.get('/inventory/summary');
export const listInventory = params => apiClient.get('/inventory', { params });
export const getInventory = id => apiClient.get('/inventory/' + key(id));
export const createInventory = data => apiClient.post('/inventory', data);
export const updateInventory = (id, data) => apiClient.patch('/inventory/' + key(id), data);
export const consumeInventory = (id, data) => apiClient.post('/inventory/' + key(id) + '/consume', data);

const demand = '/predictions/demand';
export const listDailyDemand = params => apiClient.get(demand + '/daily', { params });
export const dailyDemand = date => apiClient.get(demand + '/daily/' + key(date));
export const createDailyDemand = data => apiClient.post(demand + '/daily', data);
export const updateDailyDemand = (date, data) => apiClient.patch(demand + '/daily/' + key(date), data);
export const forecastReadiness = () => apiClient.get(demand + '/readiness');
export const generateForecast = data => apiClient.post(demand + '/generate', data);
export const latestForecast = (forecast_date) => apiClient.get(demand + '/latest', { params: { forecast_date } });
export const forecastHistory = params => apiClient.get(demand + '/history', { params });
