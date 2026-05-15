"""Scheduler agent - runs tasks on schedule."""
import logging
import subprocess
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from ..memory.store import MemoryStore

logger = logging.getLogger(__name__)


class SchedulerAgent:
    """
    Agent for scheduling and running tasks.
    Supports cron expressions and interval-based schedules.
    """

    def __init__(self, memory_store: MemoryStore, check_interval: int = 60):
        self.memory_store = memory_store
        self.scheduler = BackgroundScheduler()
        self._running = False
        self.check_interval = check_interval

    def start(self):
        """Start the scheduler."""
        if not self._running:
            self.scheduler.start()
            self._running = True
            logger.info("Scheduler started")

            # Load and schedule saved tasks
            tasks = self.memory_store.list_tasks()
            for task in tasks:
                self._schedule_task(task)

    def stop(self):
        """Stop the scheduler."""
        if self._running:
            self.scheduler.shutdown()
            self._running = False
            logger.info("Scheduler stopped")

    def add_task(self, name: str, command: str, schedule: str, description: str = "") -> Dict[str, Any]:
        """Add and schedule a new task."""
        # Store in database
        task_id = self.memory_store.add_task(name, command, schedule, description)

        # Parse schedule and add to scheduler
        trigger = self._parse_schedule(schedule)
        if trigger:
            self.scheduler.add_job(
                self._execute_task,
                trigger,
                id=name,
                name=name,
                replace_existing=True,
            )

        return {
            "id": task_id,
            "name": name,
            "command": command,
            "schedule": schedule,
            "status": "scheduled",
        }

    def _schedule_task(self, task: Dict[str, Any]):
        """Schedule a task from database."""
        trigger = self._parse_schedule(task["schedule"])
        if trigger:
            self.scheduler.add_job(
                self._execute_task,
                trigger,
                id=task["name"],
                name=task["name"],
                replace_existing=True,
            )
            logger.info(f"Scheduled task: {task['name']}")

    def _parse_schedule(self, schedule: str):
        """Parse schedule string into APScheduler trigger."""
        # Support different formats:
        # - "cron:0 9 * * *" -> daily at 9am
        # - "interval:60" -> every 60 seconds
        # - "every 5 minutes" -> natural language

        schedule = schedule.strip().lower()

        # Cron format: "cron:minute hour day month day_of_week"
        if schedule.startswith("cron:"):
            parts = schedule.split(":")[1].split()
            if len(parts) >= 5:
                return CronTrigger(
                    minute=parts[0],
                    hour=parts[1],
                    day=parts[2],
                    month=parts[3],
                    day_of_week=parts[4],
                )

        # Interval format: "interval:60" (seconds)
        if schedule.startswith("interval:"):
            seconds = int(schedule.split(":")[1])
            return IntervalTrigger(seconds=seconds)

        # Simple formats
        if schedule in ["daily", "every day"]:
            return CronTrigger(hour=9, minute=0)
        if schedule in ["hourly", "every hour"]:
            return IntervalTrigger(hours=1)
        if schedule in ["every minute", "minute"]:
            return IntervalTrigger(minutes=1)

        # Try to parse as cron directly (e.g., "0 9 * * *")
        parts = schedule.split()
        if len(parts) == 5:
            try:
                return CronTrigger(
                    minute=parts[0],
                    hour=parts[1],
                    day=parts[2],
                    month=parts[3],
                    day_of_week=parts[4],
                )
            except Exception as e:
                logger.error(f"Invalid cron schedule '{schedule}': {e}")
                return None

        logger.warning(f"Unknown schedule format: {schedule}")
        return None

    def _execute_task(self):
        """Execute a scheduled task."""
        job = self.scheduler.get_jobs()[0]  # Get current job
        task_name = job.id

        task = self.memory_store.get_task(task_name)
        if not task:
            logger.error(f"Task not found in database: {task_name}")
            return

        logger.info(f"Executing task: {task_name}")

        try:
            # Execute command
            result = subprocess.run(
                task["command"],
                shell=True,
                capture_output=True,
                text=True,
                timeout=300,  # 5 minute timeout
            )

            status = "success" if result.returncode == 0 else "failed"
            output = result.stdout + result.stderr

            logger.info(f"Task {task_name} completed with status: {status}")

        except subprocess.TimeoutExpired:
            status = "timeout"
            output = "Task timed out after 5 minutes"
            logger.error(f"Task {task_name} timed out")

        except Exception as e:
            status = "error"
            output = str(e)
            logger.error(f"Task {task_name} failed: {e}")

        # Update database
        self.memory_store.update_task_run(task_name, status, output[:1000])  # Truncate long output

        # Send notification on failure
        if status != "success":
            self._notify_failure(task_name, status, output)

    def _notify_failure(self, task_name: str, status: str, output: str):
        """Send desktop notification on task failure."""
        try:
            from plyer import notification
            notification.notify(
                title=f"Jarvis Task Failed: {task_name}",
                message=f"Status: {status}\n{output[:200]}",
                timeout=10,
            )
        except ImportError:
            logger.warning("plyer not installed, skipping notification")
        except Exception as e:
            logger.error(f"Failed to send notification: {e}")

    def run_task(self, name: str) -> Dict[str, Any]:
        """Run a task immediately (not on schedule)."""
        task = self.memory_store.get_task(name)
        if not task:
            return {"success": False, "error": f"Task not found: {name}"}

        logger.info(f"Running task manually: {name}")

        try:
            result = subprocess.run(
                task["command"],
                shell=True,
                capture_output=True,
                text=True,
                timeout=300,
            )

            status = "success" if result.returncode == 0 else "failed"
            output = result.stdout + result.stderr

            self.memory_store.update_task_run(name, status, output[:1000])

            return {
                "success": result.returncode == 0,
                "status": status,
                "output": output,
            }

        except Exception as e:
            return {"success": False, "error": str(e)}

    def list_tasks(self) -> List[Dict[str, Any]]:
        """List all scheduled tasks."""
        return self.memory_store.list_tasks()

    def delete_task(self, name: str) -> bool:
        """Remove a scheduled task."""
        # Remove from scheduler
        job = self.scheduler.get_job(name)
        if job:
            job.remove()

        # Remove from database
        return self.memory_store.delete_task(name)

    def get_next_run(self, name: str) -> Optional[str]:
        """Get next scheduled run time for a task."""
        job = self.scheduler.get_job(name)
        if job and job.next_run_time:
            return job.next_run_time.isoformat()
        return None

    @property
    def is_running(self) -> bool:
        """Check if scheduler is running."""
        return self._running