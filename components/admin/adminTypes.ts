import { getBrowserSupabase } from "@/lib/supabase";
import type { UserRole } from "@/types";

export type Company = {
  id: string;
  name: string;
  gstin: string | null;
  email: string | null;
  phone: string | null;
  created_at: string | null;
};

export type Assignment = {
  id: string;
  employee_id: string;
  company_id: string;
  created_at: null;
  entry_status: string;
};

export type EmployeeWorkLog = {
  id: string;
  user_id: string;
  company_id: string;
  login_time: string;
  logout_time: string | null;
  total_hours: number | string | null;
  completed_tasks: string[] | string | null;
  pending_work: string[] | string | null;
  pending_tasks?: string[] | string | null;
};

export type AdminTab = "companies" | "users" | "assignments" | "employee-activity";
export type DirectoryErrors = Partial<Record<AdminTab, string>>;

export const adminInputClassName =
  "w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/15 dark:border-[#334155] dark:bg-[#0F172A]/60 dark:text-slate-100 dark:placeholder:text-slate-500";
export const adminLabelClassName =
  "mb-1.5 block text-sm font-medium text-slate-700 dark:text-slate-300";
export const adminButtonClassName =
  "inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:bg-blue-700 hover:shadow-lg active:scale-95 disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:translate-y-0 disabled:hover:shadow-sm dark:bg-[#60A5FA] dark:text-slate-950 dark:hover:bg-blue-300";
export const adminRowActionClassName =
  "inline-flex min-h-12 items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-rose-700 transition-all duration-200 hover:-translate-y-0.5 hover:bg-rose-50 hover:shadow-sm active:scale-95 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-y-0 dark:text-rose-300 dark:hover:bg-rose-950/40";

export async function callAdminApi(
  pathname: string,
  payload: Record<string, unknown>,
): Promise<void> {
  const { data, error } = await getBrowserSupabase().auth.getSession();
  if (error) throw new Error(error.message);
  const accessToken = data.session?.access_token;
  if (!accessToken) {
    throw new Error("Your admin session has expired. Sign in again.");
  }

  const response = await fetch(pathname, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(payload),
  });
  const result = (await response.json()) as {
    success?: boolean;
    error?: string;
  };
  if (!response.ok || !result.success) {
    throw new Error(result.error ?? "The admin action could not be completed.");
  }
}

export function formatAdminDate(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(
    date,
  );
}

export function formatAdminDateTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function parseTaskList(
  value: string[] | string | null | undefined,
): string[] {
  if (Array.isArray(value)) return value;
  return value ? [value] : [];
}

export function roleLabel(role: UserRole) {
  return role === "company"
    ? "Client"
    : role === "employee"
      ? "Employee"
      : "Admin";
}
