"""
QuestionVision API — FastAPI application.

Processing pipeline (per request)
───────────────────────────────────
  PRIMARY  (digital PDFs with selectable images)
    pdf2docx  →  DOCX  →  word/media/ images  →  sequence-based mapping

  FALLBACK  (if pdf2docx fails — e.g. password-protected or malformed PDF)
    PyMuPDF text blocks  +  OpenCV visual detection  →  coordinate-based mapping
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
import uuid
from pathlib import Path

import shutil

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import MAX_FILE_SIZE_MB, OUTPUTS_DIR, UPLOADS_DIR
from app.schemas import ParseQuestionsResponse, ProcessResponse, SaveQuestionsRequest, UploadResponse
from app.services import (
    docx_service,
    mapping_engine,
    metadata_generator,
    pdf_service,
    question_detector,
    visual_detector,
    zip_service,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("questionvision")

# Per-file parse locks — prevents two simultaneous AI-parse requests for the same file_id.
_parse_locks: dict[str, asyncio.Lock] = {}

_UPLOAD_TTL_SECONDS = 24 * 60 * 60  # 24 hours


def _cleanup_old_files() -> None:
    """Delete uploads and output dirs that are older than TTL."""
    cutoff = time.time() - _UPLOAD_TTL_SECONDS
    for pdf in UPLOADS_DIR.glob("*.pdf"):
        try:
            if pdf.stat().st_mtime < cutoff:
                file_id = pdf.stem
                pdf.unlink(missing_ok=True)
                out_dir = OUTPUTS_DIR / file_id
                if out_dir.exists():
                    shutil.rmtree(out_dir, ignore_errors=True)
                logger.info("[cleanup] Deleted expired file_id=%s", file_id)
        except Exception as exc:
            logger.warning("[cleanup] Could not remove %s: %s", pdf, exc)

app = FastAPI(title="QuestionVision API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/upload
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: UploadFile = File(...), background_tasks: BackgroundTasks = BackgroundTasks()):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted.")

    content = await file.read()

    if len(content) / (1024 * 1024) > MAX_FILE_SIZE_MB:
        raise HTTPException(413, f"File exceeds {MAX_FILE_SIZE_MB} MB limit.")

    if not content.startswith(b"%PDF"):
        raise HTTPException(400, "File does not appear to be a valid PDF.")

    file_id   = str(uuid.uuid4())[:8]
    save_path = UPLOADS_DIR / f"{file_id}.pdf"
    save_path.write_bytes(content)

    # Evict stale uploads older than 24 h (non-blocking)
    background_tasks.add_task(_cleanup_old_files)

    return UploadResponse(
        file_id=file_id,
        filename=file.filename,
        size_bytes=len(content),
        message="Upload successful",
    )


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/process/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/process/{file_id}", response_model=ProcessResponse)
async def process_pdf(file_id: str):
    pdf_path   = UPLOADS_DIR / f"{file_id}.pdf"
    output_dir = OUTPUTS_DIR / file_id

    if not pdf_path.exists():
        raise HTTPException(404, f"File ID '{file_id}' not found.")

    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        page_count = pdf_service.get_page_count(pdf_path)

        # ── Try primary DOCX pipeline ─────────────────────────────────────────
        use_docx  = True
        visuals   = []
        questions = []
        set_headings       = []
        refer_instructions = []
        sequence           = []

        try:
            logger.info("[%s] PRIMARY: pdf2docx pipeline starting", file_id)

            logger.info("[%s] Step 1: PDF → DOCX + image extraction", file_id)
            visuals, sequence = docx_service.extract_visuals_from_pdf(
                pdf_path, output_dir, file_id
            )
            logger.info("[%s] %d visuals extracted", file_id, len(visuals))

            logger.info("[%s] Step 2: Question / set-heading detection (sequence)", file_id)
            questions          = question_detector.detect_questions_from_sequence(sequence)
            set_headings       = question_detector.detect_set_headings_from_sequence(sequence)
            refer_instructions = question_detector.detect_refer_instructions_from_sequence(sequence)
            logger.info(
                "[%s] %d questions | %d sets | %d instructions",
                file_id, len(questions), len(set_headings), len(refer_instructions),
            )

            logger.info("[%s] Step 3: Sequence-based mapping", file_id)
            visuals = mapping_engine.map_visuals_sequence(
                visuals, questions, set_headings, refer_instructions, sequence
            )

        except Exception as docx_err:
            logger.warning(
                "[%s] DOCX pipeline failed (%s) — switching to PyMuPDF fallback",
                file_id, docx_err,
            )
            use_docx = False

        # ── Fallback: PyMuPDF + OpenCV ────────────────────────────────────────
        if not use_docx:
            logger.info("[%s] FALLBACK: PyMuPDF + OpenCV pipeline", file_id)

            logger.info("[%s] Step 1: Text extraction (PyMuPDF)", file_id)
            text_blocks = pdf_service.extract_text_blocks(pdf_path)

            logger.info("[%s] Step 2: Question / set detection (blocks)", file_id)
            questions          = question_detector.detect_questions(text_blocks)
            set_headings       = question_detector.detect_set_headings(text_blocks)
            refer_instructions = question_detector.detect_refer_instructions(text_blocks)
            logger.info(
                "[%s] %d questions | %d sets | %d instructions",
                file_id, len(questions), len(set_headings), len(refer_instructions),
            )

            logger.info("[%s] Step 3: Visual detection (OpenCV)", file_id)
            raw_visuals = visual_detector.collect_all_visuals(pdf_path)
            logger.info("[%s] %d raw visuals found", file_id, len(raw_visuals))

            from app.services import image_cropper
            logger.info("[%s] Step 4: Cropping visuals", file_id)
            visuals = image_cropper.crop_all(pdf_path, raw_visuals, output_dir, file_id)

            logger.info("[%s] Step 5: Coordinate-based mapping", file_id)
            visuals = mapping_engine.map_visuals_to_questions(
                visuals, questions, set_headings, refer_instructions, text_blocks
            )

        # ── Step 4 (both paths): Metadata generation ─────────────────────────
        logger.info("[%s] Step 4: Generating metadata for %d visuals", file_id, len(visuals))
        final_visuals = []

        for v in visuals:
            img_filename = v.get("image_filename", "")
            img_path     = output_dir / img_filename
            img_bytes    = img_path.read_bytes() if img_path.exists() else b""

            context_text = (
                " ".join(v.get("context_before", []))
                + " " + (v.get("set_title") or "")
                + " " + (v.get("instruction_text") or "")
            )

            meta = metadata_generator.generate_metadata(
                img_bytes,
                context_text.strip(),
                num_linked_questions=len(v.get("used_by_questions", [])),
                output_dir=output_dir,
                asset_id=v["asset_id"],
            )

            # Normalise page_number field (DOCX uses "page_number", fallback uses "page")
            page_num = v.get("page_number") or v.get("page") or 0
            qr       = v.get("question_range")

            final_visuals.append({
                "asset_id":              v["asset_id"],
                "page_number":           page_num,
                "asset_type":            meta["detected_type"],
                "image_path":            f"/outputs/{file_id}/{img_filename}",
                "set_title":             v.get("set_title"),
                "question_range":        qr,
                "primary_question_number": v.get("primary_question_number"),
                "used_by_questions":     v.get("used_by_questions", []),
                "instruction_text":      v.get("instruction_text", ""),
                "mapping_reason":        v.get("mapping_reason", ""),
                "confidence":            v.get("confidence", 0.0),
                "metadata":              meta,
            })

        # ── Step 5: Persist results JSON ──────────────────────────────────────
        result = {
            "file_id":        file_id,
            "total_pages":    page_count,
            "total_questions": len(questions),
            "total_visuals":  len(final_visuals),
            "pipeline":       "docx" if use_docx else "pymupdf_fallback",
            "visuals":        final_visuals,
        }

        results_path = output_dir / f"{file_id}_results.json"
        results_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        logger.info(
            "[%s] Done — %d visuals, pipeline=%s",
            file_id, len(final_visuals), result["pipeline"],
        )

        return ProcessResponse(
            file_id=file_id,
            total_pages=page_count,
            total_questions=len(questions),
            total_visuals=len(final_visuals),
            message=f"Processing complete ({result['pipeline']})",
        )

    except Exception as exc:
        logger.error("[%s] Processing failed:\n%s", file_id, traceback.format_exc())
        raise HTTPException(500, f"Processing failed: {exc}")


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/results/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/results/{file_id}")
async def get_results(file_id: str):
    results_path = OUTPUTS_DIR / file_id / f"{file_id}_results.json"
    if not results_path.exists():
        raise HTTPException(404, "Results not found. Process the file first.")
    return JSONResponse(content=json.loads(results_path.read_text(encoding="utf-8")))


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/assets/{file_id}/{filename}
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/assets/{file_id}/{filename}")
async def get_asset(file_id: str, filename: str):
    asset_path = OUTPUTS_DIR / file_id / filename
    if not asset_path.exists():
        raise HTTPException(404, "Asset not found.")
    return FileResponse(str(asset_path), media_type="image/png")


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/download/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/download/{file_id}")
async def download_zip(file_id: str):
    output_dir   = OUTPUTS_DIR / file_id
    results_path = output_dir / f"{file_id}_results.json"
    if not results_path.exists():
        raise HTTPException(404, "Results not found. Process the file first.")

    result    = json.loads(results_path.read_text(encoding="utf-8"))
    zip_bytes = zip_service.create_zip(output_dir, file_id, result)

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition":
                f'attachment; filename="questionvision_{file_id}.zip"'
        },
    )


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/parse-questions/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/parse-questions/{file_id}", response_model=ParseQuestionsResponse)
async def parse_questions(file_id: str, provider: str = "openrouter"):
    """
    Extract all text from the uploaded PDF, send to AI, and return structured
    question JSON.  Cross-references existing visual extraction results to flag
    diagram-based questions automatically.

    Query param:
      provider — "openrouter" (default) | "deepseek"
    """
    pdf_path   = UPLOADS_DIR / f"{file_id}.pdf"
    output_dir = OUTPUTS_DIR / file_id

    if not pdf_path.exists():
        raise HTTPException(404, f"File ID '{file_id}' not found. Upload the PDF first.")

    if provider not in ("openrouter", "deepseek"):
        raise HTTPException(400, "provider must be 'openrouter' or 'deepseek'")

    # Reject concurrent parse requests for the same file
    if file_id not in _parse_locks:
        _parse_locks[file_id] = asyncio.Lock()
    lock = _parse_locks[file_id]
    if lock.locked():
        raise HTTPException(409, f"Parsing already in progress for file '{file_id}'. Please wait.")

    output_dir.mkdir(parents=True, exist_ok=True)
    results_path = output_dir / f"{file_id}_results.json"

    async with lock:
        try:
            from app.services import ai_question_parser, text_extractor

            # ── Step 1: extract PDF text ──────────────────────────────────────
            logger.info("[%s] Extracting full text from PDF", file_id)
            extracted_text = text_extractor.extract_full_text(pdf_path)
            logger.info("[%s] Extracted %d chars", file_id, len(extracted_text))

            # ── Step 2: AI parsing (sections in parallel) ─────────────────────
            questions = await ai_question_parser.parse_questions_with_ai(
                extracted_text, output_dir, file_id, provider=provider
            )

            # ── Step 3: sequential image → diagram_set mapping ───────────────
            #  Both lists are in vertical document order:
            #    visuals[0..N-1]       — extracted images, page order
            #    diagram_sets[0..M-1]  — AI-identified question groups, document order
            #  Map diagram_sets[i] → visuals[i]; log when counts differ.
            diagram_sets_path = output_dir / f"{file_id}_diagram_sets.json"
            if diagram_sets_path.exists() and results_path.exists():
                diagram_sets = json.loads(diagram_sets_path.read_text(encoding="utf-8"))
                results_data = json.loads(results_path.read_text(encoding="utf-8"))
                visuals      = results_data.get("visuals", [])

                visuals.sort(key=lambda v: (v.get("page_number", 0), v.get("asset_id", "")))

                n_vis = len(visuals)
                n_set = len(diagram_sets)

                if n_vis != n_set:
                    logger.warning(
                        "[%s] %d diagram_set(s) vs %d visual(s) — mapping min(%d,%d) pairs",
                        file_id, n_set, n_vis, n_set, n_vis,
                    )

                for i, ds in enumerate(diagram_sets):
                    if i >= n_vis:
                        break
                    qnums = ds["question_numbers"]
                    visuals[i]["used_by_questions"]       = qnums
                    visuals[i]["primary_question_number"] = qnums[0] if qnums else None
                    if qnums:
                        try:
                            visuals[i]["question_range"] = {
                                "start": int(qnums[0]),
                                "end":   int(qnums[-1]),
                            }
                        except (ValueError, TypeError):
                            pass

                for i in range(n_set, n_vis):
                    visuals[i]["used_by_questions"]       = []
                    visuals[i]["primary_question_number"] = None

                results_data["visuals"] = visuals
                results_path.write_text(
                    json.dumps(results_data, indent=2, ensure_ascii=False), encoding="utf-8"
                )
                logger.info(
                    "[%s] Sequential mapping done: %d pair(s) updated in results.json",
                    file_id, min(n_vis, n_set),
                )

            return ParseQuestionsResponse(
                file_id=file_id,
                total_questions=len(questions),
                message=f"Parsed {len(questions)} questions via {provider}.",
            )

        except Exception as exc:
            logger.error("[%s] parse-questions failed:\n%s", file_id, traceback.format_exc())
            raise HTTPException(500, f"Question parsing failed: {exc}")


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/parsed-questions/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/parsed-questions/{file_id}")
async def get_parsed_questions(file_id: str):
    parsed_path = OUTPUTS_DIR / file_id / f"{file_id}_parsed_questions.json"
    if not parsed_path.exists():
        raise HTTPException(404, "Parsed questions not found. Run /parse-questions first.")
    return JSONResponse(content=json.loads(parsed_path.read_text(encoding="utf-8")))


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/passages/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/passages/{file_id}")
async def get_passages(file_id: str):
    """Return the passage registry: each passage with its id, text, and used_by_questions."""
    passages_path = OUTPUTS_DIR / file_id / f"{file_id}_passages.json"
    if not passages_path.exists():
        raise HTTPException(404, "Passage registry not found. Run /parse-questions first.")
    return JSONResponse(content=json.loads(passages_path.read_text(encoding="utf-8")))


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/diagram-sets/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/diagram-sets/{file_id}")
async def get_diagram_sets(file_id: str):
    """
    Return the ordered diagram-set registry.
    Each entry: { set_index, question_numbers }
    set_index N maps to the N-th extracted visual image (1-based, document order).
    """
    path = OUTPUTS_DIR / file_id / f"{file_id}_diagram_sets.json"
    if not path.exists():
        raise HTTPException(404, "Diagram sets not found. Run /parse-questions first.")
    return JSONResponse(content=json.loads(path.read_text(encoding="utf-8")))


# ─────────────────────────────────────────────────────────────────────────────
# PUT /api/parsed-questions/{file_id}
# ─────────────────────────────────────────────────────────────────────────────

@app.put("/api/parsed-questions/{file_id}")
async def save_parsed_questions(file_id: str, body: SaveQuestionsRequest):
    """Persist edited questions back to disk."""
    output_dir = OUTPUTS_DIR / file_id
    if not output_dir.exists():
        raise HTTPException(404, f"File ID '{file_id}' not found.")

    parsed_path = output_dir / f"{file_id}_parsed_questions.json"
    parsed_path.write_text(
        json.dumps(body.questions, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"file_id": file_id, "saved": len(body.questions), "message": "Questions saved."}


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/health
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "QuestionVision", "version": "2.0.0"}
