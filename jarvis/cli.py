"""CLI interface for Jarvis."""
import sys
import os
from pathlib import Path
import click
import logging

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Import after logging setup
from .config import get_config
from .memory.store import MemoryStore
from .memory.embeddings import EmbeddingManager
from .orchestrator import Orchestrator
from .agents.indexer import IndexerAgent
from .agents.query import QueryAgent
from .agents.scheduler import SchedulerAgent


# Global state
_orchestrator = None
_scheduler = None


def get_orchestrator():
    """Get or create global orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        config = get_config()
        memory_store = MemoryStore(config.database_path)
        embedding_manager = EmbeddingManager(config.model_name)

        _orchestrator = Orchestrator(memory_store, embedding_manager)

        # Register agents
        indexer = IndexerAgent(memory_store, embedding_manager)
        query = QueryAgent(memory_store, embedding_manager)
        scheduler = SchedulerAgent(memory_store)

        _orchestrator.register_agent("indexer", indexer.index_directory)
        _orchestrator.register_agent("query", lambda **kwargs: query.ask(kwargs.get("question", ""), kwargs.get("top_k", 5)))
        _orchestrator.register_agent("scheduler", lambda **kwargs: scheduler.list_tasks())

        global _scheduler
        _scheduler = scheduler

    return _orchestrator, _scheduler


@click.group()
@click.version_option(version="0.1.0")
def cli():
    """Jarvis - Your personal AI agent system."""
    pass


@cli.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--extensions", "-e", help="Comma-separated extensions to index (e.g., .py,.md)")
def index(path, extensions):
    """Index a directory into Jarvis's memory."""
    orch, _ = get_orchestrator()

    ext_list = None
    if extensions:
        ext_list = [e.strip() for e in extensions.split(",")]

    click.echo(f"Indexing {path}...")

    result = orch.dispatch("indexer", {"path": path, "extensions": ext_list})

    if result.success:
        data = result.data
        click.echo(f"\n[OK] Indexing complete!")
        click.echo(f"  Files indexed: {data['files_indexed']}")
        click.echo(f"  Chunks indexed: {data['chunks_indexed']}")
        if data["errors"]:
            click.echo(f"  Errors: {len(data['errors'])}")
    else:
        click.echo(f"[ERROR] {result.error}", err=True)
        sys.exit(1)


@cli.command()
@click.argument("question", type=str)
@click.option("--top-k", "-k", default=5, help="Number of results to consider")
def ask(question, top_k):
    """Ask a question about your indexed codebase."""
    orch, _ = get_orchestrator()

    click.echo(f"Thinking about: {question}\n")

    result = orch.dispatch("query", {"question": question, "top_k": top_k})

    if result.success:
        data = result.data
        click.echo("=" * 60)
        click.echo(data["answer"])
        click.echo("=" * 60)

        if data["sources"]:
            click.echo(f"\nSources ({len(data['sources'])} found):")
            for i, src in enumerate(data["sources"], 1):
                click.echo(f"  {i}. {src['file']}:{src['line']}")
    else:
        click.echo(f"[ERROR] Error: {result.error}", err=True)
        sys.exit(1)


@cli.group()
def task():
    """Manage scheduled tasks."""
    pass


@task.command("add")
@click.argument("name")
@click.argument("command")
@click.option("--schedule", "-s", required=True, help="Schedule (cron:minute hour day month dow, interval:seconds, or daily)")
@click.option("--description", "-d", default="", help="Task description")
def task_add(name, command, schedule, description):
    """Add a scheduled task."""
    _, scheduler = get_orchestrator()

    result = scheduler.add_task(name, command, schedule, description)

    click.echo(f"[OK] Task '{name}' added successfully")
    click.echo(f"  Command: {command}")
    click.echo(f"  Schedule: {schedule}")


@task.command("list")
def task_list():
    """List all scheduled tasks."""
    _, scheduler = get_orchestrator()

    tasks = scheduler.list_tasks()

    if not tasks:
        click.echo("No tasks scheduled.")
        return

    click.echo(f"Scheduled tasks ({len(tasks)}):\n")
    for t in tasks:
        status = t.get("last_status", "never run")
        last_run = t.get("last_run", "never")
        click.echo(f"  {t['name']}")
        click.echo(f"    Command: {t['command']}")
        click.echo(f"    Schedule: {t['schedule']}")
        click.echo(f"    Last run: {last_run} - {status}")
        click.echo()


@task.command("run")
@click.argument("name")
def task_run(name):
    """Run a task immediately."""
    _, scheduler = get_orchestrator()

    click.echo(f"Running task '{name}'...")

    result = scheduler.run_task(name)

    if result.get("success"):
        click.echo(f"[OK] Task completed successfully")
        if result.get("output"):
            click.echo(f"\nOutput:\n{result['output']}")
    else:
        click.echo(f"[ERROR] Task failed: {result.get('error', result.get('status', 'unknown'))}", err=True)


@task.command("delete")
@click.argument("name")
def task_delete(name):
    """Delete a scheduled task."""
    _, scheduler = get_orchestrator()

    if scheduler.delete_task(name):
        click.echo(f"[OK] Task '{name}' deleted")
    else:
        click.echo(f"[ERROR] Task '{name}' not found", err=True)


@cli.command()
def status():
    """Show Jarvis system status."""
    orch, scheduler = get_orchestrator()

    status_data = orch.status()

    click.echo("Jarvis Status")
    click.echo("=" * 40)
    click.echo(f"Agents: {', '.join(status_data['agents'])}")

    mem_stats = status_data["memory_stats"]
    click.echo(f"\nIndexed files: {mem_stats['files']}")
    click.echo(f"Total chunks: {mem_stats['chunks']}")

    tasks = scheduler.list_tasks()
    click.echo(f"\nScheduled tasks: {len(tasks)}")
    click.echo(f"Scheduler: {'running' if scheduler.is_running else 'stopped'}")


@cli.command()
def start():
    """Start Jarvis's background services."""
    _, scheduler = get_orchestrator()

    if scheduler.is_running:
        click.echo("Jarvis is already running")
        return

    scheduler.start()
    click.echo("[OK] Jarvis started in background")


@cli.command()
def stop():
    """Stop Jarvis's background services."""
    _, scheduler = get_orchestrator()

    if not scheduler.is_running:
        click.echo("Jarvis is not running")
        return

    scheduler.stop()
    click.echo("[OK] Jarvis stopped")


if __name__ == "__main__":
    cli()