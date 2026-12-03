"""The Microsoft Graph token: Enterprise Data & Knowledge Portal signs in as an app with a certificate (MSAL client credentials).

    msal.ConfidentialClientApplication(
        client_id, authority=<authority host>/<tenant id>,
        validate_authority=False,
        client_credential={"private_key": <PEM key>, "thumbprint": <SHA-1 of the certificate>,
                           "passphrase": <if the key is encrypted>,
                           "public_certificate": <the certificate, only for subject name/issuer auth>})
    .acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])

Settings (PORTAL_…): SHAREPOINT_TENANT_ID, SHAREPOINT_CLIENT_ID, SHAREPOINT_PRIVATE_KEY_FILE (PEM),
SHAREPOINT_CERTIFICATE_FILE (.crt / PEM; its thumbprint is worked out from it), and optionally
SHAREPOINT_KEY_PASSPHRASE, SHAREPOINT_SEND_CERTIFICATE, SHAREPOINT_AUTHORITY_HOST, SHAREPOINT_SCOPE.

MSAL's HTTP goes through http.MsalHttpClient: the session shared with Graph, with
SHAREPOINT_PROXY, SHAREPOINT_CA_BUNDLE and the timeout (see http.py).

The key and certificate are read once and checked (they belong together, the certificate hasn't
expired). MSAL keeps the token in memory and asks Microsoft again when it's about to expire. When
Graph answers 401, get(refresh=True) starts over with an empty cache, so a new token is fetched.
Nothing is written to disk. Tests and other sources can plug in with set_token_provider().
"""

import threading
from datetime import UTC, datetime
from typing import Protocol

import requests

from app.core.config import get_settings
from app.knowledge_bases import http


class TokenUnavailable(Exception):
    pass


class TokenProvider(Protocol):
    def get(self, refresh: bool = False) -> str: ...


def _read(path, what: str) -> bytes:
    if path is None:
        raise TokenUnavailable(f"SharePoint sign-in isn't configured: set PORTAL_SHAREPOINT_{what}_FILE.")
    try:
        return path.read_bytes()
    except OSError as e:
        raise TokenUnavailable(f"Can't read the SharePoint {what.lower().replace('_', ' ')} file {path}: {e.strerror}.") from None


def load_credential() -> dict:
    """The client_credential for MSAL, from the key and certificate files, checked."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization

    s = get_settings()
    key_pem = _read(s.sharepoint_private_key_file, "PRIVATE_KEY")
    cert_pem = _read(s.sharepoint_certificate_file, "CERTIFICATE")
    passphrase = s.sharepoint_key_passphrase.encode() if s.sharepoint_key_passphrase else None
    try:
        key = serialization.load_pem_private_key(key_pem, password=passphrase)
    except TypeError:
        raise TokenUnavailable("The SharePoint private key is encrypted: set PORTAL_SHAREPOINT_KEY_PASSPHRASE.") from None
    except ValueError:
        raise TokenUnavailable("The SharePoint private key isn't a PEM key, or the passphrase is wrong.") from None
    try:
        cert = x509.load_pem_x509_certificate(cert_pem)
    except ValueError:
        raise TokenUnavailable("The SharePoint certificate file isn't a PEM certificate (.crt).") from None
    if cert.public_key().public_numbers() != key.public_key().public_numbers():
        raise TokenUnavailable("The SharePoint certificate doesn't belong to the private key.")
    if cert.not_valid_after_utc <= datetime.now(UTC):
        raise TokenUnavailable(f"The SharePoint certificate expired on {cert.not_valid_after_utc:%d %b %Y}.")
    credential = {
        "private_key": key_pem.decode("utf-8"),
        "thumbprint": cert.fingerprint(hashes.SHA1()).hex().upper(),  # what Azure lists for the certificate
    }
    if s.sharepoint_key_passphrase:
        credential["passphrase"] = s.sharepoint_key_passphrase
    if s.sharepoint_send_certificate:  # subject name/issuer auth: send the certificate itself (x5c)
        credential["public_certificate"] = cert_pem.decode("utf-8")
    return credential


class CertificateTokenProvider:
    """App-only Graph tokens from msal.ConfidentialClientApplication with a certificate."""

    def __init__(self):
        self._app = None
        self._lock = threading.Lock()  # syncs run in threads

    def _application(self):
        import msal

        s = get_settings()
        missing = [name for name, value in (("TENANT_ID", s.sharepoint_tenant_id), ("CLIENT_ID", s.sharepoint_client_id))
                   if not value.strip()]
        if missing:
            raise TokenUnavailable("SharePoint sign-in isn't configured: set "
                                   + " and ".join(f"PORTAL_SHAREPOINT_{m}" for m in missing) + ".")
        credential = load_credential()
        try:
            return msal.ConfidentialClientApplication(
                s.sharepoint_client_id.strip(),
                authority=f"{s.sharepoint_authority_host.rstrip('/')}/{s.sharepoint_tenant_id.strip()}",
                client_credential=credential,
                http_client=http.MsalHttpClient(http.session(), http.timeout()),
                validate_authority=False,  # don't ask Microsoft to vouch for the authority URL first
            )
        except requests.RequestException as e:  # MSAL looks the authority up while it starts
            raise TokenUnavailable(f"Couldn't reach Microsoft to sign in to SharePoint: {http.describe(e)}.") from None
        except Exception as e:  # e.g. an authority MSAL can't reach or doesn't accept
            raise TokenUnavailable(f"Couldn't set up the SharePoint sign-in: {e}") from None

    def get(self, refresh: bool = False) -> str:
        with self._lock:
            if self._app is None or refresh:  # after a 401: a fresh app, so no cached token is reused
                self._app = None
                self._app = self._application()
            try:
                result = self._app.acquire_token_for_client(scopes=[get_settings().sharepoint_scope])
            except requests.RequestException as e:
                self._app = None
                raise TokenUnavailable(f"Couldn't reach Microsoft to sign in to SharePoint: {http.describe(e)}.") from None
            except Exception as e:  # anything else inside MSAL
                self._app = None
                raise TokenUnavailable(f"Couldn't reach Microsoft to sign in to SharePoint: {e}") from None
        if "access_token" in result:
            return result["access_token"]
        reason = (result.get("error_description") or result.get("error") or "no reason given").splitlines()[0]
        raise TokenUnavailable(f"Microsoft refused the SharePoint sign-in: {reason}")


_provider: TokenProvider = CertificateTokenProvider()


def token_provider() -> TokenProvider:
    return _provider


def set_token_provider(provider: TokenProvider) -> None:
    global _provider
    _provider = provider
