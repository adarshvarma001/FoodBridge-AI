import { apiClient, getSessionVersion, sessionChanged } from './apiClient.js';

export function notificationsFor(sessionVersion) {
  async function request(method, path = '', params) {
    const data = await apiClient.request({
      method, url: '/notifications' + path, params, sessionVersion,
      ...(method === 'patch' && { data: {} }),
    });
    if (sessionVersion !== getSessionVersion()) throw sessionChanged();
    return data;
  }
  const itemPath = id => '/' + encodeURIComponent(id);
  return {
    list: params => request('get', '', params),
    unreadCount: () => request('get', '/unread-count'),
    detail: id => request('get', itemPath(id)),
    read: id => request('patch', itemPath(id) + '/read'),
    readAll: () => request('patch', '/read-all'),
  };
}
