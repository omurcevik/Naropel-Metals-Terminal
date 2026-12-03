import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["NAROPEL_DB"] = "sqlite:///" + os.path.join(_tmp, "test.db")
os.environ["NAROPEL_ADMIN_PASSWORD"] = "admin123"
os.environ["NAROPEL_SECRET"] = "test-secret"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "Admin", "password": "admin123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = "Bearer " + r.json()["token"]
        yield c
