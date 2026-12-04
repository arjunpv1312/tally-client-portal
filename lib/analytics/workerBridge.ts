/**
 * Promise-based RPC bridge to analytics.worker with a direct calculation
 * fallback in SSR and environments where Web Workers are unavailable.
 */
import { calculateFinancialMetrics, type FinancialVoucher, type FinancialEngineResult } from "./financialEngine";
import { calculateForecast, type ForecastVoucher, type CashForecast } from "./forecasting";

let nextId = 1;
const pending = new Map<number, { resolve: (value: unknown) => void; reject: (error: Error) => void }>();
let worker: Worker | null = null;

function getWorker(): Worker | null {
  if (typeof window === "undefined" || typeof Worker === "undefined") return null;
  if (!worker) {
    worker = new Worker(new URL("../../workers/analytics.worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (event: MessageEvent<{ id: number; result: unknown }>) => {
      const job = pending.get(event.data.id);
      if (!job) return;
      pending.delete(event.data.id);
      job.resolve(event.data.result);
    };
    worker.onerror = (event) => {
      for (const job of pending.values()) job.reject(new Error(event.message || "Analytics worker failed"));
      pending.clear();
    };
  }
  return worker;
}

function request<T>(operation: "analytics" | "forecast", vouchers: unknown[]): Promise<T> {
  const activeWorker = getWorker();
  if (!activeWorker) {
    return Promise.resolve(
      (operation === "analytics"
        ? calculateFinancialMetrics(vouchers as FinancialVoucher[])
        : calculateForecast(vouchers as ForecastVoucher[])) as T,
    );
  }
  return new Promise<T>((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve: (value) => resolve(value as T), reject });
    activeWorker.postMessage({ id, operation, vouchers });
  });
}

export function computeFinancialAnalyticsWorker(
  vouchers: FinancialVoucher[],
): Promise<FinancialEngineResult> {
  return request<FinancialEngineResult>("analytics", vouchers);
}

export function computeForecastWorker(
  vouchers: ForecastVoucher[],
): Promise<CashForecast> {
  return request<CashForecast>("forecast", vouchers);
}
