import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from app.config import get_settings

settings = get_settings()


@dataclass
class Chunk:
    """Represents a text chunk with metadata."""
    content: str
    index: int
    char_count: int
    token_count: int
    metadata: Dict[str, Any]


class TextChunker:
    """Chunks text using multiple strategies based on content type."""

    @staticmethod
    def chunk(
        text: str,
        chunk_size: int = None,
        chunk_overlap: int = None,
        file_type: str = "text",
        metadata: Dict[str, Any] = None,
    ) -> List[Chunk]:
        """Chunk text using the appropriate strategy."""
        chunk_size = chunk_size or settings.CHUNK_SIZE
        chunk_overlap = chunk_overlap or settings.CHUNK_OVERLAP
        metadata = metadata or {}

        if file_type == "code":
            return TextChunker._chunk_code(text, chunk_size, chunk_overlap, metadata)
        elif file_type == "markdown":
            return TextChunker._chunk_markdown(text, chunk_size, chunk_overlap, metadata)
        elif file_type == "pdf":
            return TextChunker._chunk_by_paragraphs(text, chunk_size, chunk_overlap, metadata)
        else:
            return TextChunker._chunk_recursive(text, chunk_size, chunk_overlap, metadata)

    @staticmethod
    def _chunk_recursive(
        text: str,
        chunk_size: int,
        chunk_overlap: int,
        metadata: Dict[str, Any],
    ) -> List[Chunk]:
        """Recursive character chunking - splits by separators in order of priority."""
        separators = ["\n\n", "\n", ". ", " ", ""]
        chunks = []
        index = 0

        def _split_recursive(text: str, separator_idx: int) -> List[str]:
            if separator_idx >= len(separators):
                return [text]

            sep = separators[separator_idx]
            if not sep:
                # Final fallback: character-level split
                return [text[i:i+chunk_size] for i in range(0, len(text), chunk_size)]

            parts = text.split(sep)
            result = []
            current = ""

            for part in parts:
                candidate = (current + sep + part).strip() if current else part
                if len(candidate) <= chunk_size:
                    current = candidate
                else:
                    if current:
                        result.append(current)
                    current = part
                    if len(current) > chunk_size:
                        # Recurse with next separator
                        result.extend(_split_recursive(current, separator_idx + 1))
                        current = ""

            if current:
                result.append(current)

            return result

        parts = _split_recursive(text, 0)

        for i, part in enumerate(parts):
            # Apply overlap with previous chunk
            if i > 0 and chunk_overlap > 0:
                overlap_text = parts[i-1][-chunk_overlap:]
                part = overlap_text + part

            chunk_metadata = {
                **metadata,
                "chunk_strategy": "recursive",
                "chunk_index": i,
            }

            chunks.append(Chunk(
                content=part,
                index=i,
                char_count=len(part),
                token_count=TextChunker._estimate_tokens(part),
                metadata=chunk_metadata,
            ))

        return chunks

    @staticmethod
    def _chunk_markdown(
        text: str,
        chunk_size: int,
        chunk_overlap: int,
        metadata: Dict[str, Any],
    ) -> List[Chunk]:
        """Chunk markdown by headers, preserving document structure."""
        # Split by headers (##, ###, etc.)
        header_pattern = r'^(#{1,6}\s+.+)$'
        lines = text.split("\n")

        sections = []
        current_section = []
        current_header = ""

        for line in lines:
            if re.match(header_pattern, line):
                if current_section:
                    sections.append((current_header, "\n".join(current_section)))
                current_header = line
                current_section = [line]
            else:
                current_section.append(line)

        if current_section:
            sections.append((current_header, "\n".join(current_section)))

        # Now chunk each section if it's too large
        chunks = []
        index = 0

        for header, section_text in sections:
            if len(section_text) <= chunk_size:
                chunks.append(Chunk(
                    content=section_text,
                    index=index,
                    char_count=len(section_text),
                    token_count=TextChunker._estimate_tokens(section_text),
                    metadata={
                        **metadata,
                        "chunk_strategy": "markdown_header",
                        "header": header,
                        "chunk_index": index,
                    },
                ))
                index += 1
            else:
                # Split large sections recursively
                sub_chunks = TextChunker._chunk_recursive(
                    section_text, chunk_size, chunk_overlap, metadata
                )
                for sub in sub_chunks:
                    sub.metadata["header"] = header
                    sub.index = index
                    index += 1
                    chunks.append(sub)

        return chunks

    @staticmethod
    def _chunk_code(
        text: str,
        chunk_size: int,
        chunk_overlap: int,
        metadata: Dict[str, Any],
    ) -> List[Chunk]:
        """Chunk code by functions/classes, preserving syntax boundaries."""
        # Try to split by function/class definitions
        code_patterns = [
            r'(^def\s+\w+\s*\([^)]*\)\s*:)',  # Python functions
            r'(^class\s+\w+[^:]*:)',  # Python classes
            r'(^function\s+\w+\s*\()',  # JS functions
            r'(^const\s+\w+\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)',  # Arrow functions
            r'(^\w+\s+\w+\s*\([^)]*\)\s*\{)',  # C-style functions
            r'(^public\s+(?:static\s+)?\w+\s+\w+\s*\()',  # Java methods
        ]

        combined_pattern = '|'.join(f'({p})' for p in code_patterns)

        # Find all function/class boundaries
        matches = list(re.finditer(combined_pattern, text, re.MULTILINE))

        if not matches:
            # Fallback to recursive chunking
            return TextChunker._chunk_recursive(text, chunk_size, chunk_overlap, metadata)

        chunks = []
        index = 0

        for i, match in enumerate(matches):
            start = match.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            content = text[start:end].strip()

            if len(content) > chunk_size:
                # Large function - split further
                sub_chunks = TextChunker._chunk_recursive(
                    content, chunk_size, chunk_overlap, metadata
                )
                for sub in sub_chunks:
                    sub.index = index
                    sub.metadata["chunk_strategy"] = "code_function"
                    sub.metadata["function_start"] = match.group(0)[:100]
                    index += 1
                    chunks.append(sub)
            else:
                chunks.append(Chunk(
                    content=content,
                    index=index,
                    char_count=len(content),
                    token_count=TextChunker._estimate_tokens(content),
                    metadata={
                        **metadata,
                        "chunk_strategy": "code_function",
                        "function_start": match.group(0)[:100],
                        "chunk_index": index,
                    },
                ))
                index += 1

        return chunks

    @staticmethod
    def _chunk_by_paragraphs(
        text: str,
        chunk_size: int,
        chunk_overlap: int,
        metadata: Dict[str, Any],
    ) -> List[Chunk]:
        """Chunk by paragraphs for PDF/documents."""
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        chunks = []
        index = 0
        current = ""

        for para in paragraphs:
            if len(current) + len(para) + 2 <= chunk_size:
                current = (current + "\n\n" + para).strip() if current else para
            else:
                if current:
                    chunks.append(Chunk(
                        content=current,
                        index=index,
                        char_count=len(current),
                        token_count=TextChunker._estimate_tokens(current),
                        metadata={
                            **metadata,
                            "chunk_strategy": "paragraph",
                            "chunk_index": index,
                        },
                    ))
                    index += 1
                current = para
                if len(current) > chunk_size:
                    # Split large paragraph
                    sub_chunks = TextChunker._chunk_recursive(
                        current, chunk_size, chunk_overlap, metadata
                    )
                    for sub in sub_chunks:
                        sub.index = index
                        index += 1
                        chunks.append(sub)
                    current = ""

        if current:
            chunks.append(Chunk(
                content=current,
                index=index,
                char_count=len(current),
                token_count=TextChunker._estimate_tokens(current),
                metadata={
                    **metadata,
                    "chunk_strategy": "paragraph",
                    "chunk_index": index,
                },
            ))

        return chunks

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        """Rough token estimation (1 token ≈ 4 chars for English)."""
        return len(text) // 4


class ChunkingStrategy:
    """Enum-like class for chunking strategies."""
    RECURSIVE = "recursive"
    MARKDOWN = "markdown_header"
    CODE = "code_function"
    PARAGRAPH = "paragraph"
    FIXED = "fixed"
