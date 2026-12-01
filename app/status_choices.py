"""Manager status choice operations without HTTP dependencies."""

from app.models import DemoRole
from app.repository.status_choices import StatusChoiceRepository
from app.status_choice_models import StatusChoice, StatusChoiceRequest


async def add_status_choice(
    repository: StatusChoiceRepository, request: StatusChoiceRequest, role: DemoRole
) -> StatusChoice:
    return await repository.add(request, role)
