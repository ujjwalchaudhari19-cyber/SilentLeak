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

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function formatSingleDate(iso) {
  if (!iso) return null;
  const [y, m, d] = String(iso).split('-').map(Number);
  if (!y || !m || !d) return iso;
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

export default function BaselineBarChart({ baselineSeries, leakDates }) {
  if (!baselineSeries) {
    return <div className="preview-missing">Baseline comparison data unavailable.</div>;
  }

  const median = Number(baselineSeries.median || 0);
  const actual = Number(baselineSeries.actual || 0);
  const singleDayGap = Math.max(0, median - actual);
  const shownDate =
    Array.isArray(leakDates) && leakDates.length > 0
      ? formatSingleDate(leakDates[leakDates.length - 1])
      : null;

  const data = [
    { name: 'Wk -4', value: baselineSeries.wk_minus_4, fill: '#94A3B8' },
    { name: 'Wk -3', value: baselineSeries.wk_minus_3, fill: '#94A3B8' },
    { name: 'Wk -2', value: baselineSeries.wk_minus_2, fill: '#94A3B8' },
    { name: 'Wk -1', value: baselineSeries.wk_minus_1, fill: '#94A3B8' },
    { name: 'Median', value: median, fill: '#1F4D3A' },
    { name: 'Actual', value: actual, fill: '#141B34' },
    { name: 'Shortfall', value: singleDayGap, fill: '#C62828' },
  ];

  return (
    <div>
      <div className="chart-caption">
        <span>
          {shownDate ? `${shownDate} · ` : ''}
          Usual sales for this weekday: ₹{(median / 1000).toFixed(1)}k
        </span>
        <span className="chart-caption-muted">
          Actual: ₹{(actual / 1000).toFixed(1)}k · Shortfall:{' '}
          <strong className="loss-text">₹{(singleDayGap / 1000).toFixed(1)}k</strong>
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
              width={48}
            />
            <ReferenceLine y={median} stroke="#1F4D3A" strokeDasharray="4 3" />
            <Tooltip
              formatter={(v, _name, item) => [
                `₹${Number(v || 0).toLocaleString('en-IN')}`,
                item?.payload?.name === 'Shortfall'
                  ? `Shortfall${shownDate ? ` (${shownDate})` : ''}`
                  : 'Successful sales',
              ]}
              contentStyle={{ fontSize: 12, borderRadius: 4, borderColor: '#DCDFD8' }}
            />
            <Bar dataKey="value" isAnimationActive={false}>
              {data.map((entry) => (
                <Cell key={entry.name} fill={entry.fill} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
