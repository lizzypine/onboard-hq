"""Pure demo-only input/checklist bounds; permanent contracts stay independent."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from pydantic import BaseModel

from app.auth_models import WorkspaceAccess
from app.demo_models import DEMO_LIMITS, DemoInputInvalid, DemoOutputInvalid, is_demo
from app.generation_limits import demo_generation_active
from app.models import AnalyzeUpdateResponse
from app.provider_models import (
    AdditionalRequirementInput,
    CreateProviderRequest,
    ProviderTypeTemplate,
)

if TYPE_CHECKING:
    from app.agent import ExtractionResult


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


def _output_text(value: str | None, limit: int) -> None:
    if value is not None and len(value) > limit:
        raise DemoOutputInvalid("Demo analysis output exceeds its text limit.")


def require_demo_extraction(extracted: "ExtractionResult") -> None:
    if not demo_generation_active.get():
        return
    if len(extracted.suggestions) > 50 or len(extracted.ambiguities) > 50:
        raise DemoOutputInvalid("Demo analysis output exceeds its item limit.")
    for warning in extracted.ambiguities:
        _output_text(warning, 500)
    for suggestion in extracted.suggestions:
        _output_text(suggestion.requirement, DEMO_LIMITS.max_name_characters)
        _output_text(suggestion.proposed_status, DEMO_LIMITS.max_status_characters)
        _output_text(suggestion.supporting_text, DEMO_LIMITS.max_update_characters)
        if suggestion.date:
            _output_text(suggestion.date.text, DEMO_LIMITS.max_update_characters)


def require_demo_analysis(result: AnalyzeUpdateResponse) -> None:
    if not demo_generation_active.get():
        return
    names = [suggestion.requirement for suggestion in result.suggestions]
    if (
        len(names) > 50
        or len(names) != len(set(names))
        or len(result.ambiguities) > 150
    ):
        raise DemoOutputInvalid("Demo analysis output exceeds its item limit.")
    _output_text(result.message, 500)
    for warning in result.ambiguities:
        _output_text(warning, 500)
    for suggestion in result.suggestions:
        _output_text(suggestion.requirement, DEMO_LIMITS.max_name_characters)
        _output_text(suggestion.proposed_status, DEMO_LIMITS.max_status_characters)
        _output_text(suggestion.supporting_text, DEMO_LIMITS.max_update_characters)
        _output_text(suggestion.date_text, DEMO_LIMITS.max_update_characters)
        _output_text(suggestion.date_explanation, 500)
