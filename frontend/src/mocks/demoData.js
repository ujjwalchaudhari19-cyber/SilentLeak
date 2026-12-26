/**
 * Mock JSON fixtures for SilentLeak (mirrors SHARED_CONTRACT.md schemas).
 */

export const DEMO_ALERTS = [
  {
    alert_id: 'alt_upi_iphone_maharashtra',
    rank: 1,
    status: 'open',
    severity: 'P1',
    slice: 'UPI × iPhone × Maharashtra',
    tags: ['UPI', 'iPhone', 'Maharashtra'],
    attempts: 142,
    success_rate_before: 91.0,
    success_rate_after: 47.0,
    drop_pts: -44.0,
    drop_pct: -48.0,
    daily_loss_inr: 40000,
    est_loss_min_inr: 100000,
    est_loss_max_inr: 140000,
    trigger: 'App v4.2',
    release_hint: 'App v4.2',
    leak_start_day: 9,
    detected_day: 11,
    leak_dates: ['2026-12-09', '2026-12-10', '2026-12-11'],
    adtributor_tree: [
      { group: 'All UPI', drop_pct: -4.0, status: 'suppressed' },
      { group: 'UPI × iPhone', drop_pct: -18.0, status: 'suppressed' },
      {
        group: 'UPI × iPhone × Maharashtra',
        drop_pct: -48.0,
        explains_pct: 88.0,
        status: 'root_cause',
      },
    ],
    baseline_series: {
      wk_minus_4: 81400,
      wk_minus_3: 84100,
      wk_minus_2: 82000,
      wk_minus_1: 83300,
      median: 82700,
      actual: 42700,
    },
    storewide_daily_series: [
      { date: '2026-12-01', sales_inr: 1000000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-02', sales_inr: 1012000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-03', sales_inr: 988000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-04', sales_inr: 1005000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-05', sales_inr: 995000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-06', sales_inr: 1020000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-07', sales_inr: 990000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-08', sales_inr: 1000000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-09', sales_inr: 960000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-10', sales_inr: 960000, normal_min_inr: 950000, normal_max_inr: 1050000 },
      { date: '2026-12-11', sales_inr: 960000, normal_min_inr: 950000, normal_max_inr: 1050000 },
    ],
    slice_daily_series: [
      { date: '2026-12-01', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-02', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-03', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-04', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-05', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-06', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-07', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-08', success_rate: 91.0, attempts: 142, successes: 129 },
      { date: '2026-12-09', success_rate: 47.0, attempts: 142, successes: 67 },
      { date: '2026-12-10', success_rate: 47.0, attempts: 142, successes: 67 },
      { date: '2026-12-11', success_rate: 47.0, attempts: 142, successes: 67 },
    ],
  },
];

export const MULTI_ALERT_FIXTURE = [
  ...DEMO_ALERTS,
  {
    ...DEMO_ALERTS[0],
    alert_id: 'alt_card_desktop_karnataka',
    rank: 2,
    severity: 'P2',
    slice: 'Card × Desktop × Karnataka',
    tags: ['Card', 'Desktop', 'Karnataka'],
    attempts: 95,
    success_rate_before: 93.0,
    success_rate_after: 74.0,
    drop_pts: -19.0,
    drop_pct: -20.4,
    daily_loss_inr: 18500,
    est_loss_min_inr: 45000,
    est_loss_max_inr: 65000,
    trigger: null,
    release_hint: null,
    adtributor_tree: [
      { group: 'All Card', drop_pct: -3.2, status: 'suppressed' },
      { group: 'Card × Desktop', drop_pct: -9.5, status: 'suppressed' },
      {
        group: 'Card × Desktop × Karnataka',
        drop_pct: -20.4,
        explains_pct: 84.0,
        status: 'root_cause',
      },
    ],
    baseline_series: {
      wk_minus_4: 90200,
      wk_minus_3: 92400,
      wk_minus_2: 89800,
      wk_minus_1: 91100,
      median: 90650,
      actual: 72150,
    },
  },
];

export const DEMO_REPLAY = {
  alert_id: 'alt_upi_iphone_maharashtra',
  silent_leak_day: 3,
  basic_alert_day: 21,
  daily_loss_inr: 40000,
  saved_inr: 720000,
  saved_pct: 86,
  days: Array.from({ length: 21 }, (_, idx) => {
    const day = idx + 1;
    return {
      day,
      daily_loss_inr: 40000,
      cumulative_loss_inr: day * 40000,
      saved_inr: Math.max(0, day - 3) * 40000,
      is_projected: day > 3,
    };
  }),
};
