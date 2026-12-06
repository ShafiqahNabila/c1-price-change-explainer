"""Web app: first-run setup, local-only access, CSRF, pages, settings loader."""
import json
import re

from pce import config
from pce.app import create_app


def client(monkeypatch, configured=True):
    if configured:
        monkeypatch.setenv("USE_SAMPLE_DATA", "true")
    app = create_app()
    app.testing = True
    return app.test_client()


def token(c):
    html = c.get("/setup").data
    return re.search(rb'name="csrf" content="(\w+)"', html).group(1).decode()


def test_first_run_goes_to_setup(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    c = client(monkeypatch, configured=False)
    r = c.get("/")
    assert r.status_code == 302 and "/setup" in r.headers["Location"]


def test_pages_and_headers(monkeypatch):
    c = client(monkeypatch)
    r = c.get("/")
    assert r.status_code == 200 and b"RICE COOKER 1.8L" in r.data
    assert r.headers["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert c.get("/product/200001").status_code == 200
    assert c.get("/product/abc").status_code == 404
    assert c.get("/issues").status_code == 200
    csv = c.get("/product/200001.csv").data.decode()
    assert "PriceList_100018_AIR_FRYER_BASKET.xlsx" in csv


def test_only_local_requests(monkeypatch):
    c = client(monkeypatch)
    assert c.get("/", environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 403
    assert c.post("/setup/save", environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 403


def test_explain_needs_csrf(monkeypatch):
    c = client(monkeypatch)
    assert c.post("/api/explain/200001", json={"use_ai": True}).status_code == 400
    t = token(c)
    r = c.post("/api/explain/200001", json={"use_ai": True}, headers={"X-CSRF-Token": t})
    assert r.status_code == 200 and r.json["meta"]["mode"] == "ai"


def test_setup_saves_settings_and_never_returns_key(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    c = client(monkeypatch, configured=False)
    t = token(c)
    r = c.post("/setup/save", json={"key": "sk-test-1234567890abcd", "sample": True}, headers={"X-CSRF-Token": t})
    assert r.json["ok"]
    saved = json.loads(config.settings_path().read_text())
    assert saved["USE_SAMPLE_DATA"] == "true"
    page = c.get("/setup").data.decode()
    assert "sk-test-1234567890abcd" not in page and "abcd" in page  # masked, last 4 only


def test_settings_order_env_first(monkeypatch):
    config.save_settings({"LLM_MODEL": "from-file"})
    assert config.get_settings()["LLM_MODEL"] == "from-file"
    monkeypatch.setenv("LLM_MODEL", "from-env")
    assert config.get_settings()["LLM_MODEL"] == "from-env"


def test_folder_check_messages(monkeypatch):
    c = client(monkeypatch)
    t = token(c)
    r = c.post("/setup/check-folders", json={"export_dir": "/nope", "company_dir": "/nope"}, headers={"X-CSRF-Token": t})
    assert not r.json["export_ok"] and "not found" in " ".join(r.json["messages"])
    r = c.post("/setup/check-folders", json={"sample": True}, headers={"X-CSRF-Token": t})
    assert r.json["export_ok"] and r.json["company_ok"]
