import io
import json
import zipfile
from pathlib import Path
from typing import Dict, Any


def create_zip(output_dir: Path, file_id: str, result: Dict[str, Any]) -> bytes:
    """
    Build a ZIP archive containing:
    - All PNG images for the given file_id
    - results.json with the full processing result
    Returns raw ZIP bytes.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Add all images
        for png_file in output_dir.glob(f"{file_id}_*.png"):
            zf.write(png_file, arcname=f"images/{png_file.name}")

        # Add JSON
        json_path = output_dir / f"{file_id}_results.json"
        if json_path.exists():
            zf.write(json_path, arcname="results.json")
        else:
            zf.writestr("results.json", json.dumps(result, indent=2, ensure_ascii=False))

    buffer.seek(0)
    return buffer.read()
