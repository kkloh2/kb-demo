from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEV_JWT_SECRET = "dev-only-secret-change-me-32-bytes-min"


class Settings(BaseSettings):
    """All settings can be overridden with DATAHUB_* environment variables or backend/.env."""

    # backend/.env, wherever the server is started from
    model_config = SettingsConfigDict(env_prefix="DATAHUB_", env_file=BACKEND_DIR / ".env", extra="ignore")

    app_name: str = "Data Hub API"
    environment: Literal["development", "test", "production"] = "development"

    # Database (SQLite for the demo; any SQLAlchemy URL works)
    database_url: str = f"sqlite:///{BACKEND_DIR / 'data' / 'datahub.db'}"
    # Bring the database up to the latest migration at start-up. In production, set it to false and
    # run `alembic upgrade head` as a deployment step (after a backup); the app then refuses to start
    # against a database that isn't up to date.
    auto_migrate: bool = True

    # Tokens
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "data-hub"
    jwt_audience: str = "data-hub-api"
    access_token_minutes: int = 60

    # Sign-in directory (see app/auth/ldap.py). Password policy and account lockout are the
    # directory's job, not Data Hub's.
    #   "yaml": a local file stands in for the directory (demo and tests)
    #   "ldap": a real LDAP / Active Directory server, through ldap3
    directory: Literal["yaml", "ldap"] = "yaml"
    ldap_directory_file: Path = BACKEND_DIR / "ldap-directory.yaml"  # for directory="yaml"

    # For directory="ldap". Sign-in binds as the person, with their own LAN ID and password, then
    # reads their own entry; no service account is needed.
    ldap_server_url: str = ""  # e.g. "ldaps://ad.corp.example.com" (ldaps:// or start TLS outside dev)
    ldap_start_tls: bool = False  # upgrade an ldap:// connection to TLS before binding
    ldap_ca_certs_file: Path | None = None  # CA bundle for the server certificate; None = system CAs
    ldap_bind_format: str = "{lan_id}"  # e.g. "{lan_id}@corp.example.com" or "CORP\\{lan_id}"
    ldap_search_base: str = ""  # e.g. "DC=corp,DC=example,DC=com"
    ldap_search_filter: str = "(sAMAccountName={lan_id})"  # {lan_id} is escaped
    ldap_timeout_seconds: int = 5
    # Directory attribute holding each detail Data Hub keeps (Active Directory names by default).
    ldap_attribute_display_name: str = "displayName"
    ldap_attribute_email: str = "mail"
    ldap_attribute_department: str = "department"
    ldap_attribute_title: str = "title"

    # LAN IDs made administrators (ADMIN at the Administration root) at start-up when nobody active
    # is one: how the first administrator gets in.
    bootstrap_admins: list[str] = ["admin"]

    cors_origins: list[str] = ["http://localhost:5173"]

    # Knowledge bases: SharePoint document libraries synced into local storage through Microsoft Graph.
    # Where synced files are kept (app/knowledge_bases/storage.py): "local" (knowledge_base_dir, the
    # default), or shared storage "s3" / "hdfs" at knowledge_base_storage_url (placeholders for now).
    knowledge_base_storage: Literal["local", "s3", "hdfs"] = "local"
    knowledge_base_dir: Path = BACKEND_DIR / "data" / "knowledge-bases"
    knowledge_base_storage_url: str = ""  # s3://bucket/prefix  or  hdfs://namenode:8020/path
    s3_endpoint_url: str = ""  # only for S3-compatible stores (MinIO…); empty = AWS
    s3_region: str = ""
    hdfs_user: str = ""
    # Downloads land here first, then go to the store (keep it on fast local disk).
    knowledge_base_staging_dir: Path = BACKEND_DIR / "data" / "staging"
    graph_base_url: str = "https://graph.microsoft.com/v1.0"
    # The bearer token for Graph (a service account's). Data Hub reads it before every sync and again
    # after a 401, and never stores it in the database. Either a file or the token itself; see
    # app/knowledge_bases/token.py. The file is either the token on a line, or an MSAL token cache
    # (JSON: Account, AccessToken, RefreshToken, AppMetadata), whose Graph access token is used
    # until it expires (no renewal for now: replace the file then).
    sharepoint_token_file: Path | None = None
    sharepoint_token: str = ""
    sharepoint_account: str = ""  # which account in an MSAL cache (its username); empty = the only one
    # Development without SharePoint: a local folder stands in for every document library. Any
    # valid link then resolves to it, and syncs copy from it; no Graph call and no token is needed.
    sharepoint_mock_dir: Path | None = None
    graph_timeout_seconds: int = 60
    knowledge_base_scheduler: bool = True  # run the DAILY syncs in the background
    knowledge_base_timezone: str = "Asia/Singapore"  # the clock a daily sync's time and days are read on
    knowledge_base_sync_inline: bool = False  # tests: run syncs inside the request instead of a thread

    @model_validator(mode="after")
    def _require_real_secret_outside_dev(self) -> "Settings":
        if self.environment == "production" and (
            self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError(
                "DATAHUB_JWT_SECRET must be set to a random value of at least 32 characters "
                "when DATAHUB_ENVIRONMENT=production."
            )
        return self

    @model_validator(mode="after")
    def _require_complete_ldap_settings(self) -> "Settings":
        if self.directory != "ldap":
            return self
        missing = [name for name in ("ldap_server_url", "ldap_search_base") if not getattr(self, name)]
        if missing:
            raise ValueError(f"DATAHUB_DIRECTORY=ldap needs {', '.join('DATAHUB_' + m.upper() for m in missing)}.")
        if "{lan_id}" not in self.ldap_bind_format or "{lan_id}" not in self.ldap_search_filter:
            raise ValueError("DATAHUB_LDAP_BIND_FORMAT and DATAHUB_LDAP_SEARCH_FILTER must contain {lan_id}.")
        plain = self.ldap_server_url.lower().startswith("ldap://") and not self.ldap_start_tls
        if plain and self.environment == "production":
            raise ValueError(
                "Passwords would cross the network unencrypted: use an ldaps:// DATAHUB_LDAP_SERVER_URL "
                "or set DATAHUB_LDAP_START_TLS=true."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
