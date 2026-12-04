/**
 * Worker RPC endpoint for expensive voucher analytics.
 * Requests carry a monotonically assigned ID and operation; each response
 * returns the same ID with a serializable result.
 */
import { calculateFinancialMetrics, type FinancialVoucher } from "../lib/analytics/financialEngine";
import { calculateForecast, type ForecastVoucher } from "../lib/analytics/forecasting";

type WorkerRequest =
  | { id: number; operation: "analytics"; vouchers: FinancialVoucher[] }
  | { id: number; operation: "forecast"; vouchers: ForecastVoucher[] };

self.onmessage = (event: MessageEvent<WorkerRequest>) => {
  const request = event.data;
  if (request.operation === "analytics") {
    self.postMessage({ id: request.id, result: calculateFinancialMetrics(request.vouchers) });
    return;
  }
  self.postMessage({ id: request.id, result: calculateForecast(request.vouchers) });
};
