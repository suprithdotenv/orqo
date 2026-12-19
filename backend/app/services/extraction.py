"""Document -> structured question drafts.

Two DISTINCT workflows (never mixed):
  reconstruct: faithfully recover questions that exist in the uploaded paper. Never invents answer keys.
  generate:    LLM writes NEW questions from faculty-provided material. Requires an LLM provider.
Everything produced is a *draft*; faculty must review and approve.
"""
import io
import re
from dataclasses import dataclass, field

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..config import get_settings


class ExtractedOption(BaseModel):
    text: str
    is_correct: bool | None = None  # None = unknown (answer key not found)


class ExtractedQuestion(BaseModel):
    qtype: str = Field(pattern="^(mcq|multi_select|short_answer|coding)$")
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    marks: float | None = None
    difficulty: str = "medium"
    topic: str = "general"
    options: list[ExtractedOption] = []
    accepted_answers: list[str] = []
    confidence: float = Field(default=0.5, ge=0, le=1)
    notes: list[str] = []


class ExtractionOutput(BaseModel):
    questions: list[ExtractedQuestion]


@dataclass
class Extracted:
    text: str
    ocr_used: bool = False
    warnings: list[str] = field(default_factory=list)


class OCRUnavailable(Exception):
    pass


def extract_text(data: bytes, ext: str) -> Extracted:
    if ext == "docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return Extracted("\n".join(parts))
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(data))
    if r.is_encrypted:
        raise ValueError("Encrypted PDFs are not supported")
    pages = [(p.extract_text() or "") for p in r.pages]
    text = "\n".join(pages)
    if len(text.strip()) >= 40 * max(1, len(pages)) * 0.25:
        return Extracted(text, warnings=["Math/diagram content in PDFs is not preserved by text extraction."])
    # likely scanned -> OCR
    try:
        import pytesseract
        from PIL import Image
        pytesseract.get_tesseract_version()
    except Exception as e:
        raise OCRUnavailable("This PDF looks scanned but OCR (tesseract) is not installed on the worker.") from e
    out = []
    for p in r.pages:
        for img in p.images:
            out.append(pytesseract.image_to_string(Image.open(io.BytesIO(img.data))))
    if not any(s.strip() for s in out):
        raise OCRUnavailable("OCR produced no text.")
    return Extracted("\n".join(out), ocr_used=True,
                     warnings=["Text recovered by OCR; verify every question and option carefully."])


# ---------------- heuristic reconstruction ----------------
Q_START = re.compile(r"^\s*(?:Q\.?\s*)?(\d{1,3})\s*[\.\)\:]\s+(.*\S)", re.I)
OPT = re.compile(r"^\s*\(?([A-Ha-h])[\.\)]\s+(.*\S)")
ANS = re.compile(r"^\s*(?:correct\s+)?(?:ans(?:wer)?|key)\s*[:\-]\s*(.+)$", re.I)
MARKS = re.compile(r"[\[\(]\s*(\d+(?:\.\d+)?)\s*(?:marks?|m)\s*[\]\)]", re.I)
CODE_HINT = re.compile(r"\b(write|implement|develop)\b.*\b(program|function|code|algorithm)\b|\bC program\b", re.I)


def heuristic_reconstruct(text: str) -> list[ExtractedQuestion]:
    blocks: list[list[str]] = []
    for line in text.splitlines():
        if Q_START.match(line):
            blocks.append([line])
        elif blocks and line.strip():
            blocks[-1].append(line)
    out = []
    for blk in blocks:
        m = Q_START.match(blk[0])
        stem = [m.group(2)]
        opts: list[ExtractedOption] = []
        ans_raw = None
        for ln in blk[1:]:
            a = ANS.match(ln)
            o = OPT.match(ln)
            if a:
                ans_raw = a.group(1).strip()
            elif o:
                opts.append(ExtractedOption(text=o.group(2)))
            elif not opts:
                stem.append(ln.strip())
            elif opts:
                opts[-1].text += " " + ln.strip()
        body = " ".join(stem)
        mk = MARKS.search(body)
        marks = float(mk.group(1)) if mk else None
        body = MARKS.sub("", body).strip()
        notes: list[str] = []
        conf = 0.55
        if marks is None:
            notes.append("Marks not found in the document; faculty must set marks.")
            conf -= 0.1
        if len(opts) >= 2:
            letters = [chr(ord("A") + i) for i in range(len(opts))]
            qtype = "mcq"
            if ans_raw:
                picked = {x.strip().upper().strip("().") for x in re.split(r"[,&/ ]+|and", ans_raw) if x.strip()}
                picked = {p for p in picked if p in letters}
                if picked:
                    for L, op in zip(letters, opts):
                        op.is_correct = L in picked
                    if len(picked) > 1:
                        qtype = "multi_select"
                    conf += 0.2
                else:
                    notes.append(f"Answer line '{ans_raw}' did not match an option letter; answer key NOT set.")
                    conf -= 0.15
            else:
                notes.append("No answer key found in the document; answer key NOT set. Choose the correct option.")
                conf -= 0.15
            out.append(ExtractedQuestion(qtype=qtype, title=body[:300], description=body if len(body) > 300 else "",
                                         marks=marks, options=opts, confidence=max(0.05, min(conf, 0.95)), notes=notes))
        else:
            if CODE_HINT.search(body):
                out.append(ExtractedQuestion(qtype="coding", title=body[:300], description=body, marks=marks,
                                             confidence=0.4,
                                             notes=notes + ["Coding question detected; test cases must be added by faculty."]))
            else:
                acc = [ans_raw] if ans_raw else []
                if not acc:
                    notes.append("No answer found; short answer will need manual marking.")
                out.append(ExtractedQuestion(qtype="short_answer", title=body[:300], description=body if len(body) > 300 else "",
                                             marks=marks, accepted_answers=acc, confidence=0.45, notes=notes))
    return out


# ---------------- LLM provider interface ----------------
TOOL = {
    "name": "emit_questions",
    "description": "Return the structured exam questions.",
    "input_schema": {"type": "object", "properties": {"questions": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "qtype": {"type": "string", "enum": ["mcq", "multi_select", "short_answer", "coding"]},
            "title": {"type": "string"}, "description": {"type": "string"},
            "marks": {"type": ["number", "null"]}, "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
            "topic": {"type": "string"},
            "options": {"type": "array", "items": {"type": "object", "properties": {
                "text": {"type": "string"}, "is_correct": {"type": ["boolean", "null"]}}, "required": ["text"]}},
            "accepted_answers": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "number"}, "notes": {"type": "array", "items": {"type": "string"}}},
        "required": ["qtype", "title"]}}}, "required": ["questions"]},
}

RECONSTRUCT_PROMPT = ("You convert an exam paper into structured questions. Copy questions faithfully. "
                      "NEVER invent an answer key: if the document does not state the correct option/answer, set "
                      "is_correct to null for every option and add a note. Do not add questions that are not in the "
                      "document. Report your confidence (0-1) per question and note any ambiguity, garbled text or "
                      "missing marks.")
GENERATE_PROMPT = ("Write NEW exam questions based only on the study material below. Provide a correct answer key "
                   "for each (is_correct / accepted_answers), mark confidence honestly, and note any assumption. "
                   "These are drafts that a teacher will verify.")


class LLMProvider:
    name = "none"

    def extract(self, text: str, mode: str, count: int = 10) -> list[ExtractedQuestion]:
        raise NotImplementedError


class AnthropicProvider(LLMProvider):
    """Calls the Anthropic Messages API with a forced tool call and validates the result with pydantic.
    NOTE: not exercised by this repo's automated tests (requires a real key)."""
    name = "anthropic"

    def extract(self, text: str, mode: str, count: int = 10) -> list[ExtractedQuestion]:
        s = get_settings()
        system = RECONSTRUCT_PROMPT if mode == "reconstruct" else GENERATE_PROMPT
        user = (f"Document text:\n\n{text[:60000]}" if mode == "reconstruct"
                else f"Study material:\n\n{text[:60000]}\n\nGenerate {count} questions.")
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=120,
                       headers={"x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01"},
                       json={"model": s.anthropic_model, "max_tokens": 8000, "system": system,
                             "tools": [TOOL], "tool_choice": {"type": "tool", "name": "emit_questions"},
                             "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        for block in r.json().get("content", []):
            if block.get("type") == "tool_use":
                try:
                    return ExtractionOutput.model_validate(block["input"]).questions
                except ValidationError as e:
                    raise ValueError(f"LLM output failed schema validation: {e.errors()[:3]}")
        raise ValueError("LLM returned no structured output")


def get_provider() -> LLMProvider | None:
    s = get_settings()
    if s.llm_provider == "anthropic" and s.anthropic_api_key:
        return AnthropicProvider()
    return None


def run_extraction(text: str, mode: str, count: int = 10) -> tuple[list[ExtractedQuestion], str]:
    prov = get_provider()
    if mode == "generate":
        if not prov:
            raise ValueError("Question generation needs an AI provider; none is configured (LLM_PROVIDER / API key).")
        return prov.extract(text, "generate", count), prov.name
    if prov:
        return prov.extract(text, "reconstruct"), prov.name
    return heuristic_reconstruct(text), "heuristic"


def sanitize_for_db(qs: list[ExtractedQuestion], mode: str) -> list[ExtractedQuestion]:
    """Post-validation shared by all providers: no fabricated keys, bounded sizes."""
    for q in qs:
        if q.qtype in ("mcq", "multi_select"):
            known = [o.is_correct for o in q.options]
            if not any(k is True for k in known):
                q.notes.append("No correct option identified; answer key must be set by faculty.")
                q.confidence = min(q.confidence, 0.4)
            if q.qtype == "mcq" and sum(1 for k in known if k) > 1:
                q.qtype = "multi_select"
                q.notes.append("Several correct options found; converted to multiple-select.")
        if mode == "generate":
            q.notes.append("AI-generated question: verify correctness and difficulty before approving.")
            q.confidence = min(q.confidence, 0.8)
        q.title = q.title[:300]
        q.options = q.options[:10]
    return qs
