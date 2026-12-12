"""API contract tests for issue #41.

These pin the shared /api/v1 contract used by the desktop app, the web UI and local services:
versioned paths, authentication on every protected route, the error envelope, request IDs,
pagination, the version endpoint and the committed OpenAPI snapshot.
"""
import json
import os
import re
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/trinetra-contract-test.db")
os.environ["TESTING"] = "true"

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.app.api.contract import install_contract
from backend.app.main import app
from scripts.check_openapi_compat import breaking_changes
from scripts.export_openapi import SNAPSHOT, render

PREFIX = "/api/v1"
PUBLIC_ROUTES = {
    ("POST", f"{PREFIX}/auth/register"),
    ("POST", f"{PREFIX}/auth/login"),
    ("GET", f"{PREFIX}/meta"),
}


def _token(client):
    email = f"contract-{uuid.uuid4()}@example.com"
    return client.post(f"{PREFIX}/auth/register", json={"email": email, "password": "password123"}).json()["access_token"]


def _auth(client):
    return {"Authorization": f"Bearer {_token(client)}"}


def _assert_envelope(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert "detail" in body, "the legacy 'detail' field must be kept for existing clients"
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]


# --- versioning and the OpenAPI snapshot -------------------------------------------------------

def test_openapi_snapshot_is_current():
    committed = Path(SNAPSHOT).read_text(encoding="utf-8")
    assert render(app) == committed, "API changed: run `python -m scripts.export_openapi` and review the diff"


def test_every_api_route_is_versioned():
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path != "/health":
            assert route.path.startswith(PREFIX + "/"), route.path


def test_meta_is_public_and_reports_versions():
    with TestClient(app) as client:
        response = client.get(f"{PREFIX}/meta")
    assert response.status_code == 200
    body = response.json()
    assert body["current_api_version"] == "v1"
    assert "v1" in body["supported_api_versions"]
    assert re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?", body["product_version"])


# --- authentication ----------------------------------------------------------------------------

def _protected_routes():
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith(PREFIX):
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            if (method, route.path) not in PUBLIC_ROUTES:
                yield method, route.path


@pytest.mark.parametrize("method,path", list(_protected_routes()))
def test_protected_routes_reject_anonymous_requests(method, path):
    concrete = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
    with TestClient(app) as client:
        response = client.request(method, concrete, json={})
    _assert_envelope(response, 401, "unauthenticated")


# --- error envelope and request IDs -------------------------------------------------------------

def test_not_found_uses_envelope_and_keeps_detail():
    with TestClient(app) as client:
        response = client.get(f"{PREFIX}/watchlists/{uuid.uuid4()}", headers=_auth(client))
    _assert_envelope(response, 404, "not_found")
    assert response.json()["detail"] == "Watchlist not found"


def test_unknown_route_uses_envelope():
    with TestClient(app) as client:
        response = client.get(f"{PREFIX}/does-not-exist")
    _assert_envelope(response, 404, "not_found")


def test_validation_error_uses_envelope():
    with TestClient(app) as client:
        response = client.post(f"{PREFIX}/auth/login", json={})
    _assert_envelope(response, 422, "validation_failed")
    assert isinstance(response.json()["detail"], list)


def test_conflict_uses_envelope():
    with TestClient(app) as client:
        headers = _auth(client)
        wid = client.post(f"{PREFIX}/watchlists", json={"name": "Contract"}, headers=headers).json()["id"]
        response = client.post(f"{PREFIX}/watchlists/{wid}/activate", headers=headers)
    _assert_envelope(response, 409, "conflict")


def test_valid_request_id_is_echoed_and_invalid_one_replaced():
    with TestClient(app) as client:
        echoed = client.get("/health", headers={"X-Request-ID": "desk-123_ab.c"})
        replaced = client.get("/health", headers={"X-Request-ID": "bad id\r\ninjected"})
    assert echoed.headers["X-Request-ID"] == "desk-123_ab.c"
    assert replaced.headers["X-Request-ID"] != "bad id\r\ninjected"
    assert re.fullmatch(r"[0-9a-f]{32}", replaced.headers["X-Request-ID"])


def test_unhandled_error_returns_envelope_without_internals():
    probe = FastAPI()
    install_contract(probe)

    @probe.get("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    @probe.get("/teapot")
    def teapot():
        raise HTTPException(418, "short and stout")

    with TestClient(probe, raise_server_exceptions=False) as client:
        response = client.get("/boom")
        unknown_status = client.get("/teapot")
    _assert_envelope(response, 500, "internal_error")
    assert "secret internal detail" not in response.text
    _assert_envelope(unknown_status, 418, "http_error")


# --- pagination --------------------------------------------------------------------------------

def test_watchlist_list_pagination():
    with TestClient(app) as client:
        headers = _auth(client)
        for name in ("A", "B", "C"):
            client.post(f"{PREFIX}/watchlists", json={"name": name}, headers=headers)
        first = client.get(f"{PREFIX}/watchlists?limit=2", headers=headers)
        rest = client.get(f"{PREFIX}/watchlists?limit=2&offset=2", headers=headers)
        too_big = client.get(f"{PREFIX}/watchlists?limit=101", headers=headers)
        zero = client.get(f"{PREFIX}/watchlists?limit=0", headers=headers)
    assert first.status_code == 200 and len(first.json()) == 2
    assert first.headers["X-Total-Count"] == "3"
    assert len(rest.json()) == 1
    assert {w["id"] for w in first.json()}.isdisjoint({w["id"] for w in rest.json()})
    _assert_envelope(too_big, 422, "validation_failed")
    _assert_envelope(zero, 422, "validation_failed")


def test_watchlist_audit_pagination():
    with TestClient(app) as client:
        headers = _auth(client)
        wid = client.post(f"{PREFIX}/watchlists", json={"name": "Audited"}, headers=headers).json()["id"]
        client.post(f"{PREFIX}/watchlists/{wid}/validate", headers=headers)
        page = client.get(f"{PREFIX}/watchlists/{wid}/audit?limit=1", headers=headers)
    assert page.status_code == 200
    assert len(page.json()) == 1
    assert page.headers["X-Total-Count"] == "2"
    assert page.json()[0]["event_type"] == "WATCHLIST_VALIDATED"


# --- breaking-change checker -------------------------------------------------------------------

def _spec(paths):
    return {"openapi": "3.1.0", "paths": paths}


def test_compat_checker_flags_breaking_changes_only():
    old = _spec({
        "/a": {"get": {"parameters": [{"name": "q", "in": "query", "required": False}]}},
        "/b": {"post": {}},
    })
    additive = _spec({
        "/a": {"get": {"parameters": [{"name": "q", "in": "query", "required": False},
                                       {"name": "limit", "in": "query", "required": False}]}},
        "/b": {"post": {}},
        "/c": {"get": {}},
    })
    breaking = _spec({
        "/a": {"get": {"parameters": [{"name": "q", "in": "query", "required": True}]}},
    })
    assert breaking_changes(old, additive) == []
    problems = breaking_changes(old, breaking)
    assert any("POST /b" in p for p in problems)
    assert any("q" in p and "required" in p for p in problems)
