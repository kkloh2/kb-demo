"""HTTP to Microsoft: the sign-in (MSAL) and Microsoft Graph share one requests.Session.

    DATAHUB_SHAREPOINT_PROXY       one proxy for every call, e.g. http://proxy.corp:8080 or
                                   http://user:password@proxy.corp:8080. Empty: no proxy.
    DATAHUB_SHAREPOINT_CA_BUNDLE   a PEM file of trusted CA certificates, for a proxy that inspects
                                   HTTPS. Empty: the usual trusted certificates.
    DATAHUB_GRAPH_TIMEOUT_SECONDS  connect and read timeout for each call.

Only these settings decide the route: the session ignores HTTP_PROXY / HTTPS_PROXY / NO_PROXY and
the other environment variables requests would otherwise read (trust_env = False).

MSAL gets the session wrapped in MsalHttpClient (ConfidentialClientApplication(http_client=...)).
MSAL then ignores its own proxies/verify/timeout arguments, so the wrapper applies them. Throttling
(429) and "unavailable" answers (503, 504) are retried a few times, honouring Retry-After.
"""

import threading
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.core.config import get_settings

_lock = threading.Lock()
_cached: tuple[tuple, requests.Session] | None = None


def safe_proxy(proxy: str) -> str:
    """The proxy URL without its user name and password, for messages and logs."""
    parts = urlsplit(proxy)
    if parts.username is None and parts.password is None:
        return proxy
    host = parts.hostname or ""
    if parts.port:
        host += f":{parts.port}"
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def _build(proxy: str, ca_bundle: Path | None) -> requests.Session:
    session = requests.Session()
    session.trust_env = False  # no HTTP(S)_PROXY / NO_PROXY / REQUESTS_CA_BUNDLE / .netrc from the environment
    if proxy:
        session.proxies = {"http": proxy, "https": proxy}
    if ca_bundle is not None:
        session.verify = str(ca_bundle)
    retry = Retry(total=3, connect=1, read=0, status=3, backoff_factor=0.5,
                  status_forcelist=(429, 503, 504), allowed_methods=frozenset({"GET", "POST"}),
                  respect_retry_after_header=True, raise_on_status=False)
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def session() -> requests.Session:
    """The shared session, rebuilt when the proxy or CA bundle setting changes."""
    global _cached
    s = get_settings()
    key = (s.sharepoint_proxy.strip(), s.sharepoint_ca_bundle)
    with _lock:
        if _cached is None or _cached[0] != key:
            if _cached is not None:
                _cached[1].close()
            _cached = (key, _build(*key))
        return _cached[1]


def timeout() -> tuple[int, int]:
    t = get_settings().graph_timeout_seconds
    return (t, t)


def describe(e: requests.RequestException) -> str:
    """A readable reason for a failed call. The proxy's password never appears in it."""
    proxy = get_settings().sharepoint_proxy.strip()
    if isinstance(e, requests.exceptions.ProxyError):
        text = f"the proxy {safe_proxy(proxy)} refused or couldn't be reached"
        if "407" in str(e):
            text = f"the proxy {safe_proxy(proxy)} needs a valid user name and password (407)"
    elif isinstance(e, requests.exceptions.SSLError):
        text = ("the secure connection couldn't be verified; if the proxy inspects HTTPS, "
                "set DATAHUB_SHAREPOINT_CA_BUNDLE to its CA certificate")
    elif isinstance(e, requests.exceptions.Timeout):
        text = "it took too long to answer"
    elif isinstance(e, requests.exceptions.ConnectionError):
        text = "couldn't connect" + (f" (through the proxy {safe_proxy(proxy)})" if proxy else "")
    else:
        text = str(e)
    if proxy and proxy != safe_proxy(proxy):
        text = text.replace(proxy, safe_proxy(proxy))
    return text


class MsalHttpClient:
    """MSAL's http_client: its get/post go through the shared session with the timeout."""

    def __init__(self, session: requests.Session, timeout: tuple[int, int]):
        self.session = session
        self.timeout = timeout

    def post(self, url, params=None, data=None, headers=None, **kwargs):
        kwargs.setdefault("timeout", self.timeout)
        return self.session.post(url, params=params, data=data, headers=headers, **kwargs)

    def get(self, url, params=None, headers=None, **kwargs):
        kwargs.setdefault("timeout", self.timeout)
        return self.session.get(url, params=params, headers=headers, **kwargs)

    def close(self):
        pass  # the session is shared with Graph; it lives as long as the settings it was built from
