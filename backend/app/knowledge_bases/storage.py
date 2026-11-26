"""Where knowledge base files are kept: one FileStore, chosen by settings.

    DATAHUB_KNOWLEDGE_BASE_STORAGE=local   (default) a folder on this machine: knowledge_base_dir
    DATAHUB_KNOWLEDGE_BASE_STORAGE=s3      an S3 (or S3-compatible) bucket     placeholder, see S3Store
    DATAHUB_KNOWLEDGE_BASE_STORAGE=hdfs    a path on HDFS                      placeholder, see HdfsStore

Every store keeps a file at <root> / <knowledge base id> / <path in the library>, e.g.
s3://bucket/data-hub/knowledge-bases/0193…/Policies/Credit.pdf. The sync downloads each file to a
local staging file first (settings.knowledge_base_staging_dir) and then hands it to put(), so
the SharePoint client never needs to know where files end up.

To add a real S3 or HDFS store: implement the six FileStore methods in its class below and add
its client library (e.g. boto3, pyarrow/hdfs) to pyproject.toml and requirements.txt. Nothing
else changes.
"""

import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Protocol
from urllib.parse import urlsplit

from app.core.config import get_settings


class StorageError(Exception):
    """The store can't do what was asked (not configured, not reachable, not implemented)."""


def _parts(path: str) -> list[str]:
    """A library path's parts, minus anything that could escape the knowledge base's folder."""
    return [p for p in path.split("/") if p not in ("", ".", "..")]


class FileStore(Protocol):
    kind: str  # "local", "s3" or "hdfs"

    def location(self, kb_id: uuid.UUID, path: str = "") -> str:
        """Where a file (or the knowledge base, with no path) lives, as a path or URL. For logs."""

    def put(self, kb_id: uuid.UUID, path: str, source: Path) -> None:
        """Store a finished local file at `path`, replacing what's there. `source` is used up."""

    def exists(self, kb_id: uuid.UUID, path: str) -> bool: ...

    def open(self, kb_id: uuid.UUID, path: str) -> BinaryIO:
        """Read a stored file (the caller closes it). StorageError when it isn't there."""

    def delete(self, kb_id: uuid.UUID, path: str) -> None:
        """Remove one file; fine if it's already gone."""

    def delete_all(self, kb_id: uuid.UUID) -> None:
        """Remove everything stored for the knowledge base."""

    def prune(self, kb_id: uuid.UUID, folder: str) -> None:
        """Tidy up after a folder disappeared from SharePoint (stores without folders do nothing)."""


# --------------------------------------------------------------------------- local (works today)


class LocalStore:
    kind = "local"

    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, kb_id: uuid.UUID, path: str = "") -> Path:
        return self.root / str(kb_id) / Path(*_parts(path)) if _parts(path) else self.root / str(kb_id)

    def location(self, kb_id: uuid.UUID, path: str = "") -> str:
        return str(self.path(kb_id, path))

    def put(self, kb_id: uuid.UUID, path: str, source: Path) -> None:
        dest = self.path(kb_id, path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), dest)  # a rename when staging is on the same disk

    def exists(self, kb_id: uuid.UUID, path: str) -> bool:
        return self.path(kb_id, path).is_file()

    def open(self, kb_id: uuid.UUID, path: str) -> BinaryIO:
        try:
            return open(self.path(kb_id, path), "rb")
        except OSError:
            raise StorageError("That file has no stored copy.") from None

    def delete(self, kb_id: uuid.UUID, path: str) -> None:
        self.path(kb_id, path).unlink(missing_ok=True)

    def delete_all(self, kb_id: uuid.UUID) -> None:
        shutil.rmtree(self.path(kb_id), ignore_errors=True)

    def prune(self, kb_id: uuid.UUID, folder: str) -> None:
        """Remove the folder and its parents while they're empty (never the knowledge base's own)."""
        top = self.path(kb_id)
        d = self.path(kb_id, folder)
        while d != top and top in d.parents and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent


# --------------------------------------------------------------------------- shared storage (placeholders)


class _NotYet:
    """A configured store that isn't built yet: every operation fails with a clear message, so a
    sync ends FAILED saying so instead of writing somewhere unexpected."""

    kind = ""
    url = ""

    def _todo(self, *_args, **_kwargs):
        raise StorageError(
            f"Knowledge base storage '{self.kind}' ({self.url}) isn't available yet. "
            "Set DATAHUB_KNOWLEDGE_BASE_STORAGE=local, or implement it in app/knowledge_bases/storage.py."
        )

    def location(self, kb_id: uuid.UUID, path: str = "") -> str:
        return "/".join([self.url.rstrip("/"), str(kb_id), *_parts(path)])

    put = exists = open = delete = delete_all = _todo

    def prune(self, kb_id: uuid.UUID, folder: str) -> None:
        pass  # object stores and HDFS paths need no folder tidying


class S3Store(_NotYet):
    """S3 or an S3-compatible store (MinIO, Ceph…). URL: s3://bucket/prefix.

    To build: boto3 client from settings.s3_endpoint_url / s3_region; credentials from the
    usual AWS chain (environment, profile or instance role), never from Data Hub settings.
    put = upload_file(source, bucket, key) then unlink source; exists = head_object; open =
    get_object()["Body"]; delete = delete_object; delete_all = list + delete_objects on the
    knowledge base's prefix; keys are <prefix>/<kb id>/<path>."""

    kind = "s3"

    def __init__(self, url: str, endpoint_url: str = "", region: str = ""):
        parts = urlsplit(url)
        if parts.scheme != "s3" or not parts.netloc:
            raise StorageError("DATAHUB_KNOWLEDGE_BASE_STORAGE_URL must look like s3://bucket/prefix for S3 storage.")
        self.url, self.bucket, self.prefix = url, parts.netloc, parts.path.strip("/")
        self.endpoint_url, self.region = endpoint_url, region


class HdfsStore(_NotYet):
    """HDFS. URL: hdfs://namenode:8020/path.

    To build: pyarrow.fs.HadoopFileSystem (or WebHDFS) as settings.hdfs_user. put =
    copy_file to <path>/<kb id>/<library path> (create_dir parents) then unlink source;
    exists = get_file_info; open = open_input_stream; delete = delete_file; delete_all =
    delete_dir; prune = delete the folder when empty (optional)."""

    kind = "hdfs"

    def __init__(self, url: str, user: str = ""):
        parts = urlsplit(url)
        if parts.scheme != "hdfs" or not parts.netloc:
            raise StorageError("DATAHUB_KNOWLEDGE_BASE_STORAGE_URL must look like hdfs://namenode:8020/path for HDFS storage.")
        self.url, self.namenode, self.base_path, self.user = url, parts.netloc, parts.path or "/", user


# --------------------------------------------------------------------------- the one in use


def file_store() -> FileStore:
    """The store settings choose."""
    s = get_settings()
    if s.knowledge_base_storage == "s3":
        return S3Store(s.knowledge_base_storage_url, s.s3_endpoint_url, s.s3_region)
    if s.knowledge_base_storage == "hdfs":
        return HdfsStore(s.knowledge_base_storage_url, s.hdfs_user)
    return LocalStore(s.knowledge_base_dir)


def staging_file(kb_id: uuid.UUID) -> Path:
    """A fresh local file to download into before put()."""
    folder = get_settings().knowledge_base_staging_dir / str(kb_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{uuid.uuid4().hex}.part"


# For local storage only (tests and tools): where a file sits on this machine.
def local_root(kb_id: uuid.UUID) -> Path:
    return LocalStore(get_settings().knowledge_base_dir).path(kb_id)


def local_path(kb_id: uuid.UUID, path: str) -> Path:
    return LocalStore(get_settings().knowledge_base_dir).path(kb_id, path)
