"""Hawaii clock boundary and coherent, read-only dashboard loading."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.checklist_models import RequirementEditOptions
from app.monitoring_models import ProviderDashboard
from app.repository.providers import ProviderRepository
from app.rules.monitoring import monitor_provider
from app.rules.statuses import status_choices, status_tone


def hawaii_date_at(instant: datetime) -> date:
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("Monitoring requires a timezone-aware instant.")
    return instant.astimezone(ZoneInfo("Pacific/Honolulu")).date()


def get_monitoring_date() -> date:
    return hawaii_date_at(datetime.now(UTC))


async def get_dashboard(
    repository: ProviderRepository, provider_id: int, *, as_of_date: date
) -> ProviderDashboard:
    provider, choices, aliases = await repository.get_provider_status_options(
        provider_id
    )
    return ProviderDashboard(
        provider=provider,
        monitoring=monitor_provider(provider, as_of_date=as_of_date),
        checklist_options=[
            RequirementEditOptions(
                requirement_id=r.id,
                statuses=status_choices(
                    provider.provider_type,
                    r.name,
                    r.status,
                    is_additional=r.checklist_template_id is None,
                    custom_choices=choices[r.id],
                ),
                status_tone=status_tone(
                    provider.provider_type,
                    r.name,
                    r.status,
                    is_additional=r.checklist_template_id is None,
                    status_choice_id=r.status_choice_id,
                ),
                status_aliases=aliases[r.id],
            )
            for r in provider.requirements
        ],
    )
