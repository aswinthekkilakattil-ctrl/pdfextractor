import numpy as np
import cv2
from typing import List, Dict, Any


def analyze_image_for_table(img_bytes: bytes) -> Dict[str, Any]:
    """
    Given PNG bytes of a cropped region, determine if it looks like a table.
    Returns {is_table, estimated_rows, estimated_cols, confidence}.
    """
    img_array = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        return {"is_table": False, "estimated_rows": 0, "estimated_cols": 0, "confidence": 0.0}

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY_INV)

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (30, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 30))
    h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kernel)

    h_count = _count_lines(h_lines, axis=0)
    v_count = _count_lines(v_lines, axis=1)

    is_table = h_count >= 2 and v_count >= 1
    confidence = min(1.0, (h_count * 0.15 + v_count * 0.1))

    return {
        "is_table": is_table,
        "estimated_rows": max(0, h_count - 1),
        "estimated_cols": max(0, v_count - 1),
        "confidence": round(confidence, 2),
    }


def _count_lines(binary_img: np.ndarray, axis: int) -> int:
    """Count distinct line runs in a binary image along the given axis."""
    projection = np.sum(binary_img, axis=axis)
    threshold = binary_img.shape[axis] * 0.3 * 255
    in_line = False
    count = 0
    for val in projection:
        if val > threshold and not in_line:
            in_line = True
            count += 1
        elif val <= threshold:
            in_line = False
    return count
