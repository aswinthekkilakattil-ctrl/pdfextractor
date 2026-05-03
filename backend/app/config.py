import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "app" / "storage"
UPLOADS_DIR = STORAGE_DIR / "uploads"
OUTPUTS_DIR = STORAGE_DIR / "outputs"

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE_MB = 50
ALLOWED_EXTENSIONS = {".pdf"}
IMAGE_DPI = 150

# ── Visual detection thresholds ──────────────────────────────────────────────
# Charts in exam PDFs are large — these values filter out option labels,
# colored text, section header bars, and other non-chart elements.
MIN_VISUAL_AREA   = 60000   # px²  (~250×240 px minimum)
MIN_VISUAL_WIDTH  = 200     # px   — filters thin text columns
MIN_VISUAL_HEIGHT = 120     # px   — filters short header/divider bars
MIN_ASPECT_RATIO  = 0.15    # w/h  — rejects tall-thin strips
MAX_ASPECT_RATIO  = 8.0     # w/h  — rejects wide-flat strips (header bands)

OVERLAP_IOU_THRESHOLD = 0.35  # deduplicate overlapping crops

# ── Page margin exclusion ────────────────────────────────────────────────────
# Fraction of page height to ignore at top (header) and bottom (footer).
# Exam PDFs always have consistent headers/footers — never actual charts there.
PAGE_HEADER_RATIO = 0.09   # top  9%  excluded
PAGE_FOOTER_RATIO = 0.08   # bottom 8% excluded
