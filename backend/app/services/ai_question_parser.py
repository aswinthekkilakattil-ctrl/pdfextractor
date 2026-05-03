"""
AI-powered question parser for exam PDFs.

Pipeline:
  1. Split extracted text into per-section chunks (SECTION I / II / III)
  2. Send each chunk to the AI in parallel, with per-chunk retry + backoff
  3. AI returns { "passages": [...], "diagram_sets": [...], "questions": [...] }
       passages     — each unique RC passage ONCE, with passage_id + used_by_questions
       diagram_sets — groups of question numbers sharing ONE diagram, in document order
       questions    — every question (paragraph=null, is_diagram_based flagged)
  4. Merge chunks; reassign globally-unique passage IDs and diagram set indices
  5. Stamp paragraph text onto questions from passage lookup
  6. Sequential image mapping done in main.py using {file_id}_diagram_sets.json
  7. Persist passages, diagram_sets, parsed_questions JSON files

Production hardening:
  - Per-provider max_tokens cap (DeepSeek: 8 000, OpenRouter: 16 000)
  - response_format=json_object with automatic fallback for models that reject it
  - Up to 3 retries with exponential backoff per chunk
  - Robust truncation recovery: suffix-closing + complete-object extraction
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import AsyncOpenAI, APIStatusError

load_dotenv()

logger = logging.getLogger("questionvision.ai_parser")

# ── Per-provider output token caps ────────────────────────────────────────────
_MAX_TOKENS: dict[str, int] = {
    "openrouter": 16_000,
    "deepseek":    8_000,   # deepseek-chat hard limit is 8 192
}

# ─────────────────────────────────────────────────────────────────────────────
# Prompts
# ─────────────────────────────────────────────────────────────────────────────

_SYSTEM = """You are an expert exam question parser. Extract every question from the exam section text and return structured JSON.

STRICT RULES:
1. Return ONLY valid JSON — no markdown fences, no explanation.
2. Output THREE top-level keys: "passages", "diagram_sets", "questions".

── PASSAGES ARRAY ──────────────────────────────────────────────────────────────
For Reading Comprehension / passage-based questions only:
- Extract each unique passage TEXT exactly ONCE.
- Assign it a sequential integer passage_id (1, 2, 3 …).
- List every question number that uses this passage in "used_by_questions".
- No passages → "passages": [].

── DIAGRAM_SETS ARRAY ──────────────────────────────────────────────────────────
For questions that require a chart, graph, table or diagram to answer:
- Group question numbers sharing the SAME diagram into one set.
- Output sets in DOCUMENT ORDER — top to bottom, same order diagrams appear on the page.
- set_index is 1-based sequential within this section chunk.
- No diagram questions → "diagram_sets": [].

── QUESTIONS ARRAY ─────────────────────────────────────────────────────────────
Every question in the section:
- passage_id: integer from passages array if question uses a passage, else null.
- paragraph: null always (system fills from passages array).
- is_diagram_based: true if question requires a diagram; correct_answer must be null.
- TITA: options=[], correct_answer=<solved answer as string>.
- Infer section (VARC / DILR / QA) and module (Reading Comprehension, Para-Summary,
  Odd Sentence Out, Critical Reasoning, Fill in the Blank, Data Interpretation,
  Logical Reasoning, Arithmetic, Algebra, Geometry, Combinatorics …) from headings.
"""

_USER_TEMPLATE = """\
Parse every question from this exam section.

Return this exact JSON schema:

{{
  "passages": [
    {{
      "passage_id": 1,
      "text": "<full passage text>",
      "used_by_questions": ["1", "2", "3", "4", "5", "6"]
    }}
  ],
  "diagram_sets": [
    {{
      "set_index": 1,
      "question_numbers": ["25", "26", "27", "28", "29"]
    }},
    {{
      "set_index": 2,
      "question_numbers": ["30", "31", "32", "33", "34"]
    }}
  ],
  "questions": [
    {{
      "question_number": "1",
      "passage_id": 1,
      "section": "VARC",
      "module": "Reading Comprehension",
      "paragraph": null,
      "question": "<question stem>",
      "options": [
        {{"label": "A", "text": "<text>"}},
        {{"label": "B", "text": "<text>"}},
        {{"label": "C", "text": "<text>"}},
        {{"label": "D", "text": "<text>"}}
      ],
      "correct_answer": "B",
      "question_type": "MCQ_single",
      "is_diagram_based": false
    }}
  ]
}}

question_type: "MCQ_single" | "MCQ_multi" | "TITA" | "descriptive"

EXAM SECTION TEXT:
{text}"""


# ─────────────────────────────────────────────────────────────────────────────
# Section chunking
# ─────────────────────────────────────────────────────────────────────────────

def _split_into_section_chunks(text: str) -> list[tuple[str, str]]:
    pattern = re.compile(r'SECTION\s+(?:I{1,3}|IV|V)\b', re.IGNORECASE)
    matches  = list(pattern.finditer(text))

    if not matches:
        logger.warning("No SECTION markers found — sending full text as one chunk")
        return [("Full Exam", text)]

    labels = ["VARC", "DILR", "QA", "Section4", "Section5"]
    chunks: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        start = m.start()
        end   = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chunk = text[start:end].strip()
        label = labels[i] if i < len(labels) else f"Section{i + 1}"
        if chunk:
            chunks.append((label, chunk))
    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# JSON recovery
# ─────────────────────────────────────────────────────────────────────────────

def _extract_complete_objects(text: str) -> list[dict]:
    """
    Walk through a partial JSON array string character-by-character and
    collect every syntactically complete {...} object, even if the array
    itself is truncated.
    """
    objects: list[dict] = []
    depth   = 0
    start   = None

    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    objects.append(json.loads(text[start : i + 1]))
                except json.JSONDecodeError:
                    pass
                start = None
    return objects


def _recover_truncated_json(text: str) -> dict | None:
    """
    Two-strategy recovery for truncated AI JSON output.

    Strategy 1 — suffix-closing:
      Append common closing tokens and try to parse.

    Strategy 2 — partial extraction:
      Even if the outer structure is broken, extract every complete question
      object that was already serialised before truncation.
    """
    text = re.sub(r",\s*$", "", text.rstrip())

    # Strategy 1: suffix closing
    for suffix in ['"}]}', '"]}', "]}",  "}]}", '"\n    }\n  ]\n}']:
        try:
            return json.loads(text + suffix)
        except json.JSONDecodeError:
            pass

    # Strip to last complete sibling object, then close
    for sep in ['}, {', '},\n    {', '},\n  {']:
        pos = text.rfind(sep)
        if pos != -1:
            for suffix in ["]}",  ']\n}']:
                try:
                    return json.loads(text[: pos + 1] + suffix)
                except json.JSONDecodeError:
                    pass

    # Strategy 2: extract partial objects from each key
    result: dict = {"passages": [], "diagram_sets": [], "questions": []}
    recovered_any = False

    for key in ("passages", "diagram_sets", "questions"):
        m = re.search(rf'"{key}"\s*:\s*\[', text)
        if not m:
            continue
        tail = text[m.end():]
        objs = _extract_complete_objects(tail)
        if objs:
            result[key] = objs
            recovered_any = True
            logger.warning("Truncation recovery: extracted %d partial %s", len(objs), key)

    return result if recovered_any else None


def _strip_json_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*\n?", "", text)
        text = re.sub(r"\n?\s*```$", "", text)
    return text.strip()


def _safe_parse(raw: str) -> dict:
    cleaned = _strip_json_fences(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        recovered = _recover_truncated_json(cleaned)
        if recovered is not None:
            return recovered
        m = re.search(r"\{[\s\S]+\}", cleaned)
        if m:
            recovered = _recover_truncated_json(m.group(0))
            if recovered is not None:
                return recovered
        raise


# ─────────────────────────────────────────────────────────────────────────────
# Per-chunk AI call  (with response_format fallback)
# ─────────────────────────────────────────────────────────────────────────────

async def _parse_chunk(
    client: AsyncOpenAI,
    model: str,
    max_tokens: int,
    extra_headers: dict,
    chunk_text: str,
    section_label: str,
    file_id: str,
    provider: str,
) -> dict:
    """
    Parse one section chunk.
    Tries response_format=json_object first; falls back to prompt-only if the
    model rejects that parameter (e.g. some OpenRouter-proxied OSS models).
    Returns {"passages": [...], "diagram_sets": [...], "questions": [...]}.
    """
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user",   "content": _USER_TEMPLATE.format(text=chunk_text)},
    ]
    base_kwargs: dict = dict(model=model, messages=messages,
                             max_tokens=max_tokens, temperature=0.1)
    if extra_headers:
        base_kwargs["extra_headers"] = extra_headers

    logger.info("[%s] Parsing '%s': %d chars", file_id, section_label, len(chunk_text))

    # Try with json_object mode (reliable on GPT-4o-mini; not all models support it)
    response = None
    if provider != "deepseek":
        try:
            response = await client.chat.completions.create(
                **base_kwargs,
                response_format={"type": "json_object"},
            )
        except APIStatusError as exc:
            if exc.status_code in (400, 422):
                logger.warning(
                    "[%s] '%s': response_format rejected (%s), retrying without it",
                    file_id, section_label, exc.status_code,
                )
                response = None
            else:
                raise

    if response is None:
        response = await client.chat.completions.create(**base_kwargs)

    raw = (response.choices[0].message.content or "{}").strip()
    logger.info("[%s] '%s': %d chars returned", file_id, section_label, len(raw))

    parsed = _safe_parse(raw)
    return {
        "passages":     parsed.get("passages",     []),
        "diagram_sets": parsed.get("diagram_sets", []),
        "questions":    parsed.get("questions",    []),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Retry wrapper
# ─────────────────────────────────────────────────────────────────────────────

async def _parse_chunk_with_retry(
    *args,
    max_retries: int = 3,
    **kwargs,
) -> dict:
    """
    Call _parse_chunk with up to max_retries attempts, exponential backoff.
    Raises the last exception if all attempts fail.
    """
    section_label = args[4] if len(args) > 4 else kwargs.get("section_label", "?")
    file_id       = args[5] if len(args) > 5 else kwargs.get("file_id",       "?")
    last_exc: Exception | None = None

    for attempt in range(max_retries):
        try:
            return await _parse_chunk(*args, **kwargs)
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                wait = 2 ** attempt          # 1 s, 2 s, 4 s
                logger.warning(
                    "[%s] '%s' attempt %d/%d failed: %s — retrying in %ds",
                    file_id, section_label, attempt + 1, max_retries, exc, wait,
                )
                await asyncio.sleep(wait)
            else:
                logger.error(
                    "[%s] '%s' failed after %d attempts: %s",
                    file_id, section_label, max_retries, exc,
                )

    raise last_exc  # type: ignore[misc]


# ─────────────────────────────────────────────────────────────────────────────
# Merge
# ─────────────────────────────────────────────────────────────────────────────

def _merge_chunks(
    chunk_results: list[dict | Exception],
    section_labels: list[str],
) -> tuple[list[dict], list[dict], list[dict]]:
    """
    Merge per-section results. Reassigns passage IDs and diagram set indices
    to globally unique, sequential values preserving document order.
    Returns (global_passages, global_diagram_sets, all_questions).
    """
    global_passages:     list[dict] = []
    global_diagram_sets: list[dict] = []
    all_questions:       list[dict] = []
    next_passage_id = 1
    next_set_index  = 1

    for i, result in enumerate(chunk_results):
        label = section_labels[i] if i < len(section_labels) else f"chunk{i}"
        if isinstance(result, Exception):
            logger.error("[merge] Section '%s' failed after all retries: %s", label, result)
            continue

        local_passages     = result.get("passages",     [])
        local_diagram_sets = result.get("diagram_sets", [])
        local_questions    = result.get("questions",    [])

        # Passages
        pid_remap: dict = {}
        for p in local_passages:
            lid = p.get("passage_id")
            gid = next_passage_id
            next_passage_id += 1
            pid_remap[lid] = gid
            global_passages.append({
                "passage_id":        gid,
                "text":              p.get("text", ""),
                "used_by_questions": [str(q) for q in p.get("used_by_questions", [])],
            })
            logger.info("[merge] Passage %d ('%s'): Q%s", gid, label,
                        ", Q".join(str(q) for q in p.get("used_by_questions", [])))

        # Diagram sets
        for ds in local_diagram_sets:
            qnums = [str(q) for q in ds.get("question_numbers", [])]
            global_diagram_sets.append({"set_index": next_set_index, "question_numbers": qnums})
            logger.info("[merge] DiagramSet %d ('%s'): Q%s",
                        next_set_index, label, ", Q".join(qnums))
            next_set_index += 1

        # Questions — remap passage_id
        for q in local_questions:
            lpid = q.get("passage_id")
            if lpid is not None:
                q["passage_id"] = pid_remap.get(lpid, lpid)
        all_questions.extend(local_questions)

    return global_passages, global_diagram_sets, all_questions


# ─────────────────────────────────────────────────────────────────────────────
# Paragraph stamping
# ─────────────────────────────────────────────────────────────────────────────

def _assign_paragraphs(questions: list[dict], passages: list[dict]) -> None:
    lookup: dict[int, str] = {p["passage_id"]: p["text"] for p in passages}
    for q in questions:
        pid = q.get("passage_id")
        q["paragraph"] = lookup[pid] if pid is not None and pid in lookup else q.get("paragraph")


# ─────────────────────────────────────────────────────────────────────────────
# Provider resolution
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_provider(provider: str) -> tuple[str, str, str, int, float, dict]:
    """Returns (api_key, base_url, model, max_tokens, timeout, extra_headers)."""
    if provider == "deepseek":
        api_key  = os.getenv("DEEPSEEK_API_KEY", "")
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        model    = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        timeout  = 120.0
        headers: dict = {}
        if not api_key:
            raise ValueError("DEEPSEEK_API_KEY is not set in .env")
    else:
        api_key  = os.getenv("OPENROUTER_API_KEY", "")
        base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
        model    = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
        timeout  = float(os.getenv("OPENROUTER_TIMEOUT", "120"))
        headers  = {
            "HTTP-Referer": os.getenv("OPENROUTER_APP_URL", "http://localhost:3000"),
            "X-Title":      os.getenv("OPENROUTER_APP_NAME", "Mock Exam SaaS"),
        }
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is not set in .env")

    max_tokens = _MAX_TOKENS.get(provider, 12_000)
    return api_key, base_url, model, max_tokens, timeout, headers


# ─────────────────────────────────────────────────────────────────────────────
# Public entry-point
# ─────────────────────────────────────────────────────────────────────────────

async def parse_questions_with_ai(
    extracted_text: str,
    output_dir: Path,
    file_id: str,
    provider: str = "openrouter",
) -> list[dict]:
    """
    Parse all questions from extracted_text via the chosen AI provider.

    Persists:
      {file_id}_passages.json
      {file_id}_diagram_sets.json
      {file_id}_parsed_questions.json
    """
    api_key, base_url, model, max_tokens, timeout, extra_headers = _resolve_provider(provider)
    client  = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=timeout)

    sections       = _split_into_section_chunks(extracted_text)
    section_labels = [s[0] for s in sections]
    logger.info("[%s] %d chunk(s) via %s (max_tokens=%d)",
                file_id, len(sections), provider, max_tokens)

    # Parallel parse with per-chunk retry
    tasks = [
        _parse_chunk_with_retry(
            client, model, max_tokens, extra_headers,
            chunk_text, label, file_id, provider,
        )
        for label, chunk_text in sections
    ]
    raw_results = await asyncio.gather(*tasks, return_exceptions=True)

    global_passages, global_diagram_sets, all_questions = _merge_chunks(raw_results, section_labels)

    if not all_questions:
        raise ValueError("All section chunks failed. Check AI credentials and server logs.")

    logger.info("[%s] %d passage(s), %d diagram_set(s), %d question(s)",
                file_id, len(global_passages), len(global_diagram_sets), len(all_questions))

    _assign_paragraphs(all_questions, global_passages)

    # Sort by question_number
    def _key(q: dict) -> int:
        try:
            return int(q.get("question_number", 0))
        except (TypeError, ValueError):
            return 0
    all_questions.sort(key=_key)

    # Flag is_diagram_based using diagram_sets as the authoritative source
    ai_diagram_qnums: set[str] = {
        qn for ds in global_diagram_sets for qn in ds["question_numbers"]
    }
    for q in all_questions:
        if str(q.get("question_number", "")) in ai_diagram_qnums or q.get("is_diagram_based"):
            q["is_diagram_based"] = True
            if not q.get("correct_answer"):
                q["correct_answer"] = None

    # Persist
    def _save(path: Path, data) -> None:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    _save(output_dir / f"{file_id}_passages.json",         global_passages)
    _save(output_dir / f"{file_id}_diagram_sets.json",     global_diagram_sets)
    _save(output_dir / f"{file_id}_parsed_questions.json", all_questions)

    logger.info("[%s] Saved passages=%d, diagram_sets=%d, questions=%d",
                file_id, len(global_passages), len(global_diagram_sets), len(all_questions))

    return all_questions
