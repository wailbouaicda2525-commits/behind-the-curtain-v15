import json

from sync_cronjob_org_btc_pulse import TITLE, cron_payload, dispatch_url, sync


class Response:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body or {}
        self.content = json.dumps(self._body).encode()
        self.headers = {}

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, jobs):
        self.jobs = jobs
        self.calls = []

    def request(self, method, url, headers, json=None, timeout=30):
        self.calls.append((method, url, headers, json))
        if url.endswith("/actions/workflows/napoleon_vvs_pulse.yml"):
            return Response(body={"state": "active"})
        if url.endswith("/jobs") and method == "GET":
            return Response(body={"jobs": self.jobs})
        if url.endswith("/jobs") and method == "PUT":
            self.jobs = [{"jobId": 72, "title": TITLE, "enabled": True, "nextExecution": 123}]
            return Response(body={"jobId": 72})
        if "/jobs/" in url and method == "PATCH":
            job_id = int(url.rsplit("/", 1)[1])
            self.jobs = [{"jobId": job_id, "title": TITLE, "enabled": True, "nextExecution": 123}]
            return Response()
        if "/jobs/" in url and method == "DELETE":
            return Response()
        raise AssertionError((method, url))


def test_payload_is_a_non_forcing_dispatch_every_15_minutes():
    payload = cron_payload("secret-value")['job']
    assert payload["url"] == dispatch_url()
    assert payload["schedule"]["minutes"] == [0, 15, 30, 45]
    assert payload["schedule"]["timezone"] == "UTC"
    assert json.loads(payload["extendedData"]["body"]) == {
        "ref": "main", "inputs": {"external_cron": "true"}
    }
    assert "publish_now" not in payload["extendedData"]["body"]
    assert payload["notification"]["onFailure"] is True


def test_sync_creates_and_verifies_exactly_one_enabled_job_without_storing_secret():
    session = FakeSession([])
    receipt = sync("cron-key", "dispatch-pat", session)
    assert receipt["job_id"] == 72
    assert receipt["enabled"] is True
    assert receipt["credentials_in_receipt"] is False
    assert "cron-key" not in repr(receipt)
    assert "dispatch-pat" not in repr(receipt)
    assert any(call[0] == "PUT" for call in session.calls)


def test_sync_updates_primary_and_deletes_only_exact_title_duplicates():
    session = FakeSession([
        {"jobId": 20, "title": TITLE, "enabled": True},
        {"jobId": 21, "title": TITLE, "enabled": False},
        {"jobId": 22, "title": "Unrelated user job", "enabled": True},
    ])
    receipt = sync("cron-key", "dispatch-pat", session)
    assert receipt["job_id"] == 20
    assert any(call[0] == "PATCH" and call[1].endswith("/20") for call in session.calls)
    assert any(call[0] == "DELETE" and call[1].endswith("/21") for call in session.calls)
    assert not any(call[0] == "DELETE" and call[1].endswith("/22") for call in session.calls)
