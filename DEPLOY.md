# Deploy DocFlow for free (online demo)

Three free services for hosting. The AI runs on Google Vertex AI (EU region) and is paid from the Google Cloud credit.

| Part | Where | Free plan |
|---|---|---|
| Frontend (Next.js) | **Vercel** | Hobby |
| Backend (FastAPI, Docker) | **Render** | Free web service, sleeps after 15 min idle (first request then takes ~1 min) |
| Database (Postgres) | **Neon** | Free, 0.5 GB, does not expire |
| AI | **Vertex AI** (Gemini 3.8 Flash, EU multi-region) | paid from the Cloud credit, ~1 cent per document |

How it fits together: the browser only talks to the Vercel URL. Vercel forwards everything under
`/api/...` to Render (`next.config.ts`), so the login cookie is a normal first-party cookie.

## What the demo login can do

- Separate login (`DEMO_EMAIL` / `DEMO_PASSWORD`), role "Prüfer" (reviewer).
- Max. **10 documents** (uploads + re-runs) and **20 questions**, then a clear "Demo-Limit erreicht" message.
- Can't change its password, can't delete, can't see users or admin settings.
- On top, for the whole instance: max. **3 USD per month** and 150 AI requests per day.
- Sample files can be downloaded on the Dokumente page.

---

## 1. Push the code to GitHub (private is fine)

```powershell
cd $HOME\OneDrive\Desktop\docflow
git add -A
git commit -m "Online demo: trial login, files in Postgres, deploy config"
# create an empty PRIVATE repo "docflow" on github.com first, then:
git remote add origin https://github.com/<your-user>/docflow.git
git push -u origin main
```

Check on GitHub that **no `.env` file** and no `secrets/` folder were pushed.

## 2. Database: Neon

1. https://neon.com → sign up → *Create project* (region **Frankfurt / eu-central**).
2. Copy the **connection string** (`postgresql://…?sslmode=require`). That's your `DATABASE_URL`.

## 3. AI access: the service account key (already prepared)

A dedicated service account **`docflow-demo`** exists in the private Google Cloud project
(`project-c6aead30-6c55-4a19-bf3`). Its only permission is *Vertex AI User*: it can call the AI and
nothing else (checked: reading project permissions or storage → 403).

Its key file is **`C:\Users\aziza\.docflow-secrets\docflow-demo-render.json`** – outside the repo and
outside OneDrive. Never commit it, never email it. It is only uploaded to Render in step 4.

(The org "chihaouiaziz10-org" blocks key creation by default. For this one key the block was lifted for
this project only and then switched back on – no further keys can be created.)

## 4. Backend: Render

1. https://render.com → sign up with GitHub → *New* → **Blueprint** → pick the `docflow` repo.
   Render reads `render.yaml` and creates `docflow-api` (free, Frankfurt).
2. Fill in the values it asks for:
   - `DATABASE_URL` = Neon string from step 2
   - `VERTEX_PROJECT` = `project-c6aead30-6c55-4a19-bf3`
   - `ADMIN_EMAIL`, `ADMIN_PASSWORD` = **your** login (password ≥ 10 characters)
   - `DEMO_EMAIL`, `DEMO_PASSWORD` = the login for hiko, e.g. `demo@docflow.app` + a random 14-character password
   - `CORS_ORIGINS` = put `https://example.com` for now, you'll fix it in step 6
3. **Secret file:** `docflow-api` → *Environment* → *Secret Files* → *Add Secret File*:
   filename **`gcp-credentials.json`**, contents = the whole content of `docflow-demo-render.json` from step 3.
   (Render mounts it as `/etc/secrets/gcp-credentials.json`; `render.yaml` already points there.)
4. Deploy. When it's live, open `https://docflow-api-xxxx.onrender.com/health` → `{"ok":true}`.
   Copy that base URL (without `/health`).

## 5. Frontend: Vercel

1. https://vercel.com → sign up with GitHub → *Add New… → Project* → import `docflow`.
2. **Root Directory: `frontend`** (Framework: Next.js is detected).
3. Environment variable: `BACKEND_URL` = the Render URL from step 4 (no slash at the end).
   Do **not** set `NEXT_PUBLIC_API_URL`.
4. Deploy. Copy your URL, e.g. `https://docflow-xyz.vercel.app`.

`BACKEND_URL` is read when Vercel **builds** the site (the `/api` forwarding is compiled in). If you change
it later, trigger a redeploy.

## 6. Connect the two

In Render → `docflow-api` → *Environment*: set `CORS_ORIGINS` = your Vercel URL (exactly, no slash) → save
(Render redeploys).

This matters: the backend rejects every changing request (login, upload) from any other origin (CSRF
protection). Use the **production** URL (`docflow-xyz.vercel.app`), not a preview URL – preview
deployments get a different address each time.

## 7. Test it like hiko will

1. Open the Vercel URL in a private window. The first load can take up to a minute while Render wakes up.
2. Log in with the **demo** login. The amber box in the sidebar shows "0 von 10 Dokumenten".
3. Download "Rechnung korrekt" and "IBAN geändert" from the Dokumente page, upload both, check the results.
4. Log in as **admin**, open both, then delete them so hiko starts clean (deleting doesn't refund the demo counter;
   the demo then starts at 2/10, which is fine. To reset it, change `DEMO_EMAIL` in Render).

Tip: open the site yourself ~2 minutes before you expect them to look (e.g. right after sending the email),
so they don't hit the cold start.

## Turning it off later

1. Render → `docflow-api` → *Suspend* (or delete). Delete the Vercel project and the Neon project.
2. **Delete the AI key:** Google Cloud console (account chihaouiaziz10@gmail.com) → *IAM & Admin* →
   *Service Accounts* → `docflow-demo` → *Keys* → delete the key (or delete the whole service account).
   Then delete `C:\Users\aziza\.docflow-secrets\docflow-demo-render.json`.

Costs meanwhile: the demo has its own caps (3 USD/month, 150 AI requests/day, 10 documents for the demo
login), and the Google budget "DocFlow – KI-Kosten" emails at 10 € / 20 €.
