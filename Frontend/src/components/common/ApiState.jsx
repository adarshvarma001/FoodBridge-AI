import React, { useCallback, useEffect, useRef, useState } from 'react';
import AuthError from './AuthError';
import Button from '../ui/Button';

export const inputClass = 'w-full min-w-0 px-4 py-3 rounded-xl border border-gray-200 dark:border-charcoal-medium bg-white dark:bg-charcoal-darker focus:ring-2 focus:ring-brand-dark/30 outline-none';

export function Field({ label, options, ...props }) {
  return <label className="block min-w-0 space-y-1">
    <span className="block text-sm font-medium">{label}</span>
    {options ? <select className={inputClass} {...props}>
      {options.map(([key, title]) => <option key={key} value={key}>{title}</option>)}
    </select> : <input className={inputClass} {...props} />}
  </label>;
}

export function RequestError({ error, labels }) {
  return <AuthError error={error} labels={labels}
    className="rounded-xl border border-rose-500/20 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-400" />;
}

export function useResource(load) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const request = useRef(null);
  useEffect(() => {
    let current = true;
    if (request.current?.load !== load || request.current.revision !== revision) {
      request.current = { load, revision, promise: Promise.resolve().then(load) };
    }
    const { promise } = request.current;
    async function fetchResource() {
      try {
        const data = await promise;
        if (current) setResult({ load, revision, data });
      } catch (error) {
        if (current) setResult({ load, revision, error });
      }
    }
    void fetchResource();
    return () => { current = false; };
  }, [load, revision]);

  const fresh = result?.load === load && result.revision === revision;
  const refresh = useCallback(() => setRevision(value => value + 1), []);
  return { loading: !fresh, data: fresh ? result.data : undefined, error: fresh ? result.error : null, refresh };
}

export function useSubmission() {
  const locked = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState('');
  async function submit(action) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError(null);
    setMessage('');
    try {
      setMessage(await action() || '');
    } catch (failure) {
      setError(failure);
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }
  return { busy, error, message, submit };
}

export function ResourceState({ resource, children }) {
  if (resource.loading) return <p role="status" className="py-3 text-sm">Loading…</p>;
  if (resource.error) return <div className="space-y-2">
    <RequestError error={resource.error} />
    <Button variant="secondary" size="sm" onClick={resource.refresh}>Try again</Button>
  </div>;
  return children(resource.data);
}

export function Pagination({ meta, onPage }) {
  if (meta.total_pages <= 1) return null;
  return <nav aria-label="Results pages" className="flex flex-wrap items-center gap-3">
    <Button variant="secondary" size="sm" disabled={meta.page <= 1} onClick={() => onPage(meta.page - 1)}>Previous</Button>
    <span className="text-sm">Page {meta.page} of {meta.total_pages}</span>
    <Button variant="secondary" size="sm" disabled={meta.page >= meta.total_pages} onClick={() => onPage(meta.page + 1)}>Next</Button>
  </nav>;
}
