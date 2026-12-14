"""Pure demo-only input/checklist bounds; permanent contracts stay independent."""

from collections.abc import Sequence

from pydantic import BaseModel

from app.auth_models import WorkspaceAccess
from app.demo_models import DEMO_LIMITS, DemoInputInvalid, is_demo
from app.provider_models import (
    AdditionalRequirementInput,
    CreateProviderRequest,
    ProviderTypeTemplate,
)


def _text_limit(value: object, limit: int, label: str) -> None:
    if isinstance(value, str) and len(value) > limit:
        raise DemoInputInvalid(f"Use {limit} characters or fewer for the demo {label}.")


def require_demo_input(access: WorkspaceAccess, request: BaseModel) -> None:
    if not is_demo(access):
        return
    fields = {
        "name": (DEMO_LIMITS.max_name_characters, "name"),
        "status": (DEMO_LIMITS.max_status_characters, "status"),
        "corrected_status": (DEMO_LIMITS.max_status_characters, "status"),
        "update_text": (DEMO_LIMITS.max_update_characters, "update"),
    }
    for field, (limit, label) in fields.items():
        _text_limit(getattr(request, field, None), limit, label)
    if isinstance(request, CreateProviderRequest):
        for addition in request.additional_requirements:
            _text_limit(
                addition.name, DEMO_LIMITS.max_name_characters, "requirement name"
            )
            _text_limit(addition.status, DEMO_LIMITS.max_status_characters, "status")


def require_demo_checklist(
    template: ProviderTypeTemplate,
    additions: Sequence[AdditionalRequirementInput],
) -> None:
    for name in template.requirements:
        _text_limit(name, DEMO_LIMITS.max_name_characters, "requirement name")
    if len(additions) > DEMO_LIMITS.max_additions:
        raise DemoInputInvalid(
            "A demo provider can have at most 10 additional requirements."
        )
    if len(template.requirements) + len(additions) > DEMO_LIMITS.max_requirements:
        raise DemoInputInvalid("A demo provider can have at most 50 requirements.")
