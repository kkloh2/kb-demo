"""Where the Microsoft Graph bearer token comes from.

Data Hub asks the provider before every sync and again (refresh=True) after Graph answers 401.
Tokens are never stored in the database.

The default provider reads settings.sharepoint_token_file on every call, in one of two formats:

  1. Plain text: the access token on its own line ("#" lines are notes). Something else keeps the
     file fresh (a sidecar, a cron job).

  2. An MSAL token cache (JSON), as written by Microsoft's sign-in tools:
         {"Account": {...}, "AccessToken": {...}, "RefreshToken": {...}, "IdToken": {...},
          "AppMetadata": {...}}
     Data Hub picks the account (settings.sharepoint_account, or the only one) and uses its Graph
     access token until it expires. It doesn't renew it (for now): when it has expired, syncs
     fail saying so, and someone replaces the file with a fresh one. The file is only read.

Without a file, settings.sharepoint_token (DATAHUB_SHAREPOINT_TOKEN) is used as is. Production
can plug in another source with set_token_provider().
"""

import json
import time
from datetime import UTC, datetime
from typing import Any, Protocol

from app.core.config import get_settings


class TokenUnavailable(Exception):
    pass


class TokenProvider(Protocol):
    def get(self, refresh: bool = False) -> str: ...


# --------------------------------------------------------------------------- MSAL token cache


def _scopes(target: str) -> set[str]:
    return {s.lower() for s in target.split()}


def _is_graph(target: str) -> bool:
    return any("graph.microsoft.com" in s for s in _scopes(target))


class MsalCache:
    """An MSAL token cache file, read only: pick the account and its Graph access token."""

    def __init__(self, data: dict[str, Any]):
        self.data = data
        for section in ("Account", "AccessToken", "RefreshToken", "IdToken", "AppMetadata"):
            self.data.setdefault(section, {})

    def account(self) -> dict[str, Any]:
        accounts = list(self.data["Account"].values())
        wanted = get_settings().sharepoint_account.strip().lower()
        if wanted:
            found = [a for a in accounts if a.get("username", "").lower() == wanted]
            if not found:
                raise TokenUnavailable(f"The token file has no account {wanted}.")
            return found[0]
        if len(accounts) == 1:
            return accounts[0]
        if not accounts:
            # No account section: take the access tokens' own account, if they all share one.
            homes = {at.get("home_account_id") for at in self.data["AccessToken"].values()}
            if len(homes) == 1:
                return {"home_account_id": homes.pop()}
            raise TokenUnavailable("The token file has no account. Replace it with a fresh one.")
        names = ", ".join(a.get("username", "?") for a in accounts)
        raise TokenUnavailable(f"The token file has several accounts ({names}). Set DATAHUB_SHAREPOINT_ACCOUNT.")

    def access_token(self, account: dict[str, Any]) -> str:
        """The account's Graph access token that expires last; TokenUnavailable once it has expired."""
        tokens = [at for at in self.data["AccessToken"].values()
                  if at.get("home_account_id") == account.get("home_account_id")
                  and _is_graph(at.get("target", "")) and at.get("secret")]
        if not tokens:
            raise TokenUnavailable("The token file has no Microsoft Graph access token. Replace it with a fresh one.")
        best = max(tokens, key=lambda at: float(at.get("expires_on", 0) or 0))
        expires = float(best.get("expires_on", 0) or 0)
        if expires <= time.time():
            when = datetime.fromtimestamp(expires, UTC).strftime("%d %b %Y, %H:%M UTC") if expires else "an unknown time"
            raise TokenUnavailable(f"The SharePoint access token in the token file expired ({when}). "
                                   "Replace the file with a fresh one.")
        return best["secret"]


# --------------------------------------------------------------------------- the default provider

class SettingsTokenProvider:
    def get(self, refresh: bool = False) -> str:
        s = get_settings()
        token = ""
        if s.sharepoint_token_file is not None:
            try:
                text = s.sharepoint_token_file.read_text(encoding="utf-8")
            except OSError as e:
                raise TokenUnavailable(f"Can't read the SharePoint token file: {e.strerror}.") from None
            if text.lstrip().startswith("{"):
                return self._from_cache(text)
            # Plain text: the first line that isn't a "#" note (a placeholder file holds nothing else)
            token = next((ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")), "")
        token = token or s.sharepoint_token.strip()
        if not token:
            where = s.sharepoint_token_file or "DATAHUB_SHAREPOINT_TOKEN"
            raise TokenUnavailable(f"No SharePoint token yet. Put it in {where}.")
        return token

    def _from_cache(self, text: str) -> str:
        """The access token in an MSAL token cache. The file is read again on every call (and after
        a 401), so dropping in a fresh file takes effect at once."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise TokenUnavailable(f"The SharePoint token file isn't valid JSON (line {e.lineno}).") from None
        if not isinstance(data, dict):
            raise TokenUnavailable("The SharePoint token file isn't an MSAL token cache.")
        cache = MsalCache(data)
        return cache.access_token(cache.account())


_provider: TokenProvider = SettingsTokenProvider()


def token_provider() -> TokenProvider:
    return _provider


def set_token_provider(provider: TokenProvider) -> None:
    global _provider
    _provider = provider
