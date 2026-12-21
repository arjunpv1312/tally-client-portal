# Contributing

Thank you for helping improve TallySync Portal.

## Local setup

1. Install Node.js 20+ and Python 3.11+.
2. Run `npm ci`.
3. Copy `.env.example` to `.env.local` and configure a development Supabase project.
4. Apply `supabase/schema.sql` to that project.
5. Use synthetic data only; never commit live accounting records.

## Development standards

- Branch from `main`.
- Use Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `chore:`, or `security:`.
- Keep changes focused and preserve RLS, sync, local-vault, analytics, and worker behavior.
- Document schema, environment, and migration changes.

Run these checks before a pull request:

```bash
npx tsc --noEmit
npm run lint
npm run build
python -m pytest -q
npm audit --omit=dev
```

Never commit `.env`, `.env.local`, service-role keys, personal data, or production exports.
