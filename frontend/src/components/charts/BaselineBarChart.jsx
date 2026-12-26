import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

export default function BaselineBarChart({ baselineSeries, dailyLossInr }) {
  if (!baselineSeries) {
    return <div className="preview-missing">Baseline comparison data unavailable.</div>;
  }

  const lossGap =
    typeof dailyLossInr === 'number'
      ? dailyLossInr
      : Math.max(0, Number(baselineSeries.median || 0) - Number(baselineSeries.actual || 0));

  const data = [
    { name: 'Wk -4', base: baselineSeries.wk_minus_4, loss: 0, fill: '#94A3B8' },
    { name: 'Wk -3', base: baselineSeries.wk_minus_3, loss: 0, fill: '#94A3B8' },
    { name: 'Wk -2', base: baselineSeries.wk_minus_2, loss: 0, fill: '#94A3B8' },
    { name: 'Wk -1', base: baselineSeries.wk_minus_1, loss: 0, fill: '#94A3B8' },
    { name: 'Median', base: baselineSeries.median, loss: 0, fill: '#1F4D3A' },
    { name: 'Actual', base: baselineSeries.actual, loss: lossGap, fill: '#141B34' },
  ];

  return (
    <div>
      <div className="chart-caption">
        <span>
          Usual sales for this weekday: ₹{(Number(baselineSeries.median || 0) / 1000).toFixed(1)}k
        </span>
        <span className="chart-caption-muted">
          You made: ₹{(Number(baselineSeries.actual || 0) / 1000).toFixed(1)}k · Lost:{' '}
          <strong className="loss-text">₹{(lossGap / 1000).toFixed(1)}k</strong>
        </span>
      </div>
      <div style={{ width: '100%', height: 176 }}>
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#EAECEF" vertical={false} />
            <XAxis
              dataKey="name"
              tick={{ fontSize: 11, fill: '#4B5563' }}
              axisLine={{ stroke: '#CBD5E1' }}
              tickLine={false}
            />
            <YAxis
              tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`}
              tick={{ fontSize: 11, fill: '#64748B' }}
              axisLine={false}
              tickLine={false}
              width={46}
            />
            <ReferenceLine y={baselineSeries.median} stroke="#1F4D3A" strokeDasharray="4 3" />
            <Tooltip
              formatter={(v, name) => [
                `₹${Number(v).toLocaleString('en-IN')}`,
                name === 'loss' ? 'Daily loss' : 'Successful revenue',
              ]}
              contentStyle={{ fontSize: 12, borderRadius: 4, borderColor: '#DCDFD8' }}
            />
            <Bar dataKey="base" stackId="rev" isAnimationActive={false}>
              {data.map((entry) => (
                <Cell key={entry.name} fill={entry.fill} />
              ))}
            </Bar>
            <Bar dataKey="loss" stackId="rev" fill="#C62828" isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
