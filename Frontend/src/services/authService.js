import { apiClient } from './apiClient.js';
import { ApiError } from '../utils/apiErrors.js';

const publicRequest = { publicRequest: true };
const roles = ['DONOR', 'NGO', 'VOLUNTEER', 'ADMIN'];

function activeIdentity(user) {
  if (!user?.id || user.is_active !== true || !roles.includes(user.role)) {
    throw new ApiError('The server did not return an active FoodBridge account.');
  }
  return user;
}

export async function signIn(email, password) {
  const tokens = await apiClient.post('/auth/login', { email, password }, publicRequest);
  activeIdentity(tokens?.user);
  if (!tokens.access_token || !tokens.refresh_token) {
    throw new ApiError('The server did not return a complete sign-in session.');
  }
  return tokens;
}

export function registerAccount(data) {
  return apiClient.post('/auth/register', data, publicRequest);
}

export async function getCurrentUser() {
  return activeIdentity(await apiClient.get('/auth/me'));
}
