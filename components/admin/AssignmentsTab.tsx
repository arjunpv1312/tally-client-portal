"use client";

import type { FormEvent } from "react";
import { Loader2, Plus, Trash2, UserRoundX } from "lucide-react";
import { AdminDataTable, DirectoryError } from "@/components/admin/AdminShared";
import {
  adminButtonClassName,
  adminInputClassName,
  adminLabelClassName,
  adminRowActionClassName,
  type Assignment,
  type Company,
} from "@/components/admin/adminTypes";
import type { Profile } from "@/types";

type AssignmentsTabProps = {
  assignments: Assignment[];
  employees: Profile[];
  profiles: Profile[];
  companies: Company[];
  directoryError?: string;
  assignmentWarning?: string;
  busy: boolean;
  pendingAction: string | null;
  onCreateAssignment: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  onRemoveAssignment: (assignment: Assignment) => Promise<void>;
  onDeleteUser: (profile: Profile) => Promise<void>;
};

function AssignmentActions({
  assignment,
  employee,
  busy,
  pendingAction,
  onRemoveAssignment,
  onDeleteUser,
}: {
  assignment: Assignment;
  employee?: Profile;
  busy: boolean;
  pendingAction: string | null;
  onRemoveAssignment: (assignment: Assignment) => Promise<void>;
  onDeleteUser: (profile: Profile) => Promise<void>;
}) {
  const revoking = pendingAction === `assignment-revoke-${assignment.id}`;
  const deleting = employee ? pendingAction === `user-delete-${employee.id}` : false;

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={() => void onRemoveAssignment(assignment)}
        className={adminRowActionClassName}
      >
        {revoking ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <UserRoundX className="h-3.5 w-3.5" />
        )}
        {revoking ? "Revoking Access..." : "Revoke"}
      </button>
      {employee ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => void onDeleteUser(employee)}
          className={adminRowActionClassName}
        >
          {deleting ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Trash2 className="h-3.5 w-3.5" />
          )}
          {deleting ? "Deleting Account..." : "Delete account"}
        </button>
      ) : null}
    </>
  );
}

export function AssignmentsTab({
  assignments,
  employees,
  profiles,
  companies,
  directoryError,
  assignmentWarning,
  busy,
  pendingAction,
  onCreateAssignment,
  onRemoveAssignment,
  onDeleteUser,
}: AssignmentsTabProps) {
  return (
    <div className="space-y-7">
      <DirectoryError message={directoryError} />
      <DirectoryError message={assignmentWarning} />
      <div>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
          Assign an employee
        </h2>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Connect an accountant with a client company they maintain.
        </p>
        <form
          onSubmit={onCreateAssignment}
          className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
        >
          <label>
            <span className={adminLabelClassName}>Employee</span>
            <select
              className={adminInputClassName}
              name="employee_id"
              required
              defaultValue=""
            >
              <option value="" disabled>
                Select an employee
              </option>
              {employees.map((employee) => (
                <option key={employee.id} value={employee.id}>
                  {employee.full_name || employee.email}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className={adminLabelClassName}>Company</span>
            <select
              className={adminInputClassName}
              name="company_id"
              required
              defaultValue=""
            >
              <option value="" disabled>
                Select a company
              </option>
              {companies.map((company) => (
                <option key={company.id} value={company.id}>
                  {company.name}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-end">
            <button
              className={adminButtonClassName}
              disabled={busy || employees.length === 0 || companies.length === 0}
            >
              {pendingAction === "assignment" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Plus className="h-4 w-4" />
              )}
              {pendingAction === "assignment"
                ? "Creating Assignment..."
                : "Create assignment"}
            </button>
          </div>
        </form>
      </div>
      <AdminDataTable
        title="Current assignments"
        count={assignments.length}
        headers={["Employee", "Company", "Entry status", "Actions"]}
        emptyText="No employee-company assignments yet."
        mobileContent={assignments.map((assignment) => {
          const employee = profiles.find(
            (profile) => profile.id === assignment.employee_id,
          );
          const company = companies.find(
            (item) => item.id === assignment.company_id,
          );
          return (
            <article
              key={assignment.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-blue-500/40 hover:shadow-lg active:translate-y-0 dark:border-indigo-accent/15 dark:bg-slate-dark/50"
            >
              <div className="space-y-2">
                <div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Employee
                  </p>
                  <p className="font-medium text-slate-900 dark:text-slate-100">
                    {employee?.full_name || employee?.email || "Unknown employee"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Company
                  </p>
                  <p className="text-sm text-slate-700 dark:text-slate-300">
                    {company?.name || "Unknown company"}
                  </p>
                </div>
                <span className="inline-flex rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium capitalize text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">
                  {assignment.entry_status.replace("_", " ")}
                </span>
              </div>
              <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3 dark:border-indigo-accent/10">
                <AssignmentActions
                  assignment={assignment}
                  employee={employee}
                  busy={busy}
                  pendingAction={pendingAction}
                  onRemoveAssignment={onRemoveAssignment}
                  onDeleteUser={onDeleteUser}
                />
              </div>
            </article>
          );
        })}
      >
        {assignments.map((assignment) => {
          const employee = profiles.find(
            (profile) => profile.id === assignment.employee_id,
          );
          const company = companies.find(
            (item) => item.id === assignment.company_id,
          );
          return (
            <tr
              key={assignment.id}
              className="transition-colors hover:bg-blue-50/60 dark:hover:bg-[#0F172A]/40"
            >
              <td className="px-4 py-3 font-medium text-slate-900 dark:text-slate-100">
                {employee?.full_name || employee?.email || "Unknown employee"}
              </td>
              <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                {company?.name || "Unknown company"}
              </td>
              <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium capitalize text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">
                  {assignment.entry_status.replace("_", " ")}
                </span>
              </td>
              <td className="px-4 py-3 text-right">
                <div className="flex justify-end gap-1">
                  <AssignmentActions
                    assignment={assignment}
                    employee={employee}
                    busy={busy}
                    pendingAction={pendingAction}
                    onRemoveAssignment={onRemoveAssignment}
                    onDeleteUser={onDeleteUser}
                  />
                </div>
              </td>
            </tr>
          );
        })}
      </AdminDataTable>
    </div>
  );
}
