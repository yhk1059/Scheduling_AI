"""Supabase Auth 요청과 응답 판정. 외부 서비스는 부르지 않는다."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib import error, request

import pytest

from backend import auth


def test_bearer_token():
    assert auth.bearer_token("Bearer test-token") == "test-token"
    assert auth.bearer_token("bearer test-token") == "test-token"


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer", "Bearer ", "Bearer   ", "Bearer one two"])
def test_bearer_token_rejects_invalid_header(header):
    with pytest.raises(auth.AuthRejected):
        auth.bearer_token(header)


@pytest.mark.parametrize(
    ("status", "body", "error_type"),
    [
        (200, b'{"id":"user-1"}', None),
        (401, b"", "AuthRejected"),
        (403, b"", "AuthRejected"),
        (302, b"", "AuthUnavailable"),
        (204, b"", "AuthUnavailable"),
        (429, b"", "AuthUnavailable"),
        (500, b"", "AuthUnavailable"),
        (200, b"not JSON", "AuthUnavailable"),
        (200, b"\xff", "AuthUnavailable"),
        (200, b"[]", "AuthUnavailable"),
        (200, b"{}", "AuthUnavailable"),
        (200, b'{"id":1}', "AuthUnavailable"),
        (200, b'{"id":""}', "AuthUnavailable"),
    ],
)
def test_fetch_user_id(status, body, error_type):
    received = []

    class AuthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append((self.path, self.headers.get("apikey"), self.headers.get("Authorization")))
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/redirected")
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(("127.0.0.1", 0), AuthHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        kwargs = {"url": f"http://127.0.0.1:{server.server_port}/", "anon_key": "public-key", "timeout": 1}
        try:
            if error_type is None:
                assert auth.fetch_user_id("test-token", **kwargs) == "user-1"
            else:
                with pytest.raises(getattr(auth, error_type)):
                    auth.fetch_user_id("test-token", **kwargs)
        finally:
            server.shutdown()
            thread.join()
    assert received == [("/auth/v1/user", "public-key", "Bearer test-token")]


@pytest.mark.parametrize("failure", [error.URLError("연결 실패"), TimeoutError()])
def test_fetch_user_id_handles_connection_failure(failure, monkeypatch):
    def fail(self, req, *, timeout):
        assert timeout == 5
        raise failure

    monkeypatch.setattr(request.OpenerDirector, "open", fail)
    with pytest.raises(auth.AuthUnavailable):
        auth.fetch_user_id("test-token", url="https://shop.example", anon_key="public-key", timeout=5)


def test_verify_token_uses_env_and_timeout(monkeypatch):
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", "https://shop.example")
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "public-key")

    def fetch(token, *, url, anon_key, timeout):
        assert (token, url, anon_key, timeout) == ("test-token", "https://shop.example", "public-key", 5)
        return "user-1"

    monkeypatch.setattr(auth, "fetch_user_id", fetch)
    assert auth.verify_token("test-token") == "user-1"


@pytest.mark.parametrize("missing", ["NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY"])
def test_verify_token_rejects_missing_env(missing, monkeypatch):
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", "https://shop.example")
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "public-key")
    monkeypatch.delenv(missing)
    with pytest.raises(auth.AuthConfigError):
        auth.verify_token("test-token")
