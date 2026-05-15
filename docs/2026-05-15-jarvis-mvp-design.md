# Aegis OS - Jarvis MVP Specification

## Context

User wants a personal AI operating layer ("Jarvis from Iron Man") that:
- Runs continuously with multi-agent swarm capability
- Answers questions about files/codebase
- Runs scheduled tasks automatically
- Monitors filesystem, clipboard, and system state

The user has medium technical comfort and prefers guidance over pure automation.

This MVP focuses on Phase 1-3 from the vision: CLI orchestrator + codebase Q&A + scheduled tasks.

---

## Architecture

### Stack
- **Runtime**: Python 3.10+ with asyncio
- **Orchestration**: Native Python multiprocessing (no LangGraph for MVP - keeps it simple)
- **Memory**: SQLite with full-text search (FTS5)
- **Embeddings**: Local embedding model via sentence-transformers (offline-capable)
- **Agent execution**: Claude Code subagent invocations via subprocess
- **Scheduling**: APScheduler
- **File watching**: watchdog

### Directory Structure
```
aegis-os/
├── jarvis/
│   ├── __init__.py
│   ├── orchestrator.py      # Central dispatcher
│   ├── cli.py               # CLI interface (main entry)
│   ├── config.py            # Config loading
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── indexer.py       # Index files into SQLite
│   │   ├── query.py         # Q&A over indexed codebase
│   │   └── scheduler.py     # Run scheduled tasks
│   └── memory/
│       ├── __init__.py
│       ├── store.py          # SQLite wrapper
│       └── embeddings.py    # Embedding generation
├── tasks.db                 # SQLite state/result DB
├── schedules.json           # Cron definitions
├── embeddings.db            # Vector embeddings (Chroma or SQLite)
└── requirements.txt
```

---

## Components

### 1. orchestrator.py
- Receives requests from CLI
- Decomposes into subtasks
- Assigns to appropriate agent
- Tracks task graph and status
- Handles error recovery and retry

### 2. indexer.py (Agent)
- Walks specified directories recursively
- Chunks files by language-aware boundaries (Python functions, markdown sections, etc.)
- Generates embeddings via sentence-transformers (all-MiniLM-L6-v2)
- Stores in SQLite with FTS5 for keyword search + embeddings for semantic search
- Skips binary files, node_modules, __pycache__, .git, etc.

### 3. query.py (Agent)
- Receives natural language question
- Searches indexed files (semantic + keyword)
- Retrieves top-k relevant chunks with file path + line numbers
- Constructs prompt with retrieved context
- Returns answer with source citations

### 4. scheduler.py (Agent)
- Loads schedules from schedules.json
- Uses APScheduler for cron-style scheduling
- Executes tasks via subprocess (Python scripts, shell commands, or Claude Code invocations)
- Logs results to tasks.db
- Sends desktop notification on failure (via plyer or windows toast)

### 5. CLI (cli.py)
Commands:
```
jarvis index <path>           # Index a directory
jarvis ask "question"         # Query indexed codebase
jarvis task add <name> <cmd>  # Add scheduled task
jarvis task list              # List scheduled tasks
jarvis task run <name>        # Run a task now
jarvis status                 # Show system status
```

---

## Data Models

### FileChunks table (SQLite)
```sql
CREATE TABLE file_chunks (
    id INTEGER PRIMARY KEY,
    file_path TEXT,
    chunk_text TEXT,
    chunk_hash TEXT,
    lang TEXT,
    start_line INTEGER,
    end_line INTEGER,
    embedding_id INTEGER
);
CREATE VIRTUAL TABLE file_chunks_fts USING fts5(file_path, chunk_text, content=file_chunks, content_rowid=id);
```

### Tasks table (SQLite)
```sql
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE,
    command TEXT,
    schedule TEXT,
    last_run DATETIME,
    last_status TEXT,
    last_output TEXT
);
```

---

## Implementation Order

1. **requirements.txt** + virtual environment setup guide
2. **config.py** + **memory/store.py** - Foundation
3. **orchestrator.py** - Core dispatcher
4. **agents/indexer.py** - File indexing
5. **agents/query.py** - Q&A over codebase
6. **agents/scheduler.py** - Task scheduling
7. **cli.py** - CLI interface
8. **schedules.json** - Example schedules

---

## Verification

- `jarvis index ~/Documents` → indexes files, confirms count
- `jarvis ask "what projects are in my documents"` → returns relevant answer with citations
- `jarvis task add daily-backup "python scripts/backup.py"` → task registered
- `jarvis task list` → shows scheduled tasks
- `jarvis status` → shows index stats and scheduler status