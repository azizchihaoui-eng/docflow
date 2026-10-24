"""Create/update the frontend Cloud Run service and the IAM wiring (private project only, see gcp.py)."""
import json, sys
import gcp

P = gcp.PROJECT
REGION = "europe-west3"
IMAGE = sys.argv[1]
BACKEND = "https://docflow-api-7oyobsn32q-ey.a.run.app"
base = f"https://run.googleapis.com/v2/projects/{P}/locations/{REGION}/services"
WEB_SA = f"docflow-web@{P}.iam.gserviceaccount.com"

service = {
    "ingress": "INGRESS_TRAFFIC_ALL",
    "labels": {"app": "docflow"},
    "template": {
        "serviceAccount": WEB_SA,
        "scaling": {"minInstanceCount": 0, "maxInstanceCount": 2},
        "timeout": "300s",
        "containers": [{
            "image": IMAGE,
            "ports": [{"containerPort": 3000}],
            "resources": {"limits": {"cpu": "1", "memory": "512Mi"}, "cpuIdle": True, "startupCpuBoost": True},
            "env": [{"name": "BACKEND_URL", "value": BACKEND}, {"name": "BACKEND_AUTH", "value": "google"}],
        }],
    },
}
code, _ = gcp.call("GET", f"{base}/docflow-web")
code, op = (gcp.call("PATCH", f"{base}/docflow-web", service) if code == 200
            else gcp.call("POST", f"{base}?serviceId=docflow-web", service))
print("deploy:", code, op.get("error", {}).get("message", "accepted"))
if code != 200:
    sys.exit(1)
if code == 200:
    op = gcp.wait_op(f"https://run.googleapis.com/v2/{op['name']}", 900, 5)
    print("op:", json.dumps(op.get("error"))[:400] if op.get("error") else "done")
    if op.get("error"):
        sys.exit(1)  # a failed deploy must fail the GitHub Actions run

def add_binding(svc, role, member):
    c, pol = gcp.call("GET", f"{base}/{svc}:getIamPolicy")
    b = pol.setdefault("bindings", [])
    if any(x["role"] == role and member in x["members"] for x in b):
        return  # already set (GitHub Actions may deploy, but not change who can call the services)
    for x in b:
        if x["role"] == role:
            if member not in x["members"]:
                x["members"].append(member)
            break
    else:
        b.append({"role": role, "members": [member]})
    c, r = gcp.call("POST", f"{base}/{svc}:setIamPolicy", {"policy": pol})
    print(f"{svc} {role} {member}:", c, r.get("error", {}).get("message", "ok"))

# backend: only the frontend's service account may call it
add_binding("docflow-api", "roles/run.invoker", f"serviceAccount:{WEB_SA}")
# frontend: public website (the app itself requires login)
add_binding("docflow-web", "roles/run.invoker", "allUsers")
c, s = gcp.call("GET", f"{base}/docflow-web")
print("url:", s.get("uri"), s.get("urls"))
