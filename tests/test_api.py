import importlib

from fastapi.testclient import TestClient


def test_api_review_and_approval_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("FINOPSMIND_DATABASE_URL", f"sqlite:///{tmp_path / 'api.db'}")
    from finopsmind.api import app as app_module

    importlib.reload(app_module)
    client = TestClient(app_module.app)

    assert client.post("/api/demo/seed").json()["resources"] > 0
    review = client.post("/api/review", json={}).json()
    assert review["summary"]["findings"] > 0 and review["narrative_grounded"]
    assert client.get("/api/review/latest").json()["summary"] == review["summary"]

    pending = client.get("/api/approvals").json()
    assert pending
    first = pending[0]["id"]
    done = client.post(f"/api/approvals/{first}/approve", json={"approver": "hassan"}).json()
    assert done["approved_by"] == "hassan" and done["status"] != "pending_approval"
    assert client.post(f"/api/approvals/{first}/approve", json={"approver": "hassan"}).status_code == 400

    # A second review must not queue the same findings again.
    client.post("/api/review", json={})
    assert len(client.get("/api/approvals").json()) == len(pending) - 1
