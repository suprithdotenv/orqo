"""Upload validation: size, magic bytes (not the client's MIME), active-content rejection, zip-bomb guard."""
import io
import zipfile

from fastapi import HTTPException

MAX_UNCOMPRESSED = 60 * 1024 * 1024


def validate_document(data: bytes, filename: str, max_bytes: int) -> tuple[str, str]:
    """Return (ext, mime). Raises HTTPException on anything suspicious."""
    if len(data) == 0:
        raise HTTPException(400, "Empty file")
    if len(data) > max_bytes:
        raise HTTPException(413, f"File too large (max {max_bytes // (1024 * 1024)} MB)")
    low = filename.lower()
    if data[:5] == b"%PDF-":
        if not low.endswith(".pdf"):
            raise HTTPException(400, "Extension does not match PDF content")
        head = data[: 4 * 1024 * 1024]
        for bad in (b"/JavaScript", b"/JS ", b"/Launch", b"/EmbeddedFile", b"/OpenAction"):
            if bad in head:
                raise HTTPException(400, "PDF contains active or embedded content and was rejected")
        return "pdf", "application/pdf"
    if data[:2] == b"PK":
        if not low.endswith(".docx"):
            raise HTTPException(400, "Only .pdf and .docx files are supported")
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            names = z.namelist()
            if "word/document.xml" not in names:
                raise HTTPException(400, "Not a valid DOCX")
            if any(n.endswith("vbaProject.bin") for n in names) or any("macros" in n.lower() for n in names):
                raise HTTPException(400, "Macro-enabled documents are rejected")
            if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
                raise HTTPException(400, "Document expands too large")
        except zipfile.BadZipFile:
            raise HTTPException(400, "Corrupt DOCX")
        return "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    raise HTTPException(400, "Only .pdf and .docx files are supported")
