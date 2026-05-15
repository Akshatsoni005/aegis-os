"""Indexer agent - indexes files into the memory store."""
import os
import logging
from pathlib import Path
from typing import List, Set, Optional
import hashlib
import re

from ..memory.store import MemoryStore
from ..memory.embeddings import EmbeddingManager

logger = logging.getLogger(__name__)


class IndexerAgent:
    """
    Agent for indexing files into the memory store.
    Supports multiple programming languages with language-aware chunking.
    """

    CHUNK_SIZE = 1000  # characters
    CHUNK_OVERLAP = 200

    # Language detection by file extension
    LANG_MAP = {
        ".py": "python",
        ".md": "markdown",
        ".js": "javascript",
        ".ts": "typescript",
        ".jsx": "javascript",
        ".tsx": "typescript",
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".txt": "text",
        ".sh": "bash",
        ".bash": "bash",
        ".sql": "sql",
        ".html": "html",
        ".css": "css",
    }

    # Skip patterns for directories
    SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv",
                 ".idea", ".vscode", "dist", "build", ".pytest_cache"}

    # Skip patterns for files
    SKIP_FILES = {".DS_Store", "package-lock.json", "yarn.lock", "poetry.lock"}

    def __init__(self, memory_store: MemoryStore, embedding_manager: EmbeddingManager):
        self.memory_store = memory_store
        self.embeddings = embedding_manager

    def index_directory(self, path: str, extensions: Optional[List[str]] = None) -> dict:
        """
        Index all files in a directory.

        Returns dict with:
            - files_indexed: int
            - chunks_indexed: int
            - errors: list
        """
        root_path = Path(path).resolve()
        if not root_path.exists():
            return {"files_indexed": 0, "chunks_indexed": 0, "errors": [f"Path does not exist: {path}"]}

        files_indexed = 0
        chunks_indexed = 0
        errors = []

        # Build file list
        files = self._walk_directory(root_path, extensions)

        for file_path in files:
            try:
                chunks = self._index_file(str(file_path))
                chunks_indexed += len(chunks)
                files_indexed += 1
            except Exception as e:
                errors.append(f"{file_path}: {e}")
                logger.warning(f"Failed to index {file_path}: {e}")

        return {
            "files_indexed": files_indexed,
            "chunks_indexed": chunks_indexed,
            "errors": errors,
        }

    def _walk_directory(self, root: Path, extensions: Optional[List[str]]) -> List[Path]:
        """Walk directory and collect files to index."""
        files = []

        for dirpath, dirnames, filenames in os.walk(root):
            # Filter out skipped directories in-place
            dirnames[:] = [d for d in dirnames if d not in self.SKIP_DIRS]

            for filename in filenames:
                file_path = Path(dirpath) / filename

                # Skip files in skip list
                if filename in self.SKIP_FILES:
                    continue

                # Filter by extension if specified
                if extensions:
                    if file_path.suffix.lower() in extensions:
                        files.append(file_path)
                else:
                    # Default: include known languages
                    if file_path.suffix.lower() in self.LANG_MAP:
                        files.append(file_path)

        return files

    def _index_file(self, file_path: str) -> List[dict]:
        """Index a single file, returning list of chunks."""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()

        # Skip empty or binary-looking files
        if not content.strip() or '\x00' in content:
            return []

        # Determine language
        ext = Path(file_path).suffix.lower()
        lang = self.LANG_MAP.get(ext, "text")

        # Chunk the content
        chunks = self._chunk_content(content, lang)

        indexed = []
        for chunk_text in chunks:
            # Deduplicate by content hash
            chunk_hash = self.embeddings.text_hash(chunk_text)
            if self.memory_store.chunk_exists(chunk_hash):
                continue

            # Determine line numbers (approximate)
            start_line = len(content[:content.find(chunk_text)].split('\n'))
            end_line = start_line + len(chunk_text.split('\n'))

            # Store in memory
            self.memory_store.add_chunk(
                file_path=file_path,
                chunk_text=chunk_text,
                chunk_hash=chunk_hash,
                lang=lang,
                start_line=start_line,
                end_line=end_line,
            )
            indexed.append({"path": file_path, "hash": chunk_hash})

        return indexed

    def _chunk_content(self, content: str, lang: str) -> List[str]:
        """
        Chunk content intelligently based on language.
        Uses language-specific patterns for better chunk boundaries.
        """
        chunks = []

        if lang == "python":
            chunks = self._chunk_python(content)
        elif lang == "markdown":
            chunks = self._chunk_markdown(content)
        elif lang == "javascript" or lang == "typescript":
            chunks = self._chunk_js_ts(content)
        else:
            # Generic chunking for other languages
            chunks = self._chunk_generic(content)

        return chunks

    def _chunk_python(self, content: str) -> List[str]:
        """Chunk Python code by functions/classes."""
        # Split by top-level definitions
        pattern = r'^(class |def |async def )'
        lines = content.split('\n')

        chunks = []
        current_chunk = []
        in_docstring = False

        for i, line in enumerate(lines):
            # Toggle docstring state
            if '"""' in line or "'''" in line:
                in_docstring = not in_docstring

            # Check for top-level definition
            if not in_docstring and re.match(pattern, line.strip()):
                # Start new chunk if current has content
                if current_chunk:
                    chunk_text = '\n'.join(current_chunk).strip()
                    if chunk_text:
                        chunks.extend(self._split_chunk(chunk_text))

                current_chunk = [line]
            else:
                current_chunk.append(line)

        # Don't forget last chunk
        if current_chunk:
            chunk_text = '\n'.join(current_chunk).strip()
            if chunk_text:
                chunks.extend(self._split_chunk(chunk_text))

        return chunks if chunks else self._split_chunk(content)

    def _chunk_markdown(self, content: str) -> List[str]:
        """Chunk markdown by headings."""
        # Split by H1/H2/H3 headers
        sections = re.split(r'^#{1,3}\s+', content, flags=re.MULTILINE)

        chunks = []
        for section in sections:
            if section.strip():
                chunks.extend(self._split_chunk(section.strip()))

        return chunks if chunks else self._split_chunk(content)

    def _chunk_js_ts(self, content: str) -> List[str]:
        """Chunk JS/TS by functions and classes."""
        pattern = r'^(export\s+)?(function|class|const|let|var)\s+'
        lines = content.split('\n')

        chunks = []
        current_chunk = []

        for line in lines:
            if re.match(pattern, line.strip()):
                if current_chunk:
                    chunk_text = '\n'.join(current_chunk).strip()
                    if chunk_text:
                        chunks.extend(self._split_chunk(chunk_text))
                current_chunk = [line]
            else:
                current_chunk.append(line)

        if current_chunk:
            chunk_text = '\n'.join(current_chunk).strip()
            if chunk_text:
                chunks.extend(self._split_chunk(chunk_text))

        return chunks if chunks else self._split_chunk(content)

    def _chunk_generic(self, content: str) -> List[str]:
        """Generic chunking by size."""
        return self._split_chunk(content)

    def _split_chunk(self, text: str) -> List[str]:
        """Split text into chunks of CHUNK_SIZE with overlap."""
        if len(text) <= self.CHUNK_SIZE:
            return [text] if text.strip() else []

        chunks = []
        start = 0

        while start < len(text):
            end = start + self.CHUNK_SIZE
            chunk = text[start:end]

            # Try to break at word boundary
            if end < len(text):
                last_newline = chunk.rfind('\n')
                if last_newline > self.CHUNK_SIZE // 2:
                    chunk = chunk[:last_newline]

            chunks.append(chunk.strip())
            start = end - self.CHUNK_OVERLAP

        return [c for c in chunks if c]  # Filter empty