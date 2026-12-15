import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Bell } from 'lucide-react';
import { Field, Pagination, ResourceState, useResource } from '../../components/common/ApiState';
import { OperationFeedback } from '../../components/common/OperationFeedback';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { useNotifications } from '../../context/NotificationContext';
import { formatIST, readable } from '../../utils/donationFields';

const types = ['ACCOUNT_ACTIVATED', 'ACCOUNT_DEACTIVATED', 'PROFILE_VERIFIED', 'PROFILE_VERIFICATION_REVOKED',
  'DONATION_PRIORITIZED', 'DONATION_REJECTED', 'DONATION_EXPIRED', 'DONATION_COMPLETED', 'ALLOCATION_CREATED',
  'ALLOCATION_ACCEPTED', 'ALLOCATION_REJECTED', 'ALLOCATION_EXPIRED', 'VOLUNTEER_ASSIGNED',
  'VOLUNTEER_REASSIGNED', 'ASSIGNMENT_REMOVED', 'DELIVERY_PICKED_UP', 'DELIVERY_IN_TRANSIT',
  'DELIVERY_DELIVERED', 'DELIVERY_CONFIRMED', 'DELIVERY_FAILED', 'DELIVERY_EXPIRED'];
const linkClass = 'text-sm font-semibold text-emerald-700 underline dark:text-emerald-400';

function NotificationItem({ item, detail, onNavigate }) {
  const { action, mark } = useNotifications();
  return <div className="min-w-0 space-y-1 break-words">
    {detail ? <h2 className="text-xl font-bold">{item.title}</h2> :
      <Link onClick={onNavigate} to={'/notifications/' + item.id} className={linkClass}>{item.title}</Link>}
    <p className="text-sm">{item.message}</p>
    <p className="text-xs text-slate-600 dark:text-slate-400">
      {formatIST(item.created_at)} · {item.is_read ? 'Read' : 'Unread'}
    </p>
    {detail && <p className="text-sm">{readable(item.notification_type)}</p>}
    {!item.is_read && <Button size="sm" variant="secondary" disabled={action.busy}
      onClick={() => mark(item.id)}>Mark as read</Button>}
  </div>;
}

function NotificationList({ resource, onNavigate }) {
  return <ResourceState resource={resource}>{data => <>
    {data.notifications.length ? <ul className="divide-y divide-slate-200 dark:divide-slate-800">
      {data.notifications.map(item => <li className="py-3" key={item.id}><NotificationItem item={item} onNavigate={onNavigate} /></li>)}
    </ul> : <p className="py-2 text-sm">No notifications to show.</p>}
  </>}</ResourceState>;
}

function RecentNotifications({ dismiss }) {
  const { service, count, revision, action, mark } = useNotifications();
  const load = useCallback(() => service.list({ per_page: 5 }), [service, revision]);
  const resource = useResource(load);
  return <section id="notification-preview" aria-label="Recent notifications"
    className="absolute right-3 top-full mt-2 w-[min(24rem,calc(100vw-1.5rem))] space-y-2 rounded-xl border border-slate-200 bg-white p-4 shadow-xl dark:border-slate-700 dark:bg-slate-900">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-bold">Recent notifications</h2>
      <Button size="sm" variant="secondary" disabled={action.busy || count.data?.unread_count === 0}
        onClick={() => mark()}>Mark all as read</Button>
    </div>
    {count.error && <ResourceState resource={count}>{() => null}</ResourceState>}
    <OperationFeedback action={action} />
    <div className="max-h-[min(23rem,52vh)] overflow-y-auto"><NotificationList resource={resource} onNavigate={dismiss} /></div>
    <Link className={linkClass} to="/notifications" onClick={dismiss}>Open notification inbox</Link>
  </section>;
}

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const { count } = useNotifications();
  const trigger = useRef(null);
  const panel = useRef(null);
  useEffect(() => {
    if (!open) return;
    function dismiss(event) {
      if (event.key === 'Escape') {
        setOpen(false);
        trigger.current?.focus();
      } else if (event.type === 'pointerdown' && !panel.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener('keydown', dismiss);
    document.addEventListener('pointerdown', dismiss);
    return () => {
      document.removeEventListener('keydown', dismiss);
      document.removeEventListener('pointerdown', dismiss);
    };
  }, [open]);
  const unread = count.data?.unread_count;
  return <div ref={panel}>
    <button ref={trigger} type="button" aria-expanded={open} aria-controls={open ? 'notification-preview' : undefined}
      aria-label={unread == null ? 'Notifications' : 'Notifications, ' + unread + ' unread'}
      className="relative rounded-lg p-2 hover:bg-brand-dark/10" onClick={() => setOpen(value => !value)}>
      <Bell className="h-5 w-5" />
      {unread > 0 && <span aria-hidden="true" className="absolute -right-2 -top-1 rounded-full bg-red-600 px-1 text-xs text-white">
        {unread > 99 ? '99+' : unread}
      </span>}
    </button>
    {open && <RecentNotifications dismiss={() => setOpen(false)} />}
  </div>;
}

export function NotificationInbox() {
  const { id } = useParams();
  return <div className="space-y-5">
    <h1 className="text-3xl font-bold">Notifications</h1>
    {id ? <InboxDetail id={id} /> : <InboxList />}
  </div>;
}

function InboxDetail({ id }) {
  const { service, revision, action } = useNotifications();
  const load = useCallback(() => service.detail(id), [id, service, revision]);
  const resource = useResource(load);
  return <Card className="space-y-4">
    <Link className={linkClass} to="/notifications">Back to inbox</Link>
    <OperationFeedback action={action} />
    <ResourceState resource={resource}>{item => <NotificationItem item={item} detail />}</ResourceState>
  </Card>;
}

function InboxList() {
  const { service, count, revision, action, mark } = useNotifications();
  const [page, setPage] = useState(1);
  const [read, setRead] = useState('');
  const [type, setType] = useState('');
  const load = useCallback(() => service.list({
    page, ...(read && { is_read: read }), ...(type && { notification_type: type }),
  }), [service, page, read, type, revision]);
  const resource = useResource(load);
  const data = resource.data;
  useEffect(() => {
    if (data) setPage(current => Math.min(current, Math.max(1, data.pagination.total_pages)));
  }, [data]);
  return <Card className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <ResourceState resource={count}>{data => <p>{data.unread_count} unread</p>}</ResourceState>
      <Button variant="secondary" size="sm" disabled={action.busy || count.data?.unread_count === 0}
        onClick={() => mark(null, () => setPage(1))}>Mark all as read</Button>
    </div>
    <OperationFeedback action={action} />
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Read status" value={read} options={ [['', 'All notifications'], ['false', 'Unread'], ['true', 'Read']] }
        onChange={event => { setRead(event.target.value); setPage(1); }} />
      <Field label="Notification type" value={type} options={ [['', 'All types'], ...types.map(value => [value, readable(value)])] }
        onChange={event => { setType(event.target.value); setPage(1); }} />
    </div>
    <NotificationList resource={resource} />
    {data && <Pagination meta={data.pagination} onPage={setPage} />}
  </Card>;
}
