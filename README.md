<p align="center">
  <img src="./public/logo.svg" alt="TallySync Portal" width="96">
</p>

<h1 align="center">TallySync Portal</h1>

<p align="center">
  An open-source, multi-tenant reporting portal for TallyPrime accounting data.
</p>

<p align="center">
  <a href="./LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-6366F1"></a>
  <img alt="Next.js 16" src="https://img.shields.io/badge/Next.js-16-0F172A?logo=nextdotjs">
  <img alt="Supabase" src="https://img.shields.io/badge/Supabase-PostgreSQL-10B981?logo=supabase">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white">
</p>

## Overview

TallySync Portal securely moves TallyPrime Day Book data to Supabase and presents
company-scoped dashboards for administrators, employees, and client companies.
The browser never connects directly to the local Tally listener.

## Key capabilities

- **Multi-tenant architecture**: Supabase Row Level Security scopes reads and writes
  to authorized users and companies.
- **Database integrity**: PostgreSQL triggers, constraints, and voucher reconciliation
  protect accounting records and sync state.
- **Tamper-evident sync runs**: SHA-256 payload and hash-chain fields support sync
  integrity checks.
- **Local-first vault**: IndexedDB retains tenant-partitioned dashboard snapshots
  for fast hydration.
- **Worker analytics**: Web Worker calculations cover forecasting and financial
  analytics without blocking the UI.
- **Adaptive Python sync**: Streaming XML parsing, gzip payload compression,
  retry handling, and adaptive polling reduce transfer and compute overhead.
- **Realtime UI**: Supabase Realtime refreshes dashboard data after sync writes.

## Architecture

```mermaid
flowchart LR
    T[TallyPrime XML Server<br/>Port 9000] --> P[Python Streaming Worker]
    P -->|Gzip + SHA-256| S[Supabase PostgreSQL]
    S -->|Triggers + RLS| R[(Tenant-Scoped Tables)]
    R -->|Postgres Realtime| W[Next.js Portal]
```

```mermaid
flowchart LR
    UI[Next.js UI] <--> V[IndexedDB Local Vault]
    UI <--> A[Web Worker<br/>analytics.worker.ts]
    V <--> A
    UI -->|Supabase SSR| API[Supabase Realtime / REST]
```

## Repository layout

```text
tally-sync-portal/
├── app/
│   ├── admin/                 # Administrator workspace
│   ├── dashboard/             # Company financial dashboard and GST
│   ├── employee/              # Employee work-log workspace
│   └── api/admin/             # Privileged server routes
├── components/
│   ├── admin/
│   ├── auth/
│   ├── dashboard/
│   ├── navbar/
│   └── ui/
├── lib/
│   ├── analytics/
│   ├── cache/
│   └── config/
├── workers/
│   └── analytics.worker.ts
├── scripts/
│   ├── verify_pipeline.py
│   ├── schedule_sync.ps1
│   └── register_silent_sync_task.ps1
├── supabase/
│   └── schema.sql
├── tests/
├── tally_sync.py
├── run_sync.bat
├── run_sync_silent.vbs
└── proxy.ts
```

## Security model

- `profiles.role` determines portal routes.
- Supabase RLS is the database-level tenant boundary.
- The browser uses the anon/publishable key.
- The service-role key is server-only and must not appear in `NEXT_PUBLIC_*`
  variables or browser code.
- Tally listener traffic stays on the trusted local workstation.
- Never commit or paste production credentials into issues or pull requests.

## Self-hosting

### 1. Create Supabase

1. Create a Supabase project.
2. Open the SQL Editor.
3. Run [`supabase/schema.sql`](./supabase/schema.sql).
4. Configure Authentication and create the first administrator profile.
5. Copy the project URL and anon/publishable key from Project Settings.

Review RLS and constraints in the schema before production use. Re-run
[`scripts/verify_pipeline.py`](./scripts/verify_pipeline.py) with synthetic data
after schema changes:

```bash
python scripts/verify_pipeline.py --integrity-audit
python scripts/verify_pipeline.py --rls-test
```

### 2. Configure the Next.js app

```bash
npm ci
cp .env.example .env.local
npm run dev
```

Set at least:

```env
NEXT_PUBLIC_APP_NAME="TallySync Portal"
NEXT_PUBLIC_SUPABASE_URL="https://your-project-ref.supabase.co"
NEXT_PUBLIC_SUPABASE_ANON_KEY="your-supabase-anon-key"
SUPABASE_URL="https://your-project-ref.supabase.co"
SUPABASE_SERVICE_ROLE_KEY="your-supabase-service-role-key"
```

### 3. Enable the Tally XML server

On the trusted Windows workstation:

1. Open TallyPrime.
2. Open the target company.
3. Choose `F1: Help → Settings → Connectivity → Client/Server Configuration`.
4. Enable the client/server configuration and listen on port `9000`.
5. Restrict access to the local machine or trusted local network.

Do not publish port `9000` to the public internet.

### 4. Configure the sync worker

Python 3.11+ is recommended.

```powershell
py -3 tally_sync.py --validate-config
py -3 tally_sync.py --once
py -3 tally_sync.py
```

Configure these values in `.env`:

```env
TALLY_URL="http://127.0.0.1:9000"
TALLY_COMPANY_ID="your-company-uuid"
TALLY_COMPANY_NAME="Exact Tally company name"
SUPABASE_URL="https://your-project-ref.supabase.co"
SUPABASE_SERVICE_ROLE_KEY="your-supabase-service-role-key"
TALLY_EXPENSE_LEDGER_NAMES=""
```

Use `run_sync.bat` for a visible launcher and `run_sync_silent.vbs` for a hidden
launcher. Both can be scheduled with Task Scheduler.

Example logon task:

```powershell
powershell.exe -ExecutionPolicy Bypass -File C:\TallySync\scripts\register_silent_sync_task.ps1
```

Replace `C:\TallySync` with the actual folder containing this checkout. Keep the
`.env` file outside source control.

## Publishing a fork

1. Create a clean public repository under your GitHub account.
2. Set a repository-specific Git author name and email:

   ```bash
   git config user.name "Your Maintainer Name"
   git config user.email "maintainer@example.com"
   ```

3. Scan the working tree and history before pushing:

   ```bash
   git grep -inE "service_role|eyJ[a-zA-Z0-9_-]{20,}|supabase\.co"
   git log --all --name-only
   git status --short
   ```

4. If this is an existing repository with exposed secrets or private history,
   publish a fresh repository without the old `.git` history only after rotating
   every secret and confirming no private files remain.
5. Push to GitHub:

   ```bash
   git remote remove origin
   git remote add origin https://github.com/your-org/tally-sync-portal.git
   git push -u origin main
   ```

6. In Vercel, import the repository and configure:
   - `NEXT_PUBLIC_APP_NAME`
   - `NEXT_PUBLIC_APP_SHORT_NAME`
   - `NEXT_PUBLIC_REPO_URL`
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
7. Apply the Supabase schema and configure public/private keys before deployment.
8. Rotate exposed keys immediately. Update Vercel and local environments together,
   and invalidate old sessions if a service credential is replaced.

## Verification

```bash
python -m pytest -q
npx tsc --noEmit
npm run lint
npm run build
npm audit --omit=dev
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Supabase HTTP 401 | Confirm the anon/publishable key belongs to the configured project. |
| Tally connection refused | Start TallyPrime, open the company, enable port 9000, and check firewall rules. |
| Dashboard is empty | Confirm `TALLY_COMPANY_ID`, company role mapping, RLS policies, and sync results. |
| Login redirects incorrectly | Verify `profiles.role` and the proxy role-route contract. |
| Build reports missing Supabase variables | Set placeholder values for CI or real development variables locally. |
| Work-log mutations are not blocked | Apply the latest `supabase/schema.sql` and rerun `--rls-test`. |

## Contributing and governance

- [CONTRIBUTING.md](./CONTRIBUTING.md)
- [CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md)
- [SECURITY.md](./SECURITY.md)
- [NOTICE](./NOTICE)

## License

MIT License. See [LICENSE](./LICENSE).
