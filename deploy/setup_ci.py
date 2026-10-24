"""One-time setup: let GitHub Actions deploy DocFlow without any stored key.

GitHub signs a short-lived token for each workflow run; Google (Workload Identity Federation) accepts
it only from this repository's main branch and exchanges it for the docflow-deployer service account.
That account may deploy the two Cloud Run services, push images and release Firebase Hosting –
nothing else (no database, no secrets, no IAM changes). Run once with the private account.
"""
import gcp

P = gcp.PROJECT
NUM = "372523579293"
REGION = "europe-west3"
REPO_ID = "1432302953"  # github.com/azizchihaoui-eng/docflow (the id survives renames, a name could be re-used)
DEPLOYER = f"docflow-deployer@{P}.iam.gserviceaccount.com"
IAM = "https://iam.googleapis.com/v1"


def show(what, code, r):
    print(what, code, r.get("error", {}).get("message", "ok") if isinstance(r, dict) else "")


def enable(api):
    show(f"enable {api}", *gcp.call("POST", f"https://serviceusage.googleapis.com/v1/projects/{P}/services/{api}:enable"))


def add_binding(get_url, set_url, role, member, get_method="POST"):
    code, pol = gcp.call(get_method, get_url, {} if get_method == "POST" else None)
    bindings = pol.setdefault("bindings", [])
    b = next((x for x in bindings if x["role"] == role and "condition" not in x), None)
    if b and member in b["members"]:
        print("already:", role, member)
        return
    if b:
        b["members"].append(member)
    else:
        bindings.append({"role": role, "members": [member]})
    show(f"grant {role} to {member}", *gcp.call("POST", set_url, {"policy": pol}))


for api in ("iamcredentials.googleapis.com", "sts.googleapis.com"):
    enable(api)

# 1. The deployer service account
code, r = gcp.call("POST", f"{IAM}/projects/{P}/serviceAccounts",
                   {"accountId": "docflow-deployer", "serviceAccount": {"displayName": "DocFlow – GitHub Actions deploy"}})
show("service account", code, r)

# 2. Its permissions
proj = f"https://cloudresourcemanager.googleapis.com/v1/projects/{P}"
for role in ("roles/run.developer",  # deploy new revisions (not change who may call them)
             "roles/firebasehosting.admin",  # release the Firebase site
             "roles/serviceusage.serviceUsageConsumer"):  # make API calls billed to this project
    add_binding(f"{proj}:getIamPolicy", f"{proj}:setIamPolicy", role, f"serviceAccount:{DEPLOYER}")
ar = f"https://artifactregistry.googleapis.com/v1/projects/{P}/locations/{REGION}/repositories/docflow"
add_binding(f"{ar}:getIamPolicy", f"{ar}:setIamPolicy", "roles/artifactregistry.writer",
            f"serviceAccount:{DEPLOYER}", get_method="GET")
# Cloud Run services run as these accounts – deploying them requires "act as"
for sa in ("docflow-demo", "docflow-web"):
    url = f"{IAM}/projects/{P}/serviceAccounts/{sa}@{P}.iam.gserviceaccount.com"
    add_binding(f"{url}:getIamPolicy", f"{url}:setIamPolicy", "roles/iam.serviceAccountUser", f"serviceAccount:{DEPLOYER}")

# 3. Trust GitHub: a pool + an OIDC provider that only accepts this repo's main branch
pools = f"{IAM}/projects/{P}/locations/global/workloadIdentityPools"
code, r = gcp.call("POST", f"{pools}?workloadIdentityPoolId=github", {"displayName": "GitHub Actions"})
show("pool", code, r)
if code == 200:
    gcp.wait_op(f"{IAM}/{r['name']}", 120, 3)
code, r = gcp.call("POST", f"{pools}/github/providers?workloadIdentityPoolProviderId=docflow", {
    "displayName": "docflow repo",
    "oidc": {"issuerUri": "https://token.actions.githubusercontent.com"},
    "attributeMapping": {"google.subject": "assertion.sub", "attribute.repository_id": "assertion.repository_id",
                         "attribute.ref": "assertion.ref"},
    "attributeCondition": f"assertion.repository_id == '{REPO_ID}' && assertion.ref == 'refs/heads/main'",
})
show("provider", code, r)
if code == 200:
    gcp.wait_op(f"{IAM}/{r['name']}", 120, 3)

# 4. Workflow runs of that repo may act as the deployer
member = f"principalSet://iam.googleapis.com/projects/{NUM}/locations/global/workloadIdentityPools/github/attribute.repository_id/{REPO_ID}"
url = f"{IAM}/projects/{P}/serviceAccounts/{DEPLOYER}"
add_binding(f"{url}:getIamPolicy", f"{url}:setIamPolicy", "roles/iam.workloadIdentityUser", member)

# 5. Keep only the 5 newest images per package (storage costs money; old images aren't needed)
code, r = gcp.call("PATCH", f"{ar}?updateMask=cleanupPolicies,cleanupPolicyDryRun", {
    "cleanupPolicyDryRun": False,
    "cleanupPolicies": {
        "keep-5-newest": {"id": "keep-5-newest", "action": "KEEP", "mostRecentVersions": {"keepCount": 5}},
        "delete-older": {"id": "delete-older", "action": "DELETE", "condition": {"olderThan": "86400s"}},
    },
})
show("image cleanup policy", code, r)
print("provider:", f"projects/{NUM}/locations/global/workloadIdentityPools/github/providers/docflow")
