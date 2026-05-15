"""Query agent - answers questions about indexed codebase."""
import logging
from typing import List, Dict, Any, Optional

from ..memory.store import MemoryStore

logger = logging.getLogger(__name__)


class QueryAgent:
    """
    Agent for answering questions about indexed codebase.
    Uses FTS5 full-text search + semantic search to find relevant context.
    """

    def __init__(self, memory_store: MemoryStore, embedding_manager=None):
        self.memory_store = memory_store
        self.embeddings = embedding_manager

    def ask(self, question: str, top_k: int = 5) -> Dict[str, Any]:
        """
        Answer a question about the indexed codebase.

        Returns:
            {
                "question": str,
                "answer": str,
                "sources": [{"file": str, "line": int, "text": str}],
                "chunks_found": int
            }
        """
        # Search for relevant chunks
        fts_results = self.memory_store.search_fts(question, limit=top_k * 2)

        if not fts_results:
            return {
                "question": question,
                "answer": "No relevant files found in the indexed codebase. Try indexing a directory first with `jarvis index <path>`.",
                "sources": [],
                "chunks_found": 0,
            }

        # Build context from results
        sources = []
        context_parts = []

        for i, result in enumerate(fts_results[:top_k]):
            file_path = result["file_path"]
            chunk_text = result["chunk_text"]
            start_line = result.get("start_line", 0)

            sources.append({
                "file": file_path,
                "line": start_line,
                "text": chunk_text[:200] + "..." if len(chunk_text) > 200 else chunk_text,
            })

            context_parts.append(f"[{i+1}] {file_path}:{start_line}\n{chunk_text}")

        context = "\n\n".join(context_parts)

        # Generate answer using Claude Code if available, otherwise return context
        answer = self._generate_answer(question, context)

        return {
            "question": question,
            "answer": answer,
            "sources": sources,
            "chunks_found": len(fts_results),
        }

    def _generate_answer(self, question: str, context: str) -> str:
        """
        Generate answer from context.
        Uses Claude Code if available, otherwise returns structured context summary.
        """
        # Try to use Claude Code for better answers
        try:
            import subprocess
            import json

            prompt = f"""You are Jarvis, an AI assistant. Answer the user's question based ONLY on the provided code context.

Context from indexed files:
{context}

Question: {question}

Instructions:
- Answer directly and concisely
- If the context doesn't contain enough information, say so
- Reference specific files and functions when relevant

Answer:"""

            # Try calling Claude Code
            result = subprocess.run(
                ["claude", "--print", prompt],
                capture_output=True,
                text=True,
                timeout=30,
            )

            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()

        except Exception as e:
            logger.debug(f"Claude Code not available: {e}")

        # Fallback: summarize context
        return self._fallback_answer(question, context)

    def _fallback_answer(self, question: str, context: str) -> str:
        """Fallback answer when Claude is not available."""
        # Simple keyword extraction for fallback
        keywords = [w for w in question.split() if len(w) > 3]
        relevant = [s for s in context.split("[") if any(k.lower() in s.lower() for k in keywords)]

        if relevant:
            summary = "\n".join(relevant[:3])
            return f"Found {len(relevant)} relevant sections. Here's what I found:\n\n{summary[:800]}"
        else:
            return f"Found {len(context.split('[1]'))} relevant code sections. Use Claude Code for better answers - it appears not to be available in PATH."

    def search_files(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Simple file search without answer generation."""
        results = self.memory_store.search_fts(query, limit=limit)
        return [
            {
                "file": r["file_path"],
                "line": r.get("start_line", 0),
                "text": r["chunk_text"][:300],
            }
            for r in results
        ]

    def get_context(self, file_path: str) -> List[Dict[str, Any]]:
        """Get all indexed chunks for a specific file."""
        return self.memory_store.get_chunks_by_file(file_path)