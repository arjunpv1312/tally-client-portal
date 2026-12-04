"use client";

import { motion, AnimatePresence } from "framer-motion";
import { ShieldCheck } from "lucide-react";
import { useState } from "react";

type SyncRun = {
  id?: string;
  payload_hash?: string | null;
  previous_hash?: string | null;
  vouchers_processed?: number;
  duration_ms?: number;
  started_at?: string;
};

export function IntegrityBadge({ runs = [] }: { runs?: SyncRun[] }) {
  const [open, setOpen] = useState(false);
  const orderedRuns = [...runs].sort((left, right) =>
    String(right.started_at ?? "").localeCompare(String(left.started_at ?? "")),
  );
  const latest = orderedRuns[0];
  const preceding = orderedRuns[1];
  const hash = latest?.payload_hash?.trim();
  const prefix = hash ? `0x${hash.slice(0, 4)}...${hash.slice(-4)}` : "Awaiting batch";
  const speed = latest?.duration_ms
    ? Math.round(((latest.vouchers_processed ?? 0) * 1000) / latest.duration_ms)
    : 0;
  const chainVerified = Boolean(
    latest?.payload_hash &&
      (latest.previous_hash === "GENESIS" ||
        (preceding?.payload_hash &&
          latest.previous_hash === preceding.payload_hash)),
  );

  return (
    <>
      <motion.button
        type="button"
        onClick={() => setOpen(true)}
        whileTap={{ scale: 0.97 }}
        className="inline-flex min-h-9 items-center gap-2 rounded-full border border-emerald-300/60 bg-emerald-50 px-3 text-xs font-medium text-emerald-800 dark:border-emerald-400/20 dark:bg-emerald-400/10 dark:text-emerald-300"
        aria-label="Inspect cryptographic ledger verification"
      >
        <ShieldCheck className="h-3.5 w-3.5" />
        <span>
          {chainVerified
            ? "Ledger Verified • SHA-256"
            : "Ledger Check • SHA-256"}
        </span>
        <span className="hidden font-mono xl:inline">{prefix}</span>
      </motion.button>
      <AnimatePresence>
        {open ? (
          <>
            <motion.button
              type="button"
              aria-label="Close ledger verification"
              onClick={() => setOpen(false)}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="fixed inset-0 z-40 bg-slate-950/40"
            />
            <motion.aside
              initial={{ x: "100%", opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: "100%", opacity: 0 }}
              transition={{ type: "spring", stiffness: 380, damping: 32 }}
              className="fixed inset-y-0 right-0 z-50 w-[min(92vw,28rem)] border-l border-finora-gold/20 bg-white p-5 shadow-2xl dark:bg-[#111722]"
            >
              <button type="button" onClick={() => setOpen(false)} className="float-right rounded-lg border px-3 py-2 text-sm">Close</button>
              <h2 className="text-lg font-semibold">Ledger Verification</h2>
              <p className="mt-3 text-sm text-slate-500">
                {chainVerified
                  ? "The latest SHA-256 chain link matches the preceding sync run."
                  : "The latest SHA-256 chain link could not be verified. Check the sync history and database migration."}
              </p>
              <dl className="mt-5 space-y-3 text-sm">
                <div><dt className="text-slate-500">Latest batch</dt><dd className="mt-1 break-all font-mono">{hash ?? "No signed run"}</dd></div>
                <div><dt className="text-slate-500">Previous link</dt><dd className="mt-1 break-all font-mono">{latest?.previous_hash ?? "GENESIS"}</dd></div>
                <div><dt className="text-slate-500">Batch speed</dt><dd className="mt-1 font-mono">{speed} vouchers/sec</dd></div>
              </dl>
            </motion.aside>
          </>
        ) : null}
      </AnimatePresence>
    </>
  );
}
