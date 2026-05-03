"""
Metadata generator — classifies visual asset type and produces rich metadata.
Uses rule-based classification + optional OCR.
analyze_with_ai() is a placeholder for future AI integration.
"""

import io
import re
import numpy as np
import cv2
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from PIL import Image

try:
    import pytesseract
    _OCR_AVAILABLE = True
except ImportError:
    _OCR_AVAILABLE = False


# ─────────────────────────────────────────────────────────────────────────────
# Visual type classification
# ─────────────────────────────────────────────────────────────────────────────

def classify_visual_type(img_bytes: bytes, context_text: str = "") -> Dict[str, Any]:
    """
    Rule-based classification of a visual.
    Returns detected_type, contains, confidence.
    """
    img_array = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        return {"detected_type": "unknown", "contains": [], "confidence": 0.1}

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    scores: Dict[str, float] = {}

    # ── Table detection (grid lines) ──────────────────────────────────────
    _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY_INV)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(1, w // 6), 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(1, h // 6)))
    h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kernel)
    grid_pixels = int(np.sum(h_lines > 0)) + int(np.sum(v_lines > 0))
    total_pixels = h * w
    grid_ratio = grid_pixels / max(total_pixels, 1)
    if grid_ratio > 0.015:
        scores["table"] = min(0.95, 0.5 + grid_ratio * 10)

    # ── Bar/column chart (many vertical rectangles of similar width) ───────
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]
    color_ratio = float(np.mean(sat > 50))
    if color_ratio > 0.15:
        scores["bar_chart"] = 0.55 + color_ratio * 0.3

    # ── Pie chart (circular shapes with strong color) ─────────────────────
    circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1.2, minDist=h // 3,
                               param1=50, param2=30, minRadius=min(h, w) // 6,
                               maxRadius=min(h, w) // 2)
    if circles is not None:
        scores["pie_chart"] = 0.80

    # ── Line graph (many edges, continuous curves) ─────────────────────────
    edges = cv2.Canny(gray, 50, 150)
    edge_ratio = float(np.mean(edges > 0))
    if 0.03 < edge_ratio < 0.25 and "table" not in scores:
        scores["line_graph"] = 0.45 + edge_ratio * 2

    # ── Geometry / diagram (sparse lines, low color) ──────────────────────
    if edge_ratio > 0.03 and color_ratio < 0.1:
        scores["geometry_diagram"] = 0.50

    # Context-text boosting
    ctx_lower = context_text.lower()
    ctx_boosts = {
        "bar": ("bar_chart", 0.15),
        "pie": ("pie_chart", 0.15),
        "line graph": ("line_graph", 0.15),
        "table": ("table", 0.20),
        "diagram": ("geometry_diagram", 0.10),
        "figure": ("geometry_diagram", 0.05),
        "chart": ("bar_chart", 0.10),
        "graph": ("line_graph", 0.10),
        "circuit": ("circuit_diagram", 0.40),
        "chemical": ("chemical_diagram", 0.40),
    }
    for keyword, (vtype, boost) in ctx_boosts.items():
        if keyword in ctx_lower:
            scores[vtype] = scores.get(vtype, 0.0) + boost

    if not scores:
        detected_type = "figure"
        confidence = 0.30
    else:
        detected_type = max(scores, key=scores.get)
        confidence = round(min(0.99, scores[detected_type]), 2)

    contains = _infer_contains(detected_type, img, gray)

    return {
        "detected_type": detected_type,
        "contains": contains,
        "confidence": confidence,
    }


def _infer_contains(detected_type: str, img: np.ndarray, gray: np.ndarray) -> List[str]:
    contains = []
    type_contains = {
        "bar_chart": ["bars", "axes", "labels"],
        "pie_chart": ["slices", "labels", "percentages"],
        "line_graph": ["lines", "axes", "data_points"],
        "table": ["rows", "columns", "cells"],
        "geometry_diagram": ["shapes", "lines", "angles"],
        "circuit_diagram": ["components", "wires", "nodes"],
        "chemical_diagram": ["bonds", "atoms", "structures"],
    }
    return type_contains.get(detected_type, ["visual_content"])


# ─────────────────────────────────────────────────────────────────────────────
# OCR
# ─────────────────────────────────────────────────────────────────────────────

def extract_text_from_image(img_bytes: bytes) -> str:
    if not _OCR_AVAILABLE:
        return ""
    try:
        pil_img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        text = pytesseract.image_to_string(pil_img, config="--psm 6")
        return text.strip()
    except Exception:
        return ""


def extract_labels_from_image(img_bytes: bytes) -> List[str]:
    """Extract short labels (likely axis labels, legend text) from image."""
    raw = extract_text_from_image(img_bytes)
    if not raw:
        return []
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9 _\-]{1,30}", raw)
    labels = list({w.strip() for w in words if len(w.strip()) >= 2})[:20]
    return labels


# ─────────────────────────────────────────────────────────────────────────────
# Subject / topic inference
# ─────────────────────────────────────────────────────────────────────────────

_SUBJECT_RULES = [
    (re.compile(r"revenue|profit|sales|company|market|gdp|crore|lakh|percent", re.I), "DILR", "Data Interpretation"),
    (re.compile(r"velocity|force|current|resistance|circuit|magnet|lens|optics", re.I), "Physics", "Applied Physics"),
    (re.compile(r"reaction|compound|element|bond|acid|base|mole|atomic", re.I), "Chemistry", "Chemical Science"),
    (re.compile(r"angle|triangle|circle|geometry|area|perimeter|tangent", re.I), "Mathematics", "Geometry"),
    (re.compile(r"function|integral|derivative|matrix|determinant|limit", re.I), "Mathematics", "Calculus/Algebra"),
    (re.compile(r"cell|dna|rna|enzyme|protein|organism|tissue", re.I), "Biology", "Life Science"),
    (re.compile(r"passage|paragraph|comprehension|author|literary", re.I), "Verbal", "Reading Comprehension"),
]

def infer_subject_topic(context_text: str, ocr_text: str = "") -> Tuple[Optional[str], Optional[str]]:
    combined = (context_text + " " + ocr_text).lower()
    for pattern, subject, topic in _SUBJECT_RULES:
        if pattern.search(combined):
            return subject, topic
    return None, None


# ─────────────────────────────────────────────────────────────────────────────
# Complexity
# ─────────────────────────────────────────────────────────────────────────────

def estimate_complexity(img_bytes: bytes, num_linked_questions: int) -> str:
    img_array = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        return "unknown"
    h, w = img.shape[:2]
    area = h * w
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    edge_density = float(np.mean(edges > 0))

    score = edge_density * 3 + (area / 100000) * 0.5 + num_linked_questions * 0.1
    if score < 0.3:
        return "low"
    if score < 0.7:
        return "medium"
    return "high"


# ─────────────────────────────────────────────────────────────────────────────
# AI placeholder
# ─────────────────────────────────────────────────────────────────────────────

def analyze_with_ai(img_bytes: bytes, context_text: str = "") -> Dict[str, Any]:
    """
    Placeholder for future AI integration (e.g., Claude Vision or GPT-4o).
    Currently returns empty dict — integrate by calling an AI API here.
    """
    return {}


# ─────────────────────────────────────────────────────────────────────────────
# Master metadata builder
# ─────────────────────────────────────────────────────────────────────────────

def generate_metadata(
    img_bytes: bytes,
    context_text: str,
    num_linked_questions: int,
    output_dir: Path,
    asset_id: str,
) -> Dict[str, Any]:
    classification = classify_visual_type(img_bytes, context_text)
    ocr_text = extract_text_from_image(img_bytes)
    labels = extract_labels_from_image(img_bytes) if _OCR_AVAILABLE else []
    subject, topic = infer_subject_topic(context_text, ocr_text)
    complexity = estimate_complexity(img_bytes, num_linked_questions)

    ai_result = analyze_with_ai(img_bytes, context_text)

    return {
        "detected_type": ai_result.get("detected_type", classification["detected_type"]),
        "possible_subject": subject,
        "possible_topic": topic,
        "contains": classification["contains"],
        "labels_detected": labels,
        "text_inside_image": ocr_text[:300],
        "question_dependency": "required_to_solve" if num_linked_questions > 0 else "standalone",
        "complexity_level": complexity,
        "confidence": classification["confidence"],
    }
