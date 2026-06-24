import io
from typing import Optional, List
from pathlib import Path
from app.processing.storage import FileStorage


class TextExtractor:
    """Extracts text content from various file types."""

    @staticmethod
    async def extract(storage_path: str, file_type: str) -> str:
        """Extract text from a file based on its type."""
        content = await FileStorage.read_file(storage_path)

        extractors = {
            "pdf": TextExtractor._extract_pdf,
            "markdown": TextExtractor._extract_text,
            "text": TextExtractor._extract_text,
            "code": TextExtractor._extract_text,
            "docx": TextExtractor._extract_docx,
            "other": TextExtractor._extract_text,
        }

        extractor = extractors.get(file_type, TextExtractor._extract_text)
        return await extractor(content)

    @staticmethod
    async def _extract_text(content: bytes) -> str:
        """Extract text from plain text files (UTF-8)."""
        # Try UTF-8 first, fall back to latin-1
        for encoding in ["utf-8", "latin-1", "cp1252"]:
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        return content.decode("utf-8", errors="replace")

    @staticmethod
    async def _extract_pdf(content: bytes) -> str:
        """Extract text from PDF files."""
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            text_parts = []
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    text_parts.append(text)
            return "\n\n".join(text_parts)
        except Exception as e:
            raise ValueError(f"Failed to extract PDF: {str(e)}")

    @staticmethod
    async def _extract_docx(content: bytes) -> str:
        """Extract text from DOCX files."""
        try:
            from docx import Document
            doc = Document(io.BytesIO(content))
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n\n".join(paragraphs)
        except Exception as e:
            raise ValueError(f"Failed to extract DOCX: {str(e)}")


class CodeExtractor:
    """Enhanced extraction for code files with structure awareness."""

    @staticmethod
    async def extract(storage_path: str, language: Optional[str] = None) -> str:
        """Extract code with optional language detection."""
        content = await FileStorage.read_file(storage_path)
        text = content.decode("utf-8", errors="replace")

        # Add language metadata as header if detected
        if language:
            return f"# Language: {language}\n\n{text}"
        return text
