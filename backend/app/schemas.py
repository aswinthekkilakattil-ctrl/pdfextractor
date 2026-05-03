from pydantic import BaseModel
from typing import List, Optional, Dict, Any


class UploadResponse(BaseModel):
    file_id: str
    filename: str
    size_bytes: int
    message: str


class ProcessResponse(BaseModel):
    file_id: str
    total_pages: int
    total_questions: int
    total_visuals: int
    message: str


class QuestionRange(BaseModel):
    start: int
    end: int


class VisualMetadata(BaseModel):
    detected_type: str
    possible_subject: Optional[str] = None
    possible_topic: Optional[str] = None
    contains: List[str] = []
    labels_detected: List[str] = []
    text_inside_image: str = ""
    question_dependency: str = "unknown"
    complexity_level: str = "unknown"
    confidence: float = 0.0


class VisualAsset(BaseModel):
    asset_id: str
    page_number: int
    asset_type: str
    image_path: str
    set_title: Optional[str] = None
    question_range: Optional[QuestionRange] = None
    primary_question_number: Optional[str] = None
    used_by_questions: List[str] = []
    instruction_text: str = ""
    mapping_reason: str = ""
    confidence: float = 0.0
    metadata: VisualMetadata


class ProcessingResult(BaseModel):
    file_id: str
    total_pages: int
    total_questions: int
    total_visuals: int
    visuals: List[VisualAsset]


class QuestionInfo(BaseModel):
    question_number: str
    page_number: int
    bbox: List[float]
    text_preview: str


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None


# ── Mock Exam Generator schemas ───────────────────────────────────────────────

class QuestionOption(BaseModel):
    label: str
    text: str


class ParsedQuestion(BaseModel):
    question_number: str
    section: str
    module: str
    paragraph: Optional[str] = None
    question: str
    options: List[QuestionOption] = []
    correct_answer: Optional[str] = None
    question_type: str = "MCQ_single"
    is_diagram_based: bool = False


class ParseQuestionsResponse(BaseModel):
    file_id: str
    total_questions: int
    message: str


class SaveQuestionsRequest(BaseModel):
    questions: List[Dict[str, Any]]
