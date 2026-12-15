import React, { useEffect, useRef } from 'react';
import { RequestError } from './ApiState';
import Button from '../ui/Button';

export function OperationFeedback({ action }) {
  return <>
    <RequestError error={action.error} />
    {action.message && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-400">{action.message}</p>}
  </>;
}

export function OperationConfirmation({ title, children, submit, dismiss, busy }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog ref={dialog} aria-label={title} onCancel={event => {
    event.preventDefault();
    if (!busy) dismiss();
  }} className="m-auto max-w-[min(90vw,28rem)] space-y-3 rounded-xl border border-amber-500/40 bg-white p-5 text-slate-900 backdrop:bg-black/50 dark:bg-slate-900 dark:text-white">
    <h3 className="font-semibold">{title}</h3>
    <div className="text-sm">{children}</div>
    <div className="flex flex-wrap gap-2">
      <Button variant="secondary" size="sm" disabled={busy} onClick={dismiss}>Go back</Button>
      <Button size="sm" disabled={busy} onClick={submit}>{busy ? 'Working…' : 'Confirm'}</Button>
    </div>
  </dialog>;
}
