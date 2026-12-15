from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app

client = TestClient(app)


class _OkDb:
    def execute(self, *_):
        return 1


class _BrokenDb:
    def execute(self, *_):
        raise RuntimeError("down")


def test_health():
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_ready_ok():
    app.dependency_overrides[get_db] = lambda: _OkDb()
    try:
        r = client.get("/api/v1/ready")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and r.json()["database"] == "up"


def test_ready_db_down():
    app.dependency_overrides[get_db] = lambda: _BrokenDb()
    try:
        r = client.get("/api/v1/ready")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503


def test_error_shape():
    r = client.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "http_error"
