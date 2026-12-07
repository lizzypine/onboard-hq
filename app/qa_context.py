"""Request-local evidence shared by question generation and response assembly."""

from dataclasses import dataclass, field
from datetime import date, datetime

from app.assistant_models import ProgressCapture, QuestionPlan
from app.knowledge_models import CorpusSnapshot, EmbeddingSpace
from app.models import StoredProvider
from app.qa_models import AskRequest, RankedPassage
from app.qa_selection_models import LicensingExcerpt


@dataclass
class QuestionCapture:
    request: AskRequest
    provider: StoredProvider
    requirement_name: str | None
    topic_hint: str | None
    topics: list[str]
    revision: int
    space: EmbeddingSpace
    version_ids: list[int]
    mismatch: str | None
    as_of: date
    created_at: datetime
    progress: ProgressCapture | None
    corpus: CorpusSnapshot | None = None
    retrieved: list[RankedPassage] = field(default_factory=list)
    licensing_excerpts: tuple[LicensingExcerpt, ...] = ()
    plan: QuestionPlan | None = None

    @property
    def provider_type(self) -> str:
        return self.provider.provider_type
