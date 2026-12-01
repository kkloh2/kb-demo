#!/usr/bin/env python3
"""
ai_friendly.py — Score how "AI-friendly" a PowerPoint or PDF file is.

"AI-friendly" here means: how reliably an LLM / RAG / document-ingestion
pipeline can extract the file's content, understand its structure, and
answer questions about it without OCR, guessing, or lost information.

Supported inputs:  .pdf  .pptx  .pptm  .ppt (legacy .ppt is converted with LibreOffice)

Usage:
    python ai_friendly.py deck.pptx report.pdf
    python ai_friendly.py deck.pptx --json                 # machine-readable output
    python ai_friendly.py *.pdf --export-md out/           # also write extracted Markdown
    python ai_friendly.py report.pdf                       # analyses every page (default)
    python ai_friendly.py huge.pdf --max-pages 100         # optional: sample very large PDFs

Dependencies: python-pptx, pdfplumber, pypdf  (pip install python-pptx pdfplumber pypdf)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

__version__ = "1.0.0"

for _lg in ("pypdf", "pdfminer"):
    logging.getLogger(_lg).setLevel(logging.ERROR)

# --------------------------------------------------------------------------- #
#  Common scoring model
# --------------------------------------------------------------------------- #


@dataclass
class Check:
    """One scored dimension of AI-friendliness."""
    key: str
    name: str
    weight: float                 # relative importance (weights are normalised)
    score: float = 1.0            # 0.0 – 1.0
    details: dict = field(default_factory=dict)
    findings: list = field(default_factory=list)
    recommendations: list = field(default_factory=list)

    def clamp(self) -> "Check":
        self.score = max(0.0, min(1.0, float(self.score)))
        return self


@dataclass
class Report:
    file: str
    file_type: str
    units: int                    # pages or slides
    unit_name: str
    score: int = 0
    grade: str = "F"
    verdict: str = ""
    checks: list = field(default_factory=list)
    caps: list = field(default_factory=list)       # hard caps that were applied
    stats: dict = field(default_factory=dict)
    units_detail: list = field(default_factory=list)   # per page / per slide notes
    error: str | None = None

    def finalise(self) -> "Report":
        total_w = sum(c.weight for c in self.checks) or 1.0
        raw = sum(c.score * c.weight for c in self.checks) / total_w * 100
        for cap_value, reason in self.caps:
            if raw > cap_value:
                raw = cap_value
        self.score = int(round(raw))
        self.grade, self.verdict = grade_for(self.score)
        return self

    def to_dict(self) -> dict:
        d = asdict(self)
        d["caps"] = [{"max_score": v, "reason": r} for v, r in self.caps]
        for c in d["checks"]:
            c["score"] = round(c["score"] * 100)
        return d


def grade_for(score: int) -> tuple[str, str]:
    if score >= 85:
        return "A", "Excellent — AI tools can read and reason over this reliably."
    if score >= 70:
        return "B", "Good — minor gaps; most content will be understood."
    if score >= 55:
        return "C", "Fair — noticeable information loss or ambiguity likely."
    if score >= 40:
        return "D", "Poor — significant content is hidden from AI tools."
    return "F", "Not AI-friendly — content is largely unreadable without OCR/manual work."


# --------------------------------------------------------------------------- #
#  Text-quality helpers (shared by PDF and PPTX)
# --------------------------------------------------------------------------- #

_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯฀-๿]")
_PUA = re.compile(r"[-]")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_CID = re.compile(r"\(cid:\d+\)")


def text_quality(text: str) -> dict:
    """Heuristics for garbled / badly-encoded / badly-spaced extracted text."""
    n = len(text)
    if n == 0:
        return {"chars": 0, "garbled_ratio": 0.0, "spaced_letters_ratio": 0.0,
                "run_together_ratio": 0.0, "quality": 1.0}
    cids = _CID.findall(text)
    glyphs = n - sum(len(c) for c in cids) + len(cids)     # each "(cid:N)" is one unreadable glyph
    bad = len(cids) + text.count("�") + len(_PUA.findall(text)) + len(_CTRL.findall(text))
    garbled = min(1.0, bad / max(1, glyphs))

    tokens = text.split()
    nt = len(tokens) or 1
    # "H e l l o  W o r l d" — letters extracted with spaces between them
    singles = sum(1 for t in tokens if len(t) == 1 and t.isalpha())
    spaced = singles / nt
    # "Thisistextwithnospaces" — missing word boundaries (ignore CJK/Thai, URLs)
    long_tok = sum(1 for t in tokens
                   if len(t) > 30 and not _CJK.search(t) and "/" not in t and "@" not in t)
    run_together = long_tok / nt

    q = 1.0
    q -= min(1.0, garbled * 10)                  # 10% garbage → 0
    q -= max(0.0, spaced - 0.15) * 2             # some single letters are normal
    q -= min(0.5, run_together * 10)
    return {"chars": n, "garbled_ratio": round(garbled, 4),
            "spaced_letters_ratio": round(spaced, 4),
            "run_together_ratio": round(run_together, 4),
            "quality": max(0.0, round(q, 3))}


_COMMON_WORDS = set("""
the and of to in is for that with on as are was be by this it at from or an not have has will we our you your
their which can all also its been more may into than other these such per any each must shall should would
yang dan di untuk dengan ini itu dalam ke dari pada adalah akan tidak oleh atau kepada bagi telah juga ada sebagai
de la le les et des en du un une el los las que y por con del der die das und ist von den zu mit il di che per het een van
""".split())


def language_plausibility(text: str) -> dict | None:
    """Detect text that extracts as real letters but is not language — e.g. a font whose
    Unicode mapping is broken or deliberately scrambled ('Wkh txduwhuob uhylhz').
    Works for Latin-script languages; returns None when there is too little Latin text to judge."""
    words = re.findall(r"[A-Za-z]{2,}", text)
    if len(words) < 6:
        return None
    short = len(words) < 40
    letters = "".join(words).lower()
    vowel = sum(letters.count(v) for v in "aeiou") / len(letters)
    common = sum(1 for w in words if w.lower() in _COMMON_WORDS) / len(words)
    novowel = sum(1 for w in words if len(w) >= 3 and not re.search("[aeiouyAEIOUY]", w)) / len(words)
    if short:   # little evidence → demand a stronger signal
        gib = common == 0 and (vowel < 0.25 or novowel > 0.3)
    else:
        gib = common < 0.03 and (vowel < 0.30 or vowel > 0.58 or novowel > 0.2)
    return {"words": len(words), "vowel_ratio": round(vowel, 3), "common_word_ratio": round(common, 3),
            "no_vowel_word_ratio": round(novowel, 3), "gibberish": gib}


def unit_entry(label: str, n: int, kind: str, score: float | None, notes: list[str],
               words: int = 0) -> dict:
    """One page/slide verdict. score None = not scored (blank page)."""
    if score is None:
        status = "blank"
    else:
        score = max(0, min(100, int(round(score))))
        status = "ok" if score >= 85 else ("check" if score >= 50 else "fix")
    return {"n": n, "label": label, "kind": kind, "score": score, "status": status,
            "words": words, "notes": notes}


def pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def md_table(rows: list[list[Any]]) -> str:
    rows = [[("" if c is None else str(c)).replace("\n", " ").replace("|", "\\|") for c in r]
            for r in rows if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


# --------------------------------------------------------------------------- #
#  PDF analysis
# --------------------------------------------------------------------------- #

def analyse_pdf(path: Path, max_pages: int | None = None, export_md: bool = False) -> tuple[Report, str]:
    import pdfplumber
    from pypdf import PdfReader

    rep = Report(file=str(path), file_type="pdf", units=0, unit_name="pages")
    md_parts: list[str] = []

    # ---------- document-level info via pypdf ----------
    reader = PdfReader(str(path))
    encrypted = reader.is_encrypted
    can_open = True
    extract_allowed = True
    if encrypted:
        try:
            can_open = bool(reader.decrypt(""))
        except Exception:
            can_open = False
        if can_open:
            try:
                perms = reader.user_access_permissions
                if perms is not None:
                    from pypdf.constants import UserAccessPermissions as UAP
                    extract_allowed = bool(perms & UAP.EXTRACT)
            except Exception:
                pass

    if not can_open:
        rep.error = "PDF is password-protected; AI tools cannot open it."
        c = Check("access", "Access & permissions", 1, 0.0,
                  findings=["Encrypted with a user password."],
                  recommendations=["Remove the open password before sharing with AI tools."])
        rep.checks = [c]
        rep.caps.append((0, "File cannot be opened"))
        return rep.finalise(), ""

    root = reader.trailer["/Root"]
    root = root.get_object() if hasattr(root, "get_object") else root
    mark_info = root.get("/MarkInfo")
    tagged = bool(mark_info and mark_info.get_object().get("/Marked"))
    struct_root = root.get("/StructTreeRoot")
    lang = root.get("/Lang")
    meta = reader.metadata or {}
    title_meta = (meta.get("/Title") or "").strip() if meta else ""
    if title_meta.lower() in ("untitled", "untitled document", "document", "microsoft word", "slide 1", path.stem.lower()):
        title_meta = ""          # placeholder titles don't help

    outline_count = 0
    try:
        def _count(o):
            n = 0
            for item in o:
                n += _count(item) if isinstance(item, list) else 1
            return n
        outline_count = _count(reader.outline)
    except Exception:
        pass

    # Walk the structure tree: headings, figures, alt text, tables
    struct = Counter()
    if struct_root is not None:
        try:
            sr = struct_root.get_object()
            rolemap = sr.get("/RoleMap") or {}
            rolemap = rolemap.get_object() if hasattr(rolemap, "get_object") else rolemap
            stack, seen, budget = [sr.get("/K")], set(), 100_000
            while stack and budget > 0:
                budget -= 1
                node = stack.pop()
                if node is None:
                    continue
                if hasattr(node, "idnum"):
                    if node.idnum in seen:
                        continue
                    seen.add(node.idnum)
                node = node.get_object() if hasattr(node, "get_object") else node
                if isinstance(node, list):
                    stack.extend(node)
                    continue
                if not isinstance(node, dict):
                    continue
                tag = node.get("/S")
                if tag is not None:
                    tag = str(rolemap.get(tag, tag))
                    if re.fullmatch(r"/H\d?", tag):
                        struct["headings"] += 1
                    elif tag == "/Figure":
                        struct["figures"] += 1
                        if node.get("/Alt"):
                            struct["figures_with_alt"] += 1
                    elif tag == "/Table":
                        struct["tables"] += 1
                    elif tag in ("/L", "/LI"):
                        struct["list_items"] += 1 if tag == "/LI" else 0
                    struct["elements"] += 1
                k = node.get("/K")
                if k is not None:
                    stack.append(k)
        except Exception:
            pass

    # ---------- form-field values per page (not part of page text) ----------
    form_text: dict[int, list[str]] = {}
    for pi, pg in enumerate(reader.pages):
        try:
            for a in (pg.get("/Annots") or []):
                a = a.get_object()
                if a.get("/Subtype") != "/Widget":
                    continue
                v = a.get("/V")
                if v is None and a.get("/Parent") is not None:
                    v = a["/Parent"].get_object().get("/V")
                if v is not None and not str(v).startswith("/") and str(v).strip():
                    form_text.setdefault(pi, []).append(str(v).strip())
        except Exception:
            pass

    # ---------- page-level analysis via pdfplumber ----------
    total_pages = len(reader.pages)
    if max_pages and total_pages > max_pages:
        step = total_pages / max_pages
        page_idx = sorted({int(i * step) for i in range(max_pages)})
    else:
        page_idx = list(range(total_pages))
    rep.units = total_pages

    page_kinds = Counter()
    all_text = []
    sizes = Counter()
    rotated = tiny = total_chars = 0
    multi_col_pages = 0
    tables_found = 0
    empty_tables = 0
    img_count = 0
    outline_pages: list[int] = []
    form_only_pages: list[int] = []
    img_cov_text_pages = []
    scanned_pages: list[int] = []
    empty_pages: list[int] = []

    pages_info = []
    ink_map = _page_ink(path, page_idx)
    with pdfplumber.open(str(path)) as pdf:
        for i in page_idx:
            page = pdf.pages[i]
            pw, ph = float(page.width), float(page.height)
            area = pw * ph or 1.0
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            chars = page.chars
            total_chars += len(chars)
            char_area = 0.0
            p_rot = p_tiny = 0
            for ch in chars:
                s = round(float(ch.get("size", 0)), 1)
                if s:
                    sizes[s] += 1
                if not ch.get("upright", True):
                    rotated += 1; p_rot += 1
                if 0 < s < 5:
                    tiny += 1; p_tiny += 1
                try:
                    char_area += abs(float(ch["x1"]) - float(ch["x0"])) * abs(float(ch["bottom"]) - float(ch["top"]))
                except Exception:
                    pass

            imgs = page.images
            img_count += len(imgs)
            cov = 0.0
            for im in imgs:
                x0, x1 = max(0, float(im["x0"])), min(pw, float(im["x1"]))
                t0, t1 = max(0, float(im["top"])), min(ph, float(im["bottom"]))
                cov += max(0, x1 - x0) * max(0, t1 - t0) / area
            cov = min(1.0, cov)

            p_multicol = _is_multicolumn(page)
            if p_multicol:
                multi_col_pages += 1

            page_tables = []
            try:
                page_tables = page.extract_tables() or []
            except Exception:
                pass
            page_tables = [t for t in page_tables if t and len(t) >= 2 and max(len(r) for r in t) >= 2]
            filled = [t for t in page_tables
                      if sum(1 for r in t for cell in r if cell and str(cell).strip()) >= 2]
            p_empty_tables = len(page_tables) - len(filled)
            empty_tables += p_empty_tables
            tables_found += len(filled)

            # second, independent extractor (pypdf) — many RAG loaders use it
            try:
                alt_len = len((reader.pages[i].extract_text() or "").strip())
            except Exception:
                alt_len = 0

            pages_info.append({"n": i + 1, "text": text, "cov": cov, "curves": len(page.curves),
                               "char_area": min(1.0, char_area / area), "tables": filled,
                               "fvals": form_text.get(i, []), "alt_len": alt_len,
                               "ink": ink_map.get(i), "n_images": len(imgs), "multicol": p_multicol,
                               "rot": p_rot, "tiny": p_tiny, "nchars": len(chars),
                               "empty_tables": p_empty_tables})

    # ---------- boilerplate: lines repeated on most pages (headers, footers, watermarks) ----------
    def _norm(line: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"\d+", "#", line.strip().lower()))
    line_pages = Counter()
    for pi in pages_info:
        for ln in {_norm(l) for l in pi["text"].splitlines() if l.strip()}:
            line_pages[ln] += 1
    boiler = set()
    if len(pages_info) >= 3:
        thresh = max(3, 0.5 * len(pages_info))
        boiler = {ln for ln, k in line_pages.items() if k >= thresh}

    garbled_pages: list[int] = []
    invisible_pages: list[int] = []      # visible content, but no extractable text
    graphic_pages: list[int] = []        # a little text, but most visible marks aren't text
    overlay_pages: list[int] = []
    scanned_with_overlay = 0
    for pi in pages_info:
        n, text, cov, fvals = pi["n"], pi["text"], pi["cov"], pi["fvals"]
        stripped = text.strip()
        # Repeated lines only "don't count" when the page body is an image (stamped/numbered scans);
        # on normal text pages they are left alone, so identical pages aren't mistaken for blank ones.
        if cov > 0.3:
            content = "\n".join(l for l in text.splitlines() if l.strip() and _norm(l) not in boiler).strip()
        else:
            content = stripped
        pi["content_len"] = len(content)
        plaus = language_plausibility(content)
        if len(content) < 20 and sum(len(v) for v in fvals) >= 20:
            kind = "form fields only"; form_only_pages.append(n)
        elif len(content) < 20 and pi["curves"] >= 30 and cov <= 0.4:
            kind = "text as vector outlines"; outline_pages.append(n)
        elif len(content) < 20 and (cov > 0.4 or (pi["n_images"] and cov > 0.15)):
            kind = "scanned/image-only"; scanned_pages.append(n)
            scanned_with_overlay += 1 if len(stripped) >= 20 else 0
        elif len(content) < 20 and (pi["ink"] or 0) > 0.005:
            kind = "visible content, no text"; invisible_pages.append(n)
        elif len(content) < 20:
            kind = "blank/near-empty"; empty_pages.append(n)
        elif plaus is not None and plaus["gibberish"]:
            kind = "garbled text layer"; garbled_pages.append(n)
        elif (pi["ink"] or 0) > 0.05 and len(content) < 300 and pi["char_area"] < 0.1 * pi["ink"]:
            kind = "mostly non-text graphics"; graphic_pages.append(n)
        elif cov > 0.5 and pi["char_area"] < 0.02:
            kind = "image with thin text overlay"; overlay_pages.append(n)
            img_cov_text_pages.append(cov)
        elif len(content) < 200 and cov > 0.6:
            kind = "mostly image"; img_cov_text_pages.append(cov)
        else:
            kind = "text"; img_cov_text_pages.append(cov)
        page_kinds[kind] += 1
        pi["kind"] = kind
        entry = _pdf_page_notes(pi, content, plaus, tagged, struct, len(stripped) >= 20)
        rep.units_detail.append(entry)

        all_text.append(text)
        if fvals:
            all_text.append("\n".join(fvals))
        if export_md:
            md_parts.append(f"\n\n## Page {n}\n")
            if kind == "text as vector outlines":
                md_parts.append("_[No extractable text — text was converted to vector outlines]_")
            elif kind == "scanned/image-only":
                md_parts.append("_[No extractable text — image/scanned page]_")
            elif kind == "visible content, no text":
                md_parts.append("_[Page has visible content but no extractable text]_")
            elif kind == "garbled text layer":
                md_parts.append("_[Text layer is garbled (broken font mapping) — content not usable]_")
            elif stripped:
                md_parts.append(stripped)
            elif not fvals:
                md_parts.append("_[Blank page]_")
            if fvals:
                md_parts.append("\n\n**Form field values:** " + "; ".join(fvals))
            for t in pi["tables"]:
                md_parts.append("\n\n" + md_table(t))
            md_parts.append(_md_notes(entry))

    analysed = len(page_idx) or 1
    joined = "\n".join(all_text).strip()
    tq = text_quality(joined)
    plaus = language_plausibility(joined)
    plumber_len = sum(len(pi["text"].strip()) for pi in pages_info)
    pypdf_len = sum(pi["alt_len"] for pi in pages_info)

    rep.stats = {
        "pages_total": total_pages, "pages_analysed": len(page_idx),
        "page_kinds": dict(page_kinds), "characters": total_chars,
        "words": len(joined.split()), "images": img_count,
        "tables_detected": tables_found, "empty_table_grids": empty_tables,
        "form_field_values": sum(len(v) for v in form_text.values()), "tagged_pdf": tagged,
        "structure_tags": dict(struct), "outline_entries": outline_count,
        "language": str(lang) if lang else None, "title": title_meta or None,
        "encrypted": encrypted, "pdf_producer": (meta.get("/Producer") if meta else None),
    }

    checks = []

    # 1. Text extractability (most important)
    textual = (page_kinds["text"] + 0.5 * page_kinds["mostly image"] + 0.5 * page_kinds["form fields only"]
               + 0.2 * page_kinds["image with thin text overlay"] + 0.2 * page_kinds["mostly non-text graphics"])
    content_pages = analysed - page_kinds["blank/near-empty"]
    if content_pages <= 0:            # every page blank → nothing to read at all
        content_pages = analysed
    c = Check("extractability", "Text extractability", 30, textual / content_pages)
    c.details = {"pages_with_text": page_kinds["text"], "scanned_or_image_pages": len(scanned_pages),
                 "text_as_outlines_pages": len(outline_pages), "form_only_pages": len(form_only_pages),
                 "mostly_image_pages": page_kinds["mostly image"], "blank_pages": len(empty_pages),
                 "garbled_pages": len(garbled_pages), "image_with_overlay_pages": len(overlay_pages),
                 "visible_but_no_text_pages": len(invisible_pages), "mostly_graphics_pages": len(graphic_pages),
                 "boilerplate_lines_ignored": len(boiler),
                 "extractor_chars": {"pdfplumber": plumber_len, "pypdf": pypdf_len}}
    if garbled_pages:
        c.findings.append(f"{len(garbled_pages)} page(s) have a text layer that decodes to gibberish "
                          f"(broken or scrambled font mapping): {_fmt_list(garbled_pages)}")
        c.recommendations.append("The fonts' Unicode mapping is broken or deliberately scrambled: re-export from "
                                 "the source with standard embedded fonts, or replace the text layer with OCR "
                                 "(ocrmypdf --force-ocr).")
    if invisible_pages:
        c.findings.append(f"{len(invisible_pages)} page(s) show content on screen but give no text at all "
                          f"(drawn as shapes, Type3/bitmap fonts, or images the parser can't see): "
                          f"{_fmt_list(invisible_pages)}")
        c.recommendations.append("Re-export from the source document, or OCR the PDF (ocrmypdf --force-ocr) "
                                 "so the visible text becomes real text.")
    if graphic_pages:
        c.findings.append(f"{len(graphic_pages)} page(s) have only a little text; most of what is visible is "
                          f"not text: {_fmt_list(graphic_pages)}")
    if overlay_pages:
        c.findings.append(f"{len(overlay_pages)} page(s) are a large image with only a thin layer of text "
                          f"(stamps, labels, captions): {_fmt_list(overlay_pages)}")
    if outline_pages:
        c.findings.append(f"{len(outline_pages)} page(s) draw their text as vector shapes (fonts converted "
                          f"to outlines) — it looks like text but there are no characters: {_fmt_list(outline_pages)}")
        c.recommendations.append("Re-export without 'convert text to outlines/curves' or 'print as image' "
                                 "(Illustrator, InDesign, Canva, CorelDRAW and some print drivers do this).")
    if form_only_pages:
        c.findings.append(f"{len(form_only_pages)} page(s) hold their content only in form fields — "
                          f"many AI/RAG extractors skip these: {_fmt_list(form_only_pages)}")
        c.recommendations.append("Flatten the form (Print → PDF, or Acrobat 'Flatten') so field values "
                                 "become page text.")
    if empty_pages and len(empty_pages) == analysed:
        c.findings.append("No text was found on any page.")
    if scanned_pages:
        c.findings.append(f"{len(scanned_pages)} page(s) have no real text layer (scanned/image): "
                          f"{_fmt_list(scanned_pages)}")
        if scanned_with_overlay:
            c.findings.append(f"{scanned_with_overlay} of those carry only a repeated header/footer/watermark "
                              "as text — the body itself is an image.")
        c.recommendations.append("Run OCR (e.g. Acrobat 'Recognize Text', ocrmypdf) or export from the "
                                 "source document instead of scanning/printing to PDF.")
    if page_kinds["mostly image"]:
        c.findings.append(f"{page_kinds['mostly image']} page(s) are dominated by images with little text.")
    if plumber_len > 200 and pypdf_len < 0.3 * plumber_len:
        c.findings.append(f"Extractors disagree: pypdf recovers only {pct(pypdf_len / plumber_len)} of the text "
                          "pdfplumber finds — some AI tools will see much less.")
    elif pypdf_len > 200 and plumber_len < 0.3 * pypdf_len:
        c.findings.append("Extractors disagree: pdfplumber recovers far less text than pypdf.")
    if not c.findings and c.score >= 0.999:
        c.findings.append("All content pages have a real text layer.")
    checks.append(c.clamp())

    # 2. Text quality / encoding
    c = Check("text_quality", "Text quality & encoding", 15, tq["quality"] if tq["chars"] else 0.0)
    c.details = dict(tq, language_check=plaus)
    if plaus and plaus["gibberish"]:
        c.score = 0.0
        c.findings.append("Extracted text is not readable language (e.g. 'Wkh txduwhuob…') — characters come "
                          "out, but they are the wrong ones.")
    if tq["chars"] == 0:
        c.findings.append("No text could be extracted at all.")
    if tq["garbled_ratio"] > 0.005:
        c.findings.append(f"{pct(tq['garbled_ratio'])} of extracted characters are garbled "
                          "(missing Unicode mappings / (cid:) glyphs).")
        c.recommendations.append("Re-export with embedded fonts that include ToUnicode maps "
                                 "(avoid 'print to PDF' with symbol/custom fonts).")
    if tq["spaced_letters_ratio"] > 0.25:
        c.findings.append("Text extracts as spaced-out letters (character-positioned text).")
        c.recommendations.append("Avoid letter-spacing/kerning tricks; re-export from the authoring tool.")
    if tq["run_together_ratio"] > 0.02:
        c.findings.append("Many words run together without spaces.")
    if not c.findings:
        c.findings.append("Extracted text is clean and well-encoded.")
    checks.append(c.clamp())

    # 3. Structure & navigation
    body = sizes.most_common(1)[0][0] if sizes else 0
    heading_sizes = [s for s in sizes if body and s >= body * 1.2 and sizes[s] >= 5]
    visual_headings = bool(heading_sizes)
    s = 0.0
    s += 0.45 if tagged and struct["elements"] else 0.0
    s += 0.15 if struct["headings"] else 0.0
    s += 0.2 if outline_count else (0.2 if total_pages <= 3 else 0.0)
    s += 0.2 if visual_headings else 0.0
    c = Check("structure", "Structure & headings", 15, s)
    c.details = {"tagged": tagged, "struct_headings": struct["headings"],
                 "bookmarks": outline_count, "body_font_size": body,
                 "heading_font_sizes": sorted(heading_sizes, reverse=True)[:6]}
    if not tagged:
        c.findings.append("PDF is not tagged — no semantic structure (headings, lists, tables, reading order).")
        c.recommendations.append("Export as a tagged/accessible PDF (Word/PowerPoint: Options → "
                                 "'Document structure tags for accessibility').")
    elif not struct["headings"]:
        c.findings.append("Tagged, but no heading tags (H1–H6) found.")
        c.recommendations.append("Use real heading styles in the source document.")
    if not outline_count and total_pages > 3:
        c.findings.append("No bookmarks/outline for navigation.")
        c.recommendations.append("Enable 'Create bookmarks using headings' when exporting.")
    if not visual_headings:
        c.findings.append("No visual heading hierarchy detected (uniform font sizes).")
    if not c.findings:
        c.findings.append("Well structured: tags, headings and bookmarks present.")
    checks.append(c.clamp())

    # 4. Layout & reading order
    rot_r = rotated / total_chars if total_chars else 0
    tiny_r = tiny / total_chars if total_chars else 0
    mc_r = multi_col_pages / analysed
    s = 1.0 - min(0.4, rot_r * 4) - min(0.3, tiny_r * 3) - (0.0 if tagged else 0.3 * mc_r)
    c = Check("layout", "Layout & reading order", 10, s)
    c.details = {"multi_column_pages": multi_col_pages, "rotated_text_ratio": round(rot_r, 4),
                 "tiny_text_ratio": round(tiny_r, 4)}
    if multi_col_pages:
        c.findings.append(f"{multi_col_pages} page(s) use multi-column layout"
                          + ("" if tagged else " without tags — reading order may interleave columns") + ".")
    if rot_r > 0.02:
        c.findings.append(f"{pct(rot_r)} of text is rotated/vertical.")
    if tiny_r > 0.02:
        c.findings.append(f"{pct(tiny_r)} of text is very small (<5pt) — often footnotes or hidden text.")
    if not c.findings:
        c.findings.append("Simple, linear layout.")
    if s < 0.8:
        c.recommendations.append("Prefer single-column layouts or tag the PDF so reading order is explicit.")
    checks.append(c.clamp())

    # 5. Images, charts & alt text
    if img_count == 0:
        c = Check("images", "Images & alt text", 15, 1.0,
                  findings=["No images — nothing hidden in pictures."])
    else:
        figs = struct["figures"]
        alt_cov = (struct["figures_with_alt"] / figs) if figs else 0.0
        avg_cov = statistics.mean(img_cov_text_pages) if img_cov_text_pages else 0.0
        s = 0.55 * alt_cov + 0.45 * (1 - min(1.0, avg_cov * 1.5))
        c = Check("images", "Images & alt text", 15, s)
        c.details = {"images": img_count, "tagged_figures": figs,
                     "figures_with_alt": struct["figures_with_alt"],
                     "avg_image_coverage_on_text_pages": round(avg_cov, 3)}
        if figs == 0:
            c.findings.append(f"{img_count} image(s) with no alt text (no tagged figures).")
        elif alt_cov < 1:
            c.findings.append(f"{figs - struct['figures_with_alt']} of {figs} figures lack alt text.")
        else:
            c.findings.append("All tagged figures have alt text.")
        if avg_cov > 0.3:
            c.findings.append(f"Images cover ~{pct(avg_cov)} of text pages on average — "
                              "charts/diagrams as pictures hide their data.")
        if s < 0.9:
            c.recommendations.append("Add alt text to images; include key chart numbers as text or a table.")
    checks.append(c.clamp())

    # 6. Tables (only score when there are tables)
    c = Check("tables", "Tables", 5, 1.0)
    c.details = {"tables_detected": tables_found, "empty_table_grids": empty_tables,
                 "tagged_tables": struct["tables"]}
    if empty_tables:
        c.score = 0.0
        why = ("text is drawn as outlines" if outline_pages else
               "the values are in form fields" if form_only_pages else
               "the content is an image" if scanned_pages else
               "it is a blank template, or the text is hidden in a way extractors can't read")
        c.findings.append(f"{empty_tables} table grid(s) found (ruling lines), but every cell extracts empty — "
                          f"likely because {why}.")
    if tables_found:
        c.score = 1.0 if struct["tables"] else 0.7
        c.findings.append(f"{tables_found} table(s) detected as text"
                          + ("; tagged as tables." if struct["tables"] else "; not tagged as tables."))
        if not struct["tables"]:
            c.recommendations.append("Use real table objects with header rows so structure survives export.")
    elif not empty_tables:
        c.findings.append("No text tables detected.")
    checks.append(c.clamp())

    # 7. Metadata & access
    s = 1.0
    c = Check("metadata", "Metadata & access", 10)
    if encrypted:
        s -= 0.3
        c.findings.append("PDF is encrypted" + ("" if extract_allowed else " and blocks text extraction") + ".")
        if not extract_allowed:
            s -= 0.4
            c.recommendations.append("Remove the copy/extract restriction.")
    if not title_meta:
        s -= 0.15
        c.findings.append("No document title in metadata.")
        c.recommendations.append("Set a descriptive document Title in file properties.")
    if not lang:
        s -= 0.15
        c.findings.append("No document language set.")
        c.recommendations.append("Set the document language (helps OCR, tokenisation and screen readers).")
    if not c.findings:
        c.findings.append("Title and language set; no restrictions.")
    c.score = s
    c.details = {"title": title_meta or None, "language": str(lang) if lang else None,
                 "encrypted": encrypted, "extract_allowed": extract_allowed}
    checks.append(c.clamp())

    rep.checks = checks

    # Hard caps: if there is essentially no text, nothing else matters
    ex = checks[0].score
    real_pages = page_kinds["text"] + page_kinds["mostly image"] + page_kinds["form fields only"]
    if garbled_pages and len(garbled_pages) >= 0.5 * max(1, analysed - len(empty_pages)):
        rep.caps.append((25, "The text layer is gibberish — characters extract, but not the real words."))
    if tq["chars"] == 0 or ex < 0.1:
        rep.caps.append((15, "Almost no extractable text — document is effectively an image."))
    elif ex < 0.5:
        rep.caps.append((50, "Less than half of the pages have extractable text."))
    if not extract_allowed:
        rep.caps.append((35, "Text extraction is forbidden by PDF permissions."))

    md = ""
    if export_md:
        md = f"# {title_meta or path.stem}\n" + "".join(md_parts) + "\n"
    return rep.finalise(), md


_KIND_NOTES = {
    "scanned/image-only": (0, "Image-only page (a scan or a picture, covering {cov} of the page) — there is no "
                              "text, so AI tools see nothing here. → OCR it, or export from the source file; "
                              "for a chart, add its numbers as text."),
    "text as vector outlines": (0, "Text is drawn as vector shapes (fonts converted to outlines) — it looks like "
                                   "text but contains no characters. → Re-export without 'outline/curves'."),
    "visible content, no text": (0, "Content is visible on screen but nothing extracts (drawn shapes, Type3/bitmap "
                                    "fonts or images the parser can't see). → OCR or re-export from the source."),
    "garbled text layer": (0, "Text extracts as gibberish ({sample}) — the font's Unicode mapping is broken. "
                              "→ Re-export with standard fonts or replace the text with OCR (--force-ocr)."),
    "form fields only": (50, "All content is inside form fields; many AI tools skip these. → Flatten the form."),
    "image with thin text overlay": (20, "Mostly a picture with only a thin layer of text (labels/stamps); what's in "
                                         "the picture is lost. → OCR it or add the content as text."),
    "mostly non-text graphics": (20, "Only a few words are real text; most of what you see is graphics or drawn "
                                     "shapes. → Add the key content as real text."),
    "mostly image": (50, "An image covers {cov} of the page with little text around it; information inside the "
                         "image is lost. → Add a caption/alt text or put key figures in text."),
}


def _pdf_page_notes(pi: dict, content: str, plaus: dict | None, tagged: bool, struct: Counter,
                    had_any_text: bool) -> dict:
    kind, notes = pi["kind"], []
    words = len(content.split())
    if kind == "blank/near-empty":
        return unit_entry(f"Page {pi['n']}", pi["n"], kind, None, ["Blank page — nothing to read."], 0)
    base = 100.0
    if kind in _KIND_NOTES:
        base, msg = _KIND_NOTES[kind]
        sample = "'" + re.sub(r"\s+", " ", content)[:40] + "…'" if content else ""
        notes.append(msg.format(sample=sample, cov=pct(pi["cov"])))
        if kind == "scanned/image-only" and had_any_text:
            notes.append("The only real text here is a repeated header/footer/watermark.")
    score = base
    if kind in ("text", "mostly image", "image with thin text overlay", "mostly non-text graphics", "form fields only"):
        tq = text_quality(content)
        if tq["chars"] and tq["garbled_ratio"] > 0.005:
            score -= (1 - tq["quality"]) * 40
            notes.append(f"{pct(tq['garbled_ratio'])} of characters don't decode (often bullets, symbols or icon "
                         "fonts). → Use standard fonts for symbols.")
        if tq["spaced_letters_ratio"] > 0.25:
            score -= 15
            notes.append("Text extracts as spaced-out letters ('H e l l o'). → Remove letter-spacing effects.")
        if pi["n_images"] and pi["cov"] > 0.15 and kind == "text" and not struct.get("figures_with_alt"):
            score -= 15
            notes.append(f"{pi['n_images']} image(s) covering {pct(pi['cov'])} of the page have no alt text — "
                         "charts or diagrams in them are invisible to AI. → Add alt text / key numbers as text.")
        if pi["empty_tables"]:
            score -= 20
            notes.append("A table grid is drawn here but its cells extract empty. → Check how the table text was made.")
        if pi["tables"]:
            notes.append(f"{len(pi['tables'])} table(s) extract as text"
                         + (" ✓" if struct.get("tables") else " — not tagged, so header rows may not be recognised."))
        if pi["multicol"] and not tagged:
            score -= 10
            notes.append("Multi-column layout without tags — AI may read across the columns. "
                         "→ Tag the PDF or use one column.")
        if pi["nchars"] and pi["rot"] / pi["nchars"] > 0.05:
            score -= min(30, 40 * pi["rot"] / pi["nchars"])
            notes.append(f"{pct(pi['rot'] / pi['nchars'])} of the text is rotated/vertical — it usually extracts "
                         "scrambled (backwards or one word per line). → Keep important text horizontal.")
        if pi["nchars"] and pi["tiny"] / pi["nchars"] > 0.05:
            score -= min(15, 20 * pi["tiny"] / pi["nchars"])
            notes.append("Some text is tiny (<5pt) — fine print or hidden text that AI will still read.")
        plen = len(pi["text"].strip())
        if plen > 200 and pi["alt_len"] < 0.3 * plen:
            score -= 10
            notes.append(f"A second extractor (pypdf) gets only {pct(pi['alt_len'] / plen)} of this page's text.")
        if pi["fvals"] and kind != "form fields only":
            notes.append(f"{len(pi['fvals'])} filled form field(s) — values may be skipped. → Flatten the form.")
        if kind == "text" and words < 25 and not notes:
            notes.append(f"Only {words} words on this page — fine if it's a cover or divider.")
    if not notes:
        notes.append(f"OK — {words} words of clean, extractable text.")
    return unit_entry(f"Page {pi['n']}", pi["n"], kind, score, notes, words)


def _md_notes(entry: dict) -> str:
    icon = {"ok": "✅", "check": "⚠️", "fix": "❌", "blank": "▫️"}[entry["status"]]
    sc = "" if entry["score"] is None else f" {entry['score']}/100"
    return (f"\n\n> **AI-readiness:** {icon}{sc}\n" +
            "\n".join(f"> - {n}" for n in entry["notes"]))


def _page_ink(pdf_path: Path, indices: list[int]) -> dict[int, float]:
    """Render pages at low resolution and measure the share of pixels that differ from the page
    background. Lets us tell a truly blank page from one whose visible content isn't text.
    Returns {} if no renderer is available."""
    try:
        import pypdfium2 as pdfium
    except Exception:
        return {}
    out: dict[int, float] = {}
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
        for i in indices:
            try:
                img = doc[i].render(scale=40 / 72).to_pil().convert("L")
                hist = img.histogram()
                total = sum(hist) or 1
                bg = max(range(256), key=lambda v: hist[v])          # dominant (background) shade
                ink = sum(h for v, h in enumerate(hist) if abs(v - bg) > 40)
                out[i] = ink / total
            except Exception:
                pass
        doc.close()
    except Exception:
        return {}
    return out


def _is_multicolumn(page) -> bool:
    """Detect a vertical gutter in the middle of the page shared by many lines."""
    try:
        words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
    except Exception:
        return False
    if len(words) < 60:
        return False
    w = float(page.width)
    bins = 60
    occ = [0] * bins
    for wd in words:
        a = int(max(0, float(wd["x0"])) / w * bins)
        b = int(min(w - 0.01, float(wd["x1"])) / w * bins)
        for k in range(a, min(b, bins - 1) + 1):
            occ[k] += 1
    lo, hi = int(bins * 0.3), int(bins * 0.7)
    mid_min = min(occ[lo:hi])
    left, right = max(occ[:lo] or [0]), max(occ[hi:] or [0])
    return mid_min <= 0.03 * len(words) and left > 15 and right > 15


def _fmt_list(nums: list[int], limit: int = 12) -> str:
    s = ", ".join(map(str, nums[:limit]))
    return s + (f", … (+{len(nums) - limit} more)" if len(nums) > limit else "")


# --------------------------------------------------------------------------- #
#  PowerPoint analysis
# --------------------------------------------------------------------------- #

_NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
       "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
_DGM_URI = "http://schemas.openxmlformats.org/drawingml/2006/diagram"


def _iter_shapes(shapes):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield sh, True
            yield from _iter_shapes(sh.shapes)
        else:
            yield sh, False


def _alt_text(shape) -> str:
    try:
        el = shape._element.xpath(".//p:cNvPr")
        if el:
            return (el[0].get("descr") or "").strip()
    except Exception:
        pass
    return ""


def _is_decorative(shape) -> bool:
    try:
        return "decorative" in shape._element.xml and "a16:decorative" in shape._element.xml \
            or bool(shape._element.xpath(".//*[local-name()='decorative'][@val='1']"))
    except Exception:
        return False


def analyse_pptx(path: Path, export_md: bool = False, display_name: str | None = None) -> tuple[Report, str]:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
    from pptx.util import Pt

    prs = Presentation(str(path))
    slides = list(prs.slides)
    rep = Report(file=display_name or str(path), file_type="pptx", units=len(slides), unit_name="slides")
    sw, sh_ = int(prs.slide_width or 12192000), int(prs.slide_height or 6858000)
    slide_area = sw * sh_ or 1

    md: list[str] = []
    titles: list[str] = []
    per = []                       # per-slide stats
    all_text: list[str] = []
    pics = pics_alt = pics_decor = 0
    tables = charts = smartart = groups = media = ole = 0
    tiny_runs = total_runs = 0

    for idx, slide in enumerate(slides, 1):
        st = {"n": idx, "chars": 0, "text_shapes": 0, "pic_cov": 0.0, "title": "",
              "notes": "", "hidden": slide._element.get("show") == "0", "smartart": 0,
              "pics": 0, "pics_no_alt": 0, "tables": 0, "charts": 0, "media": 0, "ole": 0,
              "groups": 0, "runs": 0, "tiny_runs": 0, "text": []}
        body_lines: list[str] = []
        slide_md: list[str] = []

        title_shape = None
        try:
            title_shape = slide.shapes.title
        except Exception:
            pass
        if title_shape is not None and title_shape.has_text_frame:
            st["title"] = title_shape.text_frame.text.strip()

        for shape, is_group in _iter_shapes(slide.shapes):
            if is_group:
                groups += 1; st["groups"] += 1
                continue
            stype = shape.shape_type
            # pictures (incl. picture placeholders that hold an image)
            is_pic = stype == MSO_SHAPE_TYPE.PICTURE or (
                getattr(shape, "is_placeholder", False) and hasattr(shape, "image")
                and shape._element.tag.endswith("}pic"))
            if is_pic:
                pics += 1; st["pics"] += 1
                alt = _alt_text(shape)
                if _is_decorative(shape):
                    pics_decor += 1
                elif alt and not re.fullmatch(r"(picture|image|graphic|screenshot)?\s*\d*(\.\w{3,4})?",
                                              alt, re.I):
                    pics_alt += 1
                    st["chars"] += len(alt)      # described images still convey content
                    slide_md.append(f"_[Image: {alt}]_")
                else:
                    st["pics_no_alt"] += 1
                    slide_md.append("_[Image without alt text]_")
                try:
                    st["pic_cov"] += (shape.width * shape.height) / slide_area
                except Exception:
                    pass
                continue
            if stype in (MSO_SHAPE_TYPE.MEDIA,) or shape._element.xpath(".//p:nvPr/a:videoFile|.//p:nvPr/a:audioFile"):
                media += 1; st["media"] += 1
            if stype in (MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT, MSO_SHAPE_TYPE.LINKED_OLE_OBJECT):
                ole += 1; st["ole"] += 1
                slide_md.append("_[Embedded object]_")
                continue
            if getattr(shape, "has_table", False) and shape.has_table:
                tables += 1; st["tables"] += 1
                rows = [[cell.text for cell in r.cells] for r in shape.table.rows]
                slide_md.append(md_table(rows))
                for r in rows:
                    all_text.append(" ".join(r)); st["text"].append(" ".join(r))
                    st["chars"] += sum(len(x) for x in r)
                continue
            if getattr(shape, "has_chart", False) and shape.has_chart:
                charts += 1; st["charts"] += 1
                slide_md.append(_chart_md(shape.chart))
                continue
            if shape._element.xpath(f".//a:graphicData[@uri='{_DGM_URI}']"):
                smartart += 1
                st["smartart"] += 1
                slide_md.append("_[SmartArt diagram — text stored outside the slide; many extractors miss it]_")
                continue
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    st["text_shapes"] += 1
                    st["chars"] += len(txt)
                    all_text.append(txt); st["text"].append(txt)
                    if shape is not title_shape and not (
                            title_shape is not None and shape.shape_id == title_shape.shape_id):
                        body_lines.append(txt)
                for p in shape.text_frame.paragraphs:
                    for r in p.runs:
                        if r.text.strip():
                            total_runs += 1; st["runs"] += 1
                            if r.font.size is not None and r.font.size < Pt(9):
                                tiny_runs += 1; st["tiny_runs"] += 1

        if slide.has_notes_slide:
            try:
                st["notes"] = slide.notes_slide.notes_text_frame.text.strip()
            except Exception:
                pass
        if st["notes"]:
            all_text.append(st["notes"])

        st["pic_cov"] = min(1.0, st["pic_cov"])
        titles.append(st["title"])
        per.append(st)

        chunk = [f"\n\n## Slide {idx}: {st['title'] or '(untitled)'}"
                 + ("  _(hidden)_" if st["hidden"] else "") + "\n"]
        if body_lines:
            chunk.append("\n\n".join(body_lines))
        if slide_md:
            chunk.append("\n\n" + "\n\n".join(slide_md))
        if st["notes"]:
            chunk.append("\n\n> **Speaker notes:** " + st["notes"].replace("\n", "\n> "))
        st["md"] = "".join(chunk)

    n = len(per) or 1
    first_with_title: dict[str, int] = {}
    for st in per:
        if st["title"]:
            first_with_title.setdefault(st["title"].lower(), st["n"])
    for st in per:
        entry = _slide_notes(st, first_with_title)
        rep.units_detail.append(entry)
        if export_md:
            md.append(st["md"] + _md_notes(entry))
    joined = "\n".join(all_text).strip()
    tq = text_quality(joined)
    image_only = [s["n"] for s in per if s["chars"] < 15 and s["pic_cov"] > 0.35]
    empty = [s["n"] for s in per if s["chars"] < 15 and s["pic_cov"] <= 0.35 and not s["smartart"]]
    titled = [s for s in per if s["title"]]
    dup_titles = sum(c - 1 for c in Counter(t.lower() for t in titles if t).values() if c > 1)
    with_notes = [s for s in per if s["notes"]]
    busy = [s["n"] for s in per if s["text_shapes"] > 8]
    hidden = [s["n"] for s in per if s["hidden"]]
    core = prs.core_properties

    rep.stats = {
        "slides": len(slides), "characters": tq["chars"], "words": len(joined.split()),
        "pictures": pics, "pictures_with_alt": pics_alt, "pictures_decorative": pics_decor,
        "tables": tables, "charts": charts, "smartart": smartart, "groups": groups,
        "media": media, "embedded_objects": ole, "slides_with_notes": len(with_notes),
        "hidden_slides": len(hidden), "title": core.title or None,
    }

    checks = []

    # 1. Extractability
    c = Check("extractability", "Text extractability", 25,
              1 - (len(image_only) + 0.5 * len(empty)) / n)
    c.details = {"image_only_slides": image_only, "empty_slides": empty}
    if image_only:
        c.findings.append(f"{len(image_only)} slide(s) are pictures with no real text: {_fmt_list(image_only)}")
        c.recommendations.append("Replace screenshot/picture slides with live text, or add the text to "
                                 "alt text / speaker notes.")
    if empty:
        c.findings.append(f"{len(empty)} slide(s) have almost no text: {_fmt_list(empty)}")
    if not c.findings:
        c.findings.append("Every slide carries real, selectable text.")
    checks.append(c.clamp())

    # 2. Slide titles
    tscore = len(titled) / n - min(0.3, dup_titles / n)
    c = Check("titles", "Slide titles", 15, tscore)
    missing = [s["n"] for s in per if not s["title"]]
    c.details = {"slides_with_title": len(titled), "missing": missing, "duplicate_titles": dup_titles}
    if missing:
        c.findings.append(f"{len(missing)} slide(s) lack a title placeholder: {_fmt_list(missing)}")
        c.recommendations.append("Give every slide a unique title in the title placeholder "
                                 "(not a free text box) — AI uses titles to segment and cite slides.")
    if dup_titles:
        c.findings.append(f"{dup_titles} duplicated slide title(s).")
    if not c.findings:
        c.findings.append("Every slide has a unique title.")
    checks.append(c.clamp())

    # 3. Alt text
    meaningful = pics - pics_decor
    c = Check("alt_text", "Images & alt text", 15, (pics_alt / meaningful) if meaningful else 1.0)
    c.details = {"pictures": pics, "with_alt": pics_alt, "decorative": pics_decor}
    if meaningful and pics_alt < meaningful:
        c.findings.append(f"{meaningful - pics_alt} of {meaningful} picture(s) have no meaningful alt text.")
        c.recommendations.append("Add alt text describing what each image shows (or mark purely "
                                 "decorative images as decorative).")
    elif pics:
        c.findings.append("All meaningful pictures have alt text.")
    else:
        c.findings.append("No pictures.")
    checks.append(c.clamp())

    # 4. Text quality
    c = Check("text_quality", "Text quality", 10, tq["quality"] if tq["chars"] else 0.0)
    c.details = dict(tq, tiny_font_runs=tiny_runs)
    if tq["garbled_ratio"] > 0.005:
        c.findings.append(f"{pct(tq['garbled_ratio'])} of characters are garbled/private-use glyphs "
                          "(e.g. icon fonts used as text).")
    if total_runs and tiny_runs / total_runs > 0.15:
        c.score -= 0.2
        c.findings.append(f"{pct(tiny_runs / total_runs)} of text runs are under 9pt.")
    if not c.findings:
        c.findings.append("Text is clean.")
    checks.append(c.clamp())

    # 5. Reading order & complexity
    sa_slides = sum(1 for s in per if s["smartart"])
    s = 1 - 0.6 * (len(busy) / n) - 0.5 * (sa_slides / n) - min(0.2, groups / (n * 10))
    c = Check("reading_order", "Reading order & complexity", 10, s)
    c.details = {"busy_slides": busy, "smartart_shapes": smartart, "group_shapes": groups}
    if busy:
        c.findings.append(f"{len(busy)} slide(s) have >8 separate text boxes — reading order is ambiguous: "
                          f"{_fmt_list(busy)}")
        c.recommendations.append("Consolidate scattered text boxes into placeholders; check the "
                                 "Selection Pane / Reading Order pane.")
    if smartart:
        c.findings.append(f"{smartart} SmartArt diagram(s) — their text is stored separately and often lost.")
        c.recommendations.append("Convert SmartArt to shapes or repeat its text as bullets/notes.")
    if groups > n * 3:
        c.findings.append(f"{groups} grouped shapes — heavy grouping fragments content.")
    if not c.findings:
        c.findings.append("Slides have a clear, simple structure.")
    checks.append(c.clamp())

    # 6. Data & visuals
    avg_pic = statistics.mean(s["pic_cov"] for s in per) if per else 0
    s = 1 - min(0.6, avg_pic * 0.9) - (0.2 if media else 0) - (0.2 if ole else 0)
    c = Check("data", "Data, charts & media", 10, s)
    c.details = {"native_tables": tables, "native_charts": charts, "avg_picture_coverage": round(avg_pic, 3),
                 "media": media, "embedded_objects": ole}
    if tables or charts:
        c.findings.append(f"{tables} native table(s) and {charts} native chart(s) — data is machine-readable.")
    if avg_pic > 0.25:
        c.findings.append(f"Pictures cover ~{pct(avg_pic)} of slide area on average; "
                          "pasted charts/tables as images hide their numbers.")
        c.recommendations.append("Use native PowerPoint charts/tables instead of pasted images.")
    if media:
        c.findings.append(f"{media} audio/video object(s) — content not visible to text-based AI.")
        c.recommendations.append("Add a transcript or summary of media in the speaker notes.")
    if ole:
        c.findings.append(f"{ole} embedded OLE object(s) (e.g. Excel/Visio) — usually not extracted.")
    if not c.findings:
        c.findings.append("No hidden data in pictures or media.")
    checks.append(c.clamp())

    # 7. Speaker notes (context)
    c = Check("notes", "Speaker notes / context", 10, min(1.0, len(with_notes) / n * 1.25))
    c.details = {"slides_with_notes": len(with_notes)}
    if len(with_notes) < n:
        c.findings.append(f"{n - len(with_notes)} of {n} slide(s) have no speaker notes.")
        c.recommendations.append("Add speaker notes — they give AI the narrative that terse bullets omit.")
    else:
        c.findings.append("All slides have speaker notes.")
    if hidden:
        c.findings.append(f"{len(hidden)} hidden slide(s): {_fmt_list(hidden)} (may confuse or leak into answers).")
    checks.append(c.clamp())

    # 8. Metadata
    c = Check("metadata", "Metadata", 5, 1.0 if core.title else 0.4)
    c.details = {"title": core.title or None, "author": core.author or None, "language": core.language or None}
    if not core.title:
        c.findings.append("No presentation title in file properties.")
        c.recommendations.append("Set File → Info → Title.")
    else:
        c.findings.append("Title set in properties.")
    checks.append(c.clamp())

    rep.checks = checks
    if tq["chars"] == 0:
        rep.caps.append((15, "No extractable text in the presentation."))
    elif checks[0].score < 0.5:
        rep.caps.append((50, "Half or more of the slides carry no real text."))

    out = ""
    if export_md:
        out = f"# {core.title or Path(display_name or path).stem}\n" + "".join(md) + "\n"
    return rep.finalise(), out


def _slide_notes(st: dict, first_with_title: dict) -> dict:
    notes, score, kind = [], 100.0, "text"
    text = "\n".join(st["text"])
    words = len(text.split())
    if st["chars"] < 15 and st["pic_cov"] > 0.35:
        kind, score = "picture-only", 0
        notes.append("This slide is a picture with no real text — AI sees nothing. → Rebuild it as text, or put "
                     "its content in alt text / speaker notes.")
    elif st["chars"] < 15 and not st["smartart"]:
        kind, score = "near-empty", 40
        notes.append("Almost no text on this slide. → Fine for a divider; otherwise add the message as text.")
    if not st["title"]:
        score -= 15
        notes.append("No title in the title placeholder. → Add a short, unique title (AI uses it to find and cite slides).")
    elif first_with_title.get(st["title"].lower()) != st["n"]:
        score -= 5
        notes.append(f"Same title as slide {first_with_title[st['title'].lower()]}. → Make titles unique.")
    if st["pics_no_alt"]:
        score -= 15
        notes.append(f"{st['pics_no_alt']} picture(s) without alt text. → Describe what each shows.")
    if st["pic_cov"] > 0.4 and kind == "text":
        score -= 10
        notes.append(f"Pictures cover {pct(st['pic_cov'])} of the slide — text, charts or tables inside them "
                     "are lost. → Use native charts/tables or add the numbers as text.")
    if st["smartart"]:
        score -= 15
        notes.append("SmartArt here — its text is stored separately and often missed. → Convert to shapes or "
                     "repeat the points as bullets.")
    if st["text_shapes"] > 8:
        score -= 10
        notes.append(f"{st['text_shapes']} separate text boxes — reading order is unclear. → Use placeholders "
                     "and check the Reading Order pane.")
    if st["runs"] and st["tiny_runs"] / st["runs"] > 0.3:
        score -= 5
        notes.append("Lots of small text (<9pt).")
    if st["media"]:
        score -= 10
        notes.append("Audio/video on this slide — AI can't hear or watch it. → Add a summary or transcript in the notes.")
    if st["ole"]:
        score -= 10
        notes.append("Embedded object (e.g. Excel/Visio) — usually not extracted. → Paste the key data as a table.")
    tq = text_quality(text)
    if tq["chars"] and tq["garbled_ratio"] > 0.005:
        score -= (1 - tq["quality"]) * 40
        notes.append(f"{pct(tq['garbled_ratio'])} of characters don't decode (icon fonts or symbols).")
    if not st["notes"]:
        score -= 5
        notes.append("No speaker notes. → Add the talking points; they give AI the context bullets leave out.")
    if st["hidden"]:
        notes.append("Hidden slide — AI tools will still read it. → Delete it if it shouldn't be used.")
    if st["tables"] or st["charts"]:
        notes.append(f"Native {'table' if st['tables'] else ''}{' and ' if st['tables'] and st['charts'] else ''}"
                     f"{'chart' if st['charts'] else ''} — data is machine-readable ✓")
    if not notes or all(n.endswith("✓") for n in notes):
        notes.insert(0, f"OK — {words} words, titled, nothing hidden.")
    return unit_entry(f"Slide {st['n']}", st["n"], kind, score, notes, words)


def _chart_md(chart) -> str:
    try:
        title = chart.chart_title.text_frame.text if chart.has_title else "Chart"
    except Exception:
        title = "Chart"
    try:
        plot = chart.plots[0]
        cats = [str(c) for c in plot.categories]
        rows = [["Series"] + cats]
        for s in plot.series:
            rows.append([s.name] + [("" if v is None else f"{v:g}") for v in s.values])
        return f"**{title}** (native chart)\n\n" + md_table(rows)
    except Exception:
        return f"**{title}** (native chart)"


# --------------------------------------------------------------------------- #
#  Legacy .ppt → .pptx
# --------------------------------------------------------------------------- #

def convert_ppt(path: Path, tmp: str) -> Path:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("Legacy .ppt needs LibreOffice (soffice) to convert to .pptx.")
    subprocess.run([soffice, "--headless", "--convert-to", "pptx", "--outdir", tmp, str(path)],
                   check=True, capture_output=True, timeout=180)
    out = Path(tmp) / (path.stem + ".pptx")
    if not out.exists():
        raise RuntimeError("LibreOffice conversion failed.")
    return out


# --------------------------------------------------------------------------- #
#  Entry points
# --------------------------------------------------------------------------- #

def analyse(path: str | Path, max_pages: int | None = None, export_md: bool = False) -> tuple[Report, str]:
    """Analyse one file. Returns (Report, markdown_or_empty)."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".pdf":
            return analyse_pdf(p, max_pages=max_pages, export_md=export_md)
        if ext in (".pptx", ".pptm", ".ppsx", ".potx"):
            return analyse_pptx(p, export_md=export_md)
        if ext in (".ppt", ".pps", ".pot"):
            with tempfile.TemporaryDirectory() as tmp:
                conv = convert_ppt(p, tmp)
                rep, md = analyse_pptx(conv, export_md=export_md, display_name=str(p))
                rep.file_type = "ppt (converted)"
                return rep, md
        raise ValueError(f"Unsupported file type: {ext}")
    except Exception as e:  # never crash a batch run
        rep = Report(file=str(p), file_type=ext.lstrip("."), units=0, unit_name="", error=str(e))
        rep.grade, rep.verdict = "?", "Could not analyse file."
        return rep, ""


def _bar(score: float, width: int = 20) -> str:
    filled = int(round(score * width))
    return "█" * filled + "░" * (width - filled)


def print_report(rep: Report, color: bool = True, page_notes: bool = True, issues_only: bool = False) -> None:
    def c(code, s):
        return f"\033[{code}m{s}\033[0m" if color else s
    gcol = {"A": "32", "B": "32", "C": "33", "D": "31", "F": "31"}.get(rep.grade, "0")
    print("=" * 72)
    print(c("1", f"{Path(rep.file).name}") + (f"  ({rep.file_type}, {rep.units} {rep.unit_name})" if rep.unit_name else ""))
    if rep.error and not rep.checks:
        print(c("31", f"  ERROR: {rep.error}"))
        return
    print(f"  AI-friendliness score: {c('1;' + gcol, f'{rep.score}/100  grade {rep.grade}')}")
    print(f"  {rep.verdict}")
    for v, r in rep.caps:
        if rep.score <= v:
            print(c("31", f"  ⚠ Score capped at {v}: {r}"))
    print("-" * 72)
    for ch in rep.checks:
        print(f"  {ch.name:<28} {_bar(ch.score)} {round(ch.score * 100):>3}   (weight {ch.weight:g})")
        for f in ch.findings:
            print(f"      • {f}")
    recs = [r for ch in sorted(rep.checks, key=lambda x: (x.score - 1) * x.weight)
            for r in ch.recommendations]
    seen, uniq = set(), []
    for r in recs:
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    if uniq:
        print("-" * 72)
        print(c("1", "  Top fixes (highest impact first):"))
        for i, r in enumerate(uniq[:8], 1):
            print(f"   {i}. {r}")
    if page_notes and rep.units_detail:
        units = [u for u in rep.units_detail if not (issues_only and u["status"] in ("ok", "blank"))]
        print("-" * 72)
        title = f"  {rep.unit_name[:-1].capitalize()}-by-{rep.unit_name[:-1]} notes"
        print(c("1", title) + (" (issues only)" if issues_only else ""))
        if not units:
            print("   Every " + rep.unit_name[:-1] + " is OK.")
        icons = {"ok": ("✓", "32"), "check": ("!", "33"), "fix": ("✗", "31"), "blank": ("·", "90")}
        import textwrap
        for u in units:
            ic, col = icons[u["status"]]
            sc = "  –" if u["score"] is None else f"{u['score']:>3}"
            print(f"   {c(col, ic)} {u['label']:<10} {sc}")
            for note in u["notes"]:
                for j, line in enumerate(textwrap.wrap(note, 78)):
                    print(" " * 6 + ("- " if j == 0 else "  ") + line)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Score how AI-friendly PPT/PPTX/PDF files are.")
    ap.add_argument("files", nargs="+", help="Files to analyse (.pdf, .pptx, .ppt)")
    ap.add_argument("--json", action="store_true", help="Print JSON instead of a text report")
    ap.add_argument("--export-md", metavar="DIR", help="Also write AI-ready Markdown extraction to DIR")
    ap.add_argument("--max-pages", type=int, default=None,
                    help="Optional: sample at most N pages of very large PDFs (default: analyse every page)")
    ap.add_argument("--min-score", type=int, help="Exit with code 2 if any file scores below this (CI use)")
    ap.add_argument("--issues-only", action="store_true",
                    help="In the page/slide notes, list only pages that need attention")
    ap.add_argument("--no-page-notes", action="store_true", help="Hide the page/slide-by-page notes")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)

    reports = []
    for f in a.files:
        rep, md = analyse(f, max_pages=a.max_pages, export_md=bool(a.export_md))
        reports.append(rep)
        if a.export_md and md:
            os.makedirs(a.export_md, exist_ok=True)
            Path(a.export_md, Path(f).stem + ".md").write_text(md, encoding="utf-8")

    if a.json:
        out = [r.to_dict() for r in reports]
        print(json.dumps(out[0] if len(out) == 1 else out, indent=2, default=str))
    else:
        color = not a.no_color and sys.stdout.isatty()
        for r in reports:
            print_report(r, color=color, page_notes=not a.no_page_notes, issues_only=a.issues_only)
        if len(reports) > 1:
            print("=" * 72)
            print("Summary")
            for r in sorted(reports, key=lambda r: r.score):
                print(f"  {r.score:>3}  {r.grade}  {Path(r.file).name}")
        print("=" * 72)

    if a.min_score is not None and any(r.score < a.min_score for r in reports):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
