# QuestionVision Backend

FastAPI backend for extracting and mapping visuals from exam PDFs.

## Setup

```bash
cd backend
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate

pip install -r requirements.txt
```

## Run

```bash
uvicorn app.main:app --reload
```

API runs at http://localhost:8000

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/upload | Upload PDF, returns file_id |
| POST | /api/process/{file_id} | Run full extraction + mapping |
| GET | /api/results/{file_id} | Fetch structured JSON results |
| GET | /api/assets/{file_id}/{filename} | Serve individual image |
| GET | /api/download/{file_id} | Download ZIP (images + JSON) |
| GET | /api/health | Health check |

## OCR (optional)

Install Tesseract: https://github.com/tesseract-ocr/tesseract

Set PATH or configure pytesseract:
```python
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
```
