"""Moi route quan tri (/admin/*, kho van ban upload) phai tu choi tai khoan user thuong (403) va tai khoan chua dang nhap
(401) - kiem tren TOAN BO route cua app that, de route moi quen require_admin bi bat ngay."""
import re
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.main import create_app

ADMIN_PREFIXES = ("/admin", "/legal-docs/uploads")


def _admin_routes(app):
    """Lay tu OpenAPI schema (FastAPI moi boc router da include, khong duyet app.routes duoc)."""
    out = []
    for path, ops in app.openapi()["paths"].items():
        if not path.startswith(ADMIN_PREFIXES):
            continue
        concrete = re.sub(r"[{](\w*id\w*)[}]", lambda _: str(uuid.uuid4()), path)
        concrete = re.sub(r"[{]\w+[}]", "x", concrete)
        out += [(m.upper(), concrete) for m in ops]
    return out


@pytest.fixture
def client():
    app = create_app()

    async def no_db():
        yield None
    app.dependency_overrides[deps.db_session] = no_db
    return app, TestClient(app, raise_server_exceptions=False)


def test_admin_routes_exist(client):
    app, _ = client
    paths = {p for _, p in _admin_routes(app)}
    assert any(p.startswith("/admin/tax-rules") for p in paths)
    assert len(_admin_routes(app)) >= 10


def test_every_admin_route_rejects_normal_user(client):
    app, c = client

    async def as_user():
        return SimpleNamespace(id=uuid.uuid4(), role="user", email="u@example.com", is_active=True)
    app.dependency_overrides[deps.authenticated] = as_user
    bad = [(m, p, r.status_code) for m, p in _admin_routes(app)
           if (r := c.request(m, p, json={})).status_code != 403]
    assert not bad, f"route quan tri khong tra 403 cho user: {bad}"


def test_every_admin_route_requires_login(client):
    app, c = client
    bad = [(m, p, r.status_code) for m, p in _admin_routes(app) if (r := c.request(m, p, json={})).status_code != 401]
    assert not bad, f"route quan tri khong doi dang nhap: {bad}"


PUBLIC = {"/health", "/ready", "/auth/login", "/auth/register"}


def test_every_non_public_route_requires_login(client):
    app, c = client
    routes = []
    for path, ops in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        concrete = re.sub(r"[{](\w*id\w*)[}]", lambda _: str(uuid.uuid4()), path)
        concrete = re.sub(r"[{]\w+[}]", "x", concrete)
        routes += [(m.upper(), concrete) for m in ops]
    assert len(routes) >= 30
    bad = [(m, p, r.status_code) for m, p in routes if (r := c.request(m, p, json={})).status_code != 401]
    assert not bad, f"route khong doi dang nhap: {bad}"



def test_public_register_disabled_by_default(client):
    _, c = client
    r = c.post("/auth/register", json={"email": "x@example.com", "password": "Matkhau@123", "ten_ho": "Thử",
                                       "nhom_nganh": "hang_hoa"})
    assert r.status_code == 403 and "quản trị viên" in r.json()["detail"]
