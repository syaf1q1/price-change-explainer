import json

import pytest

from pce.app import State, create_app
from pce.config import save_settings


@pytest.fixture
def client(monkeypatch):
    save_settings({"LLM_API_KEY": "sk-test-1234567890abcd", "PCE_USE_SAMPLE": "1"})
    st = State()
    app = create_app(st)
    c = app.test_client()
    c.environ_base["REMOTE_ADDR"] = "127.0.0.1"
    return c, st


def test_security_headers_and_pages(client):
    c, st = client
    r = c.get("/", base_url="http://127.0.0.1:8765")
    assert r.status_code == 200 and b"RICE COOKER 1.8L" in r.data
    for h in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options"):
        assert h in r.headers
    assert c.get("/product/200001", base_url="http://127.0.0.1:8765").status_code == 200
    assert c.get("/product/999999", base_url="http://127.0.0.1:8765").status_code == 404
    assert c.get("/issues", base_url="http://127.0.0.1:8765").status_code == 200


def test_full_key_never_reaches_the_browser(client):
    c, _ = client
    html = c.get("/setup", base_url="http://127.0.0.1:8765").data.decode()
    assert "sk-test-1234567890abcd" not in html and "abcd" in html


def test_remote_and_rebinding_requests_are_refused(client):
    c, _ = client
    assert c.get("/", base_url="http://evil.example:8765").status_code == 403
    assert c.get("/", base_url="http://127.0.0.1:8765", environ_base={"REMOTE_ADDR": "10.0.0.5"}).status_code == 403


def test_post_needs_csrf_token(client):
    c, st = client
    r = c.post("/api/setup/save", json={}, base_url="http://127.0.0.1:8765")
    assert r.status_code == 403
    r = c.post("/api/setup/save", json={"use_sample": True}, base_url="http://127.0.0.1:8765",
               headers={"X-CSRF-Token": st.csrf})
    assert r.status_code == 400 and "Test key" in r.get_json()["message"]   # key must pass the test first


def test_supplier_text_is_escaped(client, monkeypatch):
    c, st = client
    ds = st.get_dataset()
    entry = ds.prices["100018"][0]
    entry.remark = "<script>alert(1)</script>"
    html = c.get("/product/200001", base_url="http://127.0.0.1:8765").data.decode()
    assert "<script>alert(1)</script>" not in html


def test_request_size_is_limited(client):
    c, st = client
    r = c.post("/api/setup/check-folders", data=json.dumps({"x": "a" * 100000}), content_type="application/json",
               base_url="http://127.0.0.1:8765", headers={"X-CSRF-Token": st.csrf})
    assert r.status_code == 413


def test_health(client):
    c, _ = client
    data = c.get("/api/health", base_url="http://127.0.0.1:8765").get_json()
    assert data["status"] == "ok" and data["data_loaded"]


def test_dotenv_inline_comments(tmp_path):
    from pce.config import _read_dotenv
    p = tmp_path / ".env"
    p.write_text('A=300        # cap\nB=   # empty\nC="x # y"\nD=C:\data\exports\n', encoding="utf-8")
    assert _read_dotenv(p) == {"A": "300", "B": "", "C": "x # y", "D": "C:\data\exports"}
