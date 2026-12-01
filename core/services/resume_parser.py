"""Extract plain text from uploaded resume files (.pdf, .docx, .txt)."""
from pathlib import Path

from docx import Document
from pypdf import PdfReader


class ResumeParser:
    """Helper service to read plain text out of a resume file (PDF, DOCX, TXT)."""

    @classmethod
    def extract_text(cls, file_or_path) -> str:
        """
        Accepts a Django FieldFile / UploadedFile or a filesystem path string / Path
        and returns the extracted plain text.
        """
        path = Path(
            file_or_path.path if hasattr(file_or_path, "path") else str(file_or_path)
        )
        ext = path.suffix.lower().lstrip(".")

        if ext == "pdf":
            return cls._read_pdf(path)
        if ext == "docx":
            return cls._read_docx(path)
        if ext == "txt":
            return cls._read_txt(path)

        raise ValueError(f"Unsupported resume file type: .{ext}")

    @classmethod
    def _read_pdf(cls, path: Path) -> str:
        try:
            reader = PdfReader(str(path))
            pages = [page.extract_text() or "" for page in reader.pages]
            return "\n".join(pages).strip()
        except Exception:
            return cls._read_txt(path)

    @staticmethod
    def _read_docx(path: Path) -> str:
        doc = Document(str(path))
        paragraphs = [p.text for p in doc.paragraphs if p.text]
        return "\n".join(paragraphs).strip()

    @staticmethod
    def _read_txt(path: Path) -> str:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
