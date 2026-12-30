"""Crash-safe 15-state Finite State Machine for Module 4 Orchestrator Jobs."""

from __future__ import annotations

from src.core.exceptions import InvalidStateTransitionError
from src.models.orchestrator import OrchestratorJobStatus

S = OrchestratorJobStatus

VALID_TRANSITIONS: dict[OrchestratorJobStatus, frozenset[OrchestratorJobStatus]] = {
    S.QUEUED: frozenset({S.BRIEFING, S.REJECTED, S.FAILED_NEEDS_HUMAN}),
    S.BRIEFING: frozenset({S.BRIEF_READY, S.FAILED_NEEDS_HUMAN}),
    S.BRIEF_READY: frozenset({S.DRAFTING, S.REJECTED, S.FAILED_NEEDS_HUMAN}),
    S.DRAFTING: frozenset({S.AWAITING_APPROVAL, S.QA_CHECKING, S.FAILED_NEEDS_HUMAN}),
    S.QA_CHECKING: frozenset(
        {S.AWAITING_APPROVAL, S.MEDIA_APPROVED, S.REVISION_REQUIRED, S.FAILED_NEEDS_HUMAN}
    ),
    S.REVISION_REQUIRED: frozenset({S.DRAFTING, S.REJECTED, S.FAILED_NEEDS_HUMAN}),
    S.AWAITING_APPROVAL: frozenset({S.AWAITING_MEDIA, S.REVISION_REQUIRED, S.REJECTED}),
    S.AWAITING_MEDIA: frozenset(
        {
            S.MEDIA_APPROVED,
            S.AWAITING_APPROVAL,
            S.REVISION_REQUIRED,
            S.REJECTED,
            S.FAILED_NEEDS_HUMAN,
        }
    ),
    S.MEDIA_APPROVED: frozenset(
        {
            S.QA_CHECKING,
            S.APPROVED,
            S.AWAITING_MEDIA,
            S.AWAITING_APPROVAL,
            S.REVISION_REQUIRED,
            S.REJECTED,
            S.FAILED_NEEDS_HUMAN,
        }
    ),
    S.APPROVED: frozenset({S.PUSHING_CMS, S.FAILED_NEEDS_HUMAN}),
    S.PUSHING_CMS: frozenset(
        {S.CMS_DRAFT_PUSHED, S.DEPLOYED_MONITORING, S.FAILED_NEEDS_HUMAN}
    ),
    S.CMS_DRAFT_PUSHED: frozenset(
        {
            S.APPROVED,
            S.PUSHING_CMS,
            S.DEPLOYED_MONITORING,
            S.AWAITING_MEDIA,
            S.REVISION_REQUIRED,
            S.REJECTED,
            S.FAILED_NEEDS_HUMAN,
        }
    ),
    S.DEPLOYED_MONITORING: frozenset(),
    S.REJECTED: frozenset(),
    S.FAILED_NEEDS_HUMAN: frozenset(
        {
            S.QUEUED,
            S.BRIEF_READY,
            S.QA_CHECKING,
            S.REVISION_REQUIRED,
            S.AWAITING_APPROVAL,
            S.AWAITING_MEDIA,
            S.MEDIA_APPROVED,
            S.APPROVED,
            S.REJECTED,
        }
    ),
}

ACTIVE_JOB_STATUSES: frozenset[OrchestratorJobStatus] = frozenset(
    {
        S.QUEUED,
        S.BRIEFING,
        S.BRIEF_READY,
        S.DRAFTING,
        S.QA_CHECKING,
        S.REVISION_REQUIRED,
        S.AWAITING_APPROVAL,
        S.AWAITING_MEDIA,
        S.MEDIA_APPROVED,
        S.APPROVED,
        S.PUSHING_CMS,
        S.CMS_DRAFT_PUSHED,
    }
)

TERMINAL_JOB_STATUSES: frozenset[OrchestratorJobStatus] = frozenset(
    {S.DEPLOYED_MONITORING, S.REJECTED}
)

PROCESSABLE_JOB_STATUSES: frozenset[OrchestratorJobStatus] = frozenset(
    {
        S.QUEUED,
        S.BRIEFING,
        S.BRIEF_READY,
        S.DRAFTING,
        S.QA_CHECKING,
        S.REVISION_REQUIRED,
    }
)


def coerce_status(value: OrchestratorJobStatus | str) -> OrchestratorJobStatus:
    """Convert raw string or Enum into `OrchestratorJobStatus`."""
    if isinstance(value, OrchestratorJobStatus):
        return value
    return OrchestratorJobStatus(str(value).strip().upper())


def can_transition(
    current: OrchestratorJobStatus | str, target: OrchestratorJobStatus | str
) -> bool:
    """Return True if transitioning from `current` to `target` is valid."""
    curr_enum = coerce_status(current)
    target_enum = coerce_status(target)
    return target_enum in VALID_TRANSITIONS[curr_enum]


def assert_valid_transition(
    current: OrchestratorJobStatus | str,
    target: OrchestratorJobStatus | str,
    *,
    job_id: str | None = None,
) -> tuple[OrchestratorJobStatus, OrchestratorJobStatus]:
    """Validate an FSM transition or raise `InvalidStateTransitionError`."""
    curr_enum = coerce_status(current)
    target_enum = coerce_status(target)
    if target_enum not in VALID_TRANSITIONS[curr_enum]:
        allowed = sorted(st.value for st in VALID_TRANSITIONS[curr_enum])
        prefix = f"Job '{job_id}': " if job_id else ""
        raise InvalidStateTransitionError(
            f"{prefix}Invalid state transition {curr_enum.value} -> {target_enum.value}. "
            f"Allowed targets: {allowed}."
        )
    return curr_enum, target_enum
