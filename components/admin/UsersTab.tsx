"use client";

import type { FormEvent } from "react";
import { Loader2, Trash2, UserPlus, UserRoundX } from "lucide-react";
import { AdminDataTable, DirectoryError } from "@/components/admin/AdminShared";
import {
  adminButtonClassName,
  adminInputClassName,
  adminLabelClassName,
  adminRowActionClassName,
  formatAdminDate,
  roleLabel,
  type Company,
} from "@/components/admin/adminTypes";
import type { Profile, UserRole } from "@/types";

type UsersTabProps = {
  profiles: Profile[];
  companies: Company[];
  directoryError?: string;
  busy: boolean;
  pendingAction: string | null;
  newUserRole: UserRole;
  onNewUserRoleChange: (role: UserRole) => void;
  onCreateUser: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  onRevokeUserAccess: (profile: Profile) => Promise<void>;
  onDeleteUser: (profile: Profile) => Promise<void>;
};

function UserActions({
  profile,
  busy,
  pendingAction,
  onRevokeUserAccess,
  onDeleteUser,
}: {
  profile: Profile;
  busy: boolean;
  pendingAction: string | null;
  onRevokeUserAccess: (profile: Profile) => Promise<void>;
  onDeleteUser: (profile: Profile) => Promise<void>;
}) {
  const revoking = pendingAction === `access-revoke-${profile.id}`;
  const deleting = pendingAction === `user-delete-${profile.id}`;

  return (
    <>
      {profile.role !== "admin" ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => void onRevokeUserAccess(profile)}
          className={adminRowActionClassName}
        >
          {revoking ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <UserRoundX className="h-3.5 w-3.5" />
          )}
          {revoking ? "Revoking Access..." : "Revoke access"}
        </button>
      ) : null}
      <button
        type="button"
        disabled={busy}
        onClick={() => void onDeleteUser(profile)}
        className={adminRowActionClassName}
      >
        {deleting ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <Trash2 className="h-3.5 w-3.5" />
        )}
        {deleting ? "Deleting Account..." : "Delete account"}
      </button>
    </>
  );
}

export function UsersTab({
  profiles,
  companies,
  directoryError,
  busy,
  pendingAction,
  newUserRole,
  onNewUserRoleChange,
  onCreateUser,
  onRevokeUserAccess,
  onDeleteUser,
}: UsersTabProps) {
  return (
    <div className="space-y-7">
      <DirectoryError message={directoryError} />
      <div>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
          Provision an account
        </h2>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Accounts are created by an administrator and confirmed immediately.
        </p>
        <form
          onSubmit={onCreateUser}
          className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
        >
          <label>
            <span className={adminLabelClassName}>Full name</span>
            <input
              className={adminInputClassName}
              name="full_name"
              required
              maxLength={120}
              autoComplete="name"
              placeholder="Jordan Lee"
            />
          </label>
          <label>
            <span className={adminLabelClassName}>Email</span>
            <input
              className={adminInputClassName}
              name="email"
              required
              type="email"
              maxLength={254}
              autoComplete="email"
              placeholder="jordan@example.com"
            />
          </label>
          <label>
            <span className={adminLabelClassName}>Temporary password</span>
            <input
              className={adminInputClassName}
              name="password"
              required
              type="password"
              minLength={8}
              maxLength={128}
              autoComplete="new-password"
            />
          </label>
          <label>
            <span className={adminLabelClassName}>Account type</span>
            <select
              className={adminInputClassName}
              name="role"
              value={newUserRole}
              onChange={(event) => onNewUserRoleChange(event.target.value as UserRole)}
            >
              <option value="admin">Admin</option>
              <option value="employee">Employee</option>
              <option value="company">Company / Client</option>
            </select>
          </label>
          <label>
            <span className={adminLabelClassName}>
              {newUserRole === "company"
                ? "Client company"
                : newUserRole === "admin"
                  ? "Company scope"
                  : "Assign to company (optional)"}
            </span>
            <select
              className={adminInputClassName}
              name="company_id"
              defaultValue=""
              disabled={newUserRole === "admin"}
              required={newUserRole === "company"}
            >
              <option value="">
                {newUserRole === "company"
                  ? "Select a company"
                  : newUserRole === "admin"
                    ? "Not applicable for administrators"
                    : "No company assignment"}
              </option>
              {companies.map((company) => (
                <option key={company.id} value={company.id}>
                  {company.name}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-end">
            <button className={adminButtonClassName} disabled={busy}>
              {pendingAction === "account" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <UserPlus className="h-4 w-4" />
              )}
              {pendingAction === "account"
                ? "Provisioning Account..."
                : "Create account"}
            </button>
          </div>
        </form>
      </div>
      <AdminDataTable
        title="User directory"
        count={profiles.length}
        headers={["User", "Email", "Role", "Created", "Status", "Actions"]}
        emptyText="No user profiles have been created yet."
        mobileContent={profiles.map((profile) => (
          <article
            key={profile.id}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-blue-500/40 hover:shadow-lg active:translate-y-0 dark:border-indigo-accent/15 dark:bg-slate-dark/50"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-indigo-accent/25 bg-indigo-accent/10 text-sm font-semibold text-indigo-accent-dark dark:text-indigo-accent">
                  {(profile.full_name || profile.email || "?")
                    .slice(0, 1)
                    .toUpperCase()}
                </span>
                <div className="min-w-0">
                  <h4 className="truncate font-semibold text-slate-900 dark:text-slate-100">
                    {profile.full_name || "Unnamed user"}
                  </h4>
                  <p className="break-all text-sm text-slate-600 dark:text-slate-300">
                    {profile.email}
                  </p>
                </div>
              </div>
              <span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700 dark:bg-blue-950/50 dark:text-sky-300">
                {roleLabel(profile.role)}
              </span>
            </div>
            <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-3 text-xs dark:border-indigo-accent/10">
              <span className="text-slate-500 dark:text-slate-400">
                Created {formatAdminDate(profile.created_at)}
              </span>
              <span className="inline-flex items-center gap-1.5 font-medium text-emerald-700 dark:text-emerald-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                Active
              </span>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <UserActions
                profile={profile}
                busy={busy}
                pendingAction={pendingAction}
                onRevokeUserAccess={onRevokeUserAccess}
                onDeleteUser={onDeleteUser}
              />
            </div>
          </article>
        ))}
      >
        {profiles.map((profile) => (
          <tr
            key={profile.id}
            className="transition-colors hover:bg-blue-50/60 dark:hover:bg-[#0F172A]/40"
          >
            <td className="px-4 py-3 font-medium text-slate-900 dark:text-slate-100">
              {profile.full_name || "â€”"}
            </td>
            <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
              {profile.email}
            </td>
            <td className="px-4 py-3">
              <span className="rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700 dark:bg-blue-950/50 dark:text-sky-300">
                {roleLabel(profile.role)}
              </span>
            </td>
            <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
              {formatAdminDate(profile.created_at)}
            </td>
            <td className="px-4 py-3">
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                Active
              </span>
            </td>
            <td className="px-4 py-3">
              <div className="flex flex-wrap gap-1">
                <UserActions
                  profile={profile}
                  busy={busy}
                  pendingAction={pendingAction}
                  onRevokeUserAccess={onRevokeUserAccess}
                  onDeleteUser={onDeleteUser}
                />
              </div>
            </td>
          </tr>
        ))}
      </AdminDataTable>
    </div>
  );
}
