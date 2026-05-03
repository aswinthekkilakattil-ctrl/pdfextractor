"""
Hybrid Mapping Engine — sequence-index edition.

Replaces coordinate-based geometry with document-order proximity.
Because DOCX gives us a flat ordered sequence of [text | image | page-break],
"above" and "below" in the document are simply seq_idx comparisons —
no page-height arithmetic, no cross-page distance hacks.

Priority  (highest → lowest)
─────────────────────────────
  Rule 1  Set-based          visual is inside a named DI/passage set
  Rule 2  Instruction-based  text immediately before visual says "refer to"
  Rule 3  Pre-question        visual sits between the set heading and the
                              first question of that set
  Rule 4  Multi-Q link        questions *after* the visual back-reference it
  Rule 5  Cross-page carry    set heading is up to 2 pages before the visual
  Rule 6  Fallback            nearest question anywhere before the visual

Public API
──────────
  map_visuals_sequence(visuals, questions, set_headings, refer_instructions, sequence)
      → enriched visuals list   (sequence-based, primary path)

  map_visuals_to_questions(visuals, questions, set_headings, ...)
      → enriched visuals list   (coordinate-based, fallback path)
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# Back-reference phrase detector (same as question_detector but kept local
# to avoid circular imports)
_BACK_REF = re.compile(
    r"refer\s+to|according\s+to\s+the|based\s+on\s+the"
    r"|from\s+the\s+(?:chart|graph|table|diagram|figure)"
    r"|using\s+the\s+(?:chart|graph|table|diagram|figure)"
    r"|(?:chart|graph|table|diagram|figure)\s+(?:shown|given|below|above)",
    re.IGNORECASE,
)

_REFER_PATTERNS = [
    re.compile(r"refer\s+to\s+the\s+(chart|graph|table|diagram|figure)", re.IGNORECASE),
    re.compile(r"based\s+on\s+the\s+(chart|graph|table|diagram|figure)",  re.IGNORECASE),
    re.compile(r"according\s+to\s+the\s+(chart|graph|table|diagram|figure)", re.IGNORECASE),
    re.compile(r"from\s+the\s+(chart|graph|table|diagram|figure)",        re.IGNORECASE),
    re.compile(r"using\s+the\s+(chart|graph|table|diagram|figure)",       re.IGNORECASE),
    re.compile(r"(chart|graph|table|diagram|figure)\s+(?:given|shown|below|above)", re.IGNORECASE),
]


def _qrange(start: int, end: int) -> List[str]:
    return [str(n) for n in range(start, end + 1)]


# ═════════════════════════════════════════════════════════════════════════════
#  PRIMARY PATH — sequence-index based
# ═════════════════════════════════════════════════════════════════════════════

def map_visuals_sequence(
    visuals:           List[Dict],
    questions:         List[Dict],
    set_headings:      List[Dict],
    refer_instructions: List[Dict],
    sequence:          List[Dict],
) -> List[Dict]:
    """
    Enrich each visual with mapping fields using document-order proximity.
    All positional comparisons use seq_idx (no pixel coordinates needed).
    """
    # Sort helpers for fast lookups
    headings_by_idx = sorted(set_headings,  key=lambda s: s["seq_idx"])
    questions_by_idx = sorted(questions,    key=lambda q: q["seq_idx"])
    instruct_by_idx  = sorted(refer_instructions, key=lambda i: i["seq_idx"])

    mapped = []
    for visual in visuals:
        result = _apply_rules_seq(
            visual, questions_by_idx, headings_by_idx,
            instruct_by_idx, sequence,
        )
        mapped.append({**visual, **result})
    return mapped


def _apply_rules_seq(
    visual:      Dict,
    questions:   List[Dict],
    set_headings: List[Dict],
    refer_instructions: List[Dict],
    sequence:    List[Dict],
) -> Dict:
    v_idx  = visual.get("seq_idx", 0)
    v_page = visual.get("page_number", 0)

    # ── Rule 1: Set-based (same page or 1 page before, within 50 seq items) ──
    for sh in reversed(set_headings):
        if sh["seq_idx"] >= v_idx:
            continue
        page_gap = v_page - sh.get("page_number", 0)
        seq_gap  = v_idx  - sh["seq_idx"]
        if page_gap > 1 or seq_gap > 50:
            continue
        qr   = sh["question_range"]
        used = _qrange(qr["start"], qr["end"])
        return _result(
            primary=str(qr["start"]), used=used, qrange=qr,
            title=sh["set_title"], instruction=sh["raw_text"][:200],
            reason=f"Set-based mapping Q{qr['start']}–Q{qr['end']}",
            conf=0.95,
        )

    # ── Rule 2: Instruction-based (refer-to text ≤3 sequence items before) ──
    for inst in reversed(refer_instructions):
        if inst["seq_idx"] >= v_idx:
            continue
        if v_idx - inst["seq_idx"] > 3:
            break
        qnum = inst.get("question_number")
        return _result(
            primary=qnum, used=[qnum] if qnum else [],
            reason=f"Instruction-based: '{inst['visual_keyword']}' above visual",
            instruction=inst["text"][:200], conf=0.90,
        )

    # ── Rule 3: Pre-question visual ──────────────────────────────────────────
    for sh in reversed(set_headings):
        if sh["seq_idx"] >= v_idx:
            continue
        if v_page - sh.get("page_number", 0) > 1:
            continue
        qr = sh["question_range"]
        first_q = next(
            (q for q in questions if q["question_number"] == str(qr["start"])), None
        )
        if first_q and first_q["seq_idx"] > v_idx:
            used = _qrange(qr["start"], qr["end"])
            return _result(
                primary=str(qr["start"]), used=used, qrange=qr,
                title=sh["set_title"], instruction=sh["raw_text"][:200],
                reason=f"Pre-question visual for set Q{qr['start']}–Q{qr['end']}",
                conf=0.88,
            )

    # ── Rule 4: Multi-question back-reference ────────────────────────────────
    linked = _back_references(v_idx, questions)
    if linked:
        return _result(
            primary=linked[0], used=linked,
            reason=f"Multi-question back-reference ({len(linked)} questions)",
            conf=0.82,
        )

    # ── Rule 5: Cross-page carry (set heading up to 2 pages before) ─────────
    for sh in reversed(set_headings):
        if sh["seq_idx"] >= v_idx:
            continue
        page_gap = v_page - sh.get("page_number", 0)
        if 1 < page_gap <= 2:
            qr   = sh["question_range"]
            used = _qrange(qr["start"], qr["end"])
            return _result(
                primary=str(qr["start"]), used=used, qrange=qr,
                title=sh["set_title"], instruction=sh["raw_text"][:200],
                reason=f"Cross-page carry Q{qr['start']}–Q{qr['end']} (heading p{sh['page_number']})",
                conf=0.78,
            )

    # ── Rule 6: Fallback — nearest question before the visual ────────────────
    nearest = _nearest_before(v_idx, questions)
    if nearest:
        return _result(
            primary=nearest["question_number"],
            used=[nearest["question_number"]],
            reason="Fallback: nearest question before visual",
            conf=0.50,
        )

    return _result(reason="No mapping found", conf=0.10)


def _result(
    primary: Optional[str]     = None,
    used:    Optional[List[str]] = None,
    qrange:  Optional[Dict]    = None,
    title:   Optional[str]     = None,
    instruction: str           = "",
    reason:  str               = "",
    conf:    float             = 0.0,
) -> Dict:
    return {
        "primary_question_number": primary,
        "used_by_questions":       used or [],
        "question_range":          qrange,
        "set_title":               title,
        "instruction_text":        instruction,
        "mapping_reason":          reason,
        "confidence":              conf,
    }


def _back_references(v_idx: int, questions: List[Dict]) -> List[str]:
    """Return question numbers that appear after v_idx and contain a back-ref phrase."""
    linked: List[str] = []
    for q in questions:
        if q.get("seq_idx", 0) <= v_idx:
            continue
        if _BACK_REF.search(q["text_preview"]):
            linked.append(q["question_number"])
    return linked


def _nearest_before(v_idx: int, questions: List[Dict]) -> Optional[Dict]:
    """Return the question with the highest seq_idx that is still < v_idx."""
    candidates = [q for q in questions if q.get("seq_idx", 0) < v_idx]
    return max(candidates, key=lambda q: q["seq_idx"]) if candidates else None


# ═════════════════════════════════════════════════════════════════════════════
#  FALLBACK PATH — coordinate-based  (PyMuPDF blocks, no DOCX)
# ═════════════════════════════════════════════════════════════════════════════

def map_visuals_to_questions(
    visuals:            List[Dict],
    questions:          List[Dict],
    set_headings:       List[Dict],
    refer_instructions: List[Dict],
    text_blocks:        List[Dict],
) -> List[Dict]:
    mapped = []
    for visual in visuals:
        result = _apply_rules_coord(
            visual, questions, set_headings, refer_instructions, text_blocks
        )
        mapped.append({**visual, **result})
    return mapped


def _apply_rules_coord(
    visual:             Dict,
    questions:          List[Dict],
    set_headings:       List[Dict],
    refer_instructions: List[Dict],
    text_blocks:        List[Dict],
) -> Dict:
    v_page = visual["page"]
    v_bbox = visual["bbox"]

    # Rule 1 — set-based
    for sh in set_headings:
        sh_page = sh["page_number"]
        if sh_page not in (v_page, v_page - 1):
            continue
        if sh_page == v_page and sh["bbox"][3] > v_bbox[1] + 20:
            continue
        qr   = sh["question_range"]
        used = _qrange(qr["start"], qr["end"])
        return _result(
            primary=str(qr["start"]), used=used, qrange=qr,
            title=sh["set_title"], instruction=sh["raw_text"][:200],
            reason=f"Set-based mapping Q{qr['start']}–Q{qr['end']}", conf=0.93,
        )

    # Rule 2 — instruction-based
    for inst in refer_instructions:
        if inst["page_number"] != v_page:
            continue
        if inst["bbox"][3] > v_bbox[1] + 5:
            continue
        qnum = inst.get("question_number")
        return _result(
            primary=qnum, used=[qnum] if qnum else [],
            instruction=inst["text"][:200],
            reason=f"Instruction-based: '{inst['visual_keyword']}'", conf=0.88,
        )

    # Rule 3 — pre-question visual (coord)
    for sh in set_headings:
        if sh["page_number"] not in (v_page, v_page - 1):
            continue
        qr = sh["question_range"]
        first_q = next(
            (q for q in questions if q["question_number"] == str(qr["start"])), None
        )
        if not first_q:
            continue
        sh_y      = sh["bbox"][3] if sh["page_number"] == v_page else 0
        first_q_y = first_q["bbox"][1] if first_q["page_number"] == v_page else 99999
        vc_y      = (v_bbox[1] + v_bbox[3]) / 2
        if sh_y - 5 <= vc_y <= first_q_y + 5:
            used = _qrange(qr["start"], qr["end"])
            return _result(
                primary=str(qr["start"]), used=used, qrange=qr,
                title=sh["set_title"], instruction=sh["raw_text"][:200],
                reason=f"Pre-question visual for set Q{qr['start']}–Q{qr['end']}", conf=0.85,
            )

    # Rule 4 — multi-Q back-reference (coord)
    linked = _coord_back_refs(visual, questions, text_blocks)
    if linked:
        return _result(
            primary=linked[0], used=linked,
            reason=f"Multi-question back-reference ({len(linked)} questions)", conf=0.80,
        )

    # Rule 5 — cross-page carry
    for sh in set_headings:
        if sh["page_number"] == v_page - 1:
            qr   = sh["question_range"]
            used = _qrange(qr["start"], qr["end"])
            return _result(
                primary=str(qr["start"]), used=used, qrange=qr,
                title=sh["set_title"], instruction=sh["raw_text"][:200],
                reason=f"Cross-page carry Q{qr['start']}–Q{qr['end']}", conf=0.78,
            )

    # Rule 6 — fallback nearest
    best, best_dist = None, float("inf")
    for q in questions:
        if q["page_number"] > v_page:
            continue
        if q["page_number"] == v_page and q["bbox"][1] > v_bbox[1]:
            continue
        dist = (v_page - q["page_number"]) * 10000 + (v_bbox[1] - q["bbox"][3])
        if 0 <= dist < best_dist:
            best_dist, best = dist, q
    if best:
        return _result(
            primary=best["question_number"], used=[best["question_number"]],
            reason="Fallback: nearest question above visual (coord)", conf=0.50,
        )

    return _result(reason="No mapping found", conf=0.10)


def _coord_back_refs(visual: Dict, questions: List[Dict], text_blocks: List[Dict]) -> List[str]:
    v_page, v_bbox = visual["page"], visual["bbox"]
    linked: List[str] = []
    for block in text_blocks:
        if block["page"] < v_page:
            continue
        if block["page"] == v_page and block["bbox"][1] < v_bbox[3] - 10:
            continue
        if any(p.search(block["text"]) for p in _REFER_PATTERNS):
            from app.services.question_detector import _extract_qnum  # local import
            qnum = _extract_qnum(block["text"])
            if qnum:
                linked.append(qnum)
    return list(dict.fromkeys(linked))
