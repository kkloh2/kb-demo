"""The token file as an MSAL token cache (JSON): its Graph access token is used until it expires.
No renewal for now, and the file is only read."""

import json
import time

import pytest

from app.core.config import get_settings
from app.knowledge_bases.token import SettingsTokenProvider, TokenUnavailable

HOME = "uid-1.tid-1"
CLIENT = "client-123"
ENV = "login.microsoftonline.com"
TENANT = "tid-1"


def _cache(expires_in: int, *, accounts=((HOME, "svc.datahub@bank.com"),), target="https://graph.microsoft.com/.default") -> dict:
    now = int(time.time())
    return {
        "Account": {f"{home}-{ENV}-{TENANT}": {"home_account_id": home, "environment": ENV, "realm": TENANT,
                                               "username": user, "authority_type": "MSSTS"} for home, user in accounts},
        "AccessToken": {f"{HOME}-{ENV}-accesstoken-{CLIENT}-{TENANT}-{target}": {
            "credential_type": "AccessToken", "secret": "graph-access", "home_account_id": HOME, "environment": ENV,
            "client_id": CLIENT, "target": target, "realm": TENANT,
            "cached_at": str(now - 600), "expires_on": str(now + expires_in)}},
        "RefreshToken": {f"{HOME}-{ENV}-refreshtoken-{CLIENT}--": {
            "credential_type": "RefreshToken", "secret": "refresh-1", "home_account_id": HOME, "environment": ENV,
            "client_id": CLIENT}},
        "IdToken": {},
        "AppMetadata": {f"appmetadata-{ENV}-{CLIENT}": {"client_id": CLIENT, "environment": ENV}},
    }


@pytest.fixture
def token_file(monkeypatch, tmp_path):
    file = tmp_path / "token-cache.json"
    monkeypatch.setattr(get_settings(), "sharepoint_token_file", file)
    monkeypatch.setattr(get_settings(), "sharepoint_account", "")
    return file


def _write(file, data):
    file.write_text(json.dumps(data), encoding="utf-8")


def test_the_access_token_is_used_until_it_expires_and_the_file_is_not_touched(token_file):
    _write(token_file, _cache(expires_in=60))
    before = token_file.read_text()
    assert SettingsTokenProvider().get() == "graph-access"
    assert SettingsTokenProvider().get(refresh=True) == "graph-access"  # after a 401: read again, nothing renewed
    assert token_file.read_text() == before


def test_an_expired_token_says_replace_the_file(token_file):
    _write(token_file, _cache(expires_in=-60))
    with pytest.raises(TokenUnavailable, match="expired .*Replace the file"):
        SettingsTokenProvider().get()


def test_a_fresh_file_takes_effect_at_once(token_file):
    _write(token_file, _cache(expires_in=-60))
    with pytest.raises(TokenUnavailable):
        SettingsTokenProvider().get()
    _write(token_file, _cache(expires_in=3600))
    assert SettingsTokenProvider().get() == "graph-access"


def test_only_a_graph_token_will_do(token_file):
    _write(token_file, _cache(expires_in=3600, target="https://outlook.office.com/.default"))
    with pytest.raises(TokenUnavailable, match="no Microsoft Graph access token"):
        SettingsTokenProvider().get()


def test_several_accounts_need_choosing(token_file, monkeypatch):
    _write(token_file, _cache(expires_in=3600, accounts=((HOME, "svc.datahub@bank.com"), ("uid-2.tid-1", "someone@bank.com"))))
    with pytest.raises(TokenUnavailable, match="DATAHUB_SHAREPOINT_ACCOUNT"):
        SettingsTokenProvider().get()
    monkeypatch.setattr(get_settings(), "sharepoint_account", "SVC.datahub@bank.com")
    assert SettingsTokenProvider().get() == "graph-access"


def test_a_broken_file_is_reported(token_file):
    token_file.write_text("{ not json", encoding="utf-8")
    with pytest.raises(TokenUnavailable, match="isn't valid JSON"):
        SettingsTokenProvider().get()


def test_plain_text_token_files_still_work(token_file):
    token_file.write_text("# notes\n eyJ0eXAi.plain.token \n", encoding="utf-8")
    assert SettingsTokenProvider().get() == "eyJ0eXAi.plain.token"
