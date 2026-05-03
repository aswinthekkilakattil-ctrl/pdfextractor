"""
DOCX Service — production-grade PDF → image extraction pipeline.

Why DOCX?
  Digital PDFs with selectable content embed charts as raster images inside
  the file.  pdf2docx unpacks those images verbatim into word/media/.
  We get pixel-perfect PNG/JPEG files with zero rendering artifacts and zero
  false-positives from text — without any OpenCV contour guesswork.

Pipeline
────────
  1. pdf2docx      : PDF  →  DOCX
  2. ZIP parser    : DOCX →  word/media/image*.png  +  document.xml
  3. XML walker    : document.xml → ordered sequence [text | image | page-break]
  4. Size filter   : drop logos / decorations  (< MIN_VISUAL_WIDTH × MIN_VISUAL_HEIGHT)
  5. Hash matcher  : PyMuPDF extracts every embedded image with its real page
                     number; we match by SHA-256 to stamp accurate pages on
                     every DOCX image (DOCX page-break counting is imprecise).
  6. Save          : each useful image saved as PNG to output_dir/

Public API
──────────
  extract_visuals_from_pdf(pdf_path, output_dir, file_id)
      → (visual_items, text_sequence)

  visual_items  List[dict]  — one entry per chart/graph/table found
  text_sequence List[dict]  — full ordered sequence for question-detection
"""

from __future__ import annotations

import hashlib
import io
import logging
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import fitz  # PyMuPDF — used only for page-number resolution
from lxml import etree
from PIL import Image

from app.config import MIN_VISUAL_AREA, MIN_VISUAL_HEIGHT, MIN_VISUAL_WIDTH

logger = logging.getLogger("questionvision")

# ── DOCX XML namespace shortcuts ─────────────────────────────────────────────
_W   = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R   = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_A   = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


# ─────────────────────────────────────────────────────────────────────────────
# Step 1 — PDF → DOCX
# ─────────────────────────────────────────────────────────────────────────────

def convert_pdf_to_docx(pdf_path: Path, docx_path: Path) -> None:
    """
    Convert *pdf_path* to *docx_path* using pdf2docx.
    Import is deferred because pdf2docx has a slow module-level initialisation.
    """
    from pdf2docx import Converter  # noqa: PLC0415

    cv = Converter(str(pdf_path))
    try:
        cv.convert(str(docx_path), start=0, end=None)
    finally:
        cv.close()

    if not docx_path.exists() or docx_path.stat().st_size < 100:
        raise RuntimeError(
            f"pdf2docx produced no usable output at {docx_path}. "
            "Check that the PDF is a valid digital (non-scanned) file."
        )


# ─────────────────────────────────────────────────────────────────────────────
# Step 2 — Parse DOCX ZIP
# ─────────────────────────────────────────────────────────────────────────────

def _load_rels(zf: zipfile.ZipFile) -> Dict[str, str]:
    """
    Parse word/_rels/document.xml.rels.
    Returns {rId: "media/imageN.ext"} for every image relationship.
    """
    rels: Dict[str, str] = {}
    rels_path = "word/_rels/document.xml.rels"
    if rels_path not in zf.namelist():
        return rels

    tree = etree.fromstring(zf.read(rels_path))
    for rel in tree.findall(f"{_REL}Relationship"):
        if "/image" in rel.get("Type", ""):
            rid    = rel.get("Id", "")
            target = rel.get("Target", "")   # e.g. "media/image1.png"
            if rid:
                rels[rid] = target
    return rels


def _load_media(zf: zipfile.ZipFile) -> Dict[str, bytes]:
    """Load every file under word/media/ and return {basename: bytes}."""
    media: Dict[str, bytes] = {}
    for name in zf.namelist():
        if name.startswith("word/media/"):
            basename = name.split("/")[-1]
            media[basename] = zf.read(name)
    return media


# ─────────────────────────────────────────────────────────────────────────────
# Step 3 — Walk document.xml → ordered sequence
# ─────────────────────────────────────────────────────────────────────────────

def _walk_body(
    body_elem: etree._Element,
    rels: Dict[str, str],
) -> List[Dict]:
    """
    Walk every paragraph in the DOCX body in document order and build a flat
    sequence of typed items:

      {type: "text",       text: str,         page: int, seq_idx: int}
      {type: "image",      media_file: str,   page: int, seq_idx: int}
      {type: "page_break",                    page: int, seq_idx: int}

    Handles paragraphs that are direct children of <w:body> AND paragraphs
    nested inside table cells (<w:tbl> → <w:tr> → <w:tc> → <w:p>), so
    images placed in a table column are captured with correct context.
    """
    sequence: List[Dict] = []
    current_page = 1
    counter = 0

    def _emit(item: Dict) -> None:
        nonlocal counter
        item["seq_idx"] = counter
        counter += 1
        sequence.append(item)

    for para in body_elem.iter(f"{_W}p"):
        text_parts: List[str] = []
        img_refs:   List[str] = []

        for elem in para.iter():
            tag = elem.tag

            # ── Plain text ───────────────────────────────────────────────────
            if tag == f"{_W}t":
                text_parts.append(elem.text or "")

            # ── Explicit page-break ──────────────────────────────────────────
            if tag == f"{_W}br" and elem.get(f"{_W}type") == "page":
                current_page += 1
                _emit({"type": "page_break", "page": current_page})

            # ── pdf2docx rendered-page marker ────────────────────────────────
            if tag == f"{_W}lastRenderedPageBreak":
                current_page += 1

            # ── Image reference (DrawingML blip) ─────────────────────────────
            if tag == f"{_A}blip":
                rid = elem.get(f"{_R}embed") or elem.get(f"{_R}link", "")
                if rid and rid in rels:
                    # rels[rid] = "media/image1.png" → basename = "image1.png"
                    basename = rels[rid].split("/")[-1]
                    img_refs.append(basename)

        # Emit text paragraph
        text = " ".join(text_parts).strip()
        if text:
            _emit({"type": "text", "text": text, "page": current_page})

        # Emit image items (one per image in this paragraph)
        for media_file in img_refs:
            _emit({"type": "image", "media_file": media_file, "page": current_page})

    return sequence


def parse_docx(
    docx_path: Path,
) -> Tuple[List[Dict], Dict[str, bytes]]:
    """
    Open the DOCX ZIP and return (sequence, media_bytes).

    sequence    — ordered list of text / image / page_break items
    media_bytes — {basename: raw_bytes} for every file in word/media/
    """
    with zipfile.ZipFile(str(docx_path), "r") as zf:
        rels       = _load_rels(zf)
        media      = _load_media(zf)
        doc_xml    = zf.read("word/document.xml")

    root = etree.fromstring(doc_xml)
    body = root.find(f"{_W}body")
    if body is None:
        raise RuntimeError("Malformed DOCX: <w:body> not found in document.xml")

    sequence = _walk_body(body, rels)
    return sequence, media


# ─────────────────────────────────────────────────────────────────────────────
# Step 4 — Size filter
# ─────────────────────────────────────────────────────────────────────────────

def _is_useful(img_bytes: bytes) -> bool:
    """
    Return True if the image meets the minimum chart/diagram size threshold.
    Rejects logos, bullet icons, watermarks, and other decorations.
    """
    try:
        pil = Image.open(io.BytesIO(img_bytes))
        w, h = pil.size
        return (
            w >= MIN_VISUAL_WIDTH
            and h >= MIN_VISUAL_HEIGHT
            and w * h >= MIN_VISUAL_AREA
        )
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Step 5 — Accurate page numbers via PyMuPDF hash matching
# ─────────────────────────────────────────────────────────────────────────────

def _pdf_image_hash_map(pdf_path: Path) -> Dict[str, int]:
    """
    Walk every embedded image in the PDF with PyMuPDF and build a map
    {sha256_hex[:20]: page_number}.

    These are the ground-truth page numbers — DOCX page-break tracking
    is an estimate and can be off by one.
    """
    doc     = fitz.open(str(pdf_path))
    hashmap: Dict[str, int] = {}
    for pg_idx in range(len(doc)):
        page = doc[pg_idx]
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            try:
                base   = doc.extract_image(xref)
                digest = hashlib.sha256(base["image"]).hexdigest()[:20]
                if digest not in hashmap:
                    hashmap[digest] = pg_idx + 1
            except Exception:
                continue
    doc.close()
    return hashmap


def _resolve_pages(
    visuals: List[Dict],
    pdf_path: Path,
) -> List[Dict]:
    """
    Stamp each visual with the authoritative page number from PyMuPDF.
    Falls back to the DOCX-derived estimate when no match is found
    (e.g. if pdf2docx re-encoded the image slightly).
    """
    hashmap = _pdf_image_hash_map(pdf_path)
    for v in visuals:
        raw_bytes = v.get("_raw_bytes", b"")
        if raw_bytes:
            digest = hashlib.sha256(raw_bytes).hexdigest()[:20]
            if digest in hashmap:
                v["page_number"] = hashmap[digest]
    return visuals


# ─────────────────────────────────────────────────────────────────────────────
# Context helper
# ─────────────────────────────────────────────────────────────────────────────

def get_context(
    sequence: List[Dict],
    image_seq_idx: int,
    window: int = 10,
) -> Tuple[List[str], List[str]]:
    """
    Return (texts_before, texts_after) — up to *window* text paragraphs
    immediately surrounding the image in document order.
    """
    before: List[str] = []
    after:  List[str] = []

    for item in reversed(sequence[:image_seq_idx]):
        if item["type"] == "text":
            before.insert(0, item["text"])
            if len(before) >= window:
                break

    for item in sequence[image_seq_idx + 1:]:
        if item["type"] == "text":
            after.append(item["text"])
            if len(after) >= window:
                break

    return before, after


# ─────────────────────────────────────────────────────────────────────────────
# Step 6 — Save image and build visual dict
# ─────────────────────────────────────────────────────────────────────────────

def _save_image(
    img_bytes: bytes,
    output_dir: Path,
    asset_id: str,
) -> Tuple[str, bytes]:
    """
    Normalise to RGB PNG and save.  Returns (filename, png_bytes).
    Raises on failure so the caller can skip this image.
    """
    pil      = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    filename = f"{asset_id}.png"
    path     = output_dir / filename
    pil.save(str(path), "PNG", optimize=True)
    return filename, path.read_bytes()


# ─────────────────────────────────────────────────────────────────────────────
# Master entry point
# ─────────────────────────────────────────────────────────────────────────────

def extract_visuals_from_pdf(
    pdf_path: Path,
    output_dir: Path,
    file_id: str,
) -> Tuple[List[Dict], List[Dict]]:
    """
    Full pipeline.  Returns (visual_items, text_sequence).

    visual_items  — list of dicts, one per useful chart/graph/table:
        asset_id         str
        image_filename   str   (saved PNG name)
        page_number      int   (authoritative, from PyMuPDF)
        seq_idx          int   (position in text_sequence)
        context_before   List[str]
        context_after    List[str]
        source           "docx"

    text_sequence — full ordered sequence for question/set detection:
        {type: "text"|"image"|"page_break", text?, page, seq_idx}
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    docx_path = output_dir / f"{file_id}.docx"

    # ── 1. Convert ────────────────────────────────────────────────────────────
    logger.info("[%s] pdf2docx: converting PDF → DOCX", file_id)
    convert_pdf_to_docx(pdf_path, docx_path)

    # ── 2 & 3. Parse ZIP → sequence + media ──────────────────────────────────
    logger.info("[%s] Parsing DOCX document sequence", file_id)
    sequence, media = parse_docx(docx_path)
    logger.info(
        "[%s] Sequence: %d items, %d media files",
        file_id, len(sequence), len(media),
    )

    # ── 4. Filter + save images ───────────────────────────────────────────────
    logger.info("[%s] Filtering and saving useful images", file_id)
    page_counters: Dict[int, int] = {}
    raw_visuals:   List[Dict]     = []

    for item in sequence:
        if item["type"] != "image":
            continue

        media_file = item["media_file"]
        raw_bytes  = media.get(media_file, b"")
        if not raw_bytes:
            logger.debug("[%s] Media not found: %s", file_id, media_file)
            continue
        if not _is_useful(raw_bytes):
            logger.debug("[%s] Skipping small image: %s", file_id, media_file)
            continue

        pg  = item["page"]
        idx = page_counters.get(pg, 0) + 1
        page_counters[pg] = idx
        asset_id = f"{file_id}_page{pg}_visual{idx}"

        try:
            filename, png_bytes = _save_image(raw_bytes, output_dir, asset_id)
        except Exception as exc:
            logger.warning("[%s] Could not save %s: %s", file_id, media_file, exc)
            continue

        ctx_before, ctx_after = get_context(sequence, item["seq_idx"])

        raw_visuals.append({
            "asset_id":       asset_id,
            "image_filename": filename,
            "_raw_bytes":     raw_bytes,  # temp — removed after hash matching
            "page_number":    pg,          # DOCX estimate, overwritten below
            "seq_idx":        item["seq_idx"],
            "context_before": ctx_before,
            "context_after":  ctx_after,
            "source":         "docx",
        })

    # ── 5. Resolve accurate page numbers ─────────────────────────────────────
    logger.info("[%s] Resolving page numbers via PyMuPDF hash matching", file_id)
    raw_visuals = _resolve_pages(raw_visuals, pdf_path)

    # Strip internal field
    for v in raw_visuals:
        v.pop("_raw_bytes", None)

    logger.info("[%s] %d useful visuals extracted", file_id, len(raw_visuals))
    return raw_visuals, sequence
