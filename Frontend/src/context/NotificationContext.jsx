import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { useResource, useSubmission } from '../components/common/ApiState';
import { notificationsFor } from '../services/notificationService';
import { getSessionVersion } from '../services/apiClient';

const NotificationContext = createContext(null);

export function NotificationProvider({ sessionVersion, children }) {
  const service = useMemo(() => notificationsFor(sessionVersion), [sessionVersion]);
  const count = useResource(service.unreadCount);
  const [revision, setRevision] = useState(0);
  const action = useSubmission();
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible' && getSessionVersion() === sessionVersion) count.refresh();
    }, 60_000);
    return () => window.clearInterval(timer);
  }, [sessionVersion, count.refresh]);

  const mark = (id, onSuccess) => action.submit(async () => {
    try {
      const result = await (id ? service.read(id) : service.readAll());
      onSuccess?.();
      return id ? 'Notification marked as read.' : result.updated_count + ' notifications marked as read.';
    } finally {
      if (getSessionVersion() === sessionVersion) {
        setRevision(current => current + 1);
        count.refresh();
      }
    }
  });

  return <NotificationContext.Provider value={{ service, count, revision, action, mark }}>{children}</NotificationContext.Provider>;
}

export const useNotifications = () => useContext(NotificationContext);
