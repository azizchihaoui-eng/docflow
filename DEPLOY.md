# Online demo on Google Cloud (Cloud Run + Cloud SQL)

Runs in Aziz's **private** Google Cloud project (`project-c6aead30-6c55-4a19-bf3`, paid from the
credit), region Frankfurt (`europe-west3`). AI: Vertex AI, EU multi-region. Planned for ~2 weeks,
then torn down (see the end).

```
Browser ──HTTPS──> https://docflow-aziz.web.app (Firebase Hosting, free; forwards everything)
                        v
                   docflow-web (Cloud Run, Next.js, public)
                        │  /api/... forwarded with a Google ID token (app/api/[...path]/route.ts)
                        v
                   docflow-api (Cloud Run, FastAPI, NOT public: only docflow-web may call it)
                        │ unix socket                │
                        v                            v
                   Cloud SQL Postgres 16        Vertex AI (EU)
```

| Part | Setup | Why |
|---|---|---|
| Address | Firebase Hosting site `docflow-aziz` → rewrite to `docflow-web` | short free URL with HTTPS; Cloud Run's own domain mapping isn't available in Frankfurt. Firebase passes only a cookie named `__session`, hence `SESSION_COOKIE=__session` |
| `docflow-web` | Cloud Run, 0–2 instances, service account `docflow-web` (no project roles) | scales to zero, costs nothing when idle |
| `docflow-api` | Cloud Run, 0–1 instance, service account `docflow-demo`, CPU always on while running | one instance: the worker threads and the login limiter live in memory |
| Database | Cloud SQL `docflow-db`, db-f1-micro, no public network access allowed, TLS only, daily backups | uploaded files are stored in Postgres too (`STORE_FILES_IN_DB`) because Cloud Run's disk is wiped |
| Secrets | Secret Manager (EU only): `docflow-database-url`, `docflow-admin-password` | only `docflow-demo` can read them; nothing in git or in the image |
| Images | Artifact Registry `europe-west3-docker.pkg.dev/<project>/docflow/{api,web}` | |

## Security

- **Backend not reachable from the internet**: Cloud Run IAM rejects every request without a
  Google-signed ID token of `docflow-web` (403). The frontend fetches that token from the metadata
  server – no shared secret exists that could leak.
- **Invite only**: there is no sign-up route. The first admin comes from `ADMIN_EMAIL` /
  Secret `docflow-admin-password`; everyone else is created by the admin on the *Benutzer* page.
- **Test accounts**: per user a max. number of documents and questions (counted before any AI
  call), can't change their own password, reviewer role (no users, schemas, rules, deleting).
  Deactivating a user ends their sessions immediately.
- Session cookie `Secure` + `HttpOnly` + `SameSite=Lax`, CSRF Origin check, login lockout,
  API docs switched off (`API_DOCS=false`).
- **Costs**: app-side cap 5 USD/month and 150 AI requests/day; Google budget alert 20 €/month.
- **No service-account keys**: Cloud Run uses its built-in identity.

## Deploying an update

**Automatic:** every push to `main` runs `.github/workflows/deploy.yml` – backend tests, then both
images are built on GitHub and deployed (Cloud Run + Firebase), followed by a smoke test. If a test
fails, nothing is deployed. GitHub logs in to Google without a stored key (Workload Identity
Federation, set up once with `deploy/setup_ci.py`): only this repo's `main` branch is accepted, as
the `docflow-deployer` account. It can only deploy – it can't read secrets itself or change who may
call the services. But code on `main` runs with the app's rights, so `main` is what must be protected. Artifact Registry keeps the 5 newest images per service.

**By hand** (same steps, from your machine):

All calls go through `deploy/gcp.py`, which refuses to run unless the credentials belong to the
private account (never the ISTARI work account).

```bash
# login for Docker (token from the private account)
python -c "import sys; sys.path.insert(0,'deploy'); import gcp; print(gcp.token())" \
  | docker login europe-west3-docker.pkg.dev -u oauth2accesstoken --password-stdin

REG=europe-west3-docker.pkg.dev/project-c6aead30-6c55-4a19-bf3/docflow
docker build -t $REG/api:v2 backend && docker push $REG/api:v2
docker build --build-arg NEXT_PUBLIC_API_URL="" -t $REG/web:v2 frontend && docker push $REG/web:v2

cd deploy
python deploy_api.py $REG/api:v2
python deploy_web.py $REG/web:v2
python firebase_hosting.py   # new release = Firebase CDN cache cleared
```

New DB columns: `create_all` doesn't add them to the existing Cloud SQL tables – add them by hand
(`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`) or start with an empty database.

## Teardown (after the demo)

Delete in this order (Cloud Console of the private project, or the REST API via `gcp.py`):

1. Firebase Hosting site `docflow-aziz` (Firebase console → Hosting → disable/delete)
2. Cloud Run services `docflow-web` and `docflow-api`
3. Cloud SQL instance `docflow-db` (this is the part that costs money while it exists, ~7 €/month)
4. Secrets `docflow-database-url`, `docflow-admin-password`
5. Artifact Registry repository `docflow`
6. Service accounts `docflow-demo`, `docflow-web`, `docflow-deployer` and the
   workload identity pool `github` (IAM → Workload Identity Federation)
