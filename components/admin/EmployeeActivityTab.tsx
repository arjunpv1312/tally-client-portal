"use client";

import {
  AdminDataTable,
  DirectoryError,
  TaskBadges,
} from "@/components/admin/AdminShared";
import {
  formatAdminDateTime,
  parseTaskList,
  type Company,
  type EmployeeWorkLog,
} from "@/components/admin/adminTypes";
import type { Profile } from "@/types";

type EmployeeActivityTabProps = {
  workLogs: EmployeeWorkLog[];
  profiles: Profile[];
  companies: Company[];
  directoryError?: string;
};

export function EmployeeActivityTab({
  workLogs,
  profiles,
  companies,
  directoryError,
}: EmployeeActivityTabProps) {
  return (
    <div className="space-y-4">
      <DirectoryError message={directoryError} />
      <AdminDataTable
        title="Employee activity (latest 250 sessions)"
        count={workLogs.length}
        headers={[
          "Employee",
          "Company",
          "Login",
          "Logout",
          "Hours",
          "Completed tasks",
          "Pending work",
        ]}
        emptyText="No employee work sessions have been recorded."
        mobileContent={workLogs.map((log) => (
          <article
            key={log.id}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-900"
          >
            <p className="font-semibold">
              {profiles.find((profile) => profile.id === log.user_id)?.full_name ??
                profiles.find((profile) => profile.id === log.user_id)?.email ??
                "Unknown employee"}
            </p>
            <p className="text-sm text-slate-500">
              {companies.find((company) => company.id === log.company_id)?.name ??
                "Unknown company"}
            </p>
            <p className="mt-2 text-xs">
              {formatAdminDateTime(log.login_time)} →{" "}
              {log.logout_time ? formatAdminDateTime(log.logout_time) : "Active"}
              {" · "}
              {log.total_hours == null ? "—" : `${log.total_hours} h`}
            </p>
            <TaskBadges
              completed={parseTaskList(log.completed_tasks || "")}
              pending={parseTaskList(log.pending_work || log.pending_tasks || "")}
            />
          </article>
        ))}
      >
        {workLogs.map((log) => {
          const employee = profiles.find(
            (profile) => profile.id === log.user_id,
          );
          const company = companies.find(
            (item) => item.id === log.company_id,
          );
          return (
            <tr
              key={log.id}
              className="align-top transition-colors hover:bg-blue-50/60 dark:hover:bg-[#0F172A]/40"
            >
              <td className="px-4 py-3">
                <p className="font-medium text-slate-900 dark:text-slate-100">
                  {employee?.full_name ?? "Unknown employee"}
                </p>
                <p className="text-xs text-slate-500">
                  {employee?.email ?? "—"}
                </p>
              </td>
              <td className="px-4 py-3">
                {company?.name ?? "Unknown company"}
              </td>
              <td className="px-4 py-3 whitespace-nowrap">
                {formatAdminDateTime(log.login_time)}
              </td>
              <td className="px-4 py-3 whitespace-nowrap">
                {log.logout_time ? formatAdminDateTime(log.logout_time) : "Active"}
              </td>
              <td className="px-4 py-3">
                {log.total_hours == null ? "—" : `${log.total_hours} h`}
              </td>
              <td className="px-4 py-3">
                <TaskBadges
                  completed={parseTaskList(log.completed_tasks || "")}
                  pending={[]}
                />
              </td>
              <td className="px-4 py-3">
                <TaskBadges
                  completed={[]}
                  pending={parseTaskList(log.pending_work || log.pending_tasks || "")}
                />
              </td>
            </tr>
          );
        })}
      </AdminDataTable>
    </div>
  );
}
