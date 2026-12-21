"use client";

import type { FormEvent } from "react";
import { Copy, Eye, Loader2, Plus, Trash2 } from "lucide-react";
import { AdminDataTable, DirectoryError } from "@/components/admin/AdminShared";
import {
  adminButtonClassName,
  adminInputClassName,
  adminLabelClassName,
  formatAdminDate,
  type Company,
} from "@/components/admin/adminTypes";

type CompaniesTabProps = {
  companies: Company[];
  directoryError?: string;
  busy: boolean;
  pendingAction: string | null;
  onCreateCompany: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  onDeleteCompany: (company: Company) => Promise<void>;
  onCopyCompanyId: (companyId: string) => Promise<void>;
  onInspectCompany: (company: Company) => void;
};

export function CompaniesTab({
  companies,
  directoryError,
  busy,
  pendingAction,
  onCreateCompany,
  onDeleteCompany,
  onCopyCompanyId,
  onInspectCompany,
}: CompaniesTabProps) {
  return (
    <div className="space-y-7">
      <DirectoryError message={directoryError} />
      <div>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
          Create a company
        </h2>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Add a client organization to the reporting workspace.
        </p>
        <form
          onSubmit={onCreateCompany}
          className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
        >
          <label>
            <span className={adminLabelClassName}>Company name</span>
            <input
              className={adminInputClassName}
              name="name"
              required
              maxLength={160}
              placeholder="Acme Traders"
            />
          </label>
          <label>
            <span className={adminLabelClassName}>GSTIN</span>
            <input
              className={adminInputClassName}
              name="gstin"
              maxLength={15}
              placeholder="29ABCDE1234F1Z5"
            />
          </label>
          <label>
            <span className={adminLabelClassName}>Email</span>
            <input
              className={adminInputClassName}
              name="email"
              type="email"
              placeholder="accounts@example.com"
            />
          </label>
          <label>
            <span className={adminLabelClassName}>Phone</span>
            <input
              className={adminInputClassName}
              name="phone"
              type="tel"
              placeholder="+91 98765 43210"
            />
          </label>
          <div className="sm:col-span-2 lg:col-span-4">
            <button className={adminButtonClassName} disabled={busy}>
              {pendingAction === "company" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Plus className="h-4 w-4" />
              )}
              {pendingAction === "company" ? "Creating Company..." : "Add company"}
            </button>
          </div>
        </form>
      </div>
      <AdminDataTable
        title="Company directory"
        count={companies.length}
        headers={["Company", "Company ID", "GSTIN", "Contact", "Created", "Actions"]}
        emptyText="No companies have been added yet."
        mobileContent={companies.map((company) => {
          const deleting = pendingAction === `company-delete-${company.id}`;
          return (
            <article
              key={company.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-blue-500/40 hover:shadow-lg active:translate-y-0 dark:border-indigo-accent/15 dark:bg-slate-dark/50"
            >
              <button
                type="button"
                onClick={() => onInspectCompany(company)}
                className="mb-3 inline-flex min-h-10 w-full items-center justify-center gap-2 rounded-lg border border-blue-200 px-3 text-xs font-semibold text-blue-700 transition hover:bg-blue-50 dark:border-blue-900 dark:text-blue-300 dark:hover:bg-blue-950/40"
              >
                <Eye className="h-3.5 w-3.5" />
                Inspect Dashboard
              </button>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3 dark:border-indigo-accent/10">
                <span
                  title={company.id}
                  className="rounded-md bg-slate-100 px-2 py-1 font-mono text-xs text-slate-700 dark:bg-slate-800 dark:text-slate-200"
                >
                  {company.id.slice(0, 8)}...
                </span>
                <button
                  type="button"
                  title="Paste this Company ID into your local tally_sync.py or .env file to sync data."
                  aria-label={`Copy ID for Tally Sync for ${company.name}`}
                  onClick={() => void onCopyCompanyId(company.id)}
                  className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-700 transition hover:border-blue-500/40 hover:bg-blue-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                >
                  <Copy className="h-3.5 w-3.5" />
                  Copy ID for Tally Sync
                </button>
              </div>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h4 className="truncate font-semibold text-slate-900 dark:text-slate-100">
                    {company.name}
                  </h4>
                  <p className="mt-1 break-all text-sm text-slate-600 dark:text-slate-300">
                    {company.email || "No email"}
                  </p>
                  {company.phone ? (
                    <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
                      {company.phone}
                    </p>
                  ) : null}
                </div>
                <button
                  type="button"
                  aria-label={`Delete ${company.name}`}
                  disabled={busy}
                  onClick={() => void onDeleteCompany(company)}
                  className="inline-flex min-h-12 min-w-12 shrink-0 items-center justify-center rounded-xl text-slate-500 transition hover:bg-rose-50 hover:text-rose-600 active:scale-95 disabled:opacity-50 dark:hover:bg-rose-950/40 dark:hover:text-rose-300"
                >
                  {deleting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Trash2 className="h-4 w-4" />
                  )}
                </button>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-3 border-t border-slate-100 pt-3 text-sm dark:border-indigo-accent/10">
                <div>
                  <dt className="text-xs text-slate-500 dark:text-slate-400">GSTIN</dt>
                  <dd className="mt-0.5 break-all text-slate-800 dark:text-slate-200">
                    {company.gstin || "â€”"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500 dark:text-slate-400">Created</dt>
                  <dd className="mt-0.5 text-slate-800 dark:text-slate-200">
                    {formatAdminDate(company.created_at)}
                  </dd>
                </div>
              </dl>
            </article>
          );
        })}
      >
        {companies.map((company) => {
          const deleting = pendingAction === `company-delete-${company.id}`;
          return (
            <tr
              key={company.id}
              className="transition-colors hover:bg-blue-50/60 dark:hover:bg-[#0F172A]/40"
            >
              <td className="px-4 py-3 font-medium text-slate-900 dark:text-slate-100">
                {company.name}
              </td>
              <td className="px-4 py-3">
                <div className="flex min-w-56 items-center gap-2">
                  <span
                    title={company.id}
                    className="rounded-md bg-slate-100 px-2 py-1 font-mono text-xs text-slate-700 dark:bg-slate-800 dark:text-slate-200"
                  >
                    {company.id.slice(0, 8)}...
                  </span>
                  <button
                    type="button"
                    title="Paste this Company ID into your local tally_sync.py or .env file to sync data."
                    aria-label={`Copy ID for Tally Sync for ${company.name}`}
                    onClick={() => void onCopyCompanyId(company.id)}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-700 transition hover:border-blue-500/40 hover:bg-blue-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                  >
                    <Copy className="h-3.5 w-3.5" />
                    Copy ID
                  </button>
                </div>
              </td>
              <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                {company.gstin || "â€”"}
              </td>
              <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                <span className="block">{company.email || "â€”"}</span>
                {company.phone && (
                  <span className="text-xs text-slate-400">{company.phone}</span>
                )}
              </td>
              <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                {formatAdminDate(company.created_at)}
              </td>
              <td className="px-4 py-3 text-right">
                <div className="flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => onInspectCompany(company)}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-blue-200 px-2.5 text-xs font-semibold text-blue-700 transition hover:bg-blue-50 dark:border-blue-900 dark:text-blue-300 dark:hover:bg-blue-950/40"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Inspect Dashboard
                  </button>
                  <button
                    type="button"
                    title={`Delete ${company.name}`}
                    aria-label={`Delete ${company.name}`}
                    disabled={busy}
                    onClick={() => void onDeleteCompany(company)}
                    className="rounded-lg p-2 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50 dark:hover:bg-rose-950/40 dark:hover:text-rose-300"
                  >
                    {deleting ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Trash2 className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </td>
            </tr>
          );
        })}
      </AdminDataTable>
    </div>
  );
}
