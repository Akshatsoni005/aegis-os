"""Central orchestrator for Jarvis agent system."""
import sys
from typing import Dict, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class AgentStatus(Enum):
    IDLE = "idle"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


@dataclass
class Task:
    """Represents a task in the system."""
    id: str
    name: str
    agent: str
    params: Dict[str, Any] = field(default_factory=dict)
    status: AgentStatus = AgentStatus.IDLE
    result: Optional[Any] = None
    error: Optional[str] = None


@dataclass
class AgentResult:
    """Result from an agent execution."""
    success: bool
    data: Optional[Any] = None
    error: Optional[str] = None
    execution_time: float = 0.0


class Orchestrator:
    """
    Central dispatcher for Jarvis agent system.
    Manages agent lifecycle and task execution.
    """

    def __init__(self, memory_store, embedding_manager):
        self.memory_store = memory_store
        self.embedding_manager = embedding_manager
        self._agents: Dict[str, Callable] = {}
        self._task_count = 0

    def register_agent(self, name: str, agent_func: Callable):
        """Register an agent with the orchestrator."""
        self._agents[name] = agent_func
        logger.info(f"Registered agent: {name}")

    def get_agent(self, name: str) -> Optional[Callable]:
        """Get a registered agent."""
        return self._agents.get(name)

    def list_agents(self) -> list:
        """List all registered agents."""
        return list(self._agents.keys())

    def dispatch(self, agent_name: str, params: Dict[str, Any]) -> AgentResult:
        """Dispatch a task to the specified agent."""
        agent = self.get_agent(agent_name)
        if not agent:
            return AgentResult(
                success=False,
                error=f"Agent '{agent_name}' not found. Available: {', '.join(self.list_agents())}"
            )

        task_id = f"task_{self._task_count}"
        self._task_count += 1

        logger.info(f"Dispatching task {task_id} to agent '{agent_name}'")
        try:
            result = agent(**params)
            return AgentResult(success=True, data=result)
        except Exception as e:
            logger.error(f"Agent '{agent_name}' failed: {e}")
            return AgentResult(success=False, error=str(e))

    def execute(self, objective: str, subtasks: list, context: Optional[Dict] = None) -> Dict:
        """
        High-level execution: decompose and execute multiple tasks.
        Returns execution summary.
        """
        results = []
        for subtask in subtasks:
            agent_name = subtask.get("agent")
            params = subtask.get("params", {})
            result = self.dispatch(agent_name, params)
            results.append({
                "subtask": subtask.get("name", agent_name),
                "agent": agent_name,
                "success": result.success,
                "result": result.data,
                "error": result.error,
            })

        return {
            "objective": objective,
            "subtasks": results,
            "success": all(r["success"] for r in results),
        }

    def status(self) -> Dict[str, Any]:
        """Get system status."""
        return {
            "agents": self.list_agents(),
            "total_tasks": self._task_count,
            "memory_stats": self.memory_store.get_stats(),
        }