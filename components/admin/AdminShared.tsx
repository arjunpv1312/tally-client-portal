import type { ReactNode } from "react";

export function AdminDataTable({
  title,
  count,
  headers,
  emptyText,
  mobileContent,
  children,
}: {
  title: string;
  count: number;
  headers: string[];
  emptyText: string;
  mobileContent: ReactNode;
  children: ReactNode;
}) {
  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <h3 className="font-semibold text-slate-900 dark:text-white">{title}</h3>
        <span className="text-xs text-slate-500 dark:text-slate-400">
          {count} {count === 1 ? "record" : "records"}
        </span>
      </div>
      <div className="hidden w-full overflow-x-auto scrollbar-thin scrollbar-thumb-amber-500/20 rounded-xl border border-slate-200 bg-[#F8FAFC] shadow-sm dark:border-[#334155] dark:bg-[#1E293B] sm:block">
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm dark:divide-[#334155]">
          <thead className="bg-slate-50 dark:bg-[#1E293B]">
            <tr>
              {headers.map((header, index) => (
                <th
                  key={`${header}-${index}`}
                  scope="col"
                  className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400"
                >
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-[#F8FAFC] dark:divide-[#334155] dark:bg-[#1E293B]">
            {count === 0 ? (
              <tr>
                <td
                  colSpan={headers.length}
                  className="px-4 py-10 text-center text-sm text-slate-500 dark:text-slate-400"
                >
                  {emptyText}
                </td>
              </tr>
            ) : (
              children
            )}
          </tbody>
        </table>
      </div>
      <div className="space-y-3 sm:hidden">
        {count > 0 ? (
          mobileContent
        ) : (
          <p className="rounded-xl border border-slate-200 bg-[#F8FAFC] px-4 py-8 text-center text-sm text-slate-500 dark:border-indigo-accent/15 dark:bg-slate-surface/70 dark:text-slate-400">
            {emptyText}
          </p>
        )}
      </div>
    </section>
  );
}

export function DirectoryError({ message }: { message?: string }) {
  if (!message) return null;

  return (
    <div
      role="alert"
      className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
    >
      Admin data warning: {message}
    </div>
  );
}

export function TaskBadges({
  completed,
  pending,
}: {
  completed: string[];
  pending: string[];
}) {
  const items = [
    ...completed.map((task) => ({ task, status: "done" })),
    ...pending.map((task) => ({ task, status: "pending" })),
  ];
  return items.length ? (
    <div className="flex max-w-sm flex-wrap gap-1.5">
      {items.map(({ task, status }, index) => (
        <span
          key={`${status}-${task}-${index}`}
          title={task}
          className={`max-w-40 truncate rounded-full px-2 py-1 text-[11px] ${
            status === "done"
              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300"
              : "bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300"
          }`}
        >
          {task}
        </span>
      ))}
    </div>
  ) : (
    <span className="text-xs text-slate-400">None</span>
  );
}
