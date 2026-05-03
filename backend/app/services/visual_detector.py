"""
Visual detector — three-source pipeline:
  1. PyMuPDF embedded images  (most reliable for raster charts)
  2. pdfplumber tables        (grid-based tables)
  3. OpenCV color-saturation  (catches charts rendered as vector graphics)

Key improvements over naive contour detection:
  • Header/footer margin exclusion (top 9%, bottom 8%)
  • Size + aspect-ratio gates  (eliminates colored text, option labels, dividers)
  • Color-saturation mask instead of grayscale threshold  (ignores black text blobs)
  • Pages rendered once and cached  (performance)
  • Per-page deduplication with IoU
"""

import io
import numpy as np
import cv2
from PIL import Image
from typing import List, Dict, Any, Tuple
from pathlib import Path

from app.config import (
    MIN_VISUAL_AREA, MIN_VISUAL_WIDTH, MIN_VISUAL_HEIGHT,
    MIN_ASPECT_RATIO, MAX_ASPECT_RATIO,
    OVERLAP_IOU_THRESHOLD,
    PAGE_HEADER_RATIO, PAGE_FOOTER_RATIO,
)
from app.services.pdf_service import (
    extract_embedded_images,
    extract_pdfplumber_tables,
    render_page_as_image,
    get_page_dimensions,
)


# ─────────────────────────────────────────────────────────────────────────────
# Geometry helpers
# ─────────────────────────────────────────────────────────────────────────────

def _iou(a: List[float], b: List[float]) -> float:
    ix0 = max(a[0], b[0]); iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2]); iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _deduplicate(candidates: List[Dict]) -> List[Dict]:
    """Keep the larger of any two heavily overlapping bboxes."""
    kept: List[Dict] = []
    for cand in sorted(
        candidates,
        key=lambda c: (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1]),
        reverse=True,
    ):
        if all(_iou(cand["bbox"], k["bbox"]) < OVERLAP_IOU_THRESHOLD for k in kept):
            kept.append(cand)
    return kept


def _pdf_to_pixel_bbox(
    pdf_bbox: List[float], page_w: float, page_h: float, img_w: int, img_h: int
) -> List[int]:
    sx = img_w / page_w
    sy = img_h / page_h
    return [
        max(0, int(pdf_bbox[0] * sx)),
        max(0, int(pdf_bbox[1] * sy)),
        min(img_w, int(pdf_bbox[2] * sx)),
        min(img_h, int(pdf_bbox[3] * sy)),
    ]


def _in_margin(bbox: List[float], img_h: int) -> bool:
    """True if the bbox's vertical centre falls inside header or footer zone."""
    header_px = img_h * PAGE_HEADER_RATIO
    footer_px = img_h * (1.0 - PAGE_FOOTER_RATIO)
    cy = (bbox[1] + bbox[3]) / 2.0
    return cy < header_px or cy > footer_px


def _valid_size(bbox: List[float]) -> bool:
    """Return True only if bbox meets minimum size and aspect-ratio requirements."""
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    if w < MIN_VISUAL_WIDTH or h < MIN_VISUAL_HEIGHT:
        return False
    if w * h < MIN_VISUAL_AREA:
        return False
    ar = w / max(h, 1)
    if ar < MIN_ASPECT_RATIO or ar > MAX_ASPECT_RATIO:
        return False
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Detector 1: color-saturation chart detection
# ─────────────────────────────────────────────────────────────────────────────

def detect_colored_chart_regions(
    page_img_bytes: bytes, page_number: int, img_h: int
) -> List[Dict[str, Any]]:
    """
    Find chart/graph regions by isolating pixels with significant color saturation.

    Why saturation and not grayscale?
    Exam-paper charts (bars, pie slices, lines) use vivid fill colours.
    Black text, white backgrounds, and light-grey shading have near-zero
    saturation — so they are invisible to this detector.  This eliminates
    the false-positive flood that pure grayscale thresholding produces.
    """
    img_array = np.frombuffer(page_img_bytes, dtype=np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        return []

    h, w = img.shape[:2]
    header_px = int(h * PAGE_HEADER_RATIO)
    footer_px = int(h * (1.0 - PAGE_FOOTER_RATIO))

    # Slice the content zone — skip header / footer entirely
    roi = img[header_px:footer_px, :]

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    # Mask: hue=any, saturation>45 (vivid colours), value>35 (not pure black)
    color_mask = cv2.inRange(
        hsv,
        np.array([0,  45,  35], dtype=np.uint8),
        np.array([180, 255, 255], dtype=np.uint8),
    )

    # Dilate generously so scattered chart elements (bars, axis labels, legend)
    # merge into one bounding box per chart.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (30, 30))
    dilated = cv2.dilate(color_mask, kernel, iterations=3)

    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    results: List[Dict] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        y_full = y + header_px  # translate back to full-page pixel coords

        bbox = [float(x), float(y_full), float(x + cw), float(y_full + ch)]

        if not _valid_size(bbox):
            continue
        if _in_margin(bbox, h):
            continue
        # Extra guard: full-width but very short → coloured section-header strip
        if cw > w * 0.90 and ch < 90:
            continue

        results.append({
            "page": page_number,
            "bbox": bbox,
            "source": "color_contour",
            "pixel_space": True,
        })

    return results


# ─────────────────────────────────────────────────────────────────────────────
# Detector 2: table border detection (horizontal + vertical line grid)
# ─────────────────────────────────────────────────────────────────────────────

def detect_table_borders(
    page_img_bytes: bytes, page_number: int, img_h: int = 0
) -> List[Dict[str, Any]]:
    """Detect explicit grid/table structures via morphological line extraction."""
    img_array = np.frombuffer(page_img_bytes, dtype=np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        return []

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY_INV)

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (40, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 40))
    h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kernel)
    grid = cv2.add(h_lines, v_lines)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 10))
    grid_dilated = cv2.dilate(grid, kernel, iterations=3)
    contours, _ = cv2.findContours(grid_dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    effective_h = img_h if img_h else img.shape[0]
    results: List[Dict] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        bbox = [float(x), float(y), float(x + cw), float(y + ch)]
        if not _valid_size(bbox):
            continue
        if _in_margin(bbox, effective_h):
            continue
        results.append({
            "page": page_number,
            "bbox": bbox,
            "source": "table_border",
            "pixel_space": True,
        })
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Master collector
# ─────────────────────────────────────────────────────────────────────────────

def collect_all_visuals(pdf_path: Path, dpi: int = 150) -> List[Dict[str, Any]]:
    """
    Collect visuals from all three sources, deduplicate per page, and return
    a unified list.  Pages are rendered once and cached to avoid redundant work.
    """
    page_dims = get_page_dimensions(pdf_path)
    n_pages = len(page_dims)

    # Pre-render every page exactly once
    page_renders: Dict[int, bytes] = {}
    page_sizes: Dict[int, Tuple[int, int]] = {}   # (width_px, height_px)
    for pg in range(1, n_pages + 1):
        pg_bytes = render_page_as_image(pdf_path, pg, dpi)
        pil = Image.open(io.BytesIO(pg_bytes))
        page_renders[pg] = pg_bytes
        page_sizes[pg] = pil.size

    candidates: List[Dict] = []

    # ── Source 1: Embedded raster images (PyMuPDF) ────────────────────────────
    for img_info in extract_embedded_images(pdf_path):
        pg = img_info["page"]
        pw, ph = page_dims[pg - 1]
        iw, ih = page_sizes[pg]
        px_bbox = _pdf_to_pixel_bbox(img_info["bbox"], pw, ph, iw, ih)
        bbox_f = [float(v) for v in px_bbox]
        if _valid_size(bbox_f) and not _in_margin(bbox_f, ih):
            candidates.append({
                "page": pg,
                "bbox": bbox_f,
                "source": "embedded",
                "pixel_space": True,
            })

    # ── Source 2: pdfplumber tables ───────────────────────────────────────────
    for tbl in extract_pdfplumber_tables(pdf_path):
        pg = tbl["page"]
        pw, ph = page_dims[pg - 1]
        iw, ih = page_sizes[pg]
        px_bbox = _pdf_to_pixel_bbox(tbl["bbox"], pw, ph, iw, ih)
        bbox_f = [float(v) for v in px_bbox]
        if _valid_size(bbox_f) and not _in_margin(bbox_f, ih):
            candidates.append({
                "page": pg,
                "bbox": bbox_f,
                "source": "pdfplumber_table",
                "pixel_space": True,
            })

    # ── Source 3: OpenCV (color contours + table borders) ─────────────────────
    for pg in range(1, n_pages + 1):
        _, ih = page_sizes[pg]
        candidates.extend(detect_colored_chart_regions(page_renders[pg], pg, ih))
        candidates.extend(detect_table_borders(page_renders[pg], pg, ih))

    # Deduplicate per page (keep largest bbox when heavily overlapping)
    by_page: Dict[int, List[Dict]] = {}
    for c in candidates:
        by_page.setdefault(c["page"], []).append(c)

    final: List[Dict] = []
    for pg_candidates in by_page.values():
        final.extend(_deduplicate(pg_candidates))

    return final
