# Security Policy

## Reporting a Vulnerability

Report vulnerabilities privately to the repository maintainers. Include the
affected component, impact, reproduction steps, and a safe test environment.
Do not publish exploit details or real data before a fix is coordinated.

## Secret Handling

Never commit `.env` files, database passwords, Supabase service-role keys,
Tally credentials, personal exports, or production identifiers. Rotate an
exposed credential immediately and remove it from Git history before publishing.

The browser application uses only publishable/anon credentials. The Python
sync worker and privileged server routes use server-only service-role credentials
and must run only on trusted infrastructure.
