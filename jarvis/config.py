"""Configuration management for Jarvis."""
import os
from pathlib import Path
from typing import Optional
import yaml


class Config:
    """Jarvis configuration with sensible defaults."""

    DEFAULT_CONFIG = {
        "database": "tasks.db",
        "embeddings_model": "sentence-transformers/all-MiniLM-L6-v2",
        "index": {
            "max_file_size_mb": 5,
            "skip_dirs": [".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"],
            "extensions": [".py", ".md", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml", ".txt", ".rst", ".html", ".css", ".scss", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".sql", ".sh", ".bat", ".ps1"],
            "chunk_size": 1000,
            "chunk_overlap": 200,
        },
        "query": {
            "top_k": 5,
            "min_similarity": 0.3,
        },
        "scheduler": {
            "check_interval_seconds": 60,
        },
    }

    def __init__(self, config_path: Optional[str] = None):
        self.config = self.DEFAULT_CONFIG.copy()
        self.config_dir = Path.home() / ".jarvis"
        self.data_dir = Path.cwd()  # Current directory

        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                user_config = yaml.safe_load(f)
                self._merge_config(user_config)

        # Allow environment overrides
        if db_path := os.getenv("JARVIS_DB"):
            self.config["database"] = db_path

    def _merge_config(self, user_config: dict):
        """Deep merge user config into defaults."""
        def merge(base: dict, overlay: dict):
            for key, value in overlay.items():
                if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                    merge(base[key], value)
                else:
                    base[key] = value
        merge(self.config, user_config)

    @property
    def database_path(self) -> Path:
        return self.data_dir / self.config["database"]

    @property
    def model_name(self) -> str:
        return self.config["embeddings_model"]


# Global config instance
_config: Optional[Config] = None


def get_config(config_path: Optional[str] = None) -> Config:
    """Get or create global config instance."""
    global _config
    if _config is None:
        _config = Config(config_path)
    return _config


def reset_config():
    """Reset global config (useful for testing)."""
    global _config
    _config = None