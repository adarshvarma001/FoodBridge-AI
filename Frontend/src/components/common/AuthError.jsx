import React from 'react';

function errorMessages(value, labels, path = []) {
  if (typeof value === 'string') return [{ label: path.join(' · '), message: value }];
  if (Array.isArray(value)) return value.flatMap(item => errorMessages(item, labels, path));
  if (!value || typeof value !== 'object') return [];
  return Object.entries(value).flatMap(([name, detail]) => {
    if (name === '_schema') return errorMessages(detail, labels, path);
    if (name === 'items' && !Array.isArray(detail)) return errorMessages(detail, labels, path);
    const label = /^\d+$/.test(name) ? 'Food item ' + (Number(name) + 1)
      : labels[name] ?? name.replaceAll('_', ' ');
    return errorMessages(detail, labels, [...path, label]);
  });
}

export default function AuthError({ error, labels = {}, className = '' }) {
  if (!error) return null;
  const fields = errorMessages(error.details, labels);
  return (
    <div role="alert" className={className}>
      <p>{error.message}</p>
      {fields.length > 0 && (
        <ul className="mt-1 list-disc pl-4">
          {fields.map(({ label, message }, index) => (
            <li key={index}>{label && <strong>{label} · </strong>}{message}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
