"""Where the Microsoft Graph bearer token comes from.

Data Hub assumes it can always get a token: it asks the provider before every sync and again
(refresh=True) after Graph answers 401. The token is never stored in the database.

The default provider reads settings.sharepoint_token_file on every call, so whatever keeps that
file fresh (a sidecar, a cron job) is picked up at once, or else settings.sharepoint_token
(DATAHUB_SHAREPOINT_TOKEN). Production can plug in another source with set_token_provider().
"""

from typing import Protocol

from app.core.config import get_settings


class TokenUnavailable(Exception):
    pass


class TokenProvider(Protocol):
    def get(self, refresh: bool = False) -> str: ...


class SettingsTokenProvider:
    def get(self, refresh: bool = False) -> str:
        s = get_settings()
        token = ""
        if s.sharepoint_token_file is not None:
            try:
                lines = s.sharepoint_token_file.read_text(encoding="utf-8").splitlines()
                # "#" lines are notes; a placeholder file holds nothing else
                token = next((ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")), "")
            except OSError as e:
                raise TokenUnavailable(f"Can't read the SharePoint token file: {e.strerror}.") from None
        token = token or s.sharepoint_token.strip()
        if not token:
            where = s.sharepoint_token_file or "DATAHUB_SHAREPOINT_TOKEN"
            raise TokenUnavailable(f"No SharePoint token yet. Put it in {where}.")
        return token


_provider: TokenProvider = SettingsTokenProvider()


def token_provider() -> TokenProvider:
    return _provider


def set_token_provider(provider: TokenProvider) -> None:
    global _provider
    _provider = provider
