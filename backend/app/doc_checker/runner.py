"""Run the checker (checker.py, kept exactly as supplied) on one file, in its own process.

    python -I checker.py <file> --json --export-md <tmp dir> --no-color [--max-pages N]

A separate process because the files are untrusted: a PDF that makes a parser loop or eat memory
is stopped after DATAHUB_DOC_CHECKER_TIMEOUT_SECONDS and can't take the server down with it.
"""

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings

CHECKER = Path(__file__).with_name("checker.py")
SUPPORTED = {".pdf": "pdf", ".pptx": "pptx", ".pptm": "pptm"}  # legacy .ppt needs LibreOffice: not offered


@dataclass(frozen=True)
class Outcome:
    ok: bool
    report: dict | None = None  # the checker's JSON, with "file" set to the file's name
    markdown: str | None = None
    error: str | None = None


def file_type(name: str) -> str | None:
    return SUPPORTED.get(Path(name).suffix.lower())


def run(path: Path, name: str) -> Outcome:
    """Check one file. `name` is what people know it by (the report never shows server paths)."""
    s = get_settings()
    with tempfile.TemporaryDirectory(prefix="doc-check-") as out:
        cmd = [sys.executable, "-I", str(CHECKER), str(path), "--json", "--export-md", out, "--no-color"]
        if s.doc_checker_max_pages:
            cmd += ["--max-pages", str(s.doc_checker_max_pages)]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=s.doc_checker_timeout_seconds,
                                  stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return Outcome(False, error=f"The check took longer than {s.doc_checker_timeout_seconds} seconds and was stopped.")
        try:
            report = json.loads(done.stdout)
        except ValueError:
            return Outcome(False, error="The checker couldn't read this file.")
        report["file"] = name
        if report.get("error") and not report.get("checks"):
            return Outcome(False, report=report, error=_clean(report["error"], path))
        if report.get("error"):
            report["error"] = _clean(report["error"], path)
        md_files = list(Path(out).glob("*.md"))
        markdown = md_files[0].read_text(encoding="utf-8") if md_files else None
        return Outcome(True, report=report, markdown=markdown)


def _clean(message: str, path: Path) -> str:
    """The checker's message without the server-side path."""
    return str(message).replace(str(path.parent) + "/", "").replace(str(path), path.name)[:1000]
