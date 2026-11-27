"""A local folder standing in for a SharePoint document library (settings.sharepoint_mock_dir), for
development while no SharePoint is available. It answers the same three calls as graph.Graph, so
everything else (the wizard's tree, syncs, statuses, reports) works exactly as it will for real.

    resolve_library(url)   only https://test (and links under it) resolves, to the folder, named
                           "Library"; any other link fails, so the wizard's error path can be tried
                           too (nothing is guessed from the link; real SharePoint answers with its name)
    preview(_)             the folder's top level: how many folders and files
    children(_, item_id)   a folder's folders and files (hidden files are left out)
    download(_, item_id)   copies the file

Item ids are the files' inode numbers, which survive a rename or a move inside the folder, like
SharePoint's driveItem ids. The version tag is the modification time and size, like a cTag.
"""

import shutil
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path

from app.knowledge_bases.graph import Entry, GraphError, Library, Preview, clean_library_url

ROOT_ID = "root"
DRIVE_ID = "mock"
LIBRARY_NAME = "Library"  # the stand-in has no real name
TEST_HOST = "test"  # for testing, only https://test validates


class LocalLibrary:
    def __init__(self, folder: Path):
        self.folder = folder.resolve()
        self._paths: dict[str, Path] = {}
        if not self.folder.is_dir():
            raise GraphError(0, f"The mock SharePoint folder {self.folder} doesn't exist.")

    # ------------------------------------------------------------------ ids

    @staticmethod
    def _id(p: Path) -> str:
        return str(p.stat().st_ino)

    def _rescan(self) -> None:
        self._paths = {}
        for p in self.folder.rglob("*"):
            if not any(part.startswith(".") for part in p.relative_to(self.folder).parts):
                self._paths[self._id(p)] = p

    def _path(self, item_id: str) -> Path:
        if item_id == ROOT_ID:
            return self.folder
        p = self._paths.get(item_id)
        if p is None or not p.exists() or self._id(p) != item_id:
            self._rescan()
            p = self._paths.get(item_id)
        if p is None:
            raise GraphError(404, "Item not found")
        return p

    # ------------------------------------------------------------------ the three calls

    def resolve_library(self, url: str) -> Library:
        url = clean_library_url(url)
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise GraphError(400, "Paste the full link to a SharePoint document library.")
        if (parts.scheme, parts.netloc.lower()) != ("https", TEST_HOST):
            raise GraphError(400, "Invalid SharePoint link. Unable to access it for a preview.")
        return Library(drive_id=DRIVE_ID, root_item_id=ROOT_ID, library_name=LIBRARY_NAME, site_name="", web_url=url)

    def preview(self, drive_id: str) -> Preview:
        top = self.children(drive_id, ROOT_ID)
        folders = sum(1 for e in top if e.is_folder)
        return Preview(drive_id=DRIVE_ID, root_item_id=ROOT_ID, library_name=LIBRARY_NAME, site_name="", web_url="",
                       folders=folders, files=len(top) - folders)

    def children_page(self, drive_id: str, item_id: str, cursor: str | None = None) -> tuple[list[Entry], str | None]:
        """Like Graph: one page of PAGE items, the cursor being where the next page starts."""
        from app.knowledge_bases.graph import PAGE

        try:
            start = int(cursor) if cursor else 0
        except ValueError:
            raise GraphError(400, "That isn't the next page of this folder.") from None
        everything = self.children(drive_id, item_id)
        end = start + PAGE
        return everything[start:end], (str(end) if end < len(everything) else None)

    def children(self, drive_id: str, item_id: str) -> list[Entry]:
        folder = self._path(item_id)
        if not folder.is_dir():
            raise GraphError(400, "Not a folder")
        out = []
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
        except PermissionError:
            raise GraphError(403, "Access denied") from None
        for p in entries:
            if p.name.startswith("."):
                continue
            st = p.stat()
            item = self._id(p)
            self._paths[item] = p
            is_dir = p.is_dir()
            out.append(Entry(
                item_id=item, name=p.name, is_folder=is_dir,
                size=None if is_dir else st.st_size,
                version_tag=None if is_dir else f"{st.st_mtime_ns}-{st.st_size}",
                modified_at=datetime.fromtimestamp(st.st_mtime, UTC),
                child_count=sum(1 for c in p.iterdir() if not c.name.startswith(".")) if is_dir else None,
            ))
        return out

    def download(self, drive_id: str, item_id: str, dest: Path) -> int:
        src = self._path(item_id)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        try:
            shutil.copyfile(src, tmp)
            size = tmp.stat().st_size
            tmp.replace(dest)
            return size
        except PermissionError:
            raise GraphError(403, "Access denied") from None
        except OSError as e:
            raise GraphError(500, f"Couldn't copy the file: {e.strerror}") from None
        finally:
            tmp.unlink(missing_ok=True)
