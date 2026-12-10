"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import { toast } from "sonner";
import { AppHeader } from "@/components/AppHeader";
import { AuthGuard } from "@/components/AuthGuard";
import {
  DashboardContentSkeleton,
} from "@/components/dashboard/DashboardSkeleton";
import {
  GstSummaryBarChart,
  NetProfitAreaChart,
} from "@/components/FinancialCharts";
import {
  aggregateVoucherMonths,
  FinancialVisualizations,
  type MonthlyFinancialData,
} from "@/components/dashboard/Visualizations";
import { MetricCard } from "@/components/dashboard/MetricCard";
import { VoucherTable } from "@/components/dashboard/VoucherTable";
import { EmptyStateGraphic } from "@/components/ui/EmptyStateGraphic";
import {
  DateFilter,
  getInitialDateRange,
  type DateRange,
} from "@/components/dashboard/DateFilter";
import { ExportButtons } from "@/components/ui/ExportButtons";
import { NetworkStatusPill } from "@/components/ui/NetworkStatusPill";
import { NetworkErrorState } from "@/components/ui/NetworkErrorState";
import { DelayedSkeleton } from "@/components/ui/DelayedSkeleton";
import { calculateFinancialMetrics } from "@/lib/analytics/financialEngine";
import { computeForecastWorker } from "@/lib/analytics/workerBridge";
import type { CashForecast } from "@/lib/analytics/forecasting";
import { mergeLocalVault, readLocalVault } from "@/lib/cache/localVault";
import { IntegrityBadge } from "@/components/ui/IntegrityBadge";
import { getBrowserSupabase, getSupabase } from "@/lib/supabase";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type SummaryRow = {
  id?: string;
  company_id?: string;
  period_start?: string;
  period_end?: string;
  period_date?: string | null;
  month?: string | null;
  created_at?: string | null;
  total_sales: number | string;
  total_purchases: number | string;
  total_expenses: number | string;
  net_profit: number | string;
  cash_in_hand?: number | string | null;
  bank_balance?: number | string | null;
  gst_payable: number | string;
  gst_input: number | string;
  cgst_payable?: number | string | null;
  sgst_payable?: number | string | null;
  igst_payable?: number | string | null;
  cgst_amount?: number | string | null;
  sgst_amount?: number | string | null;
  igst_amount?: number | string | null;
  updated_at?: string | null;
  last_synced_at?: string | null;
};

type VoucherRow = {
  id: string;
  date: string | null;
  updated_at?: string | null;
  voucher_number: string | null;
  voucher_type: string;
  party_name: string | null;
  narration: string | null;
  total_amount: number | string | null;
  amount: number | string | null;
  sales_amount?: number | string | null;
  purchase_amount?: number | string | null;
  expense_amount?: number | string | null;
  voucher_date?: string | null;
};

type DashboardData = {
  companyId: string;
  companyName: string;
  profileName: string | null;
  summaries: (SummaryRow & { period_start: string })[];
  vouchers: VoucherRow[];
  summaryWarning: string | null;
  voucherWarning: string | null;
};

function numericValue(value: number | string): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatPeriod(value: string): string {
  const [year, month] = value.split("-").map(Number);
  return new Intl.DateTimeFormat("en-IN", {
    month: "short",
    year: "numeric",
  }).format(new Date(year, month - 1, 1));
}

async function fetchDashboardData(
  startDate: string,
  endDate: string,
): Promise<DashboardData> {
  const supabase = getSupabase();
  const { data: userData, error: userError } = await supabase.auth.getUser();
  if (userError) throw new Error(userError.message);
  if (!userData.user) throw new Error("Your session has expired. Sign in again.");

  const { data: profile, error: profileError } = await supabase
    .from("profiles")
    .select("company_id, full_name")
    .eq("id", userData.user.id)
    .returns<{ company_id: string | null; full_name: string | null }[]>()
    .maybeSingle();
  if (profileError) throw new Error(profileError.message);
  if (!profile?.company_id) {
    throw new Error(
      "No client company is linked to this account. Contact your administrator.",
    );
  }

  const [companyResult] = await Promise.all([
    supabase
      .from("companies")
      .select("name")
      .eq("id", profile.company_id)
      .returns<{ name: string }[]>()
      .maybeSingle(),
  ]);
  const voucherQuery = (
    columns: string,
    orderColumn: string,
    dateColumn: string,
    pageOffset: number,
  ) => {
    const query = supabase
      .from("vouchers")
      .select(columns)
      .eq("company_id", profile.company_id)
      .gte(dateColumn, startDate)
      .lte(dateColumn, endDate)
      .order(orderColumn, { ascending: false })
      .range(pageOffset, pageOffset + 499);
    return query.returns<
        {
          id: string;
          total_amount?: number | string | null;
          amount?: number | string | null;
          sales_amount?: number | string | null;
          purchase_amount?: number | string | null;
          expense_amount?: number | string | null;
          party_name?: string | null;
          voucher_type?: string | null;
          date?: string | null;
          voucher_date?: string | null;
          narration?: string | null;
          voucher_number?: string | null;
          updated_at?: string | null;
        }[]
      >();
  };
  const voucherVariants = [
    {
      columns:
        "id, total_amount, amount, sales_amount, purchase_amount, expense_amount, party_name, voucher_type, date, voucher_date, voucher_number, narration, updated_at",
      orderColumn: "date",
      dateColumn: "voucher_date",
    },
    {
      columns:
        "id, total_amount, amount, party_name, voucher_type, date, narration",
      orderColumn: "date",
      dateColumn: "date",
    },
    {
      columns:
        "id, total_amount, party_name, voucher_type, voucher_date, voucher_number, narration",
      orderColumn: "voucher_date",
      dateColumn: "voucher_date",
    },
    {
      columns:
        "id, total_amount, voucher_date, voucher_number, voucher_type, party_name",
      orderColumn: "voucher_date",
      dateColumn: "voucher_date",
    },
    {
      columns: "id, amount, date, voucher_type, party_name, narration",
      orderColumn: "date",
      dateColumn: "date",
    },
  ];
  let voucherRows: VoucherRow[] = [];
  let voucherWarning: string | null = null;
  for (const variant of voucherVariants) {
    try {
      voucherRows = [];
      voucherWarning = null;
      let pageOffset = 0;
      let variantError: string | null = null;
      while (pageOffset < 5000) {
        const result = await voucherQuery(
          variant.columns,
          variant.orderColumn,
          variant.dateColumn,
          pageOffset,
        );
        if (result.error) {
          variantError = result.error.message;
          break;
        }
        const pageRows = (result.data ?? []).map((voucher) => ({
          id: voucher.id,
          date: voucher.date ?? voucher.voucher_date ?? null,
          updated_at: voucher.updated_at ?? null,
          voucher_number: voucher.voucher_number ?? null,
          voucher_type: voucher.voucher_type ?? "unknown",
          party_name: voucher.party_name ?? null,
          narration: voucher.narration ?? null,
          total_amount: voucher.total_amount ?? null,
          amount: voucher.amount ?? null,
          sales_amount: voucher.sales_amount ?? null,
          purchase_amount: voucher.purchase_amount ?? null,
          expense_amount: voucher.expense_amount ?? null,
        }));
        voucherRows.push(...pageRows);
        if (pageRows.length < 500) break;
        pageOffset += 500;
      }
      if (!variantError) {
        voucherWarning = null;
        break;
      }
      voucherWarning = variantError;
    } catch (voucherError) {
      voucherWarning =
        voucherError instanceof Error
          ? voucherError.message
          : "Unable to load voucher data.";
    }
  }
  const summaryQuery = (
    columns: string,
    periodColumn: string,
    includesPeriodEnd: boolean,
  ) => {
    let query = supabase
      .from("financial_summaries")
      .select(columns)
      .eq("company_id", profile.company_id);
    if (includesPeriodEnd) {
      query = query.gte("period_end", startDate).lte("period_start", endDate);
    } else if (periodColumn === "month") {
      query = query
        .gte("month", startDate.slice(0, 7))
        .lte("month", endDate.slice(0, 7));
    } else {
      query = query.gte(periodColumn, startDate).lte(periodColumn, endDate);
    }
    return query
      .order(periodColumn, { ascending: true })
      .returns<SummaryRow[]>();
  };
  const metricColumnSets = [
    "cash_in_hand, bank_balance, updated_at, gst_payable, gst_input, cgst_payable, sgst_payable, igst_payable, last_synced_at",
    "updated_at, gst_payable, gst_input, cgst_payable, sgst_payable, igst_payable, last_synced_at",
    "gst_payable, gst_input, cgst_payable, sgst_payable, igst_payable, last_synced_at",
    "gst_payable, gst_input, last_synced_at",
    "cgst_payable, sgst_payable, igst_payable, last_synced_at",
    "cgst_amount, sgst_amount, igst_amount, last_synced_at",
    "last_synced_at",
    "",
  ];
  const summaryQueryPlans = [
    ...metricColumnSets.map((metrics) => ({
      periodColumn: "period_start",
      includesPeriodEnd: true,
      dateColumns: "period_start, period_end",
      metrics,
    })),
    ...[
      { periodColumn: "period_date", dateColumns: "period_date, month" },
      { periodColumn: "period_date", dateColumns: "period_date" },
      { periodColumn: "month", dateColumns: "month" },
      { periodColumn: "created_at", dateColumns: "created_at" },
    ].flatMap(({ periodColumn, dateColumns }) =>
      metricColumnSets.map((metrics) => ({
        periodColumn,
        includesPeriodEnd: false,
        dateColumns,
        metrics,
      })),
    ),
  ];
  let summaries: SummaryRow[] = [];
  let summaryWarning: string | null = null;
  for (const plan of summaryQueryPlans) {
    try {
      const columns = [
        "id",
        "company_id",
        plan.dateColumns,
        "total_sales",
        "total_purchases",
        "total_expenses",
        "net_profit",
        plan.metrics,
      ]
        .filter(Boolean)
        .join(", ");
      const result = await summaryQuery(
        columns,
        plan.periodColumn,
        plan.includesPeriodEnd,
      );
      if (!result.error) {
        summaries = result.data ?? [];
        summaryWarning = null;
        break;
      }
      summaryWarning = result.error.message;
    } catch (summaryError) {
      summaryWarning =
        summaryError instanceof Error
          ? summaryError.message
          : "Unable to load financial summaries.";
    }
  }

  if (companyResult.error) throw new Error(companyResult.error.message);
  if (!companyResult.data) {
    throw new Error("The company linked to this account could not be found.");
  }

  const normalizedSummaries = summaries.map((summary) => {
    const {
      id,
      period_end = "",
      total_sales = 0,
      total_purchases = 0,
      total_expenses = 0,
      net_profit = 0,
      gst_payable,
      gst_input = 0,
      cgst_payable,
      sgst_payable,
      igst_payable,
      cgst_amount,
      sgst_amount,
      igst_amount,
      cash_in_hand,
      bank_balance,
      updated_at,
      last_synced_at,
    } = summary ?? {};
    const period_start =
      summary.period_start ??
      summary.period_date ??
      summary.month ??
      summary.created_at?.slice(0, 10) ??
      "";
    return {
      id,
      period_start,
      period_end,
      total_sales: total_sales ?? 0,
      total_purchases: total_purchases ?? 0,
      total_expenses: total_expenses ?? 0,
      net_profit: net_profit ?? 0,
      gst_payable:
        gst_payable ??
        numericValue(cgst_payable ?? cgst_amount ?? 0) +
          numericValue(sgst_payable ?? sgst_amount ?? 0) +
          numericValue(igst_payable ?? igst_amount ?? 0),
      gst_input: gst_input ?? 0,
      cash_in_hand,
      bank_balance,
      updated_at,
      last_synced_at,
    };
  });
  if (
    !summaryWarning &&
    summaries.some(
      (summary) =>
        summary.total_sales == null ||
        summary.total_purchases == null ||
        summary.total_expenses == null ||
        summary.net_profit == null ||
        (summary.gst_payable == null &&
          summary.cgst_payable == null &&
          summary.sgst_payable == null &&
          summary.igst_payable == null &&
          summary.cgst_amount == null &&
          summary.sgst_amount == null &&
          summary.igst_amount == null),
    )
  ) {
    summaryWarning =
      "Some financial summary columns are unpopulated; missing amounts are shown as 0. Ask your administrator to review the sync schema and data.";
  }

  return {
    companyId: profile.company_id,
    companyName: companyResult.data.name,
    profileName: profile.full_name,
    summaries: normalizedSummaries,
    vouchers: voucherRows,
    summaryWarning,
    voucherWarning,
  };
}

export default function DashboardPage() {
  const [dateRange, setDateRange] = useState<DateRange>(getInitialDateRange);
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadVersion, setReloadVersion] = useState(0);
  const [realtimeError, setRealtimeError] = useState("");
  const [realtimeStatus, setRealtimeStatus] = useState<
    "SUBSCRIBED" | "TIMED_OUT" | "CHANNEL_ERROR" | "CONNECTING"
  >("CONNECTING");
  const [fetchLatencyMs, setFetchLatencyMs] = useState(0);
  const [forecast, setForecast] = useState<CashForecast | null>(null);
  const [syncRuns, setSyncRuns] = useState<Array<{
    payload_hash?: string | null;
    previous_hash?: string | null;
    vouchers_processed?: number;
    duration_ms?: number;
    started_at?: string;
  }>>([]);

  const handleDateRangeChange = useCallback((range: DateRange) => {
    setLoading(true);
    setError("");
    setDateRange(range);
  }, []);

  const refreshFromRealtime = useCallback(async () => {
    try {
      setLoading(true);
      const startedAt = performance.now();
      const data = await fetchDashboardData(
        dateRange.startDate,
        dateRange.endDate,
      );
      setFetchLatencyMs(Math.round(performance.now() - startedAt));
      setDashboard(data);
      setError("");
      setRealtimeError("");
    } catch (loadError) {
      const message =
        loadError instanceof Error
          ? loadError.message
          : "Unable to refresh live financial data.";
      setRealtimeError(message);
      toast.error(`Live dashboard update failed: ${message}`);
    } finally {
      setLoading(false);
    }
  }, [dateRange.endDate, dateRange.startDate]);

  const chartData = useMemo(
    () => {
      const summaries = dashboard?.summaries ?? [];
      const summaryRows = summaries.map((summary) => ({
        month: summary.period_start.slice(0, 7),
        period: formatPeriod(summary.period_start),
        sales: numericValue(summary.total_sales),
        purchases: numericValue(summary.total_purchases),
        totalExpenses: numericValue(summary.total_expenses),
        expenses:
          numericValue(summary.total_purchases) +
          numericValue(summary.total_expenses),
        net_profit: numericValue(summary.net_profit),
        gst_payable: numericValue(summary.gst_payable),
        gst_input: numericValue(summary.gst_input),
      }));
      const existingMonths = new Set(summaryRows.map((row) => row.month));
      const voucherRows = aggregateVoucherMonths(dashboard?.vouchers ?? [])
        .filter((month) => !existingMonths.has(month.period))
        .map((month) => ({
          month: month.period,
          period: formatPeriod(month.period),
          sales: month.sales,
          purchases: month.purchases,
          totalExpenses: month.expenses,
          expenses: month.purchases + month.expenses,
          net_profit: month.sales - month.purchases - month.expenses,
          gst_payable: 0,
          gst_input: 0,
        }));
      return [...summaryRows, ...voucherRows].sort((left, right) =>
        left.month.localeCompare(right.month),
      );
    },
    [dashboard?.summaries, dashboard?.vouchers],
  );
  const financialAnalytics = useMemo(
    () => calculateFinancialMetrics(dashboard?.vouchers ?? []),
    [dashboard?.vouchers],
  );
  useEffect(() => {
    let cancelled = false;
    void computeForecastWorker(dashboard?.vouchers ?? []).then((result) => {
      if (!cancelled) setForecast(result);
    });
    return () => {
      cancelled = true;
    };
  }, [dashboard?.vouchers]);
  const latest = chartData.at(-1);
  const latestSummary = dashboard?.summaries.at(-1);
  const latestVoucherTimestamp = dashboard?.vouchers
    .map((voucher) => voucher.updated_at)
    .filter((value): value is string => Boolean(value))
    .sort()
    .at(-1);
  const lastSyncedAt =
    [latestSummary?.last_synced_at, latestSummary?.updated_at, latestVoucherTimestamp]
      .filter((value): value is string => Boolean(value))
      .sort()
      .at(-1) ?? null;
  const metricCards = useMemo(() => {
    const latestChartData = chartData.at(-1);
    if (!latestChartData) return [];
    return [
      {
        label: `Sales · ${latestChartData.period}`,
        value: latestChartData.sales,
      },
      {
        label: `Purchases · ${latestChartData.period}`,
        value: latestChartData.purchases,
      },
      {
        label: `Expenses · ${latestChartData.period}`,
        value: latestChartData.totalExpenses,
      },
      {
        label: `Net profit · ${latestChartData.period}`,
        value: latestChartData.net_profit,
      },
    ];
  }, [chartData]);
  const monthlyFinancialData = useMemo<MonthlyFinancialData[]>(
    () =>
      chartData.map((row) => ({
        period: row.period,
        sales: row.sales,
        purchases: row.purchases,
        expenses: row.totalExpenses,
      })),
    [chartData],
  );
  const voucherExportRows = useMemo(
    () =>
      (dashboard?.vouchers ?? []).map((voucher) => ({
        Date: voucher.date ?? voucher.voucher_date ?? "",
        Voucher: voucher.voucher_number ?? "",
        Type: voucher.voucher_type,
        Party: voucher.party_name ?? voucher.narration ?? "",
        Amount: numericValue(
          voucher.total_amount ?? voucher.amount ?? 0,
        ),
      })),
    [dashboard?.vouchers],
  );

  useEffect(() => {
    let cancelled = false;
    const startedAt = performance.now();
    void (async () => {
      const supabase = getSupabase();
      const { data: userData } = await supabase.auth.getUser();
      if (cancelled || !userData.user) return;
      const { data: profile } = await supabase
        .from("profiles")
        .select("company_id, full_name")
        .eq("id", userData.user.id)
        .maybeSingle();
      if (cancelled || !profile?.company_id) return;
      const cached = await readLocalVault<VoucherRow & SummaryRow & Record<string, unknown>>(profile.company_id);
      if (cancelled || !cached) return;
      setDashboard((current) => current ?? {
        companyId: profile.company_id!,
        companyName: "Cached company",
        profileName: profile.full_name,
        summaries: (cached.financial_summaries as (SummaryRow & { period_start: string })[]) ?? [],
        vouchers: (cached.vouchers as VoucherRow[]) ?? [],
        summaryWarning: null,
        voucherWarning: null,
      });
      setSyncRuns((cached.sync_runs as typeof syncRuns) ?? []);
    })();
    void fetchDashboardData(dateRange.startDate, dateRange.endDate)
      .then((data) => {
        if (!cancelled) {
          setFetchLatencyMs(
            Math.round(performance.now() - startedAt),
          );
          setDashboard(data);
          void mergeLocalVault<VoucherRow>(data.companyId, "vouchers", data.vouchers);
          void mergeLocalVault<SummaryRow & { period_start: string }>(
            data.companyId,
            "financial_summaries",
            data.summaries,
          );
          void getSupabase()
            .from("sync_runs")
            .select("id,payload_hash,previous_hash,vouchers_processed,duration_ms,started_at")
            .eq("company_id", data.companyId)
            .order("started_at", { ascending: false })
            .limit(20)
            .then(({ data: runs }) => {
              if (!cancelled && runs) setSyncRuns(runs);
            });
        }
      })
      .catch((loadError: unknown) => {
        if (cancelled) return;
        const message =
          loadError instanceof Error
            ? loadError.message
            : "Unable to load financial data.";
        setError(message);
        toast.error(message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dateRange.endDate, dateRange.startDate, reloadVersion]);

  useEffect(() => {
    const companyId = dashboard?.companyId;
    if (!companyId) return;

    const supabase = getBrowserSupabase();
    let refreshTimeout: ReturnType<typeof setTimeout> | undefined;
    const channel = supabase
      .channel(`dashboard-realtime-${companyId}`)
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "financial_summaries",
          filter: `company_id=eq.${companyId}`,
        },
        () => {
          if (refreshTimeout) clearTimeout(refreshTimeout);
          refreshTimeout = setTimeout(() => {
            void refreshFromRealtime();
          }, 1500);
        },
      )
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "vouchers",
          filter: `company_id=eq.${companyId}`,
        },
        () => {
          if (refreshTimeout) clearTimeout(refreshTimeout);
          refreshTimeout = setTimeout(() => {
            void refreshFromRealtime();
          }, 1500);
        },
      )
      .subscribe((status, subscriptionError) => {
        if (
          status === "SUBSCRIBED" ||
          status === "TIMED_OUT" ||
          status === "CHANNEL_ERROR"
        ) {
          setRealtimeStatus(status);
        }
        if (status === "CHANNEL_ERROR" || status === "TIMED_OUT") {
          const message =
            subscriptionError?.message ??
            "Supabase Realtime could not connect. Dashboard data will remain available but may not update automatically.";
          setRealtimeError(message);
        }
      });

    return () => {
      if (refreshTimeout) clearTimeout(refreshTimeout);
      void supabase.removeChannel(channel);
    };
  }, [dashboard?.companyId, refreshFromRealtime]);

  return (
    <AuthGuard allow="company">
      <div className="min-h-screen bg-white dark:bg-transparent">
        <AppHeader
          title="Financial Overview"
          subtitle="Read-only financial reporting"
          identityName={dashboard?.companyName ?? dashboard?.profileName ?? undefined}
          identityLabel="Client company"
          roleLabel="Client"
          navItems={[
            { label: "Overview", href: "/dashboard" },
            { label: "GST Reports", href: "/dashboard/gst" },
          ]}
          statusControl={
            <div className="flex items-center gap-2">
              <NetworkStatusPill
                lastSyncedAt={
                  latestSummary?.last_synced_at ??
                  latestSummary?.updated_at ??
                  null
                }
                voucherCount={dashboard?.vouchers.length ?? 0}
                realtimeStatus={realtimeStatus}
                fetchLatencyMs={fetchLatencyMs}
                syncing={loading}
              />
              <IntegrityBadge runs={syncRuns} />
            </div>
          }
        />
        <motion.main
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: "spring", stiffness: 350, damping: 25 }}
          className="mx-auto max-w-6xl space-y-8 px-4 py-6 transform-gpu will-change-transform sm:px-6 lg:px-8"
        >
          <DateFilter onChange={handleDateRangeChange} />
          {loading ? (
            <DelayedSkeleton loading={loading}>
              <DashboardContentSkeleton />
            </DelayedSkeleton>
          ) : error ? (
            <NetworkErrorState
              explanation={
                "The financial data could not be loaded. Your connection may be slow or temporarily unavailable."
              }
              onRetry={() => {
                  setError("");
                  setLoading(true);
                  setReloadVersion((version) => version + 1);
              }}
            />
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  Showing {dateRange.startDate} through {dateRange.endDate}
                </p>
                <ExportButtons
                  reportTitle="Recent vouchers"
                  filename="finora-vouchers"
                  rows={voucherExportRows}
                />
              </div>
              {latest ? (
                <div className="grid grid-cols-1 gap-4 md:gap-6 sm:grid-cols-2 lg:grid-cols-4">
                  {metricCards.map((stat, index) => (
                    <MetricCard
                      key={stat.label}
                      label={stat.label}
                      value={stat.value}
                      delay={index * 0.04}
                    />
                  ))}
                </div>
              ) : null}
              {dashboard?.vouchers.length ? (
                <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {[
                    ["Working capital", financialAnalytics.workingCapital],
                    ["Cash-flow velocity", financialAnalytics.cashFlowVelocity],
                    ["Net inflow", financialAnalytics.netInflow],
                    ["Net outflow", financialAnalytics.netOutflow],
                  ].map(([label, value]) => (
                    <article
                      key={String(label)}
                      className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 dark:border-white/[0.08] dark:bg-[#111722]"
                    >
                      <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                        {label}
                      </p>
                      <p className="mt-2 font-mono text-xl font-semibold tabular-nums text-slate-900 dark:text-[#F8F4E8]">
                        {new Intl.NumberFormat("en-IN", {
                          style: "currency",
                          currency: "INR",
                          maximumFractionDigits: 0,
                        }).format(Number(value))}
                      </p>
                    </article>
                  ))}
                  {financialAnalytics.trends.map((trend) => (
                    <p
                      key={trend.days}
                      className="rounded-lg border border-finora-gold/15 px-3 py-2 text-xs text-slate-500 dark:text-slate-400"
                    >
                      {trend.days}-day net: {trend.netCashFlow.toLocaleString("en-IN")}
                    </p>
                  ))}
                </section>
              ) : null}

              {forecast ? (
                <section className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 shadow-sm dark:border-finora-gold/20 dark:bg-finora-surface/70 sm:p-6">
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold text-slate-900 dark:text-[#F8F4E8]">
                        30 / 60 / 90-Day Cash &amp; Tax Forecast
                      </h2>
                      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                        Deterministic Holt trend with 10% confidence bands
                      </p>
                    </div>
                    <p className="rounded-full border border-finora-gold/25 bg-finora-gold/10 px-3 py-1 text-xs font-medium text-finora-gold-dark dark:text-finora-gold">
                      GST reserve {new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(forecast.gstNetLiabilityReserve.expected)}
                    </p>
                  </div>
                  <div className="mt-4 h-72">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={[
                        { period: "30 days", Revenue: forecast.revenue[30].expected, Expenses: forecast.expenses[30].expected, Net: forecast.netCashRunway[30].expected },
                        { period: "60 days", Revenue: forecast.revenue[60].expected, Expenses: forecast.expenses[60].expected, Net: forecast.netCashRunway[60].expected },
                        { period: "90 days", Revenue: forecast.revenue[90].expected, Expenses: forecast.expenses[90].expected, Net: forecast.netCashRunway[90].expected },
                      ]}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                        <XAxis dataKey="period" tick={{ fill: "var(--foreground)", fontSize: 12 }} />
                        <YAxis tick={{ fill: "var(--foreground)", fontSize: 12 }} />
                        <Tooltip />
                        <Line type="monotone" dataKey="Revenue" stroke="#E5C365" strokeDasharray="6 4" strokeWidth={2} dot={false} />
                        <Line type="monotone" dataKey="Expenses" stroke="#9E7C28" strokeDasharray="6 4" strokeWidth={2} dot={false} />
                        <Line type="monotone" dataKey="Net" stroke="#10B981" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </section>
              ) : null}
              {lastSyncedAt ? (
                <p className="text-right text-xs text-slate-500 dark:text-slate-400">
                  Last synced{" "}
                  {new Intl.DateTimeFormat("en-IN", {
                    dateStyle: "medium",
                    timeStyle: "short",
                  }).format(new Date(lastSyncedAt))}
                </p>
              ) : null}
              {dashboard?.summaryWarning ? (
                <p
                  role="status"
                  className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
                >
                  Monthly summary data is unavailable: {dashboard.summaryWarning}
                </p>
              ) : null}
              {dashboard?.voucherWarning ? (
                <p
                  role="status"
                  className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
                >
                  Recent voucher data is unavailable: {dashboard.voucherWarning}
                </p>
              ) : null}
              {realtimeError ? (
                <p
                  role="status"
                  className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
                >
                  Live updates are unavailable: {realtimeError}
                </p>
              ) : null}

              {chartData.length > 0 || dashboard?.vouchers.length ? (
                <>
                  <FinancialVisualizations
                    vouchers={dashboard?.vouchers ?? []}
                    monthlyData={monthlyFinancialData}
                  />
                  {chartData.length ? (
                    <>
                      <section className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 shadow-sm transition-all duration-300 hover:border-finora-gold/50 hover:shadow-gold-glow dark:border-finora-gold/20 dark:bg-finora-surface/70 dark:backdrop-blur-lg sm:p-6">
                        <h2 className="mb-4 text-lg font-semibold text-slate-900 dark:text-[#F8F4E8]">
                          Net Profit Trend
                        </h2>
                        <NetProfitAreaChart data={chartData} />
                      </section>

                      <section className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 shadow-sm transition-all duration-300 hover:border-finora-gold/50 hover:shadow-gold-glow dark:border-finora-gold/20 dark:bg-finora-surface/70 dark:backdrop-blur-lg sm:p-6">
                        <h2 className="mb-4 text-lg font-semibold text-slate-900 dark:text-[#F8F4E8]">
                          GST Summary
                        </h2>
                        <GstSummaryBarChart data={chartData} />
                      </section>
                    </>
                  ) : null}
                </>
              ) : null}

              {dashboard?.vouchers.length ? (
                <VoucherTable vouchers={dashboard.vouchers} />
              ) : null}

              {chartData.length === 0 && !dashboard?.vouchers.length ? (
                <section className="rounded-xl border border-slate-200 bg-[#F8FAFC] shadow-sm dark:border-[#334155] dark:bg-[#1E293B]">
                  <EmptyStateGraphic
                    title="No Tally Sync Data Available Yet"
                    description="Your accountant has not run the Tally sync script for this company."
                  />
                </section>
              ) : null}

              {chartData.length === 0 && dashboard?.vouchers.length ? (
                <section className="rounded-xl border border-slate-200 bg-[#F8FAFC] shadow-sm dark:border-[#334155] dark:bg-[#1E293B]">
                  <EmptyStateGraphic
                    title="Monthly summaries are not available"
                    description="Voucher data is available, but monthly metrics have not been synchronized yet."
                  />
                </section>
              ) : null}
            </>
          )}
        </motion.main>
      </div>
    </AuthGuard>
  );
}
