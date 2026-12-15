import axios from 'axios';
import { ApiError, normalizeApiError, unwrapResponse } from '../utils/apiErrors.js';

const refreshKey = 'foodbridge_refresh_token';
const options = {
  baseURL: import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:5000/api/v1',
  timeout: 10000,
  allowAbsoluteUrls: false,
};
const refreshClient = axios.create(options);
const listeners = new Set();
let accessToken = null;
let refreshToken = null;
let sessionVersion = 0;
let pendingRefresh = null;

export const apiClient = axios.create(options);
export const getSessionVersion = () => sessionVersion;
export const sessionChanged = () => new ApiError('Your session has ended. Please sign in.', { code: 'SESSION_ENDED' });

export function subscribeToSessionEnd(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function storeRefreshToken(token) {
  try {
    if (token) sessionStorage.setItem(refreshKey, token);
    else sessionStorage.removeItem(refreshKey);
  } catch {
    // A browser that blocks storage can still use this session until reload.
  }
}

export function loadRefreshToken() {
  try {
    refreshToken ||= sessionStorage.getItem(refreshKey);
  } catch {
    // Session restoration requires access to the browser's session storage.
  }
  return Boolean(refreshToken);
}

export function startSession(tokens) {
  sessionVersion += 1;
  pendingRefresh = null;
  accessToken = tokens.access_token;
  refreshToken = tokens.refresh_token;
  storeRefreshToken(refreshToken);
}

export function endSession(error = null) {
  sessionVersion += 1;
  pendingRefresh = null;
  accessToken = null;
  refreshToken = null;
  storeRefreshToken(null);
  listeners.forEach(listener => listener(error));
}

export function refreshAccessToken() {
  if (pendingRefresh) return pendingRefresh;
  const version = sessionVersion;
  if (!refreshToken) return Promise.reject(sessionChanged());

  pendingRefresh = refreshClient.post('/auth/refresh', null, {
    headers: { Authorization: `Bearer ${refreshToken}` },
  }).then(unwrapResponse).then(data => {
    if (version !== sessionVersion) throw sessionChanged();
    if (!data?.access_token) throw new ApiError('The server did not return an access token.');
    accessToken = data.access_token;
  }).catch(error => {
    const failure = normalizeApiError(error);
    if (version === sessionVersion) endSession(failure);
    throw failure;
  }).finally(() => {
    if (version === sessionVersion) pendingRefresh = null;
  });

  return pendingRefresh;
}

apiClient.interceptors.request.use(config => {
  if (config.publicRequest) return config;
  config.sessionVersion ??= sessionVersion;
  if (config.sessionVersion !== sessionVersion) throw sessionChanged();
  config.sentAccessToken = accessToken;
  if (accessToken) config.headers.set('Authorization', `Bearer ${accessToken}`);
  return config;
});

apiClient.interceptors.response.use(unwrapResponse, async error => {
  const failure = normalizeApiError(error);
  const { config } = error;
  if (!config || config.publicRequest || config.sessionVersion !== sessionVersion || !config.sentAccessToken) {
    throw failure;
  }
  if (failure.status === 401 && failure.code === 'TOKEN_EXPIRED' && !config.retried && refreshToken) {
    // A delayed 401 for the old token can arrive after the shared refresh finished.
    if (config.sentAccessToken === accessToken) await refreshAccessToken();
    if (config.sessionVersion !== sessionVersion) throw sessionChanged();
    if (['get', 'head', 'options'].includes(config.method)) {
      config.retried = true;
      return apiClient.request(config);
    }
    throw new ApiError('Your session was renewed. Please submit the action again.', {
      code: failure.code,
      status: failure.status,
      requestId: failure.requestId,
    });
  }
  if (failure.status === 401 && config.sentAccessToken === accessToken) endSession(failure);
  throw failure;
});
