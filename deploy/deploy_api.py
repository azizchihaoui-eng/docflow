"""Create or update the backend Cloud Run service (private project only, see gcp.py)."""
import json
import os
import sys
import gcp

P = gcp.PROJECT
NUM = "372523579293"
REGION = "europe-west3"
IMAGE = sys.argv[1]
INGRESS = sys.argv[2] if len(sys.argv) > 2 else "INGRESS_TRAFFIC_ALL"
WEB_URL = f"https://docflow-web-{NUM}.{REGION}.run.app"
CONN = f"{P}:{REGION}:docflow-db"


def env(name, value):
    return {"name": name, "value": value}


def secret(name, sid):
    return {"name": name, "valueSource": {"secretKeyRef": {"secret": sid, "version": "latest"}}}


service = {
    "ingress": INGRESS,
    "labels": {"app": "docflow"},
    "template": {
        "serviceAccount": f"docflow-demo@{P}.iam.gserviceaccount.com",
        # Scale to zero; one instance only (in-memory login limiter and the 2 worker threads live there)
        "scaling": {"minInstanceCount": 0, "maxInstanceCount": 1},
        "timeout": "300s",
        "maxInstanceRequestConcurrency": 40,
        "volumes": [{"name": "cloudsql", "cloudSqlInstance": {"instances": [CONN]}}],
        "containers": [{
            "image": IMAGE,
            "ports": [{"containerPort": 8000}],
            # cpuIdle=false: CPU stays on while the instance lives, so background processing continues
            # after the upload request has returned
            "resources": {"limits": {"cpu": "1", "memory": "1Gi"}, "cpuIdle": False, "startupCpuBoost": True},
            "volumeMounts": [{"name": "cloudsql", "mountPath": "/cloudsql"}],
            "env": [
                secret("DATABASE_URL", "docflow-database-url"),
                secret("ADMIN_PASSWORD", "docflow-admin-password"),
                # ADMIN_EMAIL only matters on the very first start (empty database); after that the
                # admin lives in the database, so the address is passed in, not kept in code
                *([env("ADMIN_EMAIL", os.environ["ADMIN_EMAIL"])] if os.environ.get("ADMIN_EMAIL") else []),
                env("ADMIN_NAME", "Aziz Chihaoui"),
                env("VERTEX_PROJECT", P),
                env("VERTEX_LOCATION", "eu"),
                # 3.8 Flash in the EU region was overloaded for hours (429 / stalls) on 24 + 26 Oct;
                # 3.5 Flash-Lite answers in ~1 s there and scored 14/14 in the live evaluation (26 Oct).
                env("LLM_MODEL", "google/gemini-3.5-flash-lite"),
                env("LLM_REASONING_EFFORT", "low"),
                env("LLM_MONTHLY_COST_LIMIT_USD", "5"),
                env("LLM_DAILY_REQUEST_LIMIT", "150"),
                env("STORE_FILES_IN_DB", "true"),
                env("UPLOAD_DIR", "/tmp/docflow/uploads"),
                env("EXPORT_DIR", "/tmp/docflow/exports"),
                # Browser origins allowed by the CSRF check: the Firebase address and the Cloud Run URLs
                env("CORS_ORIGINS", ",".join([
                    "https://docflow-aziz.web.app", "https://docflow-aziz.firebaseapp.com",
                    WEB_URL, "https://docflow-web-7oyobsn32q-ey.a.run.app"])),
                env("SESSION_COOKIE", "__session"),  # the only cookie Firebase Hosting passes through
                env("COOKIE_SECURE", "true"),
                env("API_DOCS", "false"),
            ],
        }],
    },
}

base = f"https://run.googleapis.com/v2/projects/{P}/locations/{REGION}/services"
code, existing = gcp.call("GET", f"{base}/docflow-api")
if code == 200:
    code, op = gcp.call("PATCH", f"{base}/docflow-api", service)
else:
    code, op = gcp.call("POST", f"{base}?serviceId=docflow-api", service)
print("deploy request:", code, op.get("error", {}).get("message", "accepted"))
if code != 200:
    sys.exit(1)
if code == 200:
    op = gcp.wait_op(f"https://run.googleapis.com/v2/{op['name']}", 900, 5)
    print("operation:", "error: " + json.dumps(op["error"])[:400] if op.get("error") else "done")
    if op.get("error"):
        sys.exit(1)  # a failed deploy must fail the GitHub Actions run
    code, svc = gcp.call("GET", f"{base}/docflow-api")
    print("url:", svc.get("uri"), "| ingress:", svc.get("ingress"), "| ready:",
          [c.get("state") for c in svc.get("conditions", []) if c.get("type") == "Ready"] or svc.get("terminalCondition", {}).get("state"))
