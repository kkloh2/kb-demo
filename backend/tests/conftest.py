import os
import tempfile
from pathlib import Path

# Must be set before the app (and its cached settings) is imported.
_tmp = Path(tempfile.mkdtemp(prefix="datahub-test-"))
DIRECTORY_FILE = _tmp / "ldap-directory.yaml"
os.environ["PORTAL_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["PORTAL_ENVIRONMENT"] = "test"
os.environ["PORTAL_KNOWLEDGE_BASE_STAGING_ROOTS"] = f'["{_tmp / "staging"}"]'
os.environ["PORTAL_KNOWLEDGE_BASE_STORAGE_ROOTS"] = f'["{_tmp / "storage"}", "s3://test-bucket/kb", "hdfs://namenode:8020/kb"]'
os.environ["PORTAL_KNOWLEDGE_BASE_SCHEDULER"] = "false"
os.environ["PORTAL_KNOWLEDGE_BASE_SYNC_INLINE"] = "true"
os.environ["PORTAL_DOC_CHECKER_WORKER"] = "false"  # tests run checks explicitly (service.run_pending)
os.environ["PORTAL_DOC_CHECKER_DIR"] = str(_tmp / "doc-checker")
os.environ["PORTAL_SPACES_DIR"] = str(_tmp / "spaces")
os.environ["PORTAL_LDAP_DIRECTORY_FILE"] = str(DIRECTORY_FILE)

import pytest  # noqa: E402

from app.core.config import Settings  # noqa: E402

Settings.model_config["env_file"] = None  # tests never read the developer's backend/.env
from fastapi.testclient import TestClient  # noqa: E402

from app.db.session import reset_database  # noqa: E402
from app.main import app  # noqa: E402

# The test directory (a stand-in for LDAP / Active Directory), rewritten before every test.
DIRECTORY_YAML = """\
users:
  admin:
    password: admin123
    display_name: Portal Admin
    email: admin@datahub.local
    department: Technology
    title: Platform Administrator
  analyst:
    password: datahub123
    display_name: Alex Tan
    email: alex.tan@datahub.local
    department: Risk Management
    title: Data Analyst
  ben:
    password: ben123
    display_name: Ben Lim
    email: ben.lim@datahub.local
    department: Risk Management
    title: Risk Manager
"""
PASSWORDS = {"admin": "admin123", "analyst": "datahub123", "ben": "ben123"}


@pytest.fixture
def directory() -> Path:
    """The test directory file. Tests may rewrite it; it is restored before the next test."""
    DIRECTORY_FILE.write_text(DIRECTORY_YAML, encoding="utf-8")
    return DIRECTORY_FILE


@pytest.fixture
def client(directory):
    reset_database()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def login(client):
    """login("analyst") -> auth headers for that directory user."""

    def _login(lan_id: str, password: str | None = None) -> dict[str, str]:
        r = client.post("/api/auth/login", json={"username": lan_id, "password": password or PASSWORDS[lan_id]})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _login
