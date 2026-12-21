export const SITE_NAME =
  process.env.NEXT_PUBLIC_APP_NAME?.trim() || "TallySync Portal";

export const SITE_SHORT_NAME =
  process.env.NEXT_PUBLIC_APP_SHORT_NAME?.trim() || "TallySync";

export const SITE_DESCRIPTION =
  "Open-source TallyPrime reporting, accounting, and local-first analytics.";

export const SITE_REPO_URL =
  process.env.NEXT_PUBLIC_REPO_URL?.trim() ||
  "https://github.com/your-org/tally-sync-portal";

export const SITE_COLOR_TOKENS = {
  background: "#0F172A",
  surface: "#1E293B",
  lightSurface: "#F8FAFC",
  indigo: "#6366F1",
  emerald: "#10B981",
  border: "#334155",
} as const;
