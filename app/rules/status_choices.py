"""Role and retry rules for Manager-created status choices."""

from app.models import DemoRole
from app.status_choice_models import StatusChoice, StatusChoiceRequest


class StatusChoiceForbidden(ValueError):
    """Only the simulated Manager can create a status choice."""


class StatusChoiceConflict(ValueError):
    """A choice label or operation identity is already in use."""


def require_status_choice_manager(role: DemoRole) -> None:
    if role != "manager":
        raise StatusChoiceForbidden(
            "Manager mode is required to create a status choice."
        )


def require_same_choice(saved: StatusChoice, request: StatusChoiceRequest) -> None:
    if (
        saved.model_dump(include=set(StatusChoiceRequest.model_fields))
        != request.model_dump()
    ):
        raise StatusChoiceConflict("This choice attempt already saved different input.")
