"""A fake Microsoft Graph for one SharePoint document library, served over real HTTP on localhost,
so the knowledge base code runs exactly as it would against SharePoint.

    fake = FakeGraph(); fake.start()
    fake.add("/Policies/Credit.pdf", b"...")         folders are created as needed
    fake.change("/Policies/Credit.pdf", b"v2")       new content and cTag
    fake.fail["/Policies/Secret.pdf"] = 403          that item's content (or a folder's listing) fails
    fake.token = "t2"                                 rotate: the old token now gets 401

Implements what app.knowledge_bases.graph calls: /shares/{id}/driveItem, /drives/{id},
/sites/{id}, /drives/{id}/items/{id}/children (two per page, to exercise paging) and .../content.
"""

import base64
import itertools
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

LIBRARY_URL = "https://contoso.sharepoint.com/sites/GroupRisk/Shared Documents"
DRIVE = "drive-1"
SITE = "site-1"


class FakeGraph:
    def __init__(self) -> None:
        self.token = "token-1"
        self.items: dict[str, dict] = {"root": {"name": "root", "parent": None, "folder": True}}
        self.fail: dict[str, int] = {}  # path -> HTTP status for its content / listing
        self.ids = itertools.count(1)
        self.requests: list[str] = []
        self.server: ThreadingHTTPServer | None = None

    # ------------------------------------------------------------------ the library

    def _path(self, item_id: str) -> str:
        parts = []
        while item_id != "root":
            item = self.items[item_id]
            parts.append(item["name"])
            item_id = item["parent"]
        return "/" + "/".join(reversed(parts))

    def find(self, path: str) -> str:
        for item_id in self.items:
            if item_id != "root" and self._path(item_id) == path:
                return item_id
        raise KeyError(path)

    def folder(self, path: str) -> str:
        parent = "root"
        for name in [p for p in path.split("/") if p]:
            child = next((i for i, v in self.items.items() if v["parent"] == parent and v["name"] == name), None)
            if child is None:
                child = f"f{next(self.ids)}"
                self.items[child] = {"name": name, "parent": parent, "folder": True}
            parent = child
        return parent

    def add(self, path: str, content: bytes = b"x") -> str:
        folder, _, name = path.rpartition("/")
        item_id = f"i{next(self.ids)}"
        self.items[item_id] = {"name": name, "parent": self.folder(folder), "folder": False, "content": content,
                               "ctag": f"c{next(self.ids)}"}
        return item_id

    def change(self, path: str, content: bytes) -> None:
        item = self.items[self.find(path)]
        item["content"], item["ctag"] = content, f"c{next(self.ids)}"

    def move(self, path: str, new_path: str) -> None:
        item = self.items[self.find(path)]
        folder, _, name = new_path.rpartition("/")
        item["name"], item["parent"] = name, self.folder(folder)

    def remove(self, path: str) -> None:
        del self.items[self.find(path)]

    # ------------------------------------------------------------------ the server

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/v1.0"

    def start(self) -> "FakeGraph":
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def send(self, status: int, body: dict | bytes) -> None:
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/octet-stream" if isinstance(body, bytes) else "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                fake.requests.append(self.path)
                if self.headers.get("Authorization") != f"Bearer {fake.token}":
                    return self.send(401, {"error": {"message": "Access token has expired."}})
                url = urlsplit(self.path)
                parts = [unquote(p) for p in url.path.split("/") if p][1:]  # drop "v1.0"
                try:
                    status, body = fake.route(parts, parse_qs(url.query))
                except KeyError:
                    status, body = 404, {"error": {"message": "Item not found"}}
                self.send(status, body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()  # refuse connections at once instead of leaving them hanging

    def entry(self, item_id: str) -> dict:
        v = self.items[item_id]
        out = {"id": item_id, "name": v["name"], "lastModifiedDateTime": "2026-11-20T08:00:00Z"}
        if v["folder"]:
            out["folder"] = {"childCount": sum(1 for x in self.items.values() if x["parent"] == item_id)}
        else:
            out.update(file={}, size=len(v["content"]), cTag=v["ctag"])
        return out

    def route(self, parts: list[str], query: dict) -> tuple[int, dict | bytes]:
        if parts[0] == "shares" and parts[2] == "driveItem":
            enc = parts[1].removeprefix("u!")
            url = base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)).decode()
            if url == LIBRARY_URL:
                return 200, {"id": "root", "name": "root", "root": {}, "folder": {}, "parentReference": {"driveId": DRIVE}}
            if url.startswith(LIBRARY_URL + "/"):
                item_id = self.find(url.removeprefix(LIBRARY_URL))
                return 200, {**self.entry(item_id), "parentReference": {"driveId": DRIVE}}
            raise KeyError(url)
        if parts[0] == "sites" and parts[1] == SITE:
            return 200, {"displayName": "Group Risk"}
        if parts[0] != "drives" or parts[1] != DRIVE:
            raise KeyError(parts)
        if len(parts) == 2:
            return 200, {"id": DRIVE, "name": "Documents", "webUrl": LIBRARY_URL, "sharePointIds": {"siteId": SITE}}
        if parts[2] == "root":  # /drives/{id}/root and /drives/{id}/root/children
            if len(parts) == 3:
                return 200, {"id": "root", "name": "root", "root": {}, "folder": {}}
            parts = [*parts[:2], "items", "root", *parts[3:]]
        item_id, what = parts[3], parts[4]
        if item_id != "root" and self._path(item_id) in self.fail:
            return self.fail[self._path(item_id)], {"error": {"message": "Access denied" if
                                                              self.fail[self._path(item_id)] == 403 else "Server error"}}
        if what == "children":
            if not self.items[item_id]["folder"]:
                raise KeyError(item_id)
            kids = sorted((i for i, v in self.items.items() if v["parent"] == item_id), key=lambda i: self.items[i]["name"])
            page = int(query.get("page", ["0"])[0])
            body: dict = {"value": [self.entry(i) for i in kids[page * 2:page * 2 + 2]]}
            if len(kids) > page * 2 + 2:
                body["@odata.nextLink"] = f"{self.base_url}/drives/{DRIVE}/items/{item_id}/children?page={page + 1}"
            return 200, body
        if what == "content":
            return 200, self.items[item_id]["content"]
        raise KeyError(what)


class FakeTokens:
    """A token provider that knows the fake's current token only when asked to refresh."""

    def __init__(self, fake: FakeGraph):
        self.fake = fake
        self.known = fake.token
        self.refreshes = 0

    def get(self, refresh: bool = False) -> str:
        if refresh:
            self.refreshes += 1
            self.known = self.fake.token
        return self.known
