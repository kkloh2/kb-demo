from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEV_JWT_SECRET = "dev-only-secret-change-me-32-bytes-min"


class Settings(BaseSettings):
    """All settings can be overridden with PORTAL_* environment variables or backend/.env."""

    # backend/.env, wherever the server is started from
    model_config = SettingsConfigDict(env_prefix="PORTAL_", env_file=BACKEND_DIR / ".env", extra="ignore")

    app_name: str = "Enterprise Data & Knowledge Portal API"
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
    # directory's job, not Enterprise Data & Knowledge Portal's.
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
    # Directory attribute holding each detail Enterprise Data & Knowledge Portal keeps (Active Directory names by default).
    ldap_attribute_display_name: str = "displayName"
    ldap_attribute_email: str = "mail"
    ldap_attribute_department: str = "department"
    ldap_attribute_title: str = "title"

    # LAN IDs made administrators (ADMIN at the Administration root) at start-up when nobody active
    # is one: how the first administrator gets in.
    bootstrap_admins: list[str] = ["admin"]

    cors_origins: list[str] = ["http://localhost:5173"]

    # Knowledge bases: SharePoint document libraries synced through Microsoft Graph. Each knowledge base
    # has a local staging path (the sync writes only there) and a storage base (the final place:
    # a folder, s3://bucket/prefix or hdfs://namenode:port/path); see app/knowledge_bases/storage.py.
    # Allowed roots for each; the first is the default for new knowledge bases (<root>/<id>).
    # Empty = backend/data/knowledge-bases/staging and …/storage.
    knowledge_base_staging_roots: list[str] = []
    knowledge_base_storage_roots: list[str] = []
    # Copying staging to storage is a separate step: "manual" (an external job or an operator runs
    # it) or "after_sync" (Enterprise Data & Knowledge Portal runs it after each successful sync). Placeholders for now.
    knowledge_base_copy_mode: Literal["manual", "after_sync"] = "manual"
    # Where the in-app file viewer reads: "staging" (local) or "storage" (storage base + path).
    knowledge_base_view_from: Literal["staging", "storage"] = "staging"
    s3_endpoint_url: str = ""  # only for S3-compatible stores (MinIO…); empty = AWS
    s3_region: str = ""
    hdfs_user: str = ""
    graph_base_url: str = "https://graph.microsoft.com/v1.0"
    # SharePoint access: Enterprise Data & Knowledge Portal signs in to Microsoft Graph as an app with a certificate
    # (msal.ConfidentialClientApplication; see app/knowledge_bases/token.py).
    sharepoint_tenant_id: str = ""
    sharepoint_client_id: str = ""  # the app registration's application (client) id
    sharepoint_private_key_file: Path | None = None  # PEM private key
    sharepoint_certificate_file: Path | None = None  # the certificate (.crt, PEM); its thumbprint is worked out from it
    sharepoint_key_passphrase: str = ""  # only if the private key is encrypted
    sharepoint_send_certificate: bool = False  # send the certificate too (subject name/issuer auth)
    sharepoint_authority_host: str = "https://login.microsoftonline.com"
    sharepoint_scope: str = "https://graph.microsoft.com/.default"
    # One proxy for the sign-in and every Graph call, and the CA certificates to trust behind it
    # (app/knowledge_bases/http.py). HTTP_PROXY / HTTPS_PROXY in the environment are not used.
    sharepoint_proxy: str = ""  # e.g. http://proxy.corp:8080 or http://user:password@proxy.corp:8080
    sharepoint_ca_bundle: Path | None = None  # PEM file, for a proxy that inspects HTTPS
    # Development without SharePoint: a local folder stands in for every document library. Any
    # valid link then resolves to it, and syncs copy from it; no Graph call and no token is needed.
    sharepoint_mock_dir: Path | None = None
    graph_timeout_seconds: int = 60
    knowledge_base_scheduler: bool = True  # run the DAILY syncs in the background
    knowledge_base_timezone: str = "Asia/Singapore"  # the clock a daily sync's time and days are read on
    knowledge_base_sync_inline: bool = False  # tests: run syncs inside the request instead of a thread
    # Spaces (app/spaces): uploaded documents are kept on local disk under spaces_dir.
    spaces_dir: Path | None = None  # default backend/data/spaces
    spaces_max_upload_mb: int = 25  # per file
    spaces_max_files_per_upload: int = 200
    spaces_allowed_extensions: list[str] = [".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".csv",
                                            ".txt", ".md"]
    # Document checker (app/doc_checker): scores how AI-friendly a PDF or PowerPoint file is. Each
    # check runs in its own process, a few at a time, in the background.
    doc_checker_dir: Path | None = None  # uploads wait here until checked; default backend/data/doc-checker
    doc_checker_max_mb: int = 50  # largest file that can be uploaded
    doc_checker_max_pages: int | None = None  # check at most this many pages of a long PDF (None: all)
    doc_checker_timeout_seconds: int = 300  # a check that takes longer is stopped and marked failed
    doc_checker_workers: int = 1  # checks run at the same time
    doc_checker_worker: bool = True  # run the background worker (tests run checks explicitly)

    @model_validator(mode="after")
    def _require_real_secret_outside_dev(self) -> "Settings":
        if self.environment == "production" and (
            self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError(
                "PORTAL_JWT_SECRET must be set to a random value of at least 32 characters "
                "when PORTAL_ENVIRONMENT=production."
            )
        return self

    @model_validator(mode="after")
    def _require_complete_ldap_settings(self) -> "Settings":
        if self.directory != "ldap":
            return self
        missing = [name for name in ("ldap_server_url", "ldap_search_base") if not getattr(self, name)]
        if missing:
            raise ValueError(f"PORTAL_DIRECTORY=ldap needs {', '.join('PORTAL_' + m.upper() for m in missing)}.")
        if "{lan_id}" not in self.ldap_bind_format or "{lan_id}" not in self.ldap_search_filter:
            raise ValueError("PORTAL_LDAP_BIND_FORMAT and PORTAL_LDAP_SEARCH_FILTER must contain {lan_id}.")
        plain = self.ldap_server_url.lower().startswith("ldap://") and not self.ldap_start_tls
        if plain and self.environment == "production":
            raise ValueError(
                "Passwords would cross the network unencrypted: use an ldaps:// PORTAL_LDAP_SERVER_URL "
                "or set PORTAL_LDAP_START_TLS=true."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
