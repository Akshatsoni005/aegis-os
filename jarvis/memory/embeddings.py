"""Local embedding generation using sentence-transformers."""
import hashlib
from typing import List, Optional
import numpy as np


class EmbeddingManager:
    """Manages local embeddings using sentence-transformers."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._model = None
        self._embedding_dim = 384  # Default for all-MiniLM-L6-v2

    def _load_model(self):
        """Lazy-load the embedding model."""
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self.model_name)
                self._embedding_dim = self._model.get_sentence_embedding_dimension()
            except ImportError:
                raise ImportError(
                    "sentence-transformers not installed. Run: pip install sentence-transformers"
                )

    def encode(self, texts: List[str], normalize: bool = True) -> np.ndarray:
        """Encode texts into embeddings."""
        self._load_model()
        embeddings = self._model.encode(texts, normalize_embeddings=normalize)
        return embeddings

    @property
    def dimension(self) -> int:
        """Get embedding dimension."""
        self._load_model()
        return self._embedding_dim

    @staticmethod
    def text_hash(text: str) -> str:
        """Generate hash for text content (for deduplication)."""
        return hashlib.sha256(text.encode()).hexdigest()[:16]