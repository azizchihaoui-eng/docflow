"""Free, short address for the demo: Firebase Hosting (<site>.web.app) forwards everything to the
docflow-web Cloud Run service. Run again after every frontend deploy – a new release also clears
Firebase's CDN cache, so browsers never get old HTML that points to deleted JS files."""
import json
import sys

import gcp

P = gcp.PROJECT
SITES = sys.argv[1:] or ["docflow-aziz", "docflow-chihaoui", "docflow-aziz-demo"]
H = "https://firebasehosting.googleapis.com/v1beta1"

# Use the first site name that is free (or already ours)
site = None
for name in SITES:
    code, r = gcp.call("GET", f"{H}/projects/{P}/sites/{name}")
    if code == 200:
        site = name
        break
    code, r = gcp.call("POST", f"{H}/projects/{P}/sites?siteId={name}", {})
    print("create site", name, code, r.get("error", {}).get("message", "ok"))
    if code == 200:
        site = name
        break
if not site:
    sys.exit("no site name available")

config = {"rewrites": [{"glob": "**", "run": {"serviceId": "docflow-web", "region": "europe-west3"}}]}
code, v = gcp.call("POST", f"{H}/sites/{site}/versions", {"config": config})
print("version:", code, v.get("error", {}).get("message", v.get("name")))
if code != 200:
    sys.exit(1)
code, v = gcp.call("PATCH", f"{H}/{v['name']}?update_mask=status", {"status": "FINALIZED"})
print("finalize:", code, v.get("error", {}).get("message", v.get("status")))
if code != 200:
    sys.exit(1)
code, rel = gcp.call("POST", f"{H}/sites/{site}/releases?versionName={v['name']}", {})
print("release:", code, rel.get("error", {}).get("message", "ok"))
if code != 200:
    sys.exit(1)
print(f"URL: https://{site}.web.app")
