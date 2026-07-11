# Clerk authentication

Quorum uses [Clerk](https://clerk.com) for B2B auth with organizations. The Next.js app handles sign-in; the FastAPI backend verifies Clerk session JWTs and maps Clerk orgs to Quorum tenants.

## Clerk Dashboard setup

1. Create an application at [dashboard.clerk.com](https://dashboard.clerk.com).
2. Enable **Organizations** (Settings → Organizations).
3. Copy **Publishable key** and **Secret key** from API Keys.
4. Note the **Frontend API URL** (e.g. `https://your-app.clerk.accounts.dev`) — this is `CLERK_JWT_ISSUER` on the API.

## Vercel (frontend)

Project → Settings → Environment Variables:

| Variable | Notes |
|----------|--------|
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | From Clerk API Keys |
| `CLERK_SECRET_KEY` | Server-side Clerk (middleware, SSR) |
| `NEXT_PUBLIC_API_URL` | Fly/Railway API base URL, no trailing slash |
| `NEXT_PUBLIC_SITE_URL` | Optional — canonical app URL (defaults to `https://quorum.research` in metadata) |

Production app URL: `https://quorum-girish-hiremaths-projects.vercel.app`

### Clerk CLI — allow the Vercel domain (dev instance)

Install the CLI once: `npm install -g clerk`

Then from the repo root (uses `CLERK_SECRET_KEY` from `frontend/.env.local`):

```powershell
.\scripts\clerk-setup-vercel-domain.ps1
```

Or manually:

```powershell
cd frontend
$clerk = "$env:APPDATA\npm\clerk.cmd"
$key = "<CLERK_SECRET_KEY>"
@'
{"development_origin":"https://quorum-girish-hiremaths-projects.vercel.app","allowed_origins":["https://quorum-girish-hiremaths-projects.vercel.app","https://new-code-fin-agent-girish-hiremaths-projects.vercel.app","http://localhost:3000"]}
'@ | Set-Content -NoNewline clerk-domain.json
& $clerk api /instance -X PATCH --file clerk-domain.json --secret-key $key --yes
```

For interactive dashboard access: `clerk auth login` (browser OAuth).

Do **not** set `NEXT_PUBLIC_DEV_AUTH_TOKEN` in production.

## Fly.io (API)

```bash
fly secrets set \
  APP_ENV=production \
  CLERK_SECRET_KEY=sk_live_... \
  CLERK_JWT_ISSUER=https://your-app.clerk.accounts.dev \
  CLERK_PUBLISHABLE_KEY=pk_live_...
```

Optional: `CLERK_JWKS_URL` if you use a custom JWT template issuer.

When `APP_ENV=production` and Clerk keys are present, **dev auth bypass is disabled** — base64 dev tokens are rejected.

## Org bootstrap (no webhooks)

Clerk org IDs (`org_…`) are stored in `organizations.settings.clerk_org_id`. After a user creates or joins a Clerk org:

1. Frontend sends the Clerk session token as `Authorization: Bearer …` on API calls.
2. On first access, call `POST /api/v1/auth/sync` (Settings page does this automatically on 403).
3. Subsequent requests use `GET /api/v1/auth/me` for org context.

Users without a provisioned org receive **403** with a message to sync first.

### Verify org sync (production)

After creating an organization in the [Clerk Dashboard](https://dashboard.clerk.com) (Organizations → your org):

1. Sign in on the Vercel frontend and **select that organization** in the Clerk org switcher.
2. Open **Settings** — the page auto-calls `POST /api/v1/auth/sync` on first 403.
3. Confirm **Organization**, **Role**, and **Clerk org ID** (`org_…`) appear in the org panel.
4. Launch **War Room** — a run should enqueue without dev-token errors.

The Quorum tenant row stores `settings.clerk_org_id` matching your Clerk org id (e.g. `org_3G7zdclYqDMBg7tcINyEnW92cg9`).

## Local development

**With Clerk:** set keys in `frontend/.env.local` and root `.env`. Dev bypass stays off.

**Without Clerk (E2E / offline):** leave `CLERK_SECRET_KEY` unset and `APP_ENV=development`. The API auto-enables dev bypass; use `python scripts/e2e_prepare.py --write-env` for a seeded token.

## Role mapping

Clerk org roles map to Quorum RBAC: `org:admin` → `admin`, `org:member` → `viewer`, etc. New memberships default to **viewer** when the token omits a role.
