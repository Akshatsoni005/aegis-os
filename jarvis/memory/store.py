"""SQLite-based memory store with full-text search."""
import sqlite3
import threading
from pathlib import Path
from typing import Optional, List, Dict, Any
from contextlib import contextmanager


class MemoryStore:
    """SQLite memory store with FTS5 for full-text search."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._local = threading.local()
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        """Get thread-local connection."""
        if not hasattr(self._local, 'conn'):
            self._local.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._local.conn.row_factory = sqlite3.Row
        return self._local.conn

    @contextmanager
    def _cursor(self):
        """Context manager for cursor."""
        conn = self._get_conn()
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def _init_db(self):
        """Initialize database schema."""
        with self._cursor() as cursor:
            # File chunks table for indexed code
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS file_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    chunk_text TEXT NOT NULL,
                    chunk_hash TEXT NOT NULL,
                    lang TEXT,
                    start_line INTEGER,
                    end_line INTEGER,
                    indexed_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # FTS5 virtual table for full-text search
            cursor.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS file_chunks_fts USING fts5(
                    file_path,
                    chunk_text,
                    content=file_chunks,
                    content_rowid=id
                )
            """)

            # Triggers to keep FTS in sync
            cursor.execute("""
                CREATE TRIGGER IF NOT EXISTS file_chunks_ai AFTER INSERT ON file_chunks BEGIN
                    INSERT INTO file_chunks_fts(rowid, file_path, chunk_text)
                    VALUES (new.id, new.file_path, new.chunk_text);
                END
            """)

            cursor.execute("""
                CREATE TRIGGER IF NOT EXISTS file_chunks_ad AFTER DELETE ON file_chunks BEGIN
                    DELETE FROM file_chunks_fts WHERE rowid = old.id;
                END
            """)

            # Tasks table for scheduled tasks
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    command TEXT NOT NULL,
                    schedule TEXT NOT NULL,
                    description TEXT,
                    last_run DATETIME,
                    last_status TEXT,
                    last_output TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Index for faster lookups
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_chunks_path ON file_chunks(file_path)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tasks_name ON tasks(name)")

    # ==================== File Chunks ====================

    def add_chunk(self, file_path: str, chunk_text: str, chunk_hash: str,
                  lang: Optional[str] = None, start_line: int = 0, end_line: int = 0):
        """Add a file chunk to the index."""
        with self._cursor() as cursor:
            cursor.execute("""
                INSERT INTO file_chunks (file_path, chunk_text, chunk_hash, lang, start_line, end_line)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (file_path, chunk_text, chunk_hash, lang, start_line, end_line))
            return cursor.lastrowid

    def chunk_exists(self, chunk_hash: str) -> bool:
        """Check if chunk already exists."""
        with self._cursor() as cursor:
            cursor.execute("SELECT 1 FROM file_chunks WHERE chunk_hash = ? LIMIT 1", (chunk_hash,))
            return cursor.fetchone() is not None

    def search_fts(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Full-text search on indexed chunks."""
        # Format FTS5 query - escape quotes and special chars, add wildcards
        fts_query = query.replace('"', '""')
        # Remove or escape special FTS5 characters that cause syntax errors
        for char in ['?', '-', '+', ':', '^', '(', ')', '{', '}', '[', ']']:
            fts_query = fts_query.replace(char, ' ')
        fts_query = ' '.join(fts_query.split())  # normalize whitespace
        if fts_query and not any(op in fts_query for op in ['*', '"', '(', ')']):
            fts_query = fts_query.replace(' ', '* ') + '*'

        if not fts_query:
            return []

        with self._cursor() as cursor:
            sql = f'SELECT rowid, file_path, chunk_text FROM file_chunks_fts WHERE file_chunks_fts MATCH "{fts_query}" ORDER BY rank LIMIT {limit}'
            cursor.execute(sql)
            results = []
            for row in cursor.fetchall():
                results.append({
                    "id": row[0],
                    "file_path": row[1],
                    "chunk_text": row[2],
                })
            return results

    def get_chunks_by_file(self, file_path: str) -> List[Dict[str, Any]]:
        """Get all chunks for a specific file."""
        with self._cursor() as cursor:
            cursor.execute("""
                SELECT id, chunk_text, start_line, end_line
                FROM file_chunks
                WHERE file_path = ?
                ORDER BY start_line
            """, (file_path,))
            return [dict(row) for row in cursor.fetchall()]

    def get_stats(self) -> Dict[str, Any]:
        """Get indexing statistics."""
        with self._cursor() as cursor:
            cursor.execute("SELECT COUNT(*) as count FROM file_chunks")
            chunks_count = cursor.fetchone()["count"]

            cursor.execute("SELECT COUNT(DISTINCT file_path) as count FROM file_chunks")
            files_count = cursor.fetchone()["count"]

            return {"chunks": chunks_count, "files": files_count}

    def clear_index(self):
        """Clear all indexed chunks."""
        with self._cursor() as cursor:
            cursor.execute("DELETE FROM file_chunks")

    # ==================== Tasks ====================

    def add_task(self, name: str, command: str, schedule: str, description: str = "") -> int:
        """Add a scheduled task."""
        with self._cursor() as cursor:
            cursor.execute("""
                INSERT INTO tasks (name, command, schedule, description)
                VALUES (?, ?, ?, ?)
            """, (name, command, schedule, description))
            return cursor.lastrowid

    def get_task(self, name: str) -> Optional[Dict[str, Any]]:
        """Get task by name."""
        with self._cursor() as cursor:
            cursor.execute("SELECT * FROM tasks WHERE name = ?", (name,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def list_tasks(self) -> List[Dict[str, Any]]:
        """List all tasks."""
        with self._cursor() as cursor:
            cursor.execute("SELECT * FROM tasks ORDER BY name")
            return [dict(row) for row in cursor.fetchall()]

    def update_task_run(self, name: str, status: str, output: str):
        """Update task after execution."""
        with self._cursor() as cursor:
            cursor.execute("""
                UPDATE tasks
                SET last_run = CURRENT_TIMESTAMP, last_status = ?, last_output = ?
                WHERE name = ?
            """, (status, output, name))

    def delete_task(self, name: str) -> bool:
        """Delete a task."""
        with self._cursor() as cursor:
            cursor.execute("DELETE FROM tasks WHERE name = ?", (name,))
            return cursor.rowcount > 0

    def close(self):
        """Close database connection."""
        if hasattr(self._local, 'conn'):
            self._local.conn.close()
            del self._local.conn