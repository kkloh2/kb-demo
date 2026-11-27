"""The proxy (http.py): the sign-in (MSAL) and Graph both go through one requests.Session with
DATAHUB_SHAREPOINT_PROXY and DATAHUB_SHAREPOINT_CA_BUNDLE; the environment's proxy variables are ignored."""

import socket
import threading
import urllib.error
import urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import msal
import pytest
import requests

from app.core.config import get_settings
from app.knowledge_bases import http
from app.knowledge_bases.graph import Graph, GraphError
from app.knowledge_bases.token import CertificateTokenProvider, TokenUnavailable
from tests.knowledge_bases.fake_graph import LIBRARY_URL, FakeTokens
from tests.knowledge_bases.test_certificate_sign_in import FakeMsal, configured  # noqa: F401
from tests.knowledge_bases.test_knowledge_bases import _create, fake  # noqa: F401


class Proxy:
    """A forwarding HTTP proxy on localhost that records every URL it's asked for."""

    def __init__(self):
        self.seen: list[str] = []
        self.auth: list[str | None] = []
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                proxy.seen.append(self.path)
                proxy.auth.append(self.headers.get("Proxy-Authorization"))
                headers = {k: v for k, v in self.headers.items() if k.lower() not in ("proxy-authorization", "proxy-connection", "host")}
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                try:
                    res = opener.open(urllib.request.Request(self.path, headers=headers), timeout=10)
                    status, body, kind = res.status, res.read(), res.headers.get("Content-Type", "")
                except urllib.error.HTTPError as e:
                    status, body, kind = e.code, e.read(), e.headers.get("Content-Type", "")
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


@pytest.fixture
def proxy(monkeypatch):
    p = Proxy()
    monkeypatch.setattr(get_settings(), "sharepoint_proxy", p.url)
    yield p
    p.server.shutdown()


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --------------------------------------------------------------------------- the session


def test_the_session_uses_only_the_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("HTTPS_PROXY", "http://from-the-environment:3128")
    s = get_settings()
    monkeypatch.setattr(s, "sharepoint_proxy", "http://proxy.corp:8080")
    monkeypatch.setattr(s, "sharepoint_ca_bundle", tmp_path / "ca.pem")
    session = http.session()
    assert session.proxies == {"http": "http://proxy.corp:8080", "https": "http://proxy.corp:8080"}
    assert session.trust_env is False and session.verify == str(tmp_path / "ca.pem")
    assert http.session() is session  # shared while the settings stay the same
    monkeypatch.setattr(s, "sharepoint_proxy", "")
    assert http.session() is not session and http.session().proxies == {}


def test_the_proxy_password_never_shows():
    assert http.safe_proxy("http://svc:s3cret@proxy.corp:8080") == "http://proxy.corp:8080"
    assert http.safe_proxy("http://proxy.corp:8080") == "http://proxy.corp:8080"


# --------------------------------------------------------------------------- Graph through the proxy


def test_graph_calls_and_downloads_go_through_the_proxy(client, login, fake, proxy):
    kb = _create(client, login("admin"), fake, ("+", "/Policies"))
    assert any("/shares/" in u for u in proxy.seen)
    assert any(u.endswith("/content") for u in proxy.seen)  # the file downloads too
    assert all(u.startswith(fake.base_url) for u in proxy.seen)
    assert (Path(kb["staging_path"]) / "Policies" / "Credit.pdf").read_bytes() == b"credit v1"


def test_proxy_credentials_are_sent_to_the_proxy_only(fake, proxy, monkeypatch):
    monkeypatch.setattr(get_settings(), "sharepoint_proxy", proxy.url.replace("http://", "http://svc:s3cret@"))
    Graph(provider=FakeTokens(fake)).resolve_library(LIBRARY_URL)
    assert proxy.auth and all(a and a.startswith("Basic ") for a in proxy.auth)


def test_an_unreachable_proxy_is_reported_without_its_password(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "sharepoint_proxy", f"http://svc:s3cret@127.0.0.1:{_closed_port()}")
    with pytest.raises(GraphError) as e:
        Graph(provider=FakeTokens(fake)).resolve_library(LIBRARY_URL)
    assert "proxy http://127.0.0.1:" in e.value.message and "s3cret" not in e.value.message


# --------------------------------------------------------------------------- MSAL through the proxy


def test_msal_gets_the_wrapped_session(configured, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "sharepoint_proxy", "http://proxy.corp:8080")
    CertificateTokenProvider().get()
    [app] = FakeMsal.made
    assert isinstance(app.http_client, http.MsalHttpClient)
    assert app.http_client.session is http.session()
    assert app.http_client.session.proxies["https"] == "http://proxy.corp:8080"


def test_the_wrapper_applies_the_timeout():
    calls = []

    class Session:
        def post(self, url, **kw):
            calls.append(("post", url, kw))

        def get(self, url, **kw):
            calls.append(("get", url, kw))

    client = http.MsalHttpClient(Session(), (7, 7))
    client.post("https://login/x", data={"a": 1})
    client.get("https://login/y", timeout=3)
    assert calls[0][2]["timeout"] == (7, 7) and calls[0][2]["data"] == {"a": 1}
    assert calls[1][2]["timeout"] == 3  # MSAL's own timeout, when it gives one, wins


def test_msal_network_trouble_is_a_readable_sign_in_error(configured, monkeypatch):  # noqa: F811
    class Broken(FakeMsal):
        def acquire_token_for_client(self, scopes):
            raise requests.exceptions.ProxyError("Tunnel connection failed: 407 Proxy Authentication Required")

    monkeypatch.setattr(msal, "ConfidentialClientApplication", Broken)
    monkeypatch.setattr(get_settings(), "sharepoint_proxy", "http://svc:s3cret@proxy.corp:8080")
    with pytest.raises(TokenUnavailable) as e:
        CertificateTokenProvider().get()
    assert "proxy http://proxy.corp:8080 needs a valid user name and password" in str(e.value)
    assert "s3cret" not in str(e.value)
