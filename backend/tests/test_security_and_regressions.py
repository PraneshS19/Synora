import io
import zipfile
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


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
