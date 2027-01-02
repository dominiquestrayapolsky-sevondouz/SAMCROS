"""Exceptions used by the SAMCROS agent system."""


class AgentSystemError(Exception):
    """Base class for expected agent-system failures."""


class IntakeError(AgentSystemError):
    """The task text or repository context is not usable."""


class BudgetExceeded(AgentSystemError):
    """A recursion, fan-out, task-count, or retry limit was exceeded."""


class SafetyViolation(AgentSystemError):
    """An operation would breach the system's security or safety rules."""


class ReviewFailed(AgentSystemError):
    """QA or integration review did not pass."""


class PlanValidationError(AgentSystemError):
    """A proposed task tree violates a recursion, fan-out, or loop limit."""