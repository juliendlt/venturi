"""Context des étapes et environnements d'exécution (`--env`)."""

from venturi.core.context.context import Context
from venturi.core.context.executionContext import ExecutionContext
from venturi.core.context.githubExecutionContext import GithubExecutionContext
from venturi.core.context.localExecutionContext import LocalExecutionContext

EXECUTION_CONTEXTS: dict[str, type[ExecutionContext]] = {
    "local": LocalExecutionContext,
    "github": GithubExecutionContext,
}

__all__ = ["EXECUTION_CONTEXTS", "Context", "ExecutionContext", "GithubExecutionContext", "LocalExecutionContext"]
