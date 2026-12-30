"""Custom domain exceptions for the Multi-Project SEO Agent Platform."""


class SEOAgentError(Exception):
    """Base exception for all SEO Agent platform errors."""


class InvalidAIProviderError(SEOAgentError, ValueError):
    """Raised when an unsupported AI provider (anything other than gemini/codex) is referenced."""


class AIRouterError(SEOAgentError):
    """Raised when an AI provider call fails."""


class AIRetryableError(AIRouterError):
    """Raised on transient AI errors (rate limit, timeout, 5xx) eligible for fallback/retry."""


class BudgetExceededError(SEOAgentError):
    """Raised when a project exceeds its daily USD AI budget guardrail."""


class TokenBudgetExceededError(SEOAgentError):
    """Stop the job before another AI request exceeds its token/prompt allowance."""


class ProjectNotFoundError(SEOAgentError):
    """Raised when a requested project slug or ID does not exist."""


class ProjectAlreadyExistsError(SEOAgentError):
    """Raised when attempting to create a project with a duplicate slug."""


class ProjectDeleteError(SEOAgentError):
    """Raised when a project workspace cannot be safely removed."""


class ConnectorError(SEOAgentError):
    """Base error for external connector failures."""


class ConnectorRetryableError(ConnectorError):
    """Raised on transient connector errors (HTTP 429, 5xx, network timeout)."""


class PublishGuardrailError(PermissionError, SEOAgentError):
    """Raised when a CMS publish action violates Safe-by-Default guardrails."""


class InvalidStateTransitionError(SEOAgentError, ValueError):
    """Raised when an Orchestrator job attempts an illegal State Machine transition."""


class DuplicateJobLeaseError(SEOAgentError):
    """Raised when another worker already holds an active lease on the requested job."""


