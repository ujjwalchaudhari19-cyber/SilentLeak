import React from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function shortDate(iso) {
  const [, m, d] = String(iso).split('-').map(Number);
  if (!m || !d) return iso;
  return `${d} ${MONTHS[m - 1]}`;
}

function formatLakhs(val) {
  return `₹${(Number(val) / 100000).toFixed(1)}L`;
}

export default function TopLineVsSliceChart({
  storewideSeries,
  sliceSeries,
  trigger,
  leakDates,
}) {
  if (
    !Array.isArray(storewideSeries) ||
    storewideSeries.length === 0 ||
    !Array.isArray(sliceSeries) ||
    sliceSeries.length === 0
  ) {
    return <div className="preview-missing">Storewide and slice time-series data unavailable.</div>;
  }

  const releaseDate = Array.isArray(leakDates) && leakDates.length > 0 ? leakDates[0] : null;
  const normalMin = storewideSeries[0]?.normal_min_inr;
  const normalMax = storewideSeries[0]?.normal_max_inr;

  const outOfRangeDates = storewideSeries
    .filter((d) => {
      const min = typeof d.normal_min_inr === 'number' ? d.normal_min_inr : normalMin;
      const max = typeof d.normal_max_inr === 'number' ? d.normal_max_inr : normalMax;
      if (typeof min !== 'number' || typeof max !== 'number') return false;
      return d.sales_inr < min || d.sales_inr > max;
    })
    .map((d) => shortDate(d.date));

  const storeHeading =
    outOfRangeDates.length > 0
      ? `Total store sales (outside normal range on ${outOfRangeDates.join(', ')})`
      : 'Total store sales (stayed inside your normal range)';

  const storeData = storewideSeries.map((d) => ({
    ...d,
    label: shortDate(d.date),
  }));

  const sliceData = sliceSeries.map((d) => ({
    ...d,
    label: shortDate(d.date),
  }));

  const releaseLabel = releaseDate ? shortDate(releaseDate) : null;

  return (
    <div className="dual-chart">
      <div className="chart-subblock">
        <div className="chart-caption">
          <span>{storeHeading}</span>
          {typeof normalMin === 'number' && typeof normalMax === 'number' ? (
            <span className="chart-caption-muted">
              Normal range: {formatLakhs(normalMin)}–{formatLakhs(normalMax)}
            </span>
          ) : null}
        </div>
        <div style={{ width: '100%', height: 112 }}>
          <ResponsiveContainer>
            <LineChart
              data={storeData}
              syncId="silentleak-timeline"
              margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
            >
              <CartesianGrid stroke="#EAECEF" vertical={false} />
              <XAxis dataKey="label" hide />
              <YAxis
                domain={[(dataMin) => Math.floor(dataMin * 0.94), (dataMax) => Math.ceil(dataMax * 1.04)]}
                tickFormatter={formatLakhs}
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
                width={54}
              />
              {typeof normalMin === 'number' && typeof normalMax === 'number' ? (
                <ReferenceArea y1={normalMin} y2={normalMax} fill="#E6F0EC" fillOpacity={0.85} />
              ) : null}
              {releaseLabel ? (
                <ReferenceLine
                  x={releaseLabel}
                  stroke="#1F4D3A"
                  strokeDasharray="4 3"
                  label={
                    trigger
                      ? {
                          value: trigger,
                          position: 'insideTopRight',
                          fill: '#1F4D3A',
                          fontSize: 11,
                          fontWeight: 600,
                        }
                      : undefined
                  }
                />
              ) : null}
              <Tooltip
                formatter={(v) => [`₹${Number(v).toLocaleString('en-IN')}`, 'Storewide sales']}
                contentStyle={{ fontSize: 12, borderRadius: 4, borderColor: '#DCDFD8' }}
              />
              <Line
                type="linear"
                dataKey="sales_inr"
                stroke="#141B34"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, fill: '#141B34' }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="chart-subblock">
        <div className="chart-caption">
          <span>Payment success rate (%)</span>
          {trigger ? (
            <span className="chart-caption-muted">
              {trigger} started on {releaseLabel}
            </span>
          ) : null}
        </div>
        <div style={{ width: '100%', height: 136 }}>
          <ResponsiveContainer>
            <LineChart
              data={sliceData}
              syncId="silentleak-timeline"
              margin={{ top: 8, right: 16, left: 0, bottom: 4 }}
            >
              <CartesianGrid stroke="#EAECEF" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={{ stroke: '#CBD5E1' }}
                tickLine={false}
              />
              <YAxis
                domain={[0, 100]}
                tickFormatter={(v) => `${v}%`}
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
                width={54}
              />
              {releaseLabel ? (
                <ReferenceLine x={releaseLabel} stroke="#1F4D3A" strokeDasharray="4 3" />
              ) : null}
              <Tooltip
                formatter={(v, _name, item) => [
                  `${v}% (${item?.payload?.successes ?? 0}/${item?.payload?.attempts ?? 0} attempts)`,
                  'Success rate',
                ]}
                contentStyle={{ fontSize: 12, borderRadius: 4, borderColor: '#DCDFD8' }}
              />
              <Line
                type="linear"
                dataKey="success_rate"
                stroke="#C62828"
                strokeWidth={2.5}
                activeDot={{ r: 5, fill: '#C62828' }}
                dot={(props) => {
                  const { cx, cy, payload } = props;
                  const isLeak = Array.isArray(leakDates) && leakDates.includes(payload.date);
                  if (!isLeak) return null;
                  return <circle key={payload.date} cx={cx} cy={cy} r={4} fill="#C62828" />;
                }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
