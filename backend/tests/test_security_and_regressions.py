import io
import zipfile
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")


@pytest.mark.parametrize("text", ["पता: 42 गांधी नगर", "முகவரி: 42 காந்தி நகர்", "Address: . 42 Gandhi Nagar"])
def test_address_detection_has_exact_spans_without_name_category(text, monkeypatch):
    from app.config import settings
    from app.services.shield_detector import HybridPIIDetector

    monkeypatch.setattr(settings, "SHIELD_NER_PROVIDER", "none")
    detections, _, _ = HybridPIIDetector().detect(
        [{"text": text, "location": "Paragraph 1"}], categories=["ADDRESS"],
    )
    assert len(detections) == 1
    assert detections[0].category == "ADDRESS"
    assert text[detections[0].start_offset:detections[0].end_offset] == detections[0].raw_value


@pytest.mark.parametrize("pattern, text, expected", [
    (r"(optional)?(ID-\d+)", "ID-123", "ID-123"),
    (r"(\s+ID-\d+\s+)", "prefix  ID-123  suffix", "ID-123"),
])
def test_custom_detection_preserves_trimmed_span_and_optional_group(pattern, text, expected):
    from app.models.schemas import CustomPatternRule
    from app.services.shield_detector import HybridPIIDetector

    detections, _, _ = HybridPIIDetector().detect(
        [{"text": text, "location": "Paragraph 1"}], categories=["CUSTOM_PATTERN"],
        custom_patterns=[CustomPatternRule(name="Identifier", pattern=pattern)],
    )
    assert len(detections) == 1
    assert detections[0].raw_value == expected
    assert text[detections[0].start_offset:detections[0].end_offset] == expected


def test_translation_download_rejects_unsupported_format(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "TRANSLATION_PROVIDER", "local")
    job = client.post("/api/translate/jobs", json={
        "sourceText": "The academic council approved the policy.",
        "sourceLanguage": "English", "targetLanguage": "Tamil",
    }).json()
    response = client.get(f"/api/translate/jobs/{job['id']}/download?format=html")
    assert response.status_code == 400
    assert "Unsupported export format" in response.json()["detail"]


def test_concurrent_translation_edits_preserve_every_segment(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from app.config import settings

    monkeypatch.setattr(settings, "TRANSLATION_PROVIDER", "local")
    created = client.post("/api/translate/jobs", json={
        "sourceText": " ".join(f"This is paragraph number {index}." for index in range(12)),
        "sourceLanguage": "English", "targetLanguage": "Tamil",
    })
    assert created.status_code == 200
    job = created.json()
    assert len(job["segments"]) == 12

    def save(segment):
        return client.put(f"/api/translate/jobs/{job['id']}/segments/{segment['id']}", json={
            "translated": f"Edited {segment['id']}", "reviewFlag": "edited",
        })

    with ThreadPoolExecutor(max_workers=6) as workers:
        responses = list(workers.map(save, job["segments"]))
    assert all(response.status_code == 200 for response in responses)
    persisted = client.get(f"/api/translate/jobs/{job['id']}").json()
    assert all(segment["translated"] == f"Edited {segment['id']}" for segment in persisted["segments"])


def test_custom_pattern_processing_has_a_time_budget():
    from app.models.schemas import CustomPatternRule
    from app.services.shield_detector import HybridPIIDetector

    with pytest.raises(TimeoutError):
        HybridPIIDetector().detect(
            [{"text": "a" * 20000 + "!", "location": "Paragraph 1"}],
            categories=["CUSTOM_PATTERN"],
            custom_patterns=[CustomPatternRule(name="budget", pattern="(a+)+$")],
        )


def test_storage_connection_closes_after_context_exit():
    import sqlite3
    from app.services.storage import storage_service

    with storage_service._get_connection() as connection:
        assert connection.execute("SELECT 1").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")


def test_pdf_verification_fails_when_image_ocr_is_unavailable(tmp_path, monkeypatch):
    import pymupdf
    from PIL import Image
    from app.services.shield_redactor import verify_redacted_file

    image = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(image, format="PNG")
    output = tmp_path / "image.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_image(pymupdf.Rect(20, 20, 120, 120), stream=image.getvalue())
        document.save(output)
    monkeypatch.setattr("app.services.shield_redactor._run_local_ocr_on_pixmap", lambda _: ([], "rapidocr_failed"))
    result = verify_redacted_file(output, [], 0, 0, 0, "pdf", [])
    assert result.passed is False
    assert result.unmappedCount == 1


def test_deleted_rag_collection_cannot_be_queried_or_reopened():
    uploaded = client.post("/api/uploads", data={"module": "rag"}, files={"files": ("policy.txt", b"The filing deadline is December 4, 2026.")})
    assert uploaded.status_code == 200
    created = client.post("/api/rag/collections", json={"name": "Deletion fixture", "fileIds": [uploaded.json()["files"][0]["id"]]})
    assert created.status_code == 200
    collection_id = created.json()["id"]
    assert any(collection["id"] == collection_id for collection in client.get("/api/rag/collections").json())
    endpoint = f"/api/rag/collections/{collection_id}"
    assert client.delete(endpoint).status_code == 200
    assert client.get(endpoint).status_code == 404
    assert client.post(f"{endpoint}/questions", json={"question": "What is the filing deadline?"}).status_code == 404
    assert client.delete(endpoint).status_code == 404


def test_shield_download_lifecycle_and_unknown_findings():
    uploaded = client.post("/api/uploads", data={"module": "shield"}, files={"files": ("memo.txt", b"Email: fixture@example.org")})
    assert uploaded.status_code == 200
    scan = client.post("/api/shield/scan", json={"fileId": uploaded.json()["files"][0]["id"]})
    assert scan.status_code == 200
    endpoint = f"/api/shield/jobs/{scan.json()['id']}"
    assert client.get(f"{endpoint}/verification").status_code == 400
    assert client.get(f"{endpoint}/download?kind=sanitized_txt").status_code == 404
    assert client.get(f"{endpoint}/download").status_code == 400
    assert client.post(f"{endpoint}/redact", json={"selectedFindingIds": ["unknown"]}).status_code == 400
    selected = [finding["id"] for finding in scan.json()["findings"]]
    redacted = client.post(f"{endpoint}/redact", json={"selectedFindingIds": selected})
    assert redacted.status_code == 200
    assert redacted.json()["verification"]["passed"] is True
    output = client.get(f"{endpoint}/download")
    assert output.status_code == 200
    assert b"fixture@example.org" not in output.content
    assert client.delete(endpoint).status_code == 200
    assert client.get(f"{endpoint}/download").status_code == 404
    assert client.delete(endpoint).status_code == 404


def test_whisper_missing_weights_do_not_trigger_download(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from app.providers.audio import WhisperAudioProvider

    def unexpected_load(*args, **kwargs):
        pytest.fail("Whisper should not load or download absent weights")

    monkeypatch.setitem(sys.modules, "whisper", SimpleNamespace(
        available_models=lambda: ["base"], load_model=unexpected_load
    ))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr("app.providers.audio.shutil.which", lambda _: "ffmpeg")
    monkeypatch.setattr("app.providers.audio._WHISPER_MODEL_CACHE", {})
    with pytest.raises(RuntimeError, match="weights are unavailable locally"):
        WhisperAudioProvider("base", "cpu")._ensure_model()


def test_translation_rejects_unpinned_custom_model():
    from app.providers.translation import IndicTrans2Provider

    with pytest.raises(ValueError, match="pinned checkpoint"):
        IndicTrans2Provider._load_bundle("example/unpinned-model")


def test_api_accepts_configured_local_origins_and_hosts():
    assert client.get("/api/health", headers={"Host": "localhost:8000"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "example.invalid"}).status_code == 400
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert client.get("/api/health", headers={"Origin": "https://example.invalid"}).status_code == 403


def test_shield_report_omits_source_filename_and_undetected_context():
    filename = "person@example.org.txt"
    content = b"PAN: ABCDE1234F and contact other@example.org"
    uploaded = client.post("/api/uploads", data={"module": "shield"}, files={"files": (filename, content)})
    assert uploaded.status_code == 200
    assert filename not in uploaded.text
    file_id = uploaded.json()["files"][0]["id"]
    scan = client.post("/api/shield/scan", json={"fileId": file_id, "categories": ["PAN"]})
    assert scan.status_code == 200
    assert len(scan.json()["findings"]) == 1
    report = client.get(f"/api/shield/jobs/{scan.json()['id']}/download?kind=report")
    assert report.status_code == 200
    assert all(value not in report.text for value in (filename, "other@example.org", "ABCDE1234F"))


def test_shield_repeat_export_replaces_only_the_previous_verified_artifacts():
    fixture = "AlphaBravoCharlie – தமிழ்"
    uploaded = client.post(
        "/api/uploads", data={"module": "shield"}, files={"files": ("memo.txt", fixture.encode())}
    )
    assert uploaded.status_code == 200
    scan = client.post("/api/shield/scan", json={"fileId": uploaded.json()["files"][0]["id"]})
    assert scan.status_code == 200
    job = f"/api/shield/jobs/{scan.json()['id']}"
    first = client.post(f"{job}/redact", json={"manualTerms": ["AlphaBravo"]})
    assert first.json()["verification"]["passed"] is True
    initial_output = client.get(f"{job}/download?kind=sanitized_txt")
    assert "Charlie" in initial_output.text

    second = client.post(f"{job}/redact", json={"manualTerms": ["AlphaBravo", "BravoCharlie"]})
    assert second.json()["verification"]["passed"] is True
    updated_output = client.get(f"{job}/download?kind=sanitized_txt")
    assert updated_output.status_code == 200
    assert all(word not in updated_output.text for word in ("Alpha", "Bravo", "Charlie"))
    assert "தமிழ்" in updated_output.text


def test_health_reports_all_five_modules_and_capabilities():
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert set(data["modules"]) == {"change", "rag", "shield", "translate", "meeting"}
    assert "capabilities" in data
    assert data["capabilities"]["pymupdfRedaction"] is True
    assert data["capabilities"]["presidioNer"] is True
    assert data["capabilities"]["localOcr"] is True
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"


def test_security_docx_zip_bomb_and_invalid_archive_rejected():
    # 1. Valid ZIP missing word/document.xml
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("random.txt", "not a docx")
    res = client.post(
        "/api/uploads",
        data={"module": "change"},
        files={"files": ("fake.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert res.status_code == 400
    assert "word/document.xml" in res.json()["detail"].lower()

    # 2. High compression ratio ZIP bomb simulation (>120x ratio)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "A" * (1024 * 1024))  # 1MB of 'A' compresses to ~1-2KB
    res_bomb = client.post(
        "/api/uploads",
        data={"module": "rag"},
        files={"files": ("bomb.docx", bomb_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert res_bomb.status_code == 400
    assert "compression" in res_bomb.json()["detail"].lower()


def test_security_cross_module_file_isolation():
    up = client.post(
        "/api/uploads",
        data={"module": "shield"},
        files={"files": ("private.txt", b"Secret Aadhaar data", "text/plain")},
    )
    assert up.status_code == 200
    shield_file_id = up.json()["files"][0]["id"]

    # Attempting to use a 'shield' file in RAG must be rejected with 403
    rag_res = client.post(
        "/api/rag/collections",
        json={"name": "Cross Module Attempt", "fileIds": [shield_file_id]},
    )
    assert rag_res.status_code == 403

    # Attempting to use a 'shield' file in Translate must be rejected with 403
    tr_res = client.post(
        "/api/translate/jobs",
        json={"fileIds": [shield_file_id], "sourceLanguage": "English", "targetLanguage": "Tamil"},
    )
    assert tr_res.status_code == 403

    # Attempting to use a 'shield' file in ChangeLens must be rejected with 403
    chg_res = client.post(
        "/api/change/compare",
        json={"originalFileId": shield_file_id, "revisedFileId": shield_file_id},
    )
    assert chg_res.status_code == 403


def test_rag_long_paragraph_chunking_and_clean_answer():
    # Single paragraph > 1200 characters without newlines
    long_para = (
        "Institutional Governance Policy Overview. "
        + " ".join(f"Clause {i} specifies compliance requirements for annual administrative audits." for i in range(1, 20))
        + " The scholarship committee deadline for applications is 28 February 2027."
    ).encode("utf-8")

    up = client.post("/api/uploads", data={"module": "rag"}, files={"files": ("long_policy.txt", long_para, "text/plain")})
    assert up.status_code == 200
    fid = up.json()["files"][0]["id"]

    col = client.post("/api/rag/collections", json={"name": "Long Policy", "fileIds": [fid]})
    assert col.status_code == 200
    assert col.json()["chunkCount"] >= 2  # Properly split even without newlines

    q = client.post(
        f"/api/rag/collections/{col.json()['id']}/questions",
        json={"question": "When is the scholarship committee deadline for applications?"},
    )
    assert q.status_code == 200
    ans = q.json()
    assert ans["evidenceFound"] is True
    assert "28 February 2027" in ans["answer"]
    # Ensure internal prompt markers like [long_policy.txt | Page N/A]: do not leak into answer prose
    assert "[long_policy.txt" not in ans["answer"]


def test_translation_echoed_source_not_marked_high_confidence(monkeypatch):
    from app.providers.translation import TranslationProvider

    class EchoProvider(TranslationProvider):
        def translate_segments(self, segments, source_lang, target_lang):
            return list(segments)

    monkeypatch.setattr("app.services.translation_service.get_translation_provider", lambda: EchoProvider())
    res = client.post(
        "/api/translate/jobs",
        json={"sourceText": "The academic council approved the budget.", "sourceLanguage": "English", "targetLanguage": "Tamil"},
    )
    assert res.status_code == 200
    seg = res.json()["segments"][0]
    assert seg["confidence"] == 0.0  # Echoed source text must never get fake high confidence


def test_meeting_abbreviation_aware_sentence_splitting():
    transcript = (
        "Dr. Sharma: I will submit the revised lab safety schedule by 15 December 2026.\n"
        "Prof. Iyer: We agreed to approve the procurement proposal."
    )
    res = client.post(
        "/api/meetings/jobs",
        json={"rawTranscriptText": transcript, "meetingTitle": "Safety Review"},
    )
    assert res.status_code == 200
    actions = res.json()["draft"]["actionItems"]
    assert len(actions) == 1
    assert actions[0]["owner"] == "Dr. Sharma"
    assert actions[0]["dueDate"] == "15 December 2026"
    assert actions[0]["uncertain"] is False
