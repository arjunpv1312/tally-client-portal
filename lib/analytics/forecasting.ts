/**
 * Deterministic Holt linear forecasts and tax/liquidity estimates.
 * Inputs are voucher snapshots; the module has no browser or network effects.
 */
export type ForecastInterval = { low: number; expected: number; high: number };
export type CashForecast = {
  revenue: Record<30 | 60 | 90, ForecastInterval>;
  expenses: Record<30 | 60 | 90, ForecastInterval>;
  netCashRunway: Record<30 | 60 | 90, ForecastInterval>;
  gstNetLiabilityReserve: ForecastInterval;
};

export type ForecastVoucher = {
  voucher_date?: string | null;
  date?: string | null;
  voucher_type?: string | null;
  total_amount?: number | string | null;
  amount?: number | string | null;
  sales_amount?: number | string | null;
  purchase_amount?: number | string | null;
  expense_amount?: number | string | null;
  cgst_amount?: number | string | null;
  sgst_amount?: number | string | null;
  igst_amount?: number | string | null;
};

function number(value: number | string | null | undefined): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function holt(series: readonly number[], horizon: number): number {
  if (!series.length) return 0;
  if (series.length === 1) return series[0]!;
  const alpha = 0.35;
  const beta = 0.12;
  let level = series[0]!;
  let trend = series[1]! - series[0]!;
  for (let index = 1; index < series.length; index += 1) {
    const previousLevel = level;
    level = alpha * series[index]! + (1 - alpha) * (level + trend);
    trend = beta * (level - previousLevel) + (1 - beta) * trend;
  }
  return Math.max(0, level + trend * horizon);
}

function monthlySeries(values: readonly number[], dayCount: number): number[] {
  if (values.length === 0) return [0];
  const buckets = new Array(Math.max(3, Math.ceil(dayCount / 30))).fill(0);
  const periodSize = Math.max(1, Math.ceil(values.length / buckets.length));
  values.forEach((value, index) => {
    buckets[Math.min(buckets.length - 1, Math.floor(index / periodSize))]! += value;
  });
  return buckets;
}

export function calculateForecast(vouchers: readonly ForecastVoucher[]): CashForecast {
  const now = Date.now();
  const revenueDaily: number[] = [];
  const expenseDaily: number[] = [];
  const gstOutputDaily: number[] = [];
  const gstInputDaily: number[] = [];
  for (const voucher of vouchers) {
    const raw = voucher.voucher_date ?? voucher.date;
    const stamp = raw ? new Date(`${raw}T00:00:00Z`).getTime() : now;
    if (!Number.isFinite(stamp) || stamp < now - 270 * 86400000) continue;
    const normalizedType = (voucher.voucher_type ?? "").toLowerCase();
    const amount = number(voucher.total_amount ?? voucher.amount);
    if (normalizedType === "sales" || normalizedType === "receipt") {
      revenueDaily.push(normalizedType === "sales" ? number(voucher.sales_amount) || amount : amount);
    }
    if (normalizedType === "payment" || normalizedType === "purchase" || normalizedType === "expense") {
      expenseDaily.push(normalizedType === "purchase"
        ? number(voucher.purchase_amount) || amount
        : normalizedType === "expense"
          ? number(voucher.expense_amount) || amount
          : amount);
    }
    if (normalizedType === "sales") {
      gstOutputDaily.push(number(voucher.cgst_amount) + number(voucher.sgst_amount) + number(voucher.igst_amount));
    }
    if (normalizedType === "purchase") {
      gstInputDaily.push(number(voucher.cgst_amount) + number(voucher.sgst_amount) + number(voucher.igst_amount));
    }
  }

  const buildInterval = (value: number): ForecastInterval => ({
    low: Math.max(0, value * 0.9),
    expected: value,
    high: value * 1.1,
  });
  const makeProjection = (series: readonly number[], days: 30 | 60 | 90) =>
    buildInterval(holt(monthlySeries(series, days), days / 30));
  const revenueSeries = revenueDaily;
  const expenseSeries = expenseDaily;
  const netSeries = revenueDaily.map((value, index) => value - (expenseDaily[index] ?? 0));
  const revenue = {
    30: makeProjection(revenueSeries, 30),
    60: makeProjection(revenueSeries, 60),
    90: makeProjection(revenueSeries, 90),
  };
  const expenses = {
    30: makeProjection(expenseSeries, 30),
    60: makeProjection(expenseSeries, 60),
    90: makeProjection(expenseSeries, 90),
  };
  const netCashRunway = {
    30: buildInterval(holt(monthlySeries(netSeries, 30), 1)),
    60: buildInterval(holt(monthlySeries(netSeries, 60), 2)),
    90: buildInterval(holt(monthlySeries(netSeries, 90), 3)),
  };
  const gstOutputVelocity = gstOutputDaily.reduce((sum, value) => sum + value, 0) / 3;
  const gstInputVelocity = gstInputDaily.reduce((sum, value) => sum + value, 0) / 3;
  return {
    revenue,
    expenses,
    netCashRunway,
    gstNetLiabilityReserve: buildInterval(Math.max(0, gstOutputVelocity - gstInputVelocity)),
  };
}
