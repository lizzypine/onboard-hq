"""Construct factual progress statements; validate quoted, provider-scoped handoffs."""

import re

from app.assistant_models import (
    HandoffDraft,
    NextActionDraft,
    ProgressAnswerDraft,
    ProgressCapture,
    ProgressEvidence,
    QuestionPlan,
)
from app.models import StoredRequirement
from app.qa_models import ClaimDraft, ProgressCitationRef
from app.rules.monitoring import monitor_provider
from app.rules.qa import InvalidAnswer


def _reference(evidence: ProgressEvidence) -> ProgressCitationRef:
    return ProgressCitationRef(
        evidence_id=evidence.id, quote=evidence.text, start=0, end=len(evidence.text)
    )


def _same_provider(text: str, name: str) -> bool:
    pattern = r"\b(?i:Dr\.?|Doctor)\s+([A-Z][\w'-]*(?:\s+[A-Z][\w'-]*)*)"
    mentions = re.findall(pattern, text)
    selected = re.sub(r"^(?:Dr\.?|Doctor)\s+", "", name, flags=re.IGNORECASE)
    selected = " ".join(selected.casefold().split())
    if re.search(r"\b(?:Dr\.?|Doctor)\s+", text, re.IGNORECASE) and not mentions:
        return False
    return all(" ".join(mention.casefold().split()) == selected for mention in mentions)


PENDING = re.compile(
    r"\b(?:waiting|awaiting|pending|needs?|owes?|missing|must|required|responsible for|assigned to|to provide)\b",
    re.IGNORECASE,
)
NEGATED = re.compile(
    r"\b(?:no role|not responsible|not waiting|not blocked|not blocking|no longer|nobody|no one|unassigned)\b",
    re.IGNORECASE,
)


def _action_source(
    capture: ProgressCapture,
    action: NextActionDraft,
    evidence: dict[int, ProgressEvidence],
    unfinished: set[int],
) -> tuple[ProgressEvidence, StoredRequirement]:
    source = evidence.get(action.evidence_id)
    if source is None or action.requirement_id not in unfinished:
        raise InvalidAnswer("The action must reference captured unfinished work.")
    if source.kind not in {"update", "review"} or source.requirement_id not in {
        None,
        action.requirement_id,
    }:
        raise InvalidAnswer("The saved report does not belong to this requirement.")
    if any(
        word in (source.review_state or "").casefold()
        for word in ("rejected", "failed", "processing")
    ):
        raise InvalidAnswer("Rejected or failed reports cannot establish next actions.")
    if (
        not 0 <= action.start < action.end <= len(source.text)
        or source.text[action.start : action.end] != action.quote
    ):
        raise InvalidAnswer("An action requires an exact supplied quote.")
    if source.attribution_text is None or action.quote not in source.attribution_text:
        raise InvalidAnswer("The quote is not eligible original report evidence.")
    requirement = next(
        r for r in capture.provider.requirements if r.id == action.requirement_id
    )
    if (
        source.requirement_id is None
        and requirement.name.casefold() not in action.quote.casefold()
    ):
        raise InvalidAnswer(
            "An unbound report must explicitly identify the requirement."
        )
    if not PENDING.search(action.quote) or NEGATED.search(action.quote):
        raise InvalidAnswer(
            "The report does not establish an affirmative pending action."
        )
    return source, requirement


def _action_claim(
    capture: ProgressCapture,
    action: NextActionDraft,
    evidence: dict[int, ProgressEvidence],
    unfinished: set[int],
) -> ClaimDraft:
    source, requirement = _action_source(capture, action, evidence, unfinished)
    if isinstance(action, HandoffDraft):
        sentences = re.split(r"[;\n]|(?<=[.!?])\s+", action.quote)
        valid = any(
            all(
                value and value in sentence
                for value in (action.actor, action.role, action.action)
            )
            for sentence in sentences
        )
        if (
            not valid
            or not PENDING.search(action.action)
            or NEGATED.search(action.action)
        ):
            raise InvalidAnswer(
                "Actor, role and pending action need one affirmative original sentence."
            )
        label = "handoff"
    else:
        label = "next action"
    state = (
        "Saved" if source.review_state in {"approved", "corrected"} else "Unreviewed"
    )
    return ClaimDraft(
        text=f"{state} reported {label} for {requirement.name}: “{action.quote}”",
        progress_citations=[
            ProgressCitationRef(
                evidence_id=source.id,
                quote=action.quote,
                start=action.start,
                end=action.end,
            )
        ],
    )


def _history_conclusions(
    capture: ProgressCapture,
    plan: QuestionPlan,
    draft: ProgressAnswerDraft,
    evidence: dict[int, ProgressEvidence],
    unfinished: set[int],
    header: ProgressEvidence,
) -> list[ClaimDraft]:
    issue = draft.handoff_issue
    issue_ids = list(draft.issue_evidence_ids)
    actions = [*draft.handoffs, *draft.next_actions]
    for action in actions:
        source = evidence.get(action.evidence_id)
        if source is None:
            raise InvalidAnswer("Unknown history evidence.")
        if not _same_provider(source.text, capture.provider.name):
            issue = "multi_provider"
            issue_ids.append(source.id)
        elif source.clipped or source.attribution_text is None:
            issue = issue or "ambiguous"
            issue_ids.append(source.id)
    if issue:
        sources = [
            evidence[key]
            for key in dict.fromkeys(issue_ids)
            if key in evidence and evidence[key].kind in {"update", "review"}
        ]
        if not sources or len(sources) != len(set(issue_ids)):
            raise InvalidAnswer(
                "A clarification must identify supplied report evidence."
            )
        wording = {
            "multi_provider": "The saved report mentions multiple or different providers. Please provide a provider-specific update to clarify responsibility and next actions.",
            "conflicting": "The saved handoff reports conflict. Please ask a Manager to clarify responsibility and next actions in a provider-specific update.",
            "ambiguous": "The supplied report is incomplete or does not establish an unambiguous handoff. Please provide a provider-specific update to clarify responsibility and next actions.",
        }
        return [
            ClaimDraft(
                text=wording[issue],
                progress_citations=[_reference(source) for source in sources],
            )
        ]
    claims = [
        _action_claim(capture, action, evidence, unfinished) for action in actions
    ]
    if plan.responsibility_requested and not draft.handoffs:
        text = "This answer does not establish a responsible person or team from the supplied saved evidence. Please clarify the handoff in a provider-specific update; an update's author does not establish responsibility."
        if capture.history_truncated:
            text += " Older or omitted history may provide more context."
        claims.append(ClaimDraft(text=text, progress_citations=[_reference(header)]))
    return claims


def build_progress_claims(
    capture: ProgressCapture, plan: QuestionPlan, draft: ProgressAnswerDraft
) -> list[ClaimDraft]:
    provider = capture.provider
    if any(r.provider_id != provider.id for r in provider.requirements):
        raise InvalidAnswer("Captured checklist belongs to another provider.")
    evidence = {item.id: item for item in capture.evidence}
    rows = {
        item.requirement_id: item
        for item in capture.evidence
        if item.kind == "requirement"
    }
    header = next((item for item in capture.evidence if item.kind == "provider"), None)
    if (
        header is None
        or len(evidence) != len(capture.evidence)
        or any(r.id not in rows for r in provider.requirements)
    ):
        raise InvalidAnswer("The complete captured checklist evidence is required.")
    monitoring = monitor_provider(
        provider,
        as_of_date=capture.as_of,
        monitoring_rules_version=capture.monitoring_rules_version,
    )
    counts = monitoring.counts
    summary = (
        f"{counts.finished} of {counts.total} requirements finished; {counts.remaining} remaining; "
        f"{counts.overdue} overdue; {counts.needs_review} need review. "
        f"Proposed start: {provider.proposed_start_date or 'Not set'}."
    )
    references = [
        _reference(header),
        *(_reference(rows[r.id]) for r in provider.requirements),
    ]
    claims = [ClaimDraft(text=summary, progress_citations=references)]
    unfinished = {
        item.requirement_id
        for item in monitoring.requirements
        if item.completion != "finished"
    }
    selected = draft.requirement_ids or [
        r.id for r in provider.requirements if r.id in unfinished
    ]
    if len(set(selected)) != len(selected) or not set(selected) <= set(rows):
        raise InvalidAnswer(
            "The answer selected a requirement outside the captured checklist."
        )
    for requirement in provider.requirements:
        if requirement.id not in selected:
            continue
        item = next(
            row
            for row in monitoring.requirements
            if row.requirement_id == requirement.id
        )
        qualification = " Needs review." if item.completion == "needs_review" else ""
        if item.completion == "outstanding" and item.deadline_state == "past":
            qualification = " Overdue."
        claims.append(
            ClaimDraft(
                text=(
                    f"{requirement.name}: {requirement.status}. "
                    f"Expected completion date: {requirement.scheduled_date or 'Not set'}. "
                    f"Deadline: {requirement.deadline or 'Not set'}.{qualification}"
                ),
                progress_citations=[_reference(rows[requirement.id])],
            )
        )
    claims.extend(
        _history_conclusions(capture, plan, draft, evidence, unfinished, header)
    )
    return claims
