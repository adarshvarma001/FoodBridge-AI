export const processableStatuses = ['CREATED', 'PRIORITIZED', 'ACCEPTED', 'VOLUNTEER_ASSIGNED'];
export const reconciliationWindow = 100000;

export function isAmbiguousProcessError(error) {
  return ['TIMEOUT', 'NETWORK_ERROR'].includes(error?.code) || error?.status >= 500 || error?.status === 409;
}

export function workflowRecovery(previous, latest, now = Date.now()) {
  if (latest?.status === 'RUNNING') return 'running';
  if (!previous) return 'ready';
  if (latest && latest.id !== previous.executionId) return 'ready';
  return now - previous.startedAt >= reconciliationWindow ? 'ready' : 'checking';
}
