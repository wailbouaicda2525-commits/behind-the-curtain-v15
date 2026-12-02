#!/usr/bin/env python3
"""Idempotently sync the BTC pulse wake-up to cron-job.org.

Never prints API keys or the cron-job.org job payload (which contains the dispatch PAT).
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
import time
from typing import Any

import requests

OWNER = "wailbouaicda2525-commits"
REPO = "behind-the-curtain-v15"
WORKFLOW = "napoleon_vvs_pulse.yml"
TITLE = "Arena • Behind The Curtain pulse wake-up (every 15 min UTC)"
CRON_API = "https://api.cron-job.org"
GITHUB_API = "https://api.github.com"


def require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Required GitHub Actions secret {name} is not configured")
    return value


def api_request(method: str, url: str, *, headers: dict[str, str], json_body: dict | None = None,
                label: str, session: Any = requests) -> dict:
    """Retry transient errors and keep response/request bodies out of logs."""
    for attempt in range(1, 6):
        try:
            response = session.request(method, url, headers=headers, json=json_body, timeout=30)
        except requests.RequestException as exc:
            if attempt == 5:
                raise RuntimeError(f"{label} network request failed ({type(exc).__name__})") from None
            time.sleep(min(2 * attempt, 10))
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 5:
            try:
                retry_after = float(response.headers.get("Retry-After", 2 * attempt))
            except (ValueError, TypeError):
                retry_after = 2 * attempt
            time.sleep(max(1, min(retry_after, 15)))
            continue
        if response.status_code >= 400:
            # Do not print response text: cron-job.org may echo stored headers/payloads.
            raise RuntimeError(f"{label} returned HTTP {response.status_code}")
        try:
            return response.json() if response.content else {}
        except (ValueError, requests.JSONDecodeError):
            return {}
    raise RuntimeError(f"{label} failed after retry limit")


def dispatch_url() -> str:
    return f"{GITHUB_API}/repos/{OWNER}/{REPO}/actions/workflows/{WORKFLOW}/dispatches"


def cron_payload(dispatch_pat: str) -> dict:
    body = json.dumps({"ref": "main", "inputs": {"external_cron": "true"}}, separators=(",", ":"))
    return {"job": {
        "enabled": True,
        "title": TITLE,
        "url": dispatch_url(),
        "saveResponses": True,
        "requestTimeout": 60,
        "redirectSuccess": False,
        "requestMethod": 1,
        "schedule": {
            "timezone": "UTC", "expiresAt": 0,
            "hours": [-1], "mdays": [-1], "minutes": [0, 15, 30, 45],
            "months": [-1], "wdays": [-1],
        },
        "notification": {
            "onFailure": True, "onFailureCount": 1,
            "onSuccess": False, "onDisable": True, "onSslCertExpiry": False,
        },
        "extendedData": {"headers": {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {dispatch_pat}",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        }, "body": body},
    }}


def verify_github_workflow(dispatch_pat: str, session: Any = requests) -> None:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {dispatch_pat}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    route = f"{GITHUB_API}/repos/{OWNER}/{REPO}/actions/workflows/{WORKFLOW}"
    data = api_request("GET", route, headers=headers, label="GitHub workflow verification", session=session)
    if str(data.get("state", "")).lower() != "active":
        raise RuntimeError("GitHub pulse workflow is not active")


def sync(cron_key: str, dispatch_pat: str, session: Any = requests) -> dict:
    verify_github_workflow(dispatch_pat, session)
    headers = {"Authorization": f"Bearer {cron_key}", "Content-Type": "application/json"}
    listing = api_request("GET", f"{CRON_API}/jobs", headers=headers, label="cron-job.org list", session=session)
    matches = [job for job in listing.get("jobs", []) if str(job.get("title", "")).strip() == TITLE]
    payload = cron_payload(dispatch_pat)
    if matches:
        # Prefer enabled job and then the smallest stable job ID; delete only exact-title duplicates.
        matches.sort(key=lambda row: (not bool(row.get("enabled")), int(row.get("jobId", 0))))
        primary = matches[0]
        job_id = int(primary["jobId"])
        api_request("PATCH", f"{CRON_API}/jobs/{job_id}", headers=headers, json_body=payload,
                    label="cron-job.org update", session=session)
        action = "updated"
        for duplicate in matches[1:]:
            api_request("DELETE", f"{CRON_API}/jobs/{int(duplicate['jobId'])}", headers=headers,
                        label="cron-job.org duplicate cleanup", session=session)
            time.sleep(1)
    else:
        created = api_request("PUT", f"{CRON_API}/jobs", headers=headers, json_body=payload,
                              label="cron-job.org create", session=session)
        job_id = int(created.get("jobId", 0))
        action = "created"

    verified = api_request("GET", f"{CRON_API}/jobs", headers=headers,
                           label="cron-job.org verification", session=session)
    active = [job for job in verified.get("jobs", [])
              if str(job.get("title", "")).strip() == TITLE and bool(job.get("enabled"))]
    if len(active) != 1:
        raise RuntimeError(f"Expected exactly one enabled BTC cron trigger; found {len(active)}")
    job = active[0]
    # Only safe, non-secret metadata is persisted or printed.
    return {
        "synced_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "provider": "cron-job.org",
        "repository": f"{OWNER}/{REPO}",
        "workflow": WORKFLOW,
        "github_trigger_mode": "workflow_dispatch external_cron=true (due-check only)",
        "job_id": int(job.get("jobId", job_id)),
        "title": TITLE,
        "enabled": True,
        "schedule_utc": "every 15 minutes",
        "next_execution": job.get("nextExecution"),
        "notifications_on_failure": True,
        "credentials_in_receipt": False,
    }


def main() -> None:
    result = sync(require("CRONJOB_API_KEY"), require("GH_DISPATCH_PAT"))
    output = Path("state/cronjob_org_btc_pulse_sync_receipt.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
