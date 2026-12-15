import React from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

export default function ForecastChart({ predictions }) {
  const byDay = new Map();
  for (const prediction of predictions) {
    if (!byDay.has(prediction.forecast_date)) byDay.set(prediction.forecast_date, prediction);
  }
  const points = [...byDay.values()].sort((a, b) => a.forecast_date.localeCompare(b.forecast_date));
  if (points.length < 2) return null;
  return <div className="h-56 min-w-0" aria-label="Predicted meals by forecast date for this page">
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={points}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="forecast_date" />
        <YAxis width={36} />
        <Tooltip />
        <Line dataKey="predicted_meal_demand" name="Predicted meals" type="linear" stroke="#059669" isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  </div>;
}
