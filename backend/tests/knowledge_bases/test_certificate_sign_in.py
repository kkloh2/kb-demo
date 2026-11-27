"""Signing in to Microsoft Graph as an app with a certificate (token.py): the key and certificate
are checked and handed to msal.ConfidentialClientApplication (a fake one here, no network)."""

from datetime import UTC, datetime, timedelta

import msal
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.core.config import get_settings
from app.knowledge_bases.token import CertificateTokenProvider, TokenUnavailable


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _cert(key, *, days=365):
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "datahub-sharepoint")])
    now = datetime.now(UTC)
    return (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=2))
            .not_valid_after(now + timedelta(days=days)).sign(key, hashes.SHA256()))


def _key_pem(key, passphrase=None):
    enc = serialization.BestAvailableEncryption(passphrase.encode()) if passphrase else serialization.NoEncryption()
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc)


class FakeMsal:
    """Stands in for msal.ConfidentialClientApplication: records how it was built and what it was asked."""

    made: list["FakeMsal"] = []
    answer: dict = {"access_token": "graph-token", "token_type": "Bearer", "expires_in": 3599}

    def __init__(self, client_id, authority, client_credential, http_client=None, validate_authority=True):
        self.client_id, self.authority, self.credential = client_id, authority, client_credential
        self.validate_authority = validate_authority
        self.http_client = http_client
        self.asked: list[list[str]] = []
        FakeMsal.made.append(self)

    def acquire_token_for_client(self, scopes):
        self.asked.append(scopes)
        return dict(FakeMsal.answer)


@pytest.fixture
def configured(monkeypatch, tmp_path):
    key = _key()
    cert = _cert(key)
    (tmp_path / "sp.key").write_bytes(_key_pem(key))
    (tmp_path / "sp.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    s = get_settings()
    for name, value in (("sharepoint_tenant_id", "tenant-1"), ("sharepoint_client_id", "client-1"),
                        ("sharepoint_private_key_file", tmp_path / "sp.key"), ("sharepoint_certificate_file", tmp_path / "sp.crt"),
                        ("sharepoint_key_passphrase", ""), ("sharepoint_send_certificate", False)):
        monkeypatch.setattr(s, name, value)
    FakeMsal.made = []
    FakeMsal.answer = {"access_token": "graph-token", "token_type": "Bearer", "expires_in": 3599}
    monkeypatch.setattr(msal, "ConfidentialClientApplication", FakeMsal)
    return tmp_path, key, cert


def test_signs_in_with_the_key_and_the_certificates_thumbprint(configured):
    _, key, cert = configured
    assert CertificateTokenProvider().get() == "graph-token"
    [app] = FakeMsal.made
    assert (app.client_id, app.authority) == ("client-1", "https://login.microsoftonline.com/tenant-1")
    assert app.credential["thumbprint"] == cert.fingerprint(hashes.SHA1()).hex().upper()
    assert app.credential["private_key"].startswith("-----BEGIN PRIVATE KEY-----")
    assert "public_certificate" not in app.credential and "passphrase" not in app.credential
    assert app.asked == [["https://graph.microsoft.com/.default"]]
    assert app.validate_authority is False


def test_the_app_is_reused_and_a_401_starts_over(configured):
    provider = CertificateTokenProvider()
    provider.get()
    provider.get()
    assert len(FakeMsal.made) == 1  # MSAL's own cache serves the second one
    provider.get(refresh=True)
    assert len(FakeMsal.made) == 2  # a fresh app: no cached token after Graph said 401


def test_an_encrypted_key_and_sending_the_certificate(configured, monkeypatch):
    folder, key, _ = configured
    (folder / "sp.key").write_bytes(_key_pem(key, "s3cret"))
    with pytest.raises(TokenUnavailable, match="encrypted: set DATAHUB_SHAREPOINT_KEY_PASSPHRASE"):
        CertificateTokenProvider().get()
    monkeypatch.setattr(get_settings(), "sharepoint_key_passphrase", "wrong")
    with pytest.raises(TokenUnavailable, match="passphrase is wrong"):
        CertificateTokenProvider().get()
    monkeypatch.setattr(get_settings(), "sharepoint_key_passphrase", "s3cret")
    monkeypatch.setattr(get_settings(), "sharepoint_send_certificate", True)
    assert CertificateTokenProvider().get() == "graph-token"
    cred = FakeMsal.made[-1].credential
    assert cred["passphrase"] == "s3cret" and cred["public_certificate"].startswith("-----BEGIN CERTIFICATE-----")


def test_a_certificate_for_another_key_or_expired_is_refused(configured):
    folder, key, _ = configured
    (folder / "sp.crt").write_bytes(_cert(_key()).public_bytes(serialization.Encoding.PEM))
    with pytest.raises(TokenUnavailable, match="doesn't belong to the private key"):
        CertificateTokenProvider().get()
    (folder / "sp.crt").write_bytes(_cert(key, days=-1).public_bytes(serialization.Encoding.PEM))
    with pytest.raises(TokenUnavailable, match="certificate expired on"):
        CertificateTokenProvider().get()


@pytest.mark.parametrize("setting, value, message", [
    ("sharepoint_tenant_id", "", "set DATAHUB_SHAREPOINT_TENANT_ID"),
    ("sharepoint_client_id", " ", "set DATAHUB_SHAREPOINT_CLIENT_ID"),
    ("sharepoint_private_key_file", None, "set DATAHUB_SHAREPOINT_PRIVATE_KEY_FILE"),
    ("sharepoint_certificate_file", None, "set DATAHUB_SHAREPOINT_CERTIFICATE_FILE"),
])
def test_missing_settings_say_what_to_set(configured, monkeypatch, setting, value, message):
    monkeypatch.setattr(get_settings(), setting, value)
    with pytest.raises(TokenUnavailable, match=message):
        CertificateTokenProvider().get()


def test_unreadable_or_wrong_files(configured, monkeypatch):
    folder, _, _ = configured
    monkeypatch.setattr(get_settings(), "sharepoint_private_key_file", folder / "missing.key")
    with pytest.raises(TokenUnavailable, match="Can't read the SharePoint private key file"):
        CertificateTokenProvider().get()
    monkeypatch.setattr(get_settings(), "sharepoint_private_key_file", folder / "sp.key")
    (folder / "sp.crt").write_text("not a certificate")
    with pytest.raises(TokenUnavailable, match="isn't a PEM certificate"):
        CertificateTokenProvider().get()


def test_microsoft_refusing_is_reported(configured):
    FakeMsal.answer = {"error": "unauthorized_client",
                       "error_description": "AADSTS700027: Client assertion contains an invalid signature.\\r\\nTrace ID: x"}
    with pytest.raises(TokenUnavailable, match="Microsoft refused the SharePoint sign-in: AADSTS700027"):
        CertificateTokenProvider().get()
