"""Where synced files are kept (app/knowledge_bases/storage.py): local today, S3/HDFS placeholders."""

import uuid

import pytest

from app.core.config import get_settings
from app.knowledge_bases import storage
from tests.knowledge_bases.test_knowledge_bases import _create, _local, fake  # noqa: F401  (fixture)

KB = uuid.UUID("0193e5a0-0000-7000-8000-000000000001")


def test_local_is_the_default_and_staging_is_cleaned_up(client, login, fake):
    assert isinstance(storage.file_store(), storage.LocalStore)
    kb = _create(client, login("admin"), fake, ("+", "/Policies"))
    assert _local(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit v1"
    staging = get_settings().knowledge_base_staging_dir
    assert not any(p.is_file() for p in staging.rglob("*"))  # every download was handed to the store


@pytest.mark.parametrize("kind, url, cls", [
    ("s3", "s3://datahub-bucket/knowledge-bases", storage.S3Store),
    ("hdfs", "hdfs://namenode:8020/data-hub/knowledge-bases", storage.HdfsStore),
])
def test_shared_storage_is_a_placeholder_that_fails_the_sync_clearly(client, login, fake, monkeypatch, kind, url, cls):
    monkeypatch.setattr(get_settings(), "knowledge_base_storage", kind)
    monkeypatch.setattr(get_settings(), "knowledge_base_storage_url", url)
    store = storage.file_store()
    assert isinstance(store, cls)
    assert store.location(KB, "/Policies/Credit.pdf") == f"{url}/{KB}/Policies/Credit.pdf"
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs", headers=admin).json()[0]
    assert run["status"] == "FAILED" and f"'{kind}'" in run["error"] and "isn't available yet" in run["error"]
    assert not storage.local_root(uuid.UUID(kb["id"])).exists()  # nothing written locally instead


@pytest.mark.parametrize("kind, url", [("s3", ""), ("s3", "https://bucket"), ("hdfs", "s3://x/y"), ("hdfs", "hdfs:///no-host")])
def test_a_badly_formed_storage_url_is_refused(monkeypatch, kind, url):
    monkeypatch.setattr(get_settings(), "knowledge_base_storage", kind)
    monkeypatch.setattr(get_settings(), "knowledge_base_storage_url", url)
    with pytest.raises(storage.StorageError, match="must look like"):
        storage.file_store()


def test_local_store_keeps_files_inside_the_knowledge_base(tmp_path):
    store = storage.LocalStore(tmp_path)
    src = tmp_path / "x.part"
    src.write_bytes(b"data")
    store.put(KB, "/A/B/../../etc/passwd", src)  # ".." is dropped, never escapes
    assert (tmp_path / str(KB) / "A" / "B" / "etc" / "passwd").read_bytes() == b"data" and not src.exists()
    assert store.exists(KB, "/A/B/etc/passwd")
    with store.open(KB, "/A/B/etc/passwd") as f:
        assert f.read() == b"data"
    store.delete(KB, "/A/B/etc/passwd")
    store.prune(KB, "/A/B/etc")  # empty folders go, up to (not including) the knowledge base's own
    assert not (tmp_path / str(KB) / "A").exists() and (tmp_path / str(KB)).exists()
    with pytest.raises(storage.StorageError):
        store.open(KB, "/missing.pdf")
    store.delete_all(KB)
    assert not (tmp_path / str(KB)).exists()
