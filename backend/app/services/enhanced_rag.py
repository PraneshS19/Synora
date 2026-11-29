"""Collection-scoped hybrid retrieval, local synthesis, and evidence validation."""

import json
import re
import threading
import uuid

from fastapi import HTTPException
import numpy as np

from app.models.ai import ProcessingInfo
from app.models.schemas import Citation, QuestionResponse
from app.providers.local_ai import InferenceError, generation_budget
from app.providers.reranker import rerank
from app.runtime.model_manager import model_manager
from app.services.grounding import GroundedAnswer, GroundingError, GROUNDING_INSTRUCTION, validate_claim, question_has_support
from app.services.retrieval import bm25_scores, reciprocal_rank_fusion


class UnsupportedQuestion(GroundingError):
    pass


def conversation_state(storage, collection_id: str, conversation_id: str | None):
    with storage._get_connection() as conn:
        if conversation_id:
            row = conn.execute("SELECT * FROM rag_conversations WHERE id=? AND collection_id=?",
                               (conversation_id, collection_id)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Conversation not found in this collection.")
            return conversation_id, json.loads(row["questions_json"]), row["version"]
        conversation_id = str(uuid.uuid4())
        conn.execute("INSERT INTO rag_conversations(id,collection_id,questions_json) VALUES (?,?,?)",
                     (conversation_id, collection_id, "[]"))
        return conversation_id, [], 0


def save_turn(storage, collection_id: str, conversation_id: str, questions: list[str], version: int):
    with storage._get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        changed = conn.execute("UPDATE rag_conversations SET questions_json=?, version=version+1 "
                               "WHERE id=? AND collection_id=? AND version=?",
                               (json.dumps(questions[-6:]), conversation_id, collection_id, version)).rowcount
        if changed != 1:
            raise HTTPException(status_code=409, detail="The conversation changed. Retry in the current conversation.")


def hybrid_candidates(query: str, rows: list[dict], provider, retrieval_mode: str = "hybrid") -> list[dict]:
    if len(rows) > 20000:
        raise HTTPException(status_code=400, detail="Split this collection into smaller indexes before enhanced retrieval.")
    if not rows:
        return []
    query_vector = np.asarray(provider.embed_query(query), dtype=float)
    vectors = [np.asarray(json.loads(row["embedding_json"]), dtype=float) for row in rows]
    if query_vector.shape != (provider.dimension,) or not np.isfinite(query_vector).all() or any(
        vector.shape != query_vector.shape or not np.isfinite(vector).all() for vector in vectors
    ):
        raise HTTPException(status_code=409, detail="Embedding dimensions or values are invalid; rebuild the index.")
    dense = [float(np.dot(query_vector, vector)) for vector in vectors]
    sparse = bm25_scores(query, [row["text"] for row in rows])
    # Scores filter clearly unrelated dense hits before rank fusion; RRF scores
    # are ranking values, never presented as calibrated confidence.
    threshold = 0.45 if provider.provider_name == "sentence_transformers" else 0.08
    dense_rank = sorted((i for i, score in enumerate(dense) if score >= threshold),
                        key=lambda i: (-dense[i], rows[i]["id"]))[:20]
    sparse_rank = sorted((i for i, score in enumerate(sparse) if score > 0),
                         key=lambda i: (-sparse[i], rows[i]["id"]))[:20]
    rankings = [[rows[i]["id"] for i in dense_rank]]
    if retrieval_mode == "hybrid":
        rankings.append([rows[i]["id"] for i in sparse_rank])
    by_id = {row["id"]: row for row in rows}
    return [by_id[key] for key, _ in reciprocal_rank_fusion(rankings, limit=8)]


def answer_enhanced(service, collection_id: str, question: str, conversation_id: str | None,
                    retrieval_mode: str, cancel: threading.Event | None) -> QuestionResponse:
    cancel = cancel or threading.Event()
    _collection, rows, provider = service.retrieval_inputs(collection_id, max_rows=20001)
    conversation_id, history, version = conversation_state(service.storage, collection_id, conversation_id)
    query = question
    if history and re.search(r"\b(it|its|that|those|they|their|them|and|what about)\b|அதன்|उसका|इसके", question, re.I):
        query = history[-1] + " " + question
    candidates = hybrid_candidates(query, rows, provider, retrieval_mode)
    candidates, reranker_warning = rerank(query, candidates)
    warning_list = [reranker_warning] if reranker_warning else []
    try:
        if not candidates or not question_has_support(query, [row["text"] for row in candidates]):
            raise UnsupportedQuestion("No evidence matching the question was retrieved; generation was not attempted.")
        snapshot = model_manager.snapshot()
        model = snapshot[0]
        schema = GroundedAnswer.model_json_schema()
        # Include whole passages only, with exact location metadata. Never trim
        # away system instructions or silently truncate a source quotation.
        skeleton = json.dumps({"question": question, "previousUserQuestions": history[-2:], "evidence": []}, ensure_ascii=False)
        _, _, budget = generation_budget(model, [{"role":"system", "content":GROUNDING_INSTRUCTION},
                                                 {"role":"user", "content":skeleton}], schema)
        budget -= 160  # Reserve the bounded schema-correction instruction.
        supplied = []
        supplied_rows = {}
        for row in candidates:
            alias = f"E{len(supplied) + 1}"
            item = {"evidenceId": alias, "document": row["original_name"], "page": row["page_number"],
                    "section": row["section_title"], "text": row["text"]}
            cost = len(json.dumps(item, ensure_ascii=False).encode()) + 2
            if cost <= budget:
                supplied.append(item)
                supplied_rows[alias] = row
                budget -= cost
        if not supplied:
            raise GroundingError("No complete evidence passage fits this model's safe context budget.")
        payload = json.dumps({"question": question, "previousUserQuestions": history[-2:], "evidence": supplied}, ensure_ascii=False)
        output, _result = model_manager.generate([
            {"role": "system", "content": GROUNDING_INSTRUCTION}, {"role": "user", "content": payload},
        ], GroundedAnswer, cancel=cancel, snapshot=snapshot)
        evidence = {item["evidenceId"]: item for item in supplied}
        if output.insufficientEvidence:
            if output.claims:
                raise GroundingError("The response contradicted its insufficient-evidence status.")
            response = QuestionResponse(answer="No sufficient evidence was found in the private collection to answer this question.",
                                        citations=[], evidenceFound=False)
        else:
            if not output.claims:
                raise GroundingError("The model returned no verifiable claims.")
            citations: list[Citation] = []
            answer = []
            by_id = supplied_rows
            citation_numbers = {}
            for claim in output.claims:
                validate_claim(claim, evidence)
                references = []
                for source in claim.sources:
                    key = (source.evidenceId, source.quote)
                    if key not in citation_numbers:
                        row = by_id[source.evidenceId]
                        citations.append(Citation(fileId=row["file_id"], name=row["original_name"],
                            page=row["page_number"], section=row["section_title"], excerpt=source.quote,
                            evidenceId=row["id"]))
                        citation_numbers[key] = len(citations)
                    references.append(f"[{citation_numbers[key]}]")
                answer.append(claim.text + " " + "".join(references))
            response = QuestionResponse(answer="\n\n".join(answer), citations=citations, evidenceFound=True)
        response.processing = ProcessingInfo(requestedMode="enhanced", actualMode="enhanced", provider=model.runtime,
            model=model.id, revision=model.revision, warnings=warning_list +
            (["Some retrieved passages did not fit the evidence context."] if len(supplied) < len(candidates) else []))
        response.providerUsed = model.runtime
        if output.uncertain:
            response.uncertainties = ["The model indicated uncertainty. Review the cited source material."]
    except UnsupportedQuestion as exc:
        response = QuestionResponse(answer="No sufficient evidence was found in the private collection to answer this question.",
                                    citations=[], evidenceFound=False,
                                    processing=ProcessingInfo(requestedMode="enhanced", fallback=True, fallbackReason=str(exc)))
    except (InferenceError, GroundingError) as exc:
        if cancel.is_set():
            raise HTTPException(status_code=499, detail="Generation cancelled.") from exc
        response = service.answer_question(collection_id, query)
        response.processing = ProcessingInfo(requestedMode="enhanced", actualMode="standard", fallback=True,
            fallbackReason=str(exc), warnings=warning_list)
    if cancel.is_set():
        raise HTTPException(status_code=499, detail="Generation cancelled.")
    save_turn(service.storage, collection_id, conversation_id, history + [question], version)
    response.conversationId = conversation_id
    return response
