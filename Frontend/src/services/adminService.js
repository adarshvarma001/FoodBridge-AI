import { apiClient } from './apiClient.js';

export const getAdmin = (path, params) => apiClient.get('/admin/' + path, { params });
export const setAccountStatus = (id, is_active) => apiClient.patch('/admin/users/' + encodeURIComponent(id) + '/status', { is_active });
export const setProfileVerification = (id, is_verified) => apiClient.patch('/admin/profiles/' + encodeURIComponent(id) + '/verify', { is_verified });
