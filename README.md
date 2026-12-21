<div align="center">
  <img src="./public/logo.svg" alt="TallySync Accounting & Business Solutions" width="160">
  <h1>TallySync | Tally Client Reporting Portal</h1>
  <p>A role-based reporting workspace connecting desktop TallyPrime data to Supabase and Next.js.</p>

  <a href="https://github.com/arjunpv1312/tally-client-portal/actions/workflows/ci.yml">
    <img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/arjunpv1312/tally-client-portal/ci.yml?branch=main&style=for-the-badge&logo=github&label=CI">
  </a>
  <a href="./LICENSE">
    <img alt="Apache License 2.0" src="https://img.shields.io/badge/License-Apache_2.0-6366F1?style=for-the-badge&logo=opensourceinitiative&logoColor=0F172A">
  </a>
  <img alt="TypeScript 5" src="https://img.shields.io/badge/TypeScript-5.x-0F172A?style=for-the-badge&logo=typescript&logoColor=6366F1">
  <img alt="Next.js 16 App Router" src="https://img.shields.io/badge/Next.js-16_App_Router-0F172A?style=for-the-badge&logo=nextdotjs&logoColor=6366F1">
  <img alt="Supabase PostgreSQL and RLS" src="https://img.shields.io/badge/Supabase-PostgreSQL_%2B_RLS-0F172A?style=for-the-badge&logo=supabase&logoColor=3ECF8E">
  <img alt="Python Tally sync worker" src="https://img.shields.io/badge/Python-Tally_Sync_Worker-0F172A?style=for-the-badge&logo=python&logoColor=3776AB">
</div>

> **Demo:** No hosted demo is currently configured. Use the local setup below with a development Supabase project and synthetic data.

**Quick links:** [Architecture](#system-architecture) Â· [Security](#architecture-and-security-matrix) Â· [Quickstart](#quickstart) Â· [TallyPrime sync](#tallyprime-connection-protocol) Â· [Contributing](./CONTRIBUTING.md) Â· [Compliance notes](./COMPLIANCE.md)

## Executive overview

Tally Client Reporting Portal is a cloud reporting workspace for accounting practices and their clients. A trusted machine can read accounting data from desktop TallyPrime over its local XML/HTTP interface and send validated records to Supabase. The Next.js portal then provides a separate, role-aware experience for administrators, employees, and client companies.

The web application includes administrator-managed company and account directories, employee-to-company assignments, authentication, and a read-only financial dashboard. Supabase Row Level Security (RLS) is the database access boundary; the browser never connects directly to TallyPrime. Supabase SSR cookies and the Next.js `proxy.ts` convention provide authenticated, role-checked access to protected route paths, while RLS remains authoritative for database access.

> The portal includes a local `tally_sync.py` worker and schema for vouchers and monthly summaries. Configure the sync environment and apply the updated schema before connecting a live TallyPrime company.

### How to explain TallySync

**Simple version:** TallySync helps an accounting team move a client's TallyPrime
vouchers into a secure online dashboard. Accountants run a small sync program
on the computer with TallyPrime. Clients and employees then see only the
company information their account is allowed to access.

**Technical version:** TallyPrime exposes a local XML/HTTP endpoint. A Python
worker reads and validates Day Book vouchers, assigns the configured company
UUID, deduplicates records, and upserts vouchers and monthly totals into
Supabase PostgreSQL. Statement-level triggers refresh affected monthly
summaries; Row Level Security enforces tenant access. The Next.js App Router
application authenticates users, reads company-scoped data, listens for
filtered Realtime changes, and uses an IndexedDB snapshot. Forecast requests
run through a Web Worker; the dashboard's main financial aggregation currently
runs on the UI thread.

**What it is not:** TallySync does not replace TallyPrime or create accounting
entries. Forecasts are estimates, and dashboard figures must be reconciled to
the company's source books before statutory or tax decisions.

## System architecture

```mermaid
sequenceDiagram
    autonumber
    participant Tally as TallyPrime Desktop (Port 9000)
    participant Python as Streaming XML Worker (tally_sync.py)
    participant Supabase as Supabase REST API
    participant PG as PostgreSQL (RLS + statement triggers)
    participant Portal as Company-scoped Realtime WebSocket

    Python->>Tally: Request Day Book XML
    Tally-->>Python: Voucher stream
    Python->>Python: Parse, deduplicate, canonicalize batch
    Python->>Python: SHA-256 digest + gzip large upserts
    Python->>Supabase: Tenant-keyed voucher and summary batches
    Supabase->>PG: Apply upsert
    PG->>PG: Link sync-run hash and recalculate affected periods
    PG-->>Supabase: Persisted rows
    Supabase-->>Python: Upsert response
    PG-->>Portal: Company-filtered change event
    Portal->>Supabase: Refresh authorized company data
```

The digest and database chain make changes detectable when the stored rows are
compared. They are **tamper-evident**, not a digital signature or immutable
ledger: database administrators and service-role credentials remain privileged
and can alter records. Store and protect those credentials accordingly.

### Local-first browser data flow

```mermaid
flowchart LR
    UI[Next.js dashboard UI] --> Vault[Company-keyed IndexedDB vault]
    Vault -->|Cached snapshot read| UI
    UI --> Bridge[Promise analytics RPC bridge]
    Bridge --> Worker[analytics.worker.ts]
    Worker --> Engine[O(N) financial analytics + forecast]
    UI -->|Background request| Supabase[Supabase company-scoped query]
    Supabase -->|Company-scoped query results| UI
    UI -->|Merge snapshot| Vault
    Logout[Logout or idle timeout] -->|Purge| Vault
```

The vault is a tenant-keyed stale-while-revalidate cache. Dashboard screens
currently refresh their date-range query from Supabase; the vault's cursor field
is reserved for a future incremental query path and is not yet a server delta
sync implementation. A browser cache read is not a guaranteed sub-5 ms SLA.

The Tally listener should remain on a trusted local network and must not be
exposed directly to the public internet. The sync worker uses a service-role
key for writes; this key bypasses RLS and must be kept on the trusted sync
machine. Admin API routes also use the key server-side after verifying the
requesting administrator. Never place it in browser code or a `NEXT_PUBLIC_`
variable.

## Architecture and security matrix

| Tier | Implementation | Evidence and limits |
| --- | --- | --- |
| Authentication and roles | Supabase Auth, profiles, and role-checked Next.js routes | `proxy.ts` enforces route roles; privileged admin APIs independently verify the access token and admin profile. Route checks do not replace database authorization. |
| Tenant data access | PostgreSQL Row Level Security | [`supabase/schema.sql`](./supabase/schema.sql) enables RLS and defines user/company/employee and admin policies for the current tables. Test policies against the deployed schema and every role. |
| Tally data ingestion | Python standard-library worker using TallyPrime XML/HTTP and Supabase REST | Upserts batches of 250 records. Unique constraints cover `(company_id, tally_voucher_id)` and `(company_id, period_start)`; this provides idempotent keys for those records. |
| Database | PostgreSQL tables, foreign keys, constraints, indexes, and RLS | Current schema defines profiles, companies, assignments, employee work logs, vouchers, financial summaries, audit logging, and voucher-driven summary triggers. It does not define a `v_company_voucher_totals` view. |
| Frontend | Next.js 16 App Router, React 19, TypeScript, Tailwind CSS, Framer Motion, Recharts | Dashboard subscribes to Supabase Postgres Changes and refreshes data using the authenticated client. This is not a claim that all charts are code-split or that the UI has been independently audited. |
| Privacy and cryptography | Deployment-dependent | Hosting, TLS versions, encryption at rest, backup retention, and region depend on the configured providers. See [COMPLIANCE.md](./COMPLIANCE.md); this repository does not certify DPDP/GDPR compliance or a particular cipher suite. |

### Key capabilities

- Role-aware admin, employee, and client-company workspaces; no public
  self-registration.
- Company-scoped access policies for financial summaries and vouchers.
- Dashboard visualizations for sales, purchases, expenses, net profit, and GST
  values, including CGST/SGST/IGST values where Tally data is available.
- Dashboard date presets and custom date ranges, with CSV and print-to-PDF
  exports for voucher and GST reports.
- Employee work sessions and end-of-shift task notes, with an Admin activity
  view; employees can switch among their assigned companies.
- An Admin company preview for viewing a selected company's live financial
  summaries and recent vouchers.
- Supabase Postgres Changes subscriptions to refresh client dashboards after
  voucher or summary changes.
- Idempotent sync upserts using database uniqueness constraints.
- A company-keyed IndexedDB snapshot cache with logout/idle-timeout purge.
- Web Worker-backed financial analytics when the browser supports workers,
  with a synchronous fallback for SSR and restricted environments.
- Holt linear projections for revenue, expenses, and net cash flow; these are
  decision-support estimates, not accounting entries or tax advice.
- Sync-run SHA-256 payload digests, previous-hash links, and gzip for large
  REST payloads after the corresponding database schema is applied.

Employee work logs record shift sessions and task notes; they are not a
general-purpose audit trail of administrative or financial changes.
RLS, CI checks, and governance documents are controls and process evidence, not
an independent security audit or compliance certification. See
[`SECURITY.md`](./SECURITY.md) for disclosure guidance and known boundaries.

### Data isolation, cache, and integrity boundaries

- **Tenant isolation:** Voucher, summary, work-log, and sync-run reads are
  constrained by the active `company_id` and the database RLS policies in
  [`supabase/schema.sql`](./supabase/schema.sql). Realtime subscriptions use
  company filters as well. Keep RLS enabled; a UI filter alone is not an
  authorization boundary.
- **Batch summaries:** Voucher summary recalculation uses statement-level
  transition tables. A multi-row insert/update/delete aggregates the affected
  company-month pairs rather than recalculating once for each row.
- **Session cleanup:** The client warns after 25 minutes and signs out after
  30 minutes idle. `IdleTimer` checks activity when a laptop becomes visible,
  focused, or wakes via browser lifecycle events. Manual and idle sign-out
  purge the IndexedDB vault. Browser storage is not encrypted by this
  application; shared workstations still require OS account protections and
  users must sign out.
- **Integrity evidence:** `sync_runs` stores batch SHA-256 digests and a
  previous-hash link, and the dashboard badge checks the latest link against
  the preceding run. This does not prove that the privileged service-role key
  or a database administrator could not rewrite the history.
- **Local-first limits:** The company-keyed vault is a stale-read optimization
  with an in-memory fallback. It does not make Supabase queries offline-capable
  or promise a measured sub-5 ms latency. Current dashboard revalidation
  reloads the active date-range data; incremental `updated_at` cursor sync is
  not yet wired into those screens.

## Roles and authorization

| Capability | Admin | Employee | Client company |
| --- | :---: | :---: | :---: |
| Manage companies | Yes | â€” | â€” |
| Create employee and client accounts | Yes | â€” | â€” |
| Assign employees to companies | Yes | â€” | â€” |
| View company and account directories | Yes | â€” | â€” |
| View assigned company workspace | â€” | Yes | â€” |
| View own company financial dashboard | â€” | â€” | Yes |
| Public self-registration | No | No | No |

The login screen asks the user to select Admin, Employee, or Client. The selected tab is checked against the signed-in user's `profiles.role`; successful sessions are routed to `/admin`, `/employee`, or `/dashboard`. Database RLS policies remain authoritative even when a route is hidden or guarded in the UI.

Authenticated sessions display an inactivity warning after 25 minutes and sign out locally after 30 minutes without activity. Mouse movement, keyboard input, scrolling, touch, or a click resets the idle timer. This is a client-side session convenience and does not replace server-side authorization or the Supabase session's own expiry. Employee session tracking and task logging require the current [`supabase/schema.sql`](./supabase/schema.sql) to be applied to the Supabase project.

## Technology

| Category | Implementation |
| --- | --- |
| Framework | Next.js 16 App Router, React 19, TypeScript 5 |
| Styling and UI | Tailwind CSS 4, CSS theme tokens, Lucide React |
| Motion and feedback | Framer Motion, Sonner toast notifications |
| Database | Supabase PostgreSQL with Row Level Security |
| Authentication | Supabase Auth; administrator-provisioned accounts |
| Charts | Recharts sales, expense, profit, and GST visualizations |
| Sync engine | Python standard library, TallyPrime XML/HTTP on port `9000`, Supabase REST upserts |

## Quickstart

### Prerequisites

- Node.js LTS and npm
- A Supabase project with access to its SQL Editor
- TallyPrime and Python 3.10+ only when configuring the local integration

### 1. Clone and install

```bash
git clone https://github.com/arjunpv1312/tally-client-portal.git
cd tally-client-portal
npm install
```

### 2. Configure environment

Create `.env.local` in the repository root:

```dotenv
NEXT_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<supabase-anon-key-for-the-same-project-ref>
SUPABASE_SERVICE_ROLE_KEY=<server-only-service-role-key>
```

The browser uses the public project URL and anon/publishable key. The service-role key is used only by the admin account-provisioning API route. Keep it server-side, out of source control, and out of all `NEXT_PUBLIC_` variables. Restart the dev server after changing environment variables.

### 3. Initialize Supabase

1. Open the Supabase project **SQL Editor**.
2. Run [`supabase/schema.sql`](./supabase/schema.sql). It creates profile, company, employee-assignment, employee work-log, voucher, and financial-summary structures and configures RLS policies. The migration removes the legacy gross-total summary trigger, keeps legacy `period_date` aligned with `period_start`, and recalculates existing summaries from pre-tax voucher category amounts without rewriting voucher rows.
3. In **Authentication â†’ Users**, create the first administrator.
4. Copy the new Auth user's UUID, then run the bootstrap `INSERT` at the end of `schema.sql` with that UUID, email, and an administrator display name.
5. Sign in at `/login` using the Admin role tab.

Do not disable RLS to make the UI work. Create and review policies whenever adding data tables or access paths.

### 4. Start the application

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). There is no public sign-up form. Administrators create employee and client accounts from the admin workspace.

Useful checks:

```bash
npm run lint
npx tsc --noEmit
npm run build
```

## TallyPrime connection protocol

### Enable the local XML/HTTP listener

1. Open TallyPrime and choose **F1: Help â†’ Settings â†’ Connectivity â†’ Client/Server Configuration**.
2. Set **Role** to **Both** or **Server** and set **Port** to **9000**.
3. Save the settings and restart TallyPrime with the company to synchronize open.
4. From the same computer that runs the sync, confirm the XML/HTTP service is reachable at `http://127.0.0.1:9000`.
5. Permit the local sync process in the workstation firewall if needed. Do **not** port-forward this listener or expose it to the public internet. Menu labels can vary by TallyPrime release.

### Find the TallySync company ID

In TallySync, sign in as an administrator, open **/admin â†’ Companies**, create the client company with its legal name and GSTIN, then use **Copy ID** on that company's card. Paste the UUID into `TALLY_COMPANY_ID`; do not paste the company name into this field. The exact company name open in TallyPrime is configured separately as `TALLY_COMPANY_NAME`.

### Configure and run `tally_sync.py`

Create a `.env` file next to `tally_sync.py` from [`.env.example`](./.env.example). The launcher can create it for you. Set the following values:

```dotenv
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<server-only-service-role-key>
TALLY_URL=http://127.0.0.1:9000
TALLY_COMPANY_ID=<company-uuid-from-the-TallySync-Companies-tab>
TALLY_COMPANY_NAME=<exact-company-name-open-in-TallyPrime>
TALLY_EXPENSE_LEDGER_NAMES=Office Rent,Professional Fees
```

The sync worker reads `.env` without requiring additional Python packages; already-set process environment variables take precedence. Python 3.11 or newer is recommended (the worker currently accepts Python 3.10+). The endpoint setting `TALLY_URL` is supported; existing installations using `TALLY_HOST` remain compatible, and `TALLY_HOST` takes precedence when both are set. Use `TALLY_COMPANY_ID` for the company UUID; legacy `TARGET_COMPANY_ID` remains a fallback. The worker also requires the exact open Tally company name in `TALLY_COMPANY_NAME`.

The service-role key bypasses RLS. Keep it only in the trusted sync computer's ignored `.env` file or another protected secret store; never share it through the Admin UI, commit it, or include it in screenshots or chat. The sync URL must use HTTPS except for local development Supabase.

`TALLY_EXPENSE_LEDGER_NAMES` is an explicit comma-separated allowlist of Tally ledgers used to classify payment entries as expenses. Payment vouchers are **not** assumed to be expenses because they may settle purchases or liabilities. Configure the ledger names to match the Tally company; otherwise payment expense totals remain zero. Purchase amounts are reported separately from classified payment expenses to avoid automatically double-counting purchase settlements.

Optional range and network controls are `TALLY_SYNC_FROM_DATE` (`YYYY-MM-DD`, defaults to the current Indian financial-year start), `TALLY_SYNC_TO_DATE` (defaults to today), `TALLY_SYNC_RETRIES` (defaults to 3), and `TALLY_SYNC_TIMEOUT` (defaults to 30 seconds).

Run the sync manually after enabling Tally's local XML/HTTP listener:

```powershell
py -3 .\tally_sync.py
```

Or on Windows, double-click [`run_sync.bat`](./run_sync.bat). On first run it creates `.env` from `.env.example` and opens it for configuration. Save the settings and run the launcher again.

On success, the worker prints a line in this format:

```text
Tally sync complete: <voucher-count> vouchers and <summary-count> monthly summaries upserted.
```

The worker exports the Day Book from `http://localhost:9000`, validates XML and dates, upserts vouchers on `(company_id, tally_voucher_id)`, then upserts monthly summaries. Network failures are retried; credentials and voucher payloads are not printed. Re-running the sync uses the database uniqueness constraints to update existing records rather than creating duplicate vouchers. Vouchers absent from an export are retained: automatic deletion is disabled because a partial or empty export cannot safely prove that source records were removed.

### Verify data in TallySync

1. In Supabase, verify that `vouchers` and `financial_summaries` contain rows for the configured `company_id`.
2. Sign in to TallySync as a **Client** account whose `profiles.company_id` matches that company, then open `/dashboard`. Employee accounts use `/employee`; the client financial dashboard is for company-role accounts.
3. Check that the metric cards, charts, and recent vouchers show the imported data. Summary values depend on the source vouchers and configured expense ledgers.
4. Keep `/dashboard` open and run the sync again. The dashboard subscribes to Supabase Postgres Changes and refreshes when voucher or summary records change. This requires the Supabase Realtime publication/configuration to include the relevant tables.

### Sync telemetry, local cache, and forecast interpretation

- For each successful batch, the worker hashes a deterministic JSON encoding
  of sorted `(tally_voucher_id, voucher_date, total_amount)` tuples. The
  database trigger fills `previous_hash` from the last run with a non-empty
  payload digest, or `GENESIS` for the first digest in a company's history.
- Outbound REST batches larger than 2 KiB are gzip-compressed. Smaller payloads
  are sent uncompressed. `compressed_bytes` records the bytes actually sent in
  compressed batches; the worker logs the uncompressed and compressed sizes.
- The daemon polls again after 5 minutes when a sync returns vouchers and
  returns to its configured idle interval (30 minutes by default) when no
  vouchers are returned. This is a row-presence heuristic, not a Tally change
  notification. Graceful shutdown attempts a final sync.
- A cached dashboard snapshot may render while the current company/date-range
  query is revalidated. Authentication and company-profile resolution still
  happen before the snapshot is read. IndexedDB is partitioned by company ID
  and cleared on logout/idle timeout; it is not encrypted by the app.
- The worker endpoint supports financial aggregation, anomaly checks, and
  forecast calculation. The dashboard currently offloads forecast calculation;
  its main financial aggregation, voucher text filtering, and paging still run
  in the UI thread. Dashboard queries are bounded date-range reads rather than
  cursor-based delta sync.
- Holt forecasts use the historical voucher sequence with fixed smoothing
  parameters. The displayed low/high bands are a fixed Â±10% range, not a
  statistically calibrated prediction interval. GST reserve output is an
  estimate and must be reconciled to source books and applicable filing rules.

Apply the current [`supabase/schema.sql`](./supabase/schema.sql) before relying
on `sync_runs.payload_hash`, `previous_hash`, or `compressed_bytes`. Verify the
latest dashboard link in **Ledger Verified â€¢ SHA-256**. If the badge reports a
check issue, confirm the migration is applied and that the preceding run is
available; do not treat a green badge as a substitute for an independent audit.

Register a daily 3:00 AM Task Scheduler job from PowerShell:

```powershell
.\scripts\schedule_sync.ps1
```

The generated task uses the current user's `python` executable. For scheduled runs, configure persistent user-level environment variables for the same Windows account (rather than only setting variables in a temporary PowerShell session). Review the task and run it manually once before relying on the schedule.

The financial summary is calculated from sales and purchase voucher net amounts, tax ledger lines containing `CGST`, `SGST`, and `IGST`, and only the explicitly configured payment-expense ledgers. Validate the Tally Day Book export and ledger mapping against company books before using the figures for statutory reporting.

Never place a service-role key in the script source, browser bundle, or a checked-in configuration file.

### Local tests and mock server

The repository includes Python unit tests for streaming XML parsing,
tenant-keyed deduplication, retries, gzip, SHA-256 hashing, adaptive polling,
financial forecasts, and zero-residue verifier behavior:

```powershell
py -3 -m unittest discover -s tests -p "test_*.py"
```

These tests use local fixtures and do not connect to TallyPrime or Supabase. A `scripts/mock_tally_server.py` is not currently included, so the two-terminal mock-server procedure requires a separate mock server and is not runnable from this repository as-is.

## Non-Technical Setup Guide (For Business Owners & Accountants)

You do not need Supabase dashboard access to find your company identifier or run an already-configured TallySync sync. An administrator must securely provision the sync computer with the Supabase service-role key; TallySync never displays or copies this privileged secret in the Admin Portal.

### Step 1: Get your Company ID and project settings

1. Sign in to your TallySync Admin Portal (for example, `https://your-portal-domain.com/admin`).
2. Open the **Companies** tab.
3. Use **Copy ID** beside your company. The full UUID is copied to your clipboard.
4. Use **Copy Integration Endpoint** at the top of the Admin page for the public Supabase project URL. The local Tally URL is `http://127.0.0.1:9000`; the admin portal never displays the service-role secret.

### Step 2: Configure local sync

1. On the computer that runs TallyPrime, open the TallySync sync project folder.
2. Double-click `run_sync.bat`. On first launch, it creates `.env` from `.env.example` and opens the file.
3. Set `SUPABASE_URL` to the copied integration endpoint and `TALLY_URL` to `http://127.0.0.1:9000`.
4. Paste the Company ID into `TALLY_COMPANY_ID`. Existing setups using `TARGET_COMPANY_ID` continue to work.
5. Enter the exact company name open in TallyPrime as `TALLY_COMPANY_NAME`.
6. Ask your system administrator to provision `SUPABASE_SERVICE_ROLE_KEY` securely on this computer. Never paste this secret into the Admin Portal, a public issue, or a chat.
7. Save `.env`. It is ignored by Git and must not be sent to anyone.

### Step 3: Run and verify sync

1. Open the correct company in TallyPrime and ensure its XML/HTTP service is running on port `9000`.
2. Double-click `run_sync.bat` again. The window reports a success count or an error to help troubleshoot.
3. A client account linked to the same company can open `/dashboard` to view its financial reports. For configuration and troubleshooting, see [TallyPrime connection protocol](#tallyprime-connection-protocol).

Do not expose TallyPrime's local HTTP listener to the public internet. If the launcher reports an error, ask the administrator to verify the local `.env`, the company UUID, and that TallyPrime is open on the sync computer.

### Silent workstation startup

1. Complete `.env` setup and validate it once with the interactive `run_sync.bat` launcher. Silent startup intentionally does not open an editor or pause for prompts.
2. Double-click [`run_sync_silent.vbs`](./run_sync_silent.vbs) to start the adaptive daemon in a hidden command window. It invokes `run_sync.bat --silent`.
3. Diagnostics are appended to `sync_worker.log` beside the launcher. The log is ignored by Git; restrict workstation access because operational errors may contain company context.
4. For Windows startup, press **Win + R**, enter `shell:startup`, and add a shortcut to `run_sync_silent.vbs`. Start TallyPrime and open the correct company before relying on the worker.
5. To register the recommended Task Scheduler task automatically for the current Windows account and repository path, open PowerShell in the project folder and run:

   ```powershell
   .\scripts\register_silent_sync_task.ps1
   ```

   It triggers **At log on** and uses an interactive, least-privilege task because TallyPrime's local XML service must run in that user's desktop session. You can also create the same task manually using `wscript.exe` and the full `run_sync_silent.vbs` path.

The existing [`scripts/schedule_sync.ps1`](./scripts/schedule_sync.ps1) creates a
daily one-shot Python task; it is separate from the hidden 30-minute adaptive
daemon launcher. Do not configure both against the same company unless
duplicate polling is intended. To stop the hidden daemon, use its process/task
controls or sign out; the Python daemon performs a final sync on graceful
shutdown where possible.

## Repository layout

```text
tally-client-portal/
â”œâ”€â”€ .github/workflows/
â”‚   â”œâ”€â”€ ci.yml                         # TypeScript, lint, Python tests, production build
â”‚   â””â”€â”€ pylint.yml                     # Python lint workflow
â”œâ”€â”€ app/
â”‚   â”œâ”€â”€ admin/page.tsx                 # Company/user administration
â”‚   â”œâ”€â”€ api/admin/                     # Authenticated admin APIs
â”‚   â”œâ”€â”€ dashboard/page.tsx             # Financial dashboard, charts, forecasts
â”‚   â”œâ”€â”€ dashboard/gst/page.tsx         # GST report
â”‚   â”œâ”€â”€ employee/page.tsx              # Employee workspace and activity
â”‚   â”œâ”€â”€ login/                         # Login and role selection
â”‚   â”œâ”€â”€ globals.css                    # Theme and shared animations
â”‚   â””â”€â”€ layout.tsx                     # Root providers and idle-session handling
â”œâ”€â”€ components/
â”‚   â”œâ”€â”€ admin/                         # Admin skeleton and company preview
â”‚   â”œâ”€â”€ auth/                          # Idle timer and employee activity tracker
â”‚   â”œâ”€â”€ dashboard/                     # Voucher ledger, filters, metrics, skeletons
â”‚   â”œâ”€â”€ navbar/                        # Company selector
â”‚   â””â”€â”€ ui/                            # Network, integrity, motion, and export UI
â”œâ”€â”€ lib/
â”‚   â”œâ”€â”€ analytics/
â”‚   â”‚   â”œâ”€â”€ financialEngine.ts         # O(N) aggregations and anomaly flags
â”‚   â”‚   â”œâ”€â”€ forecasting.ts             # Deterministic Holt projections
â”‚   â”‚   â””â”€â”€ workerBridge.ts            # Promise-based worker RPC/fallback
â”‚   â”œâ”€â”€ cache/localVault.ts            # Company-keyed IndexedDB cache
â”‚   â”œâ”€â”€ supabase.ts                    # Browser/server Supabase clients
â”‚   â””â”€â”€ ...                            # Auth, theme, and employee work-log helpers
â”œâ”€â”€ workers/analytics.worker.ts         # Off-main-thread analytics endpoint
â”œâ”€â”€ scripts/
â”‚   â”œâ”€â”€ register_silent_sync_task.ps1  # Register the per-user hidden daemon task
â”‚   â”œâ”€â”€ schedule_sync.ps1              # Windows Task Scheduler helper
â”‚   â””â”€â”€ verify_pipeline.py             # Live pipeline and cleanup checks
â”œâ”€â”€ supabase/schema.sql                # Tables, indexes, triggers, and RLS
â”œâ”€â”€ tests/
â”‚   â”œâ”€â”€ test_tally_sync.py             # Sync/parser/transport tests
â”‚   â””â”€â”€ test_verify_pipeline.py        # Analytics and verifier tests
â”œâ”€â”€ public/                            # TallySync static assets
â”œâ”€â”€ run_sync.bat                       # Interactive or silent Windows launcher
â”œâ”€â”€ run_sync_silent.vbs                # Hidden-window daemon launcher
â”œâ”€â”€ tally_sync.py                      # TallyPrime XML-to-Supabase worker
â”œâ”€â”€ .env.example                       # Safe local sync configuration template
â”œâ”€â”€ proxy.ts                            # Route/session proxy
â”œâ”€â”€ types/                              # Shared TypeScript types
â”œâ”€â”€ package.json                        # Web scripts and dependencies
â”œâ”€â”€ package-lock.json                   # Locked npm dependency graph
â”œâ”€â”€ next.config.ts                      # Next.js configuration
â”œâ”€â”€ tsconfig.json                       # TypeScript configuration
â”œâ”€â”€ eslint.config.mjs                   # ESLint configuration
â”œâ”€â”€ APP_SPEC.md                         # Product and design requirements
â”œâ”€â”€ CONTRIBUTING.md                     # Contribution workflow
â”œâ”€â”€ SECURITY.md                         # Security reporting guidance
â”œâ”€â”€ COMPLIANCE.md                       # Compliance boundaries
â”œâ”€â”€ LICENSE                             # Project license
â”œâ”€â”€ .gitignore                          # Runtime and secret exclusions
â””â”€â”€ README.md
```

`...` above indicates grouped files, not a literal tracked file.
The repository root also contains the Next.js/TypeScript configuration,
package manifests, and supporting policy documents.

## Pre-launch verification checklist

Use this checklist for each deployment; items that require provider access must
be verified in the target Supabase or Vercel project.

- [ ] Apply [`supabase/schema.sql`](./supabase/schema.sql) in the Supabase SQL
      Editor. It adds compatible columns, installs voucher summary/audit
      triggers, and recalculates existing financial summaries from category
      amounts without rewriting every voucher row.
- [ ] Confirm RLS is enabled for the tables defined in the schema:
      `profiles`, `companies`, `company_employees`, `employee_work_logs`,
      `vouchers`, `financial_summaries`, `sync_runs`, and `audit_logs`. The schema creates
      voucher summary/audit triggers and backfills existing financial summaries
      from the pre-tax voucher category amounts.
- [ ] Confirm the deployed schema includes `sync_runs.payload_hash`,
      `sync_runs.previous_hash`, and `sync_runs.compressed_bytes` before
      expecting the SHA-256 integrity badge to verify sync history.
- [ ] Keep `SUPABASE_SERVICE_ROLE_KEY` only in the sync machine's ignored
      `.env` and server-side deployment settings. Never expose it with a
      `NEXT_PUBLIC_` prefix.
- [ ] Confirm `.env` and `.env.local` are ignored by Git and that no secrets
      have been committed.
- [ ] Start TallyPrime's XML/HTTP listener on port `9000` on the sync machine.
      Do not expose the listener to the public internet.
- [ ] Configure the local sync `.env`, then run `py -3 .\tally_sync.py` or
      double-click [`run_sync.bat`](./run_sync.bat). Verify its `[INFO]`,
      `[SUCCESS]`, or `[ERROR]` output.
- [ ] In `/admin`, test the project-config and company-ID copy actions and
      open a company dashboard preview.
- [ ] In `/dashboard`, test date presets and exports; open `/dashboard/gst`
      and verify the CGST, SGST, and IGST totals against known source data.
      GST is not calculated by 5%, 12%, 18%, or 28% tax slabs.
- [ ] Keep a client dashboard open during a sync and confirm updates arrive.
      This requires vouchers and summaries to be enabled in the Supabase
      Realtime publication.
- [ ] Configure `NEXT_PUBLIC_SUPABASE_URL`,
      `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and server-only
      `SUPABASE_SERVICE_ROLE_KEY` for the relevant Vercel environments, then
      verify the deployment.
- [ ] Confirm the GitHub Actions workflow passes on `main`. CI runs
      `npx tsc --noEmit`, `npm run lint`, `python -m pytest`, and
      `npm run build`.

## Troubleshooting FAQ

| Symptom | Likely cause | What to check |
| --- | --- | --- |
| Tally connection refused on port `9000` | TallyPrime is closed, its XML/HTTP listener is disabled, or the sync is running on another computer | Open the target company in TallyPrime, enable its listener, and test `http://localhost:9000` from the sync computer. |
| `42501` / RLS denied | The signed-in role has no policy path for that company, or the client is querying another tenant | Confirm the profile role/company or employee assignment, verify the company UUID, and inspect the relevant RLS policy. Do not solve this by disabling RLS or putting the service key in the browser. |
| Python not found | Python is not installed, the `py` launcher is missing, or Python is not on `PATH` | Install Python 3.11+ (3.10+ currently supported by the worker), enable the Python launcher/PATH options, open a new terminal, and check `py -3 --version` or `python --version`. |
| Sync reports missing configuration | `.env` is absent, misspelled, or missing a required value | Create `.env` beside `tally_sync.py` from [`.env.example`](./.env.example). Set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `TALLY_COMPANY_NAME`, and `TALLY_COMPANY_ID` (or legacy `TARGET_COMPANY_ID`). |
| Sync receives an authorization or permission error | The URL/key pair is wrong, the key is not the service-role key, or the request targets the wrong project | Verify the project URL and server-only key in the local `.env`. Never put the service-role key in the browser or a `NEXT_PUBLIC_` variable. |
| Empty Dashboard / sync succeeds but no rows appear | The sync company UUID does not match the user's company, no records were returned for the selected date range, or the account lacks the correct role/assignment | Compare `TALLY_COMPANY_ID` with the Admin Companies **Copy ID**, check the signed-in user's company assignment and date filter, then inspect voucher counts in `sync_worker.log` or the interactive output. |
| Dashboard does not refresh after sync | Realtime is not enabled for one or both reporting tables, or the subscription cannot connect | Ensure `vouchers` and `financial_summaries` are in the Supabase Realtime publication, then check the dashboard's live-update warning. |
| Employee activity or task logging is unavailable | The latest database schema has not been applied, or employee assignment policies do not permit the operation | Apply the current [`supabase/schema.sql`](./supabase/schema.sql) and verify the employee's company assignment and RLS policies. |
| GST totals differ from a statutory report | The report sums imported CGST/SGST/IGST values and separates sales from purchases; it does not bucket by statutory tax-rate slabs | Validate Tally's voucher/tax ledger mapping and compare with company books before filing. |

## Engineering and release validation

Install the JavaScript dependencies with `npm ci` and use Python 3.11+ for the
test environment. The sync worker itself uses Python's standard library.

```powershell
python -m pytest -q
npx tsc --noEmit
npm run lint
npm run build
```

The Python suite uses local fixtures and mocks; it does not contact TallyPrime
or Supabase. [`scripts/verify_pipeline.py`](./scripts/verify_pipeline.py) is a
separate **live integration test**: it creates synthetic companies, vouchers,
sync runs, work logs, and audit events, then runs mandatory teardown and checks
for test-marker residue. Only point it at a disposable/staging Supabase project
with the current schema applied. The service-role key grants broad access; do
not use an unreviewed live production project for this test.

```powershell
python scripts/verify_pipeline.py
python scripts/verify_pipeline.py --concurrency-test
python scripts/verify_pipeline.py --rls-test
python scripts/verify_pipeline.py --integrity-audit
```

The concurrency-only option still creates and deletes synthetic companies and
voucher rows. Confirm the final post-cleanup integrity assertion reports zero
residue before considering a live verification complete.
| Windows launcher exits before syncing | Python 3.10+ is missing, `.env.example` is unavailable, or `.env` needs configuration | Read the launcher's displayed error, install Python 3.10+, then configure and save `.env` before running it again. |

## License

Distributed under the Apache License 2.0. See [`LICENSE`](./LICENSE).
