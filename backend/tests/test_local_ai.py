"""Deterministic local-inference boundary tests; no runtime or model downloads."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.models.ai import LocalModel
from app.providers.local_ai import GenerationResult, InferenceError, LocalHttpProvider, loopback_url
from app.runtime.model_manager import CapabilityCheck, ModelManager
from app.services.grounding import EvidenceQuote, GroundedClaim, GroundingError, validate_claim
from app.services.retrieval import bm25_scores, lexical_tokens, reciprocal_rank_fusion


@pytest.mark.parametrize("url", [
    "https://example.com", "http://192.168.1.1", "http://169.254.169.254",
    "http://127.0.0.1.evil.com", "file:///tmp/model", "http://user:pass@localhost",
    "http://localhost?token=secret", "http://localhost/#fragment", "http://localhost/admin",
    "http://2130706433", "http://[::ffff:192.168.1.1]", "http://localhost:99999",
])
def test_only_literal_loopback_origins_are_permitted(url):
    with pytest.raises(ValueError):
        loopback_url(url)


@pytest.mark.parametrize("url,expected", [
    ("http://localhost:1234/v1/", "http://127.0.0.1:1234/v1"),
    ("http://[::1]:8080", "http://[::1]:8080"),
    ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
])
def test_local_api_normalization(url, expected):
    assert loopback_url(url) == expected


def model(runtime="ollama"):
    return LocalModel(key="test-key", id="arbitrary-instruct", runtime=runtime,
                      contextLength=4096, compatible=True, capabilities=["chat", "structured"])


@pytest.mark.parametrize("runtime,response", [
    ("ollama", {"model": "wrong", "done": True, "message": {"content": "hello"}}),
    ("ollama", {"model": "arbitrary-instruct", "done": True, "message": None}),
    ("ollama", {"model": "arbitrary-instruct", "done": True, "done_reason": "length"}),
    ("openai_compatible", {"model": "arbitrary-instruct", "choices": None}),
    ("openai_compatible", {"model": "arbitrary-instruct", "choices": [None]}),
    ("openai_compatible", {"model": "arbitrary-instruct", "choices": [{"finish_reason": "stop", "message": []}]}),
])
def test_invalid_runtime_responses_are_safe_failures(monkeypatch, runtime, response):
    provider = LocalHttpProvider(runtime, "http://localhost:1234")
    monkeypatch.setattr(provider, "_request", lambda *args, **kwargs: response)
    with pytest.raises(InferenceError):
        provider.generate(model(runtime), [{"role": "user", "content": "test"}], None, threading.Event(), 1)


def test_context_overflow_never_reaches_runtime(monkeypatch):
    provider = LocalHttpProvider("ollama", "http://localhost:11434")
    monkeypatch.setattr(provider, "_request", lambda *args, **kwargs: pytest.fail("context overflow was sent"))
    with pytest.raises(InferenceError, match="context budget"):
        provider.generate(model(), [{"role": "user", "content": "தமிழ்" * 1000}], None, threading.Event(), 1)


def test_structured_instructions_preserve_a_single_system_message():
    from app.providers.local_ai import structured_messages
    original = [{"role":"system", "content":"Ground every claim."}, {"role":"user", "content":"evidence"}]
    prepared = structured_messages(original, CapabilityCheck.model_json_schema(), model())
    assert [message["role"] for message in prepared] == ["system", "user"]
    assert "Ground every claim." in prepared[0]["content"] and "JSON" in prepared[0]["content"]
    assert original[0]["content"] == "Ground every claim."


def test_discovery_uses_roles_instead_of_names(monkeypatch):
    provider = LocalHttpProvider("openai_compatible", "http://localhost:1234")
    monkeypatch.setattr(provider, "_request", lambda *args, **kwargs: {"models": [
        {"id": "unfamiliar-brand", "type": "llm"},
        {"id": "chat-looking-name", "type": "embedding"},
        {"id": "unknown-task"}, None,
    ]})
    models = provider.discover()
    assert [(m.compatible, m.verifiable) for m in models] == [(False, True), (False, False), (False, True)]


class FakeProvider:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = 0

    def generate(self, selected, messages, schema, cancel, timeout):
        self.calls += 1
        return GenerationResult(next(self.outputs), selected, 0.01)


def test_structured_output_has_one_bounded_correction():
    manager = ModelManager()
    provider = FakeProvider(["invalid", '{"compatible":true}'])
    output, result = manager.generate([], CapabilityCheck, snapshot=(model(), provider))
    assert output.compatible and result.model.id == "arbitrary-instruct"
    assert provider.calls == 2 and manager._pending == 0


def test_invalid_output_releases_queue_and_rejects_coerced_booleans():
    manager = ModelManager()
    provider = FakeProvider(['{"compatible":"true"}', '{"compatible":1}'])
    with pytest.raises(InferenceError, match="after correction"):
        manager.generate([], CapabilityCheck, snapshot=(model(), provider))
    assert manager._pending == 0 and not manager._inference.locked()


def test_cancelled_request_does_not_enter_provider():
    manager = ModelManager()
    provider = FakeProvider([])
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(InferenceError, match="cancelled"):
        manager.generate([], cancel=cancelled, snapshot=(model(), provider))
    assert provider.calls == 0 and manager._pending == 0


def test_queue_is_bounded_and_selection_is_blocked(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "LLM_MAX_PENDING_REQUESTS", 0)
    manager = ModelManager()
    manager._pending = 1
    with pytest.raises(InferenceError, match="queue is full"):
        manager.generate([], snapshot=(model(), FakeProvider([])))
    with pytest.raises(InferenceError, match="switching"):
        manager.select("other")


def claim(text, quote, calculation=None, identity="e1"):
    return GroundedClaim(text=text, sources=[EvidenceQuote(evidenceId=identity, quote=quote)], calculation=calculation)


@pytest.mark.parametrize("text,quote,identity", [
    ("The fee is 600.", "The fee is 500.", "e1"),
    ("The fee is 500.", "The fee is 500.", "invented"),
    ("The fee is 500.", "The fee is 5000.", "e1"),
    ("The fee is waived.", "The fee is not waived.", "e1"),
    ("Budget was approved.", "No budget was approved.", "e1"),
])
def test_claims_reject_invented_facts_references_quotes_and_reversed_polarity(text, quote, identity):
    evidence = {"e1": {"text": "The fee is 500. The fee is not waived. No budget was approved."}}
    with pytest.raises(GroundingError):
        validate_claim(claim(text, quote, identity=identity), evidence)


def test_arithmetic_requires_exact_signed_result():
    from app.services.grounding import Calculation
    evidence = {"e1": {"text": "The balance was 2 and the charge was 5."}}
    calculation = Calculation(operation="difference", operands=["2", "5"], result="-3")
    validate_claim(claim("The balance difference is -3.", evidence["e1"]["text"], calculation), evidence)
    with pytest.raises(GroundingError, match="numerical"):
        validate_claim(claim("The balance difference is 3.", evidence["e1"]["text"], calculation), evidence)


def test_numerical_formatting_equivalence_keeps_exact_value_checks():
    from app.services.grounding import Calculation, canonical_number
    evidence = {"e1":{"text":"The budget is 18000 rupees and the deposit is 12000 rupees."}}
    validate_claim(claim("The budget is 18,000.00 rupees.", evidence["e1"]["text"]), evidence)
    value = Calculation(operation="sum", operands=["18,000.00","12000"], result="30000.00")
    validate_claim(claim("The budget and deposit total is 30,000 rupees.", evidence["e1"]["text"], value), evidence)
    with pytest.raises(GroundingError, match="numerical"):
        validate_claim(claim("The budget is 1800.00 rupees.", evidence["e1"]["text"]), evidence)
    large = "12345678901234567890123456789012345678901234567890"
    assert canonical_number(large+".00") == large


def test_passage_reference_uses_actual_source_text_and_still_checks_claim():
    evidence = {"e1":{"text":"The fee is 500 rupees."}}
    value = GroundedClaim(text="The fee is 500 rupees.", calculation=None,
                          sources=[EvidenceQuote(evidenceId="e1", quote=None)])
    validate_claim(value, evidence)
    assert value.sources[0].quote == evidence["e1"]["text"]
    value.text = "The fee is 600 rupees."
    with pytest.raises(GroundingError, match="numerical"):
        validate_claim(value, evidence)


def test_unicode_retrieval_and_stable_duplicate_safe_fusion():
    assert "கல்வி" in lexical_tokens("கல்வி அறிவிப்பு ID-2026")
    assert bm25_scores("ID-2026", ["ID-2026 exact reference", "unrelated"])[0] > 0
    assert bm25_scores("anything", []) == []
    result = reciprocal_rank_fusion([["a", "a", "b"], ["b", "a"]])
    assert [identity for identity, _ in result] == ["a", "b"]
    assert result[0][1] == result[1][1]


@pytest.mark.parametrize("limit,k", [(0, 60), (10, 0)])
def test_rank_fusion_rejects_unbounded_parameters(limit, k):
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], limit=limit, k=k)


@pytest.fixture
def runtime_server():
    release = threading.Event()
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            paths.append(self.path)
            if self.path == "/stall":
                release.wait(5)
                return
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/must-not-follow")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            try:
                self.wfile.write(b"x" * 1_048_577 if self.path == "/large" else b"not-json")
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield LocalHttpProvider("ollama", f"http://127.0.0.1:{server.server_port}"), paths
    release.set()
    server.shutdown()
    server.server_close()
    worker.join(2)


def test_socket_timeout_releases_worker(runtime_server):
    provider, _ = runtime_server
    started = time.monotonic()
    with pytest.raises(InferenceError, match="timed out"):
        provider._request("/stall", timeout=0.25)
    assert time.monotonic() - started < 2


def test_socket_cancellation_releases_worker(runtime_server):
    provider, _ = runtime_server
    cancel = threading.Event()
    timer = threading.Timer(0.2, cancel.set)
    timer.start()
    started = time.monotonic()
    try:
        with pytest.raises(InferenceError, match="cancelled"):
            provider._request("/stall", timeout=4, cancel=cancel)
        assert time.monotonic() - started < 2
    finally:
        timer.cancel()


@pytest.mark.parametrize("path,match", [("/redirect", "redirect"), ("/large", "size limit"), ("/invalid", "invalid data")])
def test_transport_rejects_redirects_oversize_and_invalid_json(runtime_server, path, match):
    provider, paths = runtime_server
    with pytest.raises(InferenceError, match=match):
        provider._request(path, timeout=2)
    assert paths == [path]


def test_multilingual_chunks_have_overlap_without_losing_words():
    from app.services.chunking import evidence_chunks
    words = [f"கல்வி{i}" for i in range(200)]
    chunks = evidence_chunks(" ".join(words))
    assert all(len(chunk.encode()) <= 800 for chunk in chunks)
    assert set(" ".join(chunks).split()) == set(words)
    assert set(chunks[0].split()) & set(chunks[1].split())


def test_removed_selection_does_not_silently_switch(monkeypatch):
    manager = ModelManager()
    class Catalog:
        def discover(self):
            return [model()]
    monkeypatch.setattr(manager, "_providers", lambda: [Catalog()])
    monkeypatch.setattr(manager, "_saved_selection", lambda: "removed-model-key")
    inventory = manager.inventory(refresh=True)
    assert not inventory.ready and inventory.selectedKey is None
    with pytest.raises(InferenceError, match="unavailable"):
        manager.snapshot()


def test_active_requests_reuse_catalog_instead_of_interrupting_runtime_discovery(monkeypatch):
    manager = ModelManager()
    calls = []
    class Catalog:
        def discover(self):
            calls.append(True)
            return [model()]
    monkeypatch.setattr(manager, "_providers", lambda: [Catalog()])
    monkeypatch.setattr(manager, "_saved_selection", lambda: model().key)
    assert manager.snapshot()[0].id == model().id
    assert manager.snapshot()[0].id == model().id
    manager._pending = 1
    assert manager.inventory(refresh=True).busy
    assert manager.snapshot()[0].id == model().id
    assert len(calls) == 1


@pytest.mark.parametrize("line", ["[00:10 - 00:01] Maya: I will send it.", "[9999:00] Maya: Hello."])
def test_meeting_rejects_invalid_timestamp_ranges(line):
    from app.services.enhanced_meetings import transcript_segments
    with pytest.raises(GroundingError, match="timestamp"):
        transcript_segments(line, 200)


@pytest.mark.parametrize("kind,text,owner,deadline,confirmed", [
    ("decision", "We might approve the budget.", None, None, True),
    ("action", "I will send the report Friday.", "Arun", "Friday", True),
    ("action", "I will send the report Friday.", "Maya", "Monday", True),
    ("summary", "I will send the report Friday.", "Maya", None, True),
])
def test_meeting_rejects_invented_assignments_and_confirmed_proposals(kind, text, owner, deadline, confirmed):
    from app.services.enhanced_meetings import MeetingFinding, _validate_finding
    finding = MeetingFinding(kind=kind, text=text, owner=owner, deadline=deadline, confirmed=confirmed,
                             sources=[EvidenceQuote(evidenceId="T1", quote=text)])
    with pytest.raises(GroundingError):
        _validate_finding(finding, {"T1": {"text": "Maya: " + text}})


def test_personal_commitment_has_verifiable_speaker_and_deadline():
    from app.services.enhanced_meetings import MeetingFinding, _validate_finding
    quote = "I will send the report Friday."
    finding = MeetingFinding(kind="action", text=quote, owner="Maya", deadline="Friday", confirmed=True,
                             sources=[EvidenceQuote(evidenceId="T1", quote=quote)])
    assert not _validate_finding(finding, {"T1": {"text": "[00:10 - 00:20] Maya: " + quote}})


@pytest.mark.parametrize("statement,status", [
    ("We have not approved the renovation.", "pending"),
    ("No budget was approved.", "pending"),
    ("The budget might be approved next week.", "pending"),
    ("The budget was approved.", "agreed"),
    ("We agreed not to accept late applications.", "agreed"),
])
def test_standard_meeting_preserves_approval_qualification(monkeypatch, statement, status):
    from app.config import settings
    from app.services.meeting_service import meeting_service
    monkeypatch.setattr(settings, "LLM_PROVIDER", "extractive")
    draft = meeting_service._generate_draft("Chair: " + statement, "Decision review")
    assert len(draft.decisions) == 1
    assert draft.decisions[0].decision == statement
    assert draft.decisions[0].status == status
    assert ("Decisions finalized" in draft.summary) == (status == "agreed")


def test_timestamp_numbers_cannot_be_used_as_meeting_budget_evidence():
    from app.services.enhanced_meetings import transcript_segments
    segments = transcript_segments("[00:10 - 00:20] Chair: The budget is 15000 rupees.", 300)
    assert segments[0]["timestamp"] == "00:10 - 00:20"
    assert segments[0]["text"] == "Chair: The budget is 15000 rupees."
    value = GroundedClaim(text="The budget is 20 rupees.", calculation=None,
                          sources=[EvidenceQuote(evidenceId=segments[0]["evidenceId"], quote=None)])
    with pytest.raises(GroundingError, match="numerical"):
        validate_claim(value, {segments[0]["evidenceId"]:segments[0]})


def test_enhanced_rag_history_is_scoped_and_fallback_is_explicit(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.runtime.model_manager import model_manager
    from app.services.grounding import GroundedAnswer
    from app.config import settings
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "local")
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    uploaded = client.post("/api/uploads", data={"module": "rag"},
                           files={"files": ("policy.txt", b"The application fee is 500. The deadline is Friday.", "text/plain")}).json()
    ids = [uploaded["files"][0]["id"]]
    collection = client.post("/api/rag/collections", json={"name": "test", "fileIds": ids}).json()
    selected = model()
    monkeypatch.setattr(model_manager, "snapshot", lambda: (selected, None))
    queries = []
    def generate(messages, response_type, **kwargs):
        payload = json.loads(messages[-1]["content"])
        queries.append(payload)
        source = payload["evidence"][0]
        output = GroundedAnswer(insufficientEvidence=False, uncertain=False, claims=[claim(
            "The application fee is 500.", "The application fee is 500.", identity=source["evidenceId"])])
        return output, GenerationResult(output.model_dump_json(), selected, 0.01)
    monkeypatch.setattr(model_manager, "generate", generate)
    url = f"/api/rag/collections/{collection['id']}/questions"
    first_response = client.post(url, json={"question": "What is the application fee?", "processingMode": "enhanced"})
    assert first_response.status_code == 200, first_response.text
    first = first_response.json()
    assert first["processing"]["actualMode"] == "enhanced" and first["citations"][0]["evidenceId"]
    second = client.post(url, json={"question": "What about its deadline?", "processingMode": "enhanced",
                                    "conversationId": first["conversationId"]})
    assert second.status_code == 200
    assert queries[-1]["previousUserQuestions"] == ["What is the application fee?"]
    count = len(queries)
    refused = client.post(url, json={"question":"What is the submarine parking policy?", "processingMode":"enhanced"})
    assert refused.status_code == 200 and not refused.json()["evidenceFound"]
    assert len(queries) == count
    other = client.post("/api/rag/collections", json={"name": "other", "fileIds": ids}).json()
    cross = client.post(f"/api/rag/collections/{other['id']}/questions", json={
        "question": "fee?", "processingMode": "enhanced", "conversationId": first["conversationId"]})
    assert cross.status_code == 404
    def unavailable():
        raise InferenceError("Selected runtime is unavailable.")
    monkeypatch.setattr(model_manager, "snapshot", unavailable)
    fallback = client.post(url, json={"question": "What is the application fee?", "processingMode": "enhanced"}).json()
    assert fallback["processing"]["fallback"] and fallback["processing"]["actualMode"] == "standard"
    assert "unavailable" in fallback["processing"]["fallbackReason"]
    for item in (collection, other):
        client.delete(f"/api/rag/collections/{item['id']}")
    client.delete(f"/api/uploads/{ids[0]}")


def test_enhanced_meeting_persists_verified_findings_and_latest_edits(monkeypatch):
    import io
    import docx
    from fastapi.testclient import TestClient
    from app.main import app
    from app.runtime.model_manager import model_manager
    from app.services.enhanced_meetings import MeetingFindings, MeetingFinding
    selected = model()
    monkeypatch.setattr(model_manager, "snapshot", lambda: (selected, None))
    def generate(messages, response_type, **kwargs):
        batch = json.loads(messages[-1]["content"])["transcript"]
        quotes = [EvidenceQuote(evidenceId=row["evidenceId"], quote=row["text"].split(": ", 1)[1]) for row in batch]
        findings = [MeetingFinding(kind=kind, text=quotes[0].quote, sources=[quotes[0]],
                    owner=None, deadline=None, confirmed=True) for kind in ("summary", "summary", "topic", "decision")]
        findings.append(MeetingFinding(kind="action", text=quotes[1].quote, sources=[quotes[1]],
                        owner="Maya", deadline="Friday", confirmed=True))
        for finding in findings:
            for source in finding.sources:
                source.quote = None
        output = MeetingFindings(findings=findings)
        return output, GenerationResult(output.model_dump_json(), selected, 0.01)
    monkeypatch.setattr(model_manager, "generate", generate)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    response = client.post("/api/meetings/jobs", json={"transcriptFileIds":[], "audioFileIds":[],
        "rawTranscriptText":"[00:00 - 00:10] Chair: We approved the budget of 15000 rupees.\n[00:10 - 00:20] Maya: I will send the budget report Friday.",
        "processingMode":"enhanced", "meetingTitle":"Budget review"})
    assert response.status_code == 200
    job = response.json()
    assert job["status"] == "completed", job
    assert job["processing"]["actualMode"] == "enhanced"
    draft = job["draft"]
    assert draft["summary"].count("approved") == 1
    assert draft["decisions"][0]["status"] == "agreed"
    assert draft["actionItems"][0]["owner"] == "Maya"
    assert draft["actionItems"][0]["sourceEvidence"][0]["timestamp"] == "00:10 - 00:20"
    draft["title"] = "Manually reviewed budget"
    draft["summary"] = "Reviewed and edited summary."
    saved = client.put(f"/api/meetings/jobs/{job['id']}/draft", json={"draft":draft})
    assert saved.status_code == 200, saved.text
    restored = client.get(f"/api/meetings/jobs/{job['id']}").json()
    assert restored["draft"]["summary"] == draft["summary"]
    assert restored["processing"]["model"] == selected.id
    exported = client.get(f"/api/meetings/jobs/{job['id']}/download?format=docx")
    assert exported.status_code == 200
    document = docx.Document(io.BytesIO(exported.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert draft["title"] in text and draft["summary"] in text
    assert "Source Evidence" in text and selected.id in text


def test_failed_meeting_retains_requested_processing_mode():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    response = client.post("/api/meetings/jobs", json={"transcriptFileIds":["missing-file"],
        "audioFileIds":[], "processingMode":"enhanced"})
    assert response.status_code == 200
    job = response.json()
    assert job["status"] == "failed" and job["draft"] is None
    assert job["processing"]["requestedMode"] == "enhanced"
    restored = client.get(f"/api/meetings/jobs/{job['id']}").json()
    assert restored["processing"] == job["processing"]


def test_selected_unknown_model_requires_strict_capability_probe(monkeypatch):
    manager = ModelManager()
    unknown = model().model_copy(update={"compatible":False, "verifiable":True, "capabilities":[]})
    provider = FakeProvider(['{"compatible":true}'])
    provider.discover = lambda: [unknown.model_copy(deep=True)]
    monkeypatch.setattr(manager, "_providers", lambda: [provider])
    monkeypatch.setattr(manager, "_saved_selection", lambda: unknown.key)
    assert not manager.inventory(refresh=True).ready
    assert provider.calls == 0  # Listing does not initialize unknown models.
    assert manager.select(unknown.key).ready
    assert provider.calls == 1
    snapshot = manager.snapshot()
    snapshot[0].capabilities.clear()
    assert manager.snapshot()[0].capabilities == ["chat"]


def test_model_verification_keeps_status_responsive_and_blocks_conflicting_work(monkeypatch):
    manager = ModelManager()
    unknown = model().model_copy(update={"compatible":False, "verifiable":True, "capabilities":[]})
    entered, release = threading.Event(), threading.Event()
    saved = [unknown.key]
    class Provider:
        def discover(self):
            return [unknown]
        def generate(self, selected, *args):
            entered.set()
            assert release.wait(3)
            return GenerationResult('{"compatible":true}', selected, 0.01)
    provider = Provider()
    monkeypatch.setattr(manager, "_providers", lambda:[provider])
    monkeypatch.setattr(manager, "_saved_selection", lambda:saved[0])
    monkeypatch.setattr(manager, "_remember", lambda key:saved.__setitem__(0,key))
    failures = []
    def select():
        try:
            manager.select(unknown.key)
        except Exception as error:
            failures.append(error)
    worker = threading.Thread(target=select)
    worker.start()
    try:
        assert entered.wait(2)
        started = time.monotonic()
        assert manager.inventory().busy
        assert time.monotonic()-started < 0.5
        with pytest.raises(InferenceError, match="verification"):
            manager.generate([], snapshot=(unknown,provider))
        with pytest.raises(InferenceError, match="switching"):
            manager.select(unknown.key)
    finally:
        release.set()
        worker.join(3)
    assert not worker.is_alive() and not failures and not manager._selecting


def test_long_meeting_limits_prevent_unbounded_model_calls(monkeypatch):
    from app.runtime.model_manager import model_manager
    from app.services.enhanced_meetings import generate_meeting
    monkeypatch.setattr(model_manager, "snapshot", lambda: (model(), None))
    monkeypatch.setattr(model_manager, "generate", lambda *args, **kwargs: pytest.fail("unbounded transcript was sent"))
    with pytest.raises(GroundingError, match="bounded"):
        generate_meeting("\n".join("Chair: " + "maintenance " * 80 for _ in range(100)), None)


@pytest.mark.parametrize("scores", [[0.1, 0.9], [float("nan"), 0.9], [0.5]])
def test_optional_reranker_preserves_results_when_scores_are_invalid(monkeypatch, scores):
    import sys
    from types import SimpleNamespace
    from app.config import settings
    from app.providers import reranker
    monkeypatch.setattr(settings, "RERANKER_MODEL", "reviewed-reranker")
    monkeypatch.setattr(settings, "RERANKER_REVISION", "a" * 40)
    # Optional packages are not required by the deterministic base suite.
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=None))
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(CrossEncoder=None))
    class Ranker:
        def predict(self, pairs):
            return scores
    monkeypatch.setattr(reranker, "_MODEL", Ranker())
    monkeypatch.setattr(reranker, "_IDENTITY", (settings.RERANKER_MODEL, settings.RERANKER_REVISION))
    rows = [{"id":"a", "text":"A"}, {"id":"b", "text":"B"}]
    result, warning = reranker.rerank("question", rows)
    if scores == [0.1, 0.9]:
        assert [row["id"] for row in result] == ["b", "a"] and warning is None
    else:
        assert result == rows and warning
