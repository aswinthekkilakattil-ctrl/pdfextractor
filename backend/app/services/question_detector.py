"""
Question detector — pattern-based extraction of question numbers, set headings,
and "refer to visual" instructions.

Two modes
─────────
  sequence-based (primary)  — operates on the ordered text sequence produced
                               by docx_service.  Position is tracked via seq_idx.

  block-based    (fallback)  — operates on PyMuPDF text-block dicts when the
                               DOCX pipeline is unavailable.  Kept for backward
                               compatibility; not used in normal operation.
"""

from __future__ import annotations

import re
from typing import List, Dict, Any, Optional


# ─────────────────────────────────────────────────────────────────────────────
# Compiled patterns
# ─────────────────────────────────────────────────────────────────────────────

# Matches: Q1  Q.1  Q. 1  Question 1  1.  1)
_Q_PATTERNS = [
    re.compile(r"^\s*Q\.?\s*(\d+)\b",         re.IGNORECASE),
    re.compile(r"^\s*Question\s+(\d+)\b",      re.IGNORECASE),
    re.compile(r"^\s*(\d+)\.\s+\S"),
    re.compile(r"^\s*(\d+)\)\s+\S"),
]

# "DI SET 1 — Revenue Comparison (Q25–Q29)"
# "SET 2 — Trade Balance (Q30-Q34)"
# "PASSAGE 1 (Q1–Q6)"
# "Directions for Q39–Q44"
_SET_PATTERN = re.compile(
    r"(?:DI\s+SET|SET|PASSAGE|DIRECTIONS?\s*(?:FOR)?)\s*\d*"
    r"\s*[—\-–:]*\s*(?P<title>[^(\n]{0,80}?)"
    r"\s*[\(\[]?\s*[Qq](?:uestions?\s*)?(?P<start>\d+)\s*(?:–|-|to)\s*"
    r"[Qq]?(?:uestions?\s*)?(?P<end>\d+)\s*[\)\]]?",
    re.IGNORECASE,
)

# Bare range on its own line: "Q25–Q29" / "Questions 25 to 29"
_BARE_RANGE = re.compile(
    r"^\s*[Qq](?:uestions?\s*)?(?P<start>\d+)\s*(?:–|-|to)\s*"
    r"[Qq]?(?:uestions?\s*)?(?P<end>\d+)\s*$",
    re.IGNORECASE,
)

# "refer to the chart below" / "based on the graph" / etc.
_REFER_PATTERNS = [
    re.compile(r"refer\s+to\s+the\s+(chart|graph|table|diagram|figure|bar chart|pie chart|scatter)", re.IGNORECASE),
    re.compile(r"based\s+on\s+the\s+(chart|graph|table|diagram|figure)",         re.IGNORECASE),
    re.compile(r"according\s+to\s+the\s+(chart|graph|table|diagram|figure)",     re.IGNORECASE),
    re.compile(r"from\s+the\s+(chart|graph|table|diagram|figure)",               re.IGNORECASE),
    re.compile(r"using\s+the\s+(chart|graph|table|diagram|figure)",              re.IGNORECASE),
    re.compile(r"(chart|graph|table|diagram|figure)\s+(?:given|shown|below|above)", re.IGNORECASE),
    re.compile(r"the\s+following\s+(chart|graph|table|diagram|figure)",          re.IGNORECASE),
    re.compile(r"refer\s+to\s+the\s+(?:stacked|grouped|bar|line|pie)?\s*"
               r"(chart|graph|table|diagram|figure)\s*below",                   re.IGNORECASE),
]

# Back-reference phrases inside question text
_BACK_REF = re.compile(
    r"refer\s+to|according\s+to\s+the|based\s+on\s+the"
    r"|from\s+the\s+(?:chart|graph|table|diagram|figure)"
    r"|using\s+the\s+(?:chart|graph|table|diagram|figure)"
    r"|(?:chart|graph|table|diagram|figure)\s+(?:shown|given|below|above)",
    re.IGNORECASE,
)


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _extract_qnum(text: str) -> Optional[str]:
    for pat in _Q_PATTERNS:
        m = pat.match(text)
        if m:
            return m.group(1)
    return None


def _seq_item_to_block(item: Dict) -> Dict:
    """Normalise a sequence item to the shape expected by block-based helpers."""
    return {
        "page":     item.get("page", 0),
        "bbox":     [0, 0, 0, 0],
        "text":     item.get("text", ""),
        "seq_idx":  item.get("seq_idx", 0),
        "block_type": "text",
    }


# ─────────────────────────────────────────────────────────────────────────────
# PRIMARY — sequence-based  (DOCX pipeline)
# ─────────────────────────────────────────────────────────────────────────────

def detect_questions_from_sequence(sequence: List[Dict]) -> List[Dict]:
    """
    Scan the document sequence and return one entry per unique question number.

    Returns list of dicts:
      question_number  str
      page_number      int
      seq_idx          int   — position in sequence (used for proximity math)
      text_preview     str
      bbox             list  — [0,0,0,0] placeholder (no coordinates in DOCX)
    """
    questions: List[Dict] = []
    seen: set = set()

    for item in sequence:
        if item.get("type") != "text":
            continue
        text  = item["text"]
        qnum  = _extract_qnum(text)
        if qnum and qnum not in seen:
            seen.add(qnum)
            questions.append({
                "question_number": qnum,
                "page_number":     item.get("page", 0),
                "seq_idx":         item.get("seq_idx", 0),
                "text_preview":    text[:250],
                "bbox":            [0, 0, 0, 0],
            })

    questions.sort(key=lambda q: int(q["question_number"]))
    return questions


def detect_set_headings_from_sequence(sequence: List[Dict]) -> List[Dict]:
    """
    Detect DI-set / passage headings that bind a range of questions to one
    shared visual.  Returns list of dicts:
      set_title        str
      question_range   {start: int, end: int}
      page_number      int
      seq_idx          int
      bbox             list
      raw_text         str
    """
    sets:  List[Dict] = []
    seen_ranges: set  = set()

    for item in sequence:
        if item.get("type") != "text":
            continue
        text = item["text"]

        # Full pattern: "DI SET 1 — Revenue Comparison (Q25–Q29)"
        m = _SET_PATTERN.search(text)
        if m:
            start, end = int(m.group("start")), int(m.group("end"))
            key = (start, end)
            if key not in seen_ranges:
                seen_ranges.add(key)
                sets.append({
                    "set_title":      m.group("title").strip(" —-–:"),
                    "question_range": {"start": start, "end": end},
                    "page_number":    item.get("page", 0),
                    "seq_idx":        item.get("seq_idx", 0),
                    "bbox":           [0, 0, 0, 0],
                    "raw_text":       text,
                })
            continue

        # Bare range: "Q25–Q29" alone on a line
        m2 = _BARE_RANGE.search(text)
        if m2:
            start, end = int(m2.group("start")), int(m2.group("end"))
            key = (start, end)
            if key not in seen_ranges:
                seen_ranges.add(key)
                sets.append({
                    "set_title":      text.strip(),
                    "question_range": {"start": start, "end": end},
                    "page_number":    item.get("page", 0),
                    "seq_idx":        item.get("seq_idx", 0),
                    "bbox":           [0, 0, 0, 0],
                    "raw_text":       text,
                })

    return sets


def detect_refer_instructions_from_sequence(sequence: List[Dict]) -> List[Dict]:
    """
    Detect paragraphs that explicitly direct the reader to look at a visual
    (e.g. "Q43 — refer to the stacked bar chart below").

    Returns list of dicts:
      question_number  str | None
      visual_keyword   str   (chart / graph / table / …)
      page_number      int
      seq_idx          int
      bbox             list
      text             str
    """
    instructions: List[Dict] = []

    for item in sequence:
        if item.get("type") != "text":
            continue
        text = item["text"]
        for pat in _REFER_PATTERNS:
            m = pat.search(text)
            if m:
                instructions.append({
                    "question_number": _extract_qnum(text),
                    "visual_keyword":  m.group(1).lower().strip(),
                    "page_number":     item.get("page", 0),
                    "seq_idx":         item.get("seq_idx", 0),
                    "bbox":            [0, 0, 0, 0],
                    "text":            text[:300],
                })
                break  # one instruction per paragraph is enough

    return instructions


# ─────────────────────────────────────────────────────────────────────────────
# FALLBACK — block-based  (PyMuPDF, used when DOCX pipeline fails)
# ─────────────────────────────────────────────────────────────────────────────

def detect_questions(text_blocks: List[Dict]) -> List[Dict]:
    questions: List[Dict] = []
    seen: set = set()
    for block in text_blocks:
        text  = block["text"]
        qnum  = _extract_qnum(text)
        if qnum and qnum not in seen:
            seen.add(qnum)
            questions.append({
                "question_number": qnum,
                "page_number":     block["page"],
                "seq_idx":         0,
                "text_preview":    text[:250],
                "bbox":            block["bbox"],
            })
    questions.sort(key=lambda q: int(q["question_number"]))
    return questions


def detect_set_headings(text_blocks: List[Dict]) -> List[Dict]:
    sets: List[Dict] = []
    seen_ranges: set = set()
    for block in text_blocks:
        text = block["text"]
        m = _SET_PATTERN.search(text)
        if m:
            start, end = int(m.group("start")), int(m.group("end"))
            if (start, end) not in seen_ranges:
                seen_ranges.add((start, end))
                sets.append({
                    "set_title":      m.group("title").strip(" —-–:"),
                    "question_range": {"start": start, "end": end},
                    "page_number":    block["page"],
                    "seq_idx":        0,
                    "bbox":           block["bbox"],
                    "raw_text":       text,
                })
            continue
        m2 = _BARE_RANGE.search(text)
        if m2 and len(text.strip()) < 60:
            start, end = int(m2.group("start")), int(m2.group("end"))
            if (start, end) not in seen_ranges:
                seen_ranges.add((start, end))
                sets.append({
                    "set_title":      text.strip(),
                    "question_range": {"start": start, "end": end},
                    "page_number":    block["page"],
                    "seq_idx":        0,
                    "bbox":           block["bbox"],
                    "raw_text":       text,
                })
    return sets


def detect_refer_instructions(text_blocks: List[Dict]) -> List[Dict]:
    instructions: List[Dict] = []
    for block in text_blocks:
        text = block["text"]
        for pat in _REFER_PATTERNS:
            m = pat.search(text)
            if m:
                instructions.append({
                    "question_number": _extract_qnum(text),
                    "visual_keyword":  m.group(1).lower().strip(),
                    "page_number":     block["page"],
                    "seq_idx":         0,
                    "bbox":            block["bbox"],
                    "text":            text[:300],
                })
                break
    return instructions


def detect_backreference_in_questions(
    text_blocks: List[Dict],
    visual_bbox: List[float],
    visual_page: int,
) -> List[str]:
    """Block-based back-reference scan (fallback only)."""
    linked: List[str] = []
    visual_y_bottom = visual_bbox[3] if visual_bbox else 0

    for block in text_blocks:
        if block["page"] < visual_page:
            continue
        if block["page"] == visual_page and block["bbox"][1] < visual_y_bottom:
            continue
        if any(p.search(block["text"]) for p in _REFER_PATTERNS):
            qnum = _extract_qnum(block["text"])
            if qnum:
                linked.append(qnum)

    return list(dict.fromkeys(linked))
