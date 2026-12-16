"""The CI-run download follows the artifact redirect without the API token."""

from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location(
        "real_machine_run", ROOT / "scripts" / "real_machine_run.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ci_mode_uses_the_universal_mac_zip_and_keeps_the_release_names():
    text = (ROOT / ".github" / "workflows" / "real-machine.yml").read_text(encoding="utf-8")
    assert "actions: read" in text
    assert "inputs.ci_run_id" in text
    assert "WhiteCliff-Mac.zip" in text
    assert "WhiteCliff-Mac-Apple-silicon.zip" in text
    assert "WhiteCliff-Mac-Intel.zip" in text
    assert "WhiteCliff-Windows.zip" in text
    script = _script()
    artifacts = [
        {"name": "smoke-arm64", "expired": False},
        {"name": "WhiteCliff-Mac", "expired": False},
        {"name": "WhiteCliff-Windows", "expired": False},
        {"name": "how-to-open-guides", "expired": False},
    ]
    mac = script._choose_artifact(artifacts, "WhiteCliff-Mac.zip")
    windows = script._choose_artifact(artifacts, "WhiteCliff-Windows.zip")
    old = script._choose_artifact(artifacts, "WhiteCliff-Mac-Intel.zip")
    assert mac["name"] == "WhiteCliff-Mac"
    assert windows["name"] == "WhiteCliff-Windows"
    assert old["name"] == "WhiteCliff-Mac"


def test_an_http_failure_names_the_status_and_host_and_not_the_token(monkeypatch):
    script = _script()
    secret = "token-value-not-for-logs"
    monkeypatch.setenv("GITHUB_TOKEN", secret)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(403)
            self.end_headers()

        def log_message(self, fmt, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/repos/x/actions/runs/1/artifacts"
        try:
            script._github(url)
            raised = None
        except Exception as exc:
            raised = exc
        assert raised is not None
        detail = script._safe_detail(raised)
        assert detail == "HTTP 403 from 127.0.0.1"
        assert secret not in detail
        assert "Bearer" not in detail
    finally:
        server.shutdown()


def test_the_artifact_zip_redirect_is_followed_without_the_token(monkeypatch):
    script = _script()
    secret = "token-value-not-for-logs"
    monkeypatch.setenv("GITHUB_TOKEN", secret)
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            host = self.headers.get("Host", "")
            if self.path.startswith("/api"):
                seen["api_auth"] = self.headers.get("Authorization")
                self.send_response(302)
                port = self.server.server_address[1]
                self.send_header("Location", f"http://localhost:{port}/blob?sig={secret}")
                self.end_headers()
                return
            seen["blob_auth"] = self.headers.get("Authorization")
            seen["blob_host"] = host
            if self.headers.get("Authorization"):
                self.send_response(400)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.end_headers()
            self.wfile.write(b"PK-zip")

        def log_message(self, fmt, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/api/zip"
        body = script._github(url)
        assert body == b"PK-zip"
        assert seen["api_auth"] == "Bearer " + secret
        assert seen["blob_auth"] is None
        assert secret not in json.dumps(seen["blob_host"])
    finally:
        server.shutdown()
