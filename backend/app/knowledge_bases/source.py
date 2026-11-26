"""Which SharePoint to talk to: the real one through Microsoft Graph, or, while
settings.sharepoint_mock_dir is set, a local folder standing in for every library (local.py)."""

from app.core.config import get_settings
from app.knowledge_bases.graph import Graph
from app.knowledge_bases.local import LocalLibrary


def is_mock() -> bool:
    return get_settings().sharepoint_mock_dir is not None


def client() -> Graph | LocalLibrary:
    folder = get_settings().sharepoint_mock_dir
    return LocalLibrary(folder) if folder is not None else Graph()
