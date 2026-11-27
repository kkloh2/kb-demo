"""A small Microsoft Graph client for SharePoint document libraries, over plain HTTPS.

    resolve_library(url)          the library a link points to: drive id, names, root item id
    children_page(drive_id, item_id, cursor)  one page of a folder, and the next page's cursor
    children(drive_id, item_id)   one folder's folders and files (all pages; the sync uses it)
    download(drive_id, item_id)   a file's content, streamed to a local path

Every request carries the bearer token from token.token_provider(). On a 401 the provider is
asked again (refresh=True) and the request retried once; a second 401 is GraphError(401).
Requests go through the session shared with the sign-in (http.py: proxy, CA bundle, timeout).
"""

import base64
import json
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from app.core.config import get_settings
from app.knowledge_bases import http
from app.knowledge_bases.token import TokenProvider, token_provider


PAGE = 200  # items per page when browsing a folder (Graph's $top)


class GraphError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Library:
    drive_id: str
    root_item_id: str
    library_name: str
    site_name: str
    web_url: str


@dataclass(frozen=True)
class Preview:
    """What a library holds at its top level, to show before anything is picked."""

    drive_id: str
    root_item_id: str
    library_name: str
    site_name: str
    web_url: str
    folders: int
    files: int


@dataclass(frozen=True)
class Entry:
    item_id: str
    name: str
    is_folder: bool
    size: int | None
    version_tag: str | None  # cTag: changes when the content does
    modified_at: datetime | None
    child_count: int | None  # folders only


def _share_id(url: str) -> str:
    """Graph's /shares id for a sharing or browser URL: "u!" + unpadded base64url."""
    return "u!" + base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")


def clean_library_url(url: str) -> str:
    """Drop the view page a browser shows for a library (…/Forms/AllItems.aspx) and any query."""
    url = url.strip()
    parts = urllib.parse.urlsplit(url)
    path = parts.path
    lower = path.lower()
    if "/forms/" in lower and lower.endswith(".aspx"):
        path = path[: lower.rindex("/forms/")]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path.rstrip("/"), "", ""))


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class Graph:
    def __init__(self, provider: TokenProvider | None = None, base_url: str | None = None):
        self.provider = provider or token_provider()
        self.base_url = (base_url or get_settings().graph_base_url).rstrip("/")
        self.session = http.session()
        self.timeout = http.timeout()
        self._token: str | None = None

    # ------------------------------------------------------------------ plumbing

    def _open(self, url: str) -> requests.Response:
        """A streamed response with a 2xx status (use it in a with block, so it's closed)."""
        if not url.startswith("http"):
            url = self.base_url + url
        for attempt in (0, 1):
            if self._token is None or attempt == 1:
                self._token = self.provider.get(refresh=attempt == 1)
            try:
                res = self.session.get(url, headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json"},
                                       timeout=self.timeout, stream=True)
            except requests.RequestException as e:
                raise GraphError(0, f"Can't reach SharePoint: {http.describe(e)}.") from None
            if res.status_code < 400:
                return res
            message = _message(res)
            res.close()
            if res.status_code == 401 and attempt == 0:
                continue  # ask for a fresh token and try once more
            raise GraphError(res.status_code, message)
        raise GraphError(401, "SharePoint refused the token.")

    def _json(self, url: str) -> dict[str, Any]:
        with self._open(url) as res:
            try:
                return json.loads(res.content.decode("utf-8"))
            except requests.RequestException as e:
                raise GraphError(0, f"Can't reach SharePoint: {http.describe(e)}.") from None

    # ------------------------------------------------------------------ calls

    def resolve_library(self, url: str) -> Library:
        url = clean_library_url(url)
        if not url.lower().startswith("https://") and not url.lower().startswith("http://"):
            raise GraphError(400, "Paste the full link to a SharePoint document library.")
        item = self._json(f"/shares/{_share_id(url)}/driveItem?$select=id,name,root,folder,parentReference,webUrl")
        if "root" not in item:
            raise GraphError(400, "That link is a folder or file, not a document library. Paste the library's link.")
        drive_id = item.get("parentReference", {}).get("driveId")
        if not drive_id:
            raise GraphError(400, "That link isn't a document library.")
        drive = self._json(f"/drives/{urllib.parse.quote(drive_id)}?$select=id,name,webUrl,sharePointIds")
        site_name = ""
        site_id = (drive.get("sharePointIds") or {}).get("siteId")
        if site_id:
            try:
                site_name = self._json(f"/sites/{urllib.parse.quote(site_id)}?$select=displayName").get("displayName", "")
            except GraphError:
                site_name = ""
        return Library(drive_id=drive_id, root_item_id=item["id"], library_name=drive.get("name", item.get("name", "")),
                       site_name=site_name, web_url=drive.get("webUrl", url))

    def preview(self, drive_id: str) -> Preview:
        """The library behind a drive id: its name, site and what's at its top level."""
        drive_id_q = urllib.parse.quote(drive_id)
        drive = self._json(f"/drives/{drive_id_q}?$select=id,name,webUrl,sharePointIds")
        root = self._json(f"/drives/{drive_id_q}/root?$select=id")
        site_name = ""
        site_id = (drive.get("sharePointIds") or {}).get("siteId")
        if site_id:
            try:
                site_name = self._json(f"/sites/{urllib.parse.quote(site_id)}?$select=displayName").get("displayName", "")
            except GraphError:
                site_name = ""
        top = self.children(drive_id, root["id"])
        folders = sum(1 for e in top if e.is_folder)
        return Preview(drive_id=drive_id, root_item_id=root["id"], library_name=drive.get("name", ""), site_name=site_name,
                       web_url=drive.get("webUrl", ""), folders=folders, files=len(top) - folders)

    def children_page(self, drive_id: str, item_id: str, cursor: str | None = None) -> tuple[list[Entry], str | None]:
        """One page (up to PAGE items) of a folder's folders and files, and the cursor for the next
        page (Graph's @odata.nextLink) or None. A cursor is only followed when it's a Graph URL for
        this same folder: it comes back from the browser, and the request carries the token."""
        url = (self._check_next(cursor, drive_id, item_id) if cursor else
               f"/drives/{urllib.parse.quote(drive_id)}/items/{urllib.parse.quote(item_id)}/children"
               f"?$select=id,name,size,folder,file,cTag,lastModifiedDateTime&$top={PAGE}")
        page = self._json(url)
        out: list[Entry] = []
        for v in page.get("value", []):
            folder = v.get("folder")
            out.append(Entry(item_id=v["id"], name=v["name"], is_folder=folder is not None,
                             size=v.get("size"), version_tag=v.get("cTag"),
                             modified_at=_when(v.get("lastModifiedDateTime")),
                             child_count=folder.get("childCount") if folder else None))
        return out, page.get("@odata.nextLink")

    def children(self, drive_id: str, item_id: str) -> list[Entry]:
        """All of a folder's folders and files (every page). Used by the sync."""
        out, cursor = self.children_page(drive_id, item_id)
        while cursor:
            more, cursor = self.children_page(drive_id, item_id, cursor)
            out += more
        return out

    def _check_next(self, cursor: str, drive_id: str, item_id: str) -> str:
        nxt, base = urllib.parse.urlsplit(cursor), urllib.parse.urlsplit(self.base_url)
        want = urllib.parse.unquote(base.path).rstrip("/") + f"/drives/{drive_id}/items/{item_id}/children"
        if (nxt.scheme, nxt.netloc) != (base.scheme, base.netloc) or urllib.parse.unquote(nxt.path) != want:
            raise GraphError(400, "That isn't the next page of this folder.")
        return cursor

    def download(self, drive_id: str, item_id: str, dest: Path) -> int:
        """Stream the file to `dest` (through a temporary file, so a failed download never leaves a
        half-written copy). Returns the size."""
        tmp = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self._open(f"/drives/{urllib.parse.quote(drive_id)}/items/{urllib.parse.quote(item_id)}/content") as res, \
                    open(tmp, "wb") as f:
                try:
                    for chunk in res.iter_content(chunk_size=1024 * 1024):
                        f.write(chunk)
                except requests.RequestException as e:
                    raise GraphError(0, f"The download stopped: {http.describe(e)}.") from None
            size = tmp.stat().st_size
            tmp.replace(dest)
            return size
        finally:
            tmp.unlink(missing_ok=True)


def _message(res: requests.Response) -> str:
    try:
        return res.json().get("error", {}).get("message") or f"SharePoint answered {res.status_code}."
    except Exception:
        return f"SharePoint answered {res.status_code}."
