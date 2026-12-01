"""Synthetic status choices and completion semantics share one vocabulary."""

from collections.abc import Sequence
from typing import Literal

from app.monitoring_models import Completion

_DENTIST_STATUSES = {
    "Offer letter": ("Outstanding", "Pending", "Incomplete", "Signed"),
    "Hawaii dental license": ("Outstanding", "Pending", "Incomplete", "Received"),
    "State NED license": ("Outstanding", "Pending", "Incomplete", "Received"),
    "Drug screening": (
        "Outstanding",
        "Pending",
        "Scheduled",
        "Incomplete",
        "Completed",
    ),
    "Insurance credentialing": (
        "Outstanding",
        "Pending",
        "Submitted",
        "Incomplete",
        "Approved",
    ),
}

GENERIC_ADDITIONAL_STATUSES = (
    "Outstanding",
    "Pending",
    "Scheduled",
    "Incomplete",
    "Completed",
)


SENT_TO_CANDIDATE = "Sent to candidate"
RESERVED_STATUS_LABELS = frozenset(
    status.casefold()
    for choices in (
        *_DENTIST_STATUSES.values(),
        GENERIC_ADDITIONAL_STATUSES,
        (SENT_TO_CANDIDATE,),
    )
    for status in choices
)


def configured_status_catalog(
    provider_type: str, custom_choices: Sequence[str] = ()
) -> dict[str, list[str]]:
    if provider_type.strip(" ").lower() != "dentist":
        return {}
    return {
        name.lower(): status_choices(provider_type, name, custom_choices=custom_choices)
        for name in _DENTIST_STATUSES
    }


def known_statuses(
    provider_type: str, requirement_name: str, *, is_additional: bool = False
) -> tuple[str, ...] | None:
    fallback = GENERIC_ADDITIONAL_STATUSES if is_additional else None
    if provider_type.strip(" ").lower() != "dentist":
        return fallback
    normalized = requirement_name.strip(" ").lower()
    return next(
        (
            choices
            for name, choices in _DENTIST_STATUSES.items()
            if name.lower() == normalized
        ),
        fallback,
    )


def status_choices(
    provider_type: str,
    requirement_name: str,
    *preserved: str,
    is_additional: bool = False,
    custom_choices: Sequence[str] = (),
) -> list[str]:
    known = known_statuses(provider_type, requirement_name, is_additional=is_additional)
    in_progress = [SENT_TO_CANDIDATE, *custom_choices]
    choices = (
        [*known[:-1], *in_progress, known[-1]]
        if known
        else ["Outstanding", *in_progress]
    )
    return list(dict.fromkeys([*choices, *preserved]))


def classify_completion(
    provider_type: str,
    requirement_name: str,
    status: str,
    *,
    is_additional: bool = False,
    status_choice_id: int | None = None,
    monitoring_rules_version: Literal["1", "2"] = "2",
) -> Completion:
    normalized = status.strip().casefold()
    if monitoring_rules_version == "2" and (
        status_choice_id is not None or normalized == SENT_TO_CANDIDATE.casefold()
    ):
        return "outstanding"
    choices = known_statuses(
        provider_type, requirement_name, is_additional=is_additional
    )
    if choices is None:
        return "needs_review"
    if normalized == choices[-1].casefold():
        return "finished"
    if normalized in {value.casefold() for value in choices[:-1]}:
        return "outstanding"
    return "needs_review"


def status_tone(
    provider_type: str,
    requirement_name: str,
    status: str,
    *,
    is_additional: bool = False,
    status_choice_id: int | None = None,
) -> Literal["finished", "progress", "attention", "unknown"]:
    completion = classify_completion(
        provider_type,
        requirement_name,
        status,
        is_additional=is_additional,
        status_choice_id=status_choice_id,
    )
    if completion == "finished":
        return "finished"
    if completion == "needs_review":
        return "unknown"
    return (
        "progress"
        if status_choice_id is not None
        or status.strip().casefold()
        in {"pending", "scheduled", "submitted", SENT_TO_CANDIDATE.casefold()}
        else "attention"
    )
