import test from 'node:test';
import assert from 'node:assert/strict';
import { apiClient, endSession, getSessionVersion, startSession } from '../src/services/apiClient.js';
import { notificationsFor } from '../src/services/notificationService.js';

const response = (config, data) => ({ config, status: 200, data: { success: true, data } });

test('notification requests use only the active session and match the personal API contract', async t => {
  const adapter = apiClient.defaults.adapter;
  t.after(() => { apiClient.defaults.adapter = adapter; endSession(); });
  startSession({ access_token: 'fixture-access', refresh_token: 'fixture-refresh' });
  const service = notificationsFor(getSessionVersion());
  const seen = [];
  apiClient.defaults.adapter = async config => {
    assert.equal(config.headers.get('Authorization'), 'Bearer fixture-access');
    seen.push([config.method, config.url, config.params ?? config.data]);
    return response(config, { unread_count: 2 });
  };
  assert.deepEqual(await service.unreadCount(), { unread_count: 2 });
  await service.list({ page: 2, is_read: 'false', notification_type: 'PROFILE_VERIFIED' });
  await service.detail('uuid');
  await service.read('uuid');
  await service.readAll();
  assert.deepEqual(seen, [
    ['get', '/notifications/unread-count', undefined],
    ['get', '/notifications', { page: 2, is_read: 'false', notification_type: 'PROFILE_VERIFIED' }],
    ['get', '/notifications/uuid', undefined],
    ['patch', '/notifications/uuid/read', '{}'],
    ['patch', '/notifications/read-all', '{}'],
  ]);
});

test('a delayed inbox response cannot cross logout or an account switch', async t => {
  const adapter = apiClient.defaults.adapter;
  t.after(() => { apiClient.defaults.adapter = adapter; endSession(); });
  startSession({ access_token: 'first', refresh_token: 'first-refresh' });
  const first = notificationsFor(getSessionVersion());
  let releaseResponse;
  let acknowledgeRequest;
  const started = new Promise(resolve => { acknowledgeRequest = resolve; });
  apiClient.defaults.adapter = config => {
    if (config.headers.get('Authorization') === 'Bearer second') {
      return Promise.resolve(response(config, { notifications: [{ id: 'second-only' }] }));
    }
    assert.equal(config.headers.get('Authorization'), 'Bearer first');
    return new Promise(resolve => {
      releaseResponse = () => resolve(response(config, { notifications: [{ id: 'first-only' }] }));
      acknowledgeRequest();
    });
  };
  const pending = first.list({ page: 1 });
  await started;
  endSession();
  startSession({ access_token: 'second', refresh_token: 'second-refresh' });
  const second = notificationsFor(getSessionVersion());
  releaseResponse();
  await assert.rejects(pending, { code: 'SESSION_ENDED' });
  await assert.rejects(first.read('first-only'), { code: 'SESSION_ENDED' });
  assert.deepEqual(await second.list(), { notifications: [{ id: 'second-only' }] });
});
