"""Bounded transcript analysis and deterministic merging of verified findings."""

import json
import re
import threading
import time
from typing import Literal

from pydantic import Field

from app.config import settings
from app.models.ai import ProcessingInfo
from app.models.schemas import ActionItem, DiscussionTopic, MeetingDecision, MeetingDraft
from app.providers.local_ai import InferenceError, generation_budget
from app.runtime.model_manager import model_manager
from app.services.grounding import (
    EvidenceQuote, GroundedClaim, GroundingError, StrictOutput, EVIDENCE_INSTRUCTION, normalized, validate_claim,
)


class MeetingFinding(StrictOutput):
    kind: Literal["summary", "topic", "decision", "action"]
    text: str = Field(min_length=3, max_length=800)
    sources: list[EvidenceQuote] = Field(min_length=1, max_length=3)
    owner: str | None
    deadline: str | None
    confirmed: bool


class MeetingFindings(StrictOutput):
    findings: list[MeetingFinding] = Field(max_length=6)


def transcript_segments(transcript: str, max_bytes: int) -> list[dict]:
    segments = []
    for index, line in enumerate(transcript.splitlines()):
        if not line.strip():
            continue
        timestamp = None
        match = re.match(r"^\[(\d{1,4}:\d{2}(?::\d{2})?)(?:\s*-\s*(\d{1,4}:\d{2}(?::\d{2})?))?\]", line)
        if match:
            def seconds(value):
                parts = value.split(":")
                if int(parts[-1]) >= 60 or (len(parts) == 3 and int(parts[-2]) >= 60):
                    raise GroundingError("Transcript timestamp components are invalid.")
                total = 0
                for part in parts:
                    total = total * 60 + int(part)
                return total
            start, end = match[1], match[2] or match[1]
            if seconds(start) > seconds(end) or seconds(end) > settings.MAX_AUDIO_MINUTES * 60:
                raise GroundingError("Transcript timestamp ranges are invalid.")
            timestamp = f"{start} - {end}"
            # Timecodes are source locations, not factual numeric operands.
            # Keep the original transcript in the job; cite the exact dialogue
            # substring and expose the verified time range separately.
            line = line[match.end():].lstrip(": ")
        # Long lines are split on whitespace with explicit stable subsegment IDs.
        chunk = ""
        part = 0
        for word in line.split():
            if len(word.encode()) > max_bytes:
                raise GroundingError("A transcript token exceeds the safe context budget.")
            if chunk and len((chunk + " " + word).encode()) > max_bytes:
                segments.append({"evidenceId": f"T{index + 1}-{part}", "text": chunk, "timestamp": timestamp})
                chunk, part = "", part + 1
            chunk = (chunk + " " + word).strip()
        if chunk:
            segments.append({"evidenceId": f"T{index + 1}-{part}", "text": chunk, "timestamp": timestamp})
    return segments


def _validate_finding(finding: MeetingFinding, evidence: dict[str, dict]):
    validate_claim(GroundedClaim(text=finding.text, sources=finding.sources, calculation=None), evidence)
    quotes = " ".join(source.quote for source in finding.sources)
    proposal = bool(re.search(r"\b(might|could|suggest\w*|propos\w*|perhaps|maybe|consider|tentative|pending)\b", quotes, re.I))
    if finding.kind == "decision" and finding.confirmed and (proposal or not re.search(
        r"\b(approved|agreed|decided|resolved|carried|confirmed)\b", quotes, re.I
    )):
        raise GroundingError("A proposed or unsupported decision was marked confirmed.")
    if finding.kind != "action" and (finding.owner is not None or finding.deadline is not None):
        raise GroundingError("Only action findings may assign owners and deadlines.")
    if finding.owner:
        owner = normalized(finding.owner)
        name = r"(?<!\w)" + re.escape(owner) + r"(?!\w)"
        assignment = name + r"\s+(?:will|shall|must|is responsible for|to)\b|(?:assigned to|owner:)\s*" + name
        direct = any(re.search(assignment, source.quote, re.I) for source in finding.sources)
        speaker = False
        for source in finding.sources:
            line = evidence[source.evidenceId]["text"]
            line = re.sub(r"^\[[^\]]+\]\s*:?\s*", "", line)
            label = re.match(r"^([^:]{1,60}):\s*(.*)", line)
            if label and normalized(label[1]).casefold() == owner.casefold() and re.search(
                r"\b(I will|I'll|I shall|I can)\b", source.quote, re.I
            ):
                speaker = True
        if not direct and not speaker:
            raise GroundingError("An action owner was not explicitly supported by the transcript.")
    if finding.deadline and not re.search(r"(?<!\w)" + re.escape(normalized(finding.deadline)) + r"(?!\w)", normalized(quotes), re.I):
        raise GroundingError("An action deadline was not explicitly present in the cited transcript.")
    return proposal


def generate_meeting(transcript: str, title: str | None, cancel: threading.Event | None = None):
    cancel = cancel or threading.Event()
    snapshot = model_manager.snapshot()
    model = snapshot[0]
    schema = MeetingFindings.model_json_schema()
    instruction = (EVIDENCE_INSTRUCTION +
        " Analyze this transcript segment into summary, topic, decision and action findings. "
        "Use owner=null and deadline=null unless explicitly stated for an action. "
        "Suggestions are not confirmed decisions. Use quote=null to reference the exact transcript segment. "
        "A speaker label is not evidence of an assignment without an explicit personal commitment. "
        "Create separate decision findings for explicit approvals and action findings for explicit commitments; "
        "do not place these only in the summary. "
        "Always include one concise summary. Use no more than four findings per batch; keep texts and quotations brief.")
    _, _, budget = generation_budget(model, [{"role":"system", "content":instruction},
                                             {"role":"user", "content":'{"transcript": []}'}], schema)
    budget -= 160
    if budget < 250:
        raise GroundingError("This model's safe context budget is too small for grounded meeting analysis.")
    segments = transcript_segments(transcript, min(budget // 2, 1200))
    batches: list[list[dict]] = []
    batch, size = [], 0
    for segment in segments:
        cost = len(json.dumps(segment, ensure_ascii=False).encode()) + 2
        if size + cost > budget and batch:
            batches.append(batch)
            batch, size = [], 0
        batch.append(segment)
        size += cost
    if batch:
        batches.append(batch)
    if not batches or len(batches) > 16:
        raise GroundingError("The transcript exceeds bounded enhanced processing; Standard mode retains the full transcript.")
    evidence = {segment["evidenceId"]: segment for segment in segments}
    all_findings = []
    started = time.monotonic()
    for batch in batches:
        if cancel.is_set() or time.monotonic() - started > 600:
            raise InferenceError("Meeting analysis was cancelled or exceeded its total time budget.")
        output, _result = model_manager.generate([
            {"role": "system", "content": instruction},
            {"role": "user", "content": json.dumps({"transcript": batch}, ensure_ascii=False)},
        ], MeetingFindings, cancel=cancel, snapshot=snapshot,
            timeout_seconds=max(0.01, 600 - (time.monotonic() - started)))
        batch_evidence = {segment["evidenceId"]: segment for segment in batch}
        for finding in output.findings:
            proposal = _validate_finding(finding, batch_evidence)
            all_findings.append((finding, proposal))
    summary, topics, decisions, actions, uncertainties, summary_evidence = [], [], [], [], [], []
    seen = set()
    for finding, proposal in all_findings:
        key = (finding.kind, normalized(finding.text).casefold(), finding.owner, finding.deadline)
        if key in seen:
            continue
        seen.add(key)
        refs = [{"evidenceId": source.evidenceId, "quote": source.quote,
                 "timestamp": evidence[source.evidenceId]["timestamp"] or ""} for source in finding.sources]
        if finding.kind == "summary":
            summary.append(finding.text)
            summary_evidence.extend(refs)
        elif finding.kind == "topic":
            topics.append(DiscussionTopic(topic=finding.text, points=[source.quote for source in finding.sources],
                                           timestamp=refs[0]["timestamp"] or None, sourceEvidence=refs))
        elif finding.kind == "decision":
            decisions.append(MeetingDecision(decision=finding.text, status="agreed" if finding.confirmed else "pending",
                evidence="; ".join(source.quote for source in finding.sources), sourceEvidence=refs))
        elif finding.kind == "action":
            uncertain = proposal or not finding.confirmed or finding.owner is None or finding.deadline is None
            actions.append(ActionItem(task=finding.text, owner=finding.owner, dueDate=finding.deadline,
                                      uncertain=uncertain, sourceEvidence=refs))
            if uncertain:
                uncertainties.append("Review the owner, deadline, or proposed status for: " + finding.text)
    if not summary:
        raise GroundingError("No source-grounded meeting summary was produced.")
    draft = MeetingDraft(title=title or "Meeting Record · Draft", summary=" ".join(summary), discussions=topics,
                         decisions=decisions, actionItems=actions, uncertainties=uncertainties,
                         summaryEvidence=summary_evidence)
    processing = ProcessingInfo(requestedMode="enhanced", actualMode="enhanced", provider=model.runtime,
        model=model.id, revision=model.revision,
        warnings=[f"Analyzed {len(batches)} bounded transcript batches and merged verified findings."])
    return draft, processing
