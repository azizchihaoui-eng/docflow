"""Tiny REST helper for Google Cloud calls in the private DocFlow project only.

Refuses to do anything unless the Application Default Credentials belong to the account in
DOCFLOW_GCP_ACCOUNT – so nothing can ever run with a wrong (e.g. work) Google account.
In GitHub Actions the credentials are the private project's docflow-deployer account (setup_ci.py).
Usage: python gcp.py METHOD URL [JSON_BODY | @file.json]
"""
import json
import os
import sys
import time

import google.auth
import requests
from google.auth.transport.requests import Request

PROJECT = "project-c6aead30-6c55-4a19-bf3"
# The account is not in code; unset means every local call is refused
EXPECTED = os.environ.get("DOCFLOW_GCP_ACCOUNT", "")
DEPLOYER = f"docflow-deployer@{PROJECT}.iam.gserviceaccount.com"

_creds = None


def token() -> str:
    global _creds
    if _creds is None:
        _creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    if not _creds.valid:
        _creds.refresh(Request())
        # GitHub Actions: the deployer account of this project, obtained via Workload Identity Federation
        if getattr(_creds, "service_account_email", None) == DEPLOYER:
            return _creds.token
        who = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"access_token": _creds.token}).json()
        if not EXPECTED or who.get("email") != EXPECTED:
            sys.exit(f"REFUSED: credentials belong to {who.get('email')!r}, not DOCFLOW_GCP_ACCOUNT={EXPECTED!r}")
    return _creds.token


def call(method: str, url: str, body=None, ok_codes=(200,)):
    r = requests.request(method, url, json=body, timeout=120,
                         headers={"Authorization": f"Bearer {token()}", "x-goog-user-project": PROJECT})
    try:
        data = r.json()
    except ValueError:
        data = {"_text": r.text[:500]}
    return r.status_code, data


def wait_op(url: str, timeout_s: int = 1200, every: int = 10):
    """Poll a long-running operation URL until done."""
    end = time.time() + timeout_s
    while time.time() < end:
        code, op = call("GET", url)
        if op.get("done") or op.get("status") == "DONE":
            return op
        time.sleep(every)
    return {"error": "timeout waiting for operation"}


if __name__ == "__main__":
    method, url = sys.argv[1], sys.argv[2]
    body = None
    if len(sys.argv) > 3:
        arg = sys.argv[3]
        body = json.load(open(arg[1:], encoding="utf-8")) if arg.startswith("@") else json.loads(arg)
    code, data = call(method, url, body)
    print(code)
    print(json.dumps(data, indent=1, ensure_ascii=False)[:4000])
