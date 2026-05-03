import fitz
import pdfplumber
from pathlib import Path
from typing import List, Dict, Any, Tuple


def load_pdf(pdf_path: Path) -> fitz.Document:
    return fitz.open(str(pdf_path))


def get_page_count(pdf_path: Path) -> int:
    doc = load_pdf(pdf_path)
    count = len(doc)
    doc.close()
    return count


def extract_text_blocks(pdf_path: Path) -> List[Dict[str, Any]]:
    """
    Returns all text blocks across all pages with their bounding boxes.
    Each block: {page, bbox, text, block_no, block_type}
    block_type 0 = text, 1 = image
    """
    doc = load_pdf(pdf_path)
    blocks = []
    for page_index in range(len(doc)):
        page = doc[page_index]
        raw = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
        for block in raw.get("blocks", []):
            if block["type"] == 0:  # text block
                text = " ".join(
                    span["text"]
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                ).strip()
                if text:
                    blocks.append({
                        "page": page_index + 1,
                        "bbox": list(block["bbox"]),
                        "text": text,
                        "block_no": block["number"],
                        "block_type": "text",
                    })
    doc.close()
    return blocks


def extract_embedded_images(pdf_path: Path) -> List[Dict[str, Any]]:
    """
    Returns metadata for embedded image objects found by PyMuPDF.
    Each entry: {page, bbox, xref, width, height}
    """
    doc = load_pdf(pdf_path)
    results = []
    for page_index in range(len(doc)):
        page = doc[page_index]
        img_list = page.get_images(full=True)
        for img_info in img_list:
            xref = img_info[0]
            try:
                rects = page.get_image_rects(xref)
                if not rects:
                    continue
                rect = rects[0]
                results.append({
                    "page": page_index + 1,
                    "bbox": [rect.x0, rect.y0, rect.x1, rect.y1],
                    "xref": xref,
                    "width": int(rect.width),
                    "height": int(rect.height),
                    "source": "embedded",
                })
            except Exception:
                continue
    doc.close()
    return results


def extract_pdfplumber_tables(pdf_path: Path) -> List[Dict[str, Any]]:
    """
    Returns table bounding boxes found by pdfplumber.
    Each entry: {page, bbox, rows, cols}
    """
    results = []
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page_index, page in enumerate(pdf.pages):
                tables = page.find_tables()
                for tbl in tables:
                    bbox = tbl.bbox  # (x0, top, x1, bottom)
                    extracted = tbl.extract()
                    rows = len(extracted) if extracted else 0
                    cols = max((len(r) for r in extracted if r), default=0) if extracted else 0
                    results.append({
                        "page": page_index + 1,
                        "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
                        "rows": rows,
                        "cols": cols,
                        "source": "pdfplumber_table",
                    })
    except Exception:
        pass
    return results


def render_page_as_image(pdf_path: Path, page_number: int, dpi: int = 150) -> bytes:
    """Render a PDF page to PNG bytes."""
    doc = load_pdf(pdf_path)
    page = doc[page_number - 1]
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    data = pix.tobytes("png")
    doc.close()
    return data


def get_page_dimensions(pdf_path: Path) -> List[Tuple[float, float]]:
    """Returns (width, height) for each page in PDF points."""
    doc = load_pdf(pdf_path)
    dims = [(page.rect.width, page.rect.height) for page in doc]
    doc.close()
    return dims
