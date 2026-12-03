"""Where a knowledge base's files live. Each knowledge base has two places:

    staging_path   a local folder: the sync downloads into it and removes from it, and nothing else.
                   It's kept as a mirror of the selection (so unchanged files aren't fetched again).
    storage_base   the final destination: a local folder, s3://bucket/prefix or hdfs://namenode:port/path.
                   Consumers read <storage_base>/<path in the library>.

Getting files from staging to storage is a separate, downstream step ("copy to storage",
app/knowledge_bases/copy.py): PORTAL_KNOWLEDGE_BASE_COPY_MODE=manual (an external job or an operator
runs it) or after_sync (Enterprise Data & Knowledge Portal runs it after each successful sync). Every storage target is a
placeholder for now, local included: it checks its path and answers "not available yet".

Both paths must sit under an allowed root (PORTAL_KNOWLEDGE_BASE_STAGING_ROOTS and
PORTAL_KNOWLEDGE_BASE_STORAGE_ROOTS; the first root of each is the default for new knowledge
bases, as <root>/<knowledge base id>), and no two knowledge bases may share or nest a path.

To build a real target: implement mirror_from() and open() in its class below and add its client
library (boto3, pyarrow…) to pyproject.toml and requirements.txt.
"""

import posixpath
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

from app.core.config import BACKEND_DIR, get_settings


class StorageError(Exception):
    """A path is invalid, or a store can't do what was asked (not available, not reachable)."""


def parts_of(path: str) -> list[str]:
    """A library path's parts, minus anything that could escape (".", "..", empty)."""
    return [p for p in path.split("/") if p not in ("", ".", "..")]


def join(base: str, path: str) -> str:
    """<base>/<path in the library>, for any kind of base (folder, s3://, hdfs://)."""
    return "/".join([base.rstrip("/"), *parts_of(path)])


# --------------------------------------------------------------------------- paths: normalise, roots, overlap


def _scheme(value: str) -> str:
    s = urlsplit(value).scheme.lower()
    return s if s in ("s3", "hdfs") else "local"


def normalize(value: str, *, local_only: bool = False) -> str:
    """A path in one standard form: local folders absolute and without "." / ".." / trailing "/";
    s3://bucket/prefix and hdfs://host:port/path likewise. StorageError when it can't be one."""
    value = (value or "").strip()
    if not value:
        raise StorageError("Enter a path.")
    kind = _scheme(value)
    if kind == "local":
        if "://" in value:
            raise StorageError("Use a folder path, s3://bucket/prefix or hdfs://namenode:port/path.")
        p = Path(value)
        if not p.is_absolute():
            raise StorageError("A local path must be absolute (start with /).")
        if ".." in p.parts:
            raise StorageError("A path can't contain '..'.")
        return str(Path(posixpath.normpath(str(p))))
    if local_only:
        raise StorageError("The staging path must be a local folder.")
    u = urlsplit(value)
    if not u.netloc:
        raise StorageError(f"An {kind} path needs a {'bucket' if kind == 's3' else 'namenode'}: "
                           f"{'s3://bucket/prefix' if kind == 's3' else 'hdfs://namenode:8020/path'}.")
    if ".." in u.path.split("/"):
        raise StorageError("A path can't contain '..'.")
    path = posixpath.normpath(u.path) if u.path not in ("", "/") else ""
    return f"{kind}://{u.netloc}{path.rstrip('/') if path != '/' else ''}"


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def overlaps(a: str, b: str) -> bool:
    """The same folder, or one inside the other."""
    return _within(a, b) or _within(b, a)


def _default_staging_root() -> str:
    return str(BACKEND_DIR / "data" / "knowledge-bases" / "staging")


def _default_storage_root() -> str:
    return str(BACKEND_DIR / "data" / "knowledge-bases" / "storage")


def staging_roots() -> list[str]:
    return [normalize(r, local_only=True) for r in (get_settings().knowledge_base_staging_roots or [_default_staging_root()])]


def storage_roots() -> list[str]:
    return [normalize(r) for r in (get_settings().knowledge_base_storage_roots or [_default_storage_root()])]


def default_paths(kb_id: uuid.UUID) -> tuple[str, str]:
    """(staging_path, storage_base) for a new knowledge base: the first root of each + its id."""
    return join(staging_roots()[0], str(kb_id)), join(storage_roots()[0], str(kb_id))


def check_path(value: str, *, staging: bool) -> str:
    """Normalise a staging path or storage base and make sure it's under an allowed root."""
    path = normalize(value, local_only=staging)
    roots = staging_roots() if staging else storage_roots()
    if not any(_within(path, r) and path != r for r in roots):
        which = "staging" if staging else "storage"
        raise StorageError(f"The {which} path must be inside one of: {', '.join(roots)}.")
    return path


# --------------------------------------------------------------------------- staging (local, working)


class StagingArea:
    """A knowledge base's local staging folder: <staging_path>/<path in the library>."""

    def __init__(self, staging_path: str):
        self.root = Path(staging_path)

    def path(self, path: str = "") -> Path:
        return self.root.joinpath(*parts_of(path))

    def exists(self, path: str) -> bool:
        return self.path(path).is_file()

    def open(self, path: str) -> BinaryIO:
        try:
            return open(self.path(path), "rb")
        except OSError:
            raise StorageError("That file isn't in staging.") from None

    def delete(self, path: str) -> None:
        self.path(path).unlink(missing_ok=True)

    def prune(self, folder: str) -> None:
        """Remove the folder and its parents while they're empty (never the staging folder itself)."""
        d = self.path(folder)
        while d != self.root and self.root in d.parents and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent

    def delete_all(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


# --------------------------------------------------------------------------- storage targets (placeholders)


class StorageTarget:
    """A final destination. Placeholder: every operation answers "not available yet", so nothing is
    written or read anywhere unexpected until a real implementation is added here."""

    kind = ""

    def __init__(self, base: str):
        self.base = base

    def location(self, path: str) -> str:
        return join(self.base, path)

    def _not_yet(self, what: str):
        raise StorageError(f"{what} {self.kind} storage ({self.base}) isn't available yet.")

    def mirror_from(self, staging: StagingArea) -> None:
        """Make the storage base match the staging folder: copy new and changed files, remove gone ones."""
        self._not_yet("Copying to")

    def open(self, path: str) -> BinaryIO:
        self._not_yet("Reading from")


class LocalTarget(StorageTarget):
    """A folder on this machine or a mounted share. To build: shutil copy of changed files
    (compare size and mtime), delete what's not in staging."""

    kind = "local"


class S3Target(StorageTarget):
    """s3://bucket/prefix (or an S3-compatible store, settings.s3_endpoint_url / s3_region).
    To build: boto3; credentials from the usual AWS chain, never from Enterprise Data & Knowledge Portal settings.
    mirror_from = upload new/changed objects (compare size + ETag/mtime), delete gone keys;
    open = get_object()["Body"]."""

    kind = "s3"


class HdfsTarget(StorageTarget):
    """hdfs://namenode:port/path, as settings.hdfs_user. To build: pyarrow.fs.HadoopFileSystem
    (or WebHDFS): copy new/changed files, delete gone ones; open = open_input_stream."""

    kind = "hdfs"


def target_for(storage_base: str) -> StorageTarget:
    kind = _scheme(storage_base)
    return {"s3": S3Target, "hdfs": HdfsTarget}.get(kind, LocalTarget)(storage_base)
