import io
from pathlib import Path
from typing import List, Dict, Any
from PIL import Image

from app.services.pdf_service import render_page_as_image


def crop_and_save(
    pdf_path: Path,
    visual: Dict[str, Any],
    output_dir: Path,
    asset_id: str,
    dpi: int = 150,
    padding: int = 8,
) -> str:
    """
    Crop the visual region from the rendered page and save as PNG.
    Returns the saved filename.
    """
    page_bytes = render_page_as_image(pdf_path, visual["page"], dpi)
    pil_img = Image.open(io.BytesIO(page_bytes)).convert("RGB")
    w_img, h_img = pil_img.size

    x0, y0, x1, y1 = visual["bbox"]
    # Apply padding, clamp to image bounds
    x0 = max(0, int(x0) - padding)
    y0 = max(0, int(y0) - padding)
    x1 = min(w_img, int(x1) + padding)
    y1 = min(h_img, int(y1) + padding)

    cropped = pil_img.crop((x0, y0, x1, y1))
    filename = f"{asset_id}.png"
    save_path = output_dir / filename
    cropped.save(str(save_path), "PNG", optimize=True)
    return filename


def crop_all(
    pdf_path: Path,
    visuals: List[Dict[str, Any]],
    output_dir: Path,
    file_id: str,
    dpi: int = 150,
) -> List[Dict[str, Any]]:
    """
    Crop all visuals and return them with added image_path and asset_id fields.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    page_counters: Dict[int, int] = {}
    enriched = []

    for visual in visuals:
        pg = visual["page"]
        idx = page_counters.get(pg, 0) + 1
        page_counters[pg] = idx
        asset_id = f"{file_id}_page{pg}_visual{idx}"
        filename = crop_and_save(pdf_path, visual, output_dir, asset_id, dpi)
        enriched.append({**visual, "asset_id": asset_id, "image_filename": filename})

    return enriched
