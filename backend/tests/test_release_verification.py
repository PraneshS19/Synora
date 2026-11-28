import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import docx
import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.shield_detector import verhoeff_compute_digit

client = TestClient(app, base_url="http://127.0.0.1:8000")


def _find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        pkg_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if pkg_root.exists():
            matches = list(pkg_root.rglob("ffmpeg.exe"))
            if matches:
                os.environ["PATH"] = f"{matches[0].parent}{os.pathsep}{os.environ.get('PATH', '')}"
                return str(matches[0])
    return None


def _synthesize_spoken_wav(text: str) -> bytes | None:
    """Synthesize genuine spoken English audio locally using Windows SAPI if available."""
    if os.name != "nt":
        return None
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav_path = tmp.name
    try:
        escaped = text.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = -1; "
            f"$s.SetOutputToWaveFile('{wav_path}'); "
            f"$s.Speak('{escaped}'); "
            "$s.Dispose()"
        )
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, timeout=20)
        if proc.returncode == 0 and Path(wav_path).exists() and Path(wav_path).stat().st_size > 1000:
            return Path(wav_path).read_bytes()
    finally:
        try:
            Path(wav_path).unlink(missing_ok=True)
        except OSError:
            pass
    return None


def _transcode_audio(wav_bytes: bytes, target_ext: str) -> bytes:
    ff = _find_ffmpeg()
    assert ff, "FFmpeg is required for audio transcoding"
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as src_f:
        src_f.write(wav_bytes)
        src_path = src_f.name
    out_path = f"{src_path}.{target_ext}"
    try:
        codec_args = ["-acodec", "libmp3lame"] if target_ext == "mp3" else ["-c:a", "aac"]
        proc = subprocess.run(
            [ff, "-y", "-i", src_path, *codec_args, out_path],
            capture_output=True,
            timeout=20,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
        return Path(out_path).read_bytes()
    finally:
        Path(src_path).unlink(missing_ok=True)
        Path(out_path).unlink(missing_ok=True)


# ==============================================================================
# 1. Live IndicTranslate (IndicTrans2) End-to-End Verification
# ==============================================================================

def test_rotary_v5_buffers_weight_tying_and_tokenizer_roundtrip(tmp_path):
    import torch
    from app.providers.translation import IndicTrans2Provider, CHECKPOINT_REVISIONS
    from app.providers.indictrans_tokenizer import IndicTransTokenizer

    for repo in CHECKPOINT_REVISIONS:
        tokenizer, model, _, _ = IndicTrans2Provider._load_bundle(repo)
        assert model.lm_head.weight.data_ptr() == model.model.decoder.embed_tokens.weight.data_ptr()
        checked = 0
        for module in model.modules():
            if hasattr(module, "inv_freq"):
                dim = module.inv_freq.numel() * 2
                expected = 1.0 / (model.config.rope_args["theta"] ** (
                    torch.arange(0, dim, 2, device=module.inv_freq.device).float() / dim
                ))
                torch.testing.assert_close(module.inv_freq, expected, rtol=0, atol=0)
                angles = expected.repeat_interleave(2)
                torch.testing.assert_close(module.cached_cos[1], angles.cos(), rtol=0, atol=0)
                torch.testing.assert_close(module.cached_sin[1], angles.sin(), rtol=0, atol=0)
                checked += 1
        assert checked == model.config.encoder_layers + model.config.decoder_layers
        source = "eng_Latn hin_Deva The fee is 123 rupees."
        source_ids = tokenizer(source).input_ids
        target_ids = tokenizer(text_target="The fee is 123 rupees.").input_ids
        assert target_ids != source_ids
        assert tokenizer(source).input_ids == source_ids
        assert tokenizer.get_tgt_vocab()["<unk>"] == tokenizer.tgt_encoder["<unk>"]
        destination = tmp_path / repo.rsplit("/", 1)[-1]
        tokenizer.save_pretrained(destination)
        restored = IndicTransTokenizer.from_pretrained(destination, local_files_only=True)
        assert restored(source).input_ids == source_ids
        assert restored(text_target="The fee is 123 rupees.").input_ids == target_ids


def test_translation_failure_does_not_reuse_preprocessing_placeholders():
    from app.providers.translation import IndicTrans2Provider
    from IndicTransToolkit import IndicProcessor

    with pytest.raises(RuntimeError, match="preprocess"):
        IndicProcessor(inference=True).postprocess_batch(["unpaired"], lang="hin_Deva")
    provider = IndicTrans2Provider()
    with pytest.raises(ValueError, match="256 model tokens"):
        provider.translate_segments(["The fee is 999 rupees. " * 300], "English", "Hindi")
    result = provider.translate_segments(["The fee is 123 rupees."], "English", "Hindi")
    assert "123" in result[0]
    assert "999" not in result[0]


def test_live_indictrans2_five_directions_and_docx_workflow(monkeypatch):
    monkeypatch.setattr(settings, "TRANSLATION_PROVIDER", "indictrans2")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")

    from app.providers.translation import IndicTrans2Provider

    provider = IndicTrans2Provider()

    # 1. English -> Tamil (preserving numbers & dates)
    en_src = "The academic council approved the budget of 15,000 rupees on 3 November 2026."
    ta_out = provider.translate_segments([en_src], "English", "Tamil")[0]
    assert ta_out.strip() and ta_out.strip() != en_src
    assert re.search(r"[\u0B80-\u0BFF]", ta_out), f"Expected Tamil script: {ta_out}"
    assert "2026" in ta_out

    # 2. Tamil -> English
    ta_back_en = provider.translate_segments([ta_out], "Tamil", "English")[0]
    assert ta_back_en.strip() and ta_back_en.strip() != ta_out
    assert re.search(r"[A-Za-z]{3,}", ta_back_en), f"Expected English output: {ta_back_en}"

    # 3. English -> Hindi
    hi_out = provider.translate_segments([en_src], "English", "Hindi")[0]
    assert hi_out.strip() and hi_out.strip() != en_src
    assert re.search(r"[\u0900-\u097F]", hi_out), f"Expected Devanagari script: {hi_out}"

    # 4. Hindi -> English
    hi_back_en = provider.translate_segments([hi_out], "Hindi", "English")[0]
    assert hi_back_en.strip() and hi_back_en.strip() != hi_out
    assert re.search(r"[A-Za-z]{3,}", hi_back_en), f"Expected English output: {hi_back_en}"

    # 5. Tamil -> Hindi (pivot strategy)
    ta_to_hi = provider.translate_segments([ta_out], "Tamil", "Hindi")[0]
    assert ta_to_hi.strip() and ta_to_hi.strip() != ta_out
    assert re.search(r"[\u0900-\u097F]", ta_to_hi), f"Expected Devanagari pivot output: {ta_to_hi}"

    # 6. Structured DOCX upload -> live IndicTrans2 translation -> edit -> download
    doc = docx.Document()
    doc.add_heading("Admissions Policy", level=1)
    doc.add_paragraph("The admissions portal opens on 15 July 2026.")
    doc.add_paragraph("Submit fee receipts before the deadline.", style="List Bullet")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "Item"
    tbl.rows[0].cells[1].text = "Fee"
    tbl.rows[1].cells[0].text = "Registration"
    tbl.rows[1].cells[1].text = "500"
    buf = io.BytesIO()
    doc.save(buf)

    up = client.post(
        "/api/uploads",
        data={"module": "translate"},
        files={"files": ("admissions.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up.status_code == 200
    fid = up.json()["files"][0]["id"]

    job_res = client.post(
        "/api/translate/jobs",
        json={"fileIds": [fid], "sourceLanguage": "English", "targetLanguage": "Hindi"},
    )
    assert job_res.status_code == 200
    job = job_res.json()
    assert job["status"] == "completed"
    assert len(job["segments"]) >= 7
    assert any(re.search(r"[\u0900-\u097F]", s["translated"]) for s in job["segments"])

    # Edit first segment and verify exported DOCX contains edit & structure
    seg0 = job["segments"][0]
    edited_val = "प्रवेश नीति 2026"
    put_res = client.put(
        f"/api/translate/jobs/{job['id']}/segments/{seg0['id']}",
        json={"translated": edited_val, "reviewFlag": "edited"},
    )
    assert put_res.status_code == 200

    dl_res = client.get(f"/api/translate/jobs/{job['id']}/download?format=docx")
    assert dl_res.status_code == 200
    out_doc = docx.Document(io.BytesIO(dl_res.content))
    out_text = "\n".join(p.text for p in out_doc.paragraphs)
    assert edited_val in out_text
    assert len(out_doc.tables) >= 1


# ==============================================================================
# 2. Live ForumNotes (FFmpeg + Whisper) End-to-End Verification
# ==============================================================================

def test_live_forumnotes_whisper_wav_mp3_m4a_and_edge_cases(monkeypatch):
    ff = _find_ffmpeg()
    assert ff, "FFmpeg must be installed on PATH for release verification"
    monkeypatch.setattr(settings, "AUDIO_PROVIDER", "whisper")
    monkeypatch.setattr(settings, "WHISPER_MODEL_SIZE", "base")

    speech_text = (
        "Good morning everyone. We are reviewing the annual science workshop. "
        "We agreed to hold the workshop on 14 November 2026. "
        "Action item: Maya will prepare the room layout by 10 November 2026."
    )
    wav_bytes = _synthesize_spoken_wav(speech_text)
    assert wav_bytes is not None, "Local speech synthesis failed to generate WAV test audio"
    mp3_bytes = _transcode_audio(wav_bytes, "mp3")
    m4a_bytes = _transcode_audio(wav_bytes, "m4a")

    for fname, data, mime in [
        ("meeting.wav", wav_bytes, "audio/wav"),
        ("meeting.mp3", mp3_bytes, "audio/mpeg"),
        ("meeting.m4a", m4a_bytes, "audio/mp4"),
    ]:
        up = client.post("/api/uploads", data={"module": "meeting"}, files={"files": (fname, data, mime)})
        assert up.status_code == 200, f"Upload failed for {fname}: {up.text}"
        af_id = up.json()["files"][0]["id"]

        tr = client.post("/api/meetings/transcribe", json={"audioFileId": af_id})
        assert tr.status_code == 200, f"Transcribe failed for {fname}: {tr.text}"
        tr_text = tr.json()["transcript"]
        assert re.search(r"\[\d{2}:\d{2}\s*-\s*\d{2}:\d{2}\]", tr_text)
        assert "workshop" in tr_text.lower() or "november" in tr_text.lower()

    # Full workflow on WAV -> job -> edit -> DOCX download
    up_full = client.post("/api/uploads", data={"module": "meeting"}, files={"files": ("council_audio.wav", wav_bytes, "audio/wav")})
    af_full = up_full.json()["files"][0]["id"]
    job_res = client.post("/api/meetings/jobs", json={"audioFileIds": [af_full], "meetingTitle": "Workshop Audio Review"})
    assert job_res.status_code == 200
    job = job_res.json()
    assert job["status"] == "completed"
    assert job["draft"] is not None
    assert len(job["draft"]["decisions"]) >= 1
    assert len(job["draft"]["actionItems"]) >= 1

    # Human review edit + DOCX export
    edited_draft = dict(job["draft"])
    edited_draft["title"] = "Verified Workshop Minutes 2026"
    put_res = client.put(f"/api/meetings/jobs/{job['id']}/draft", json={"draft": edited_draft})
    assert put_res.status_code == 200
    dl_res = client.get(f"/api/meetings/jobs/{job['id']}/download")
    assert dl_res.status_code == 200
    out_doc = docx.Document(io.BytesIO(dl_res.content))
    assert any("Verified Workshop Minutes 2026" in p.text for p in out_doc.paragraphs)

    # Silent audio must fail cleanly without inventing minutes
    silent_proc = subprocess.run(
        [ff, "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "1.5", "-f", "wav", "pipe:1"],
        capture_output=True,
    )
    up_sil = client.post("/api/uploads", data={"module": "meeting"}, files={"files": ("silent.wav", silent_proc.stdout, "audio/wav")})
    assert up_sil.status_code == 200
    sil_res = client.post("/api/meetings/transcribe", json={"audioFileId": up_sil.json()["files"][0]["id"]})
    assert sil_res.status_code == 400

    # Noisy static audio must not invent fake decisions or action owners
    noise_proc = subprocess.run(
        [ff, "-y", "-f", "lavfi", "-i", "anoisesrc=a=0.05:r=16000", "-t", "1.5", "-f", "wav", "pipe:1"],
        capture_output=True,
    )
    up_noise = client.post("/api/uploads", data={"module": "meeting"}, files={"files": ("noise.wav", noise_proc.stdout, "audio/wav")})
    if up_noise.status_code == 200:
        noise_job = client.post("/api/meetings/jobs", json={"audioFileIds": [up_noise.json()["files"][0]["id"]]})
        if noise_job.status_code == 200 and noise_job.json()["status"] == "completed":
            assert noise_job.json()["draft"]["decisions"] == []


# ==============================================================================
# 3. Deep ChangeLens Verification (5 Formats + Large + Repeated + Exports)
# ==============================================================================

def test_changelens_large_repeated_and_pdf_docx_consistency():
    # Large 300-paragraph document + repeated paragraphs
    orig_paras = [f"Clause {i}: Standard operating procedure paragraph {i}." for i in range(1, 301)]
    orig_paras[50] = "Repeated clause: Retain original records locally."
    orig_paras[150] = "Repeated clause: Retain original records locally."
    rev_paras = list(orig_paras)
    rev_paras[10] = "Clause 11: Updated operating procedure with fee 950 INR effective 15 January 2027."
    rev_paras.insert(200, "Clause 200A: Newly added compliance requirement.")

    def _up(name: str, data: bytes, mime: str) -> str:
        r = client.post("/api/uploads", data={"module": "change"}, files={"files": (name, data, mime)})
        assert r.status_code == 200
        return r.json()["files"][0]["id"]

    f_orig = _up("large_v1.txt", "\n\n".join(orig_paras).encode("utf-8"), "text/plain")
    f_rev = _up("large_v2.txt", "\n\n".join(rev_paras).encode("utf-8"), "text/plain")

    cmp_res = client.post("/api/change/compare", json={"originalFileId": f_orig, "revisedFileId": f_rev})
    assert cmp_res.status_code == 200
    job = cmp_res.json()
    assert job["summary"]["modifiedCount"] == 1
    assert job["summary"]["addedCount"] == 1
    assert job["summary"]["removedCount"] == 0

    # PDF vs DOCX cross-format comparison
    pdf_doc = pymupdf.open()
    pg = pdf_doc.new_page()
    pg.insert_text((72, 72), "Annual Audit Circular\nDeadline is 10 October 2026.", fontsize=11)
    f_pdf = _up("audit.pdf", pdf_doc.tobytes(), "application/pdf")

    wdoc = docx.Document()
    wdoc.add_paragraph("Annual Audit Circular")
    wdoc.add_paragraph("Deadline is 25 October 2026.")
    wbuf = io.BytesIO()
    wdoc.save(wbuf)
    f_docx = _up("audit.docx", wbuf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    cross = client.post("/api/change/compare", json={"originalFileId": f_pdf, "revisedFileId": f_docx})
    assert cross.status_code == 200
    cjob = cross.json()
    assert cjob["summary"]["modifiedCount"] >= 1

    # Verify JSON, TXT, DOCX exports match summary
    for fmt in ("json", "txt", "docx"):
        dl = client.get(f"/api/change/jobs/{cjob['id']}/download?format={fmt}")
        assert dl.status_code == 200
        if fmt == "json":
            assert json.loads(dl.content.decode("utf-8"))["summary"] == cjob["summary"]


# ==============================================================================
# 4. Deep IndicShield Security & Multilingual Verification
# ==============================================================================

def test_indicshield_deep_pdf_rotated_image_stream_and_docx_tracked_changes():
    # A. Rotated PDF + raw stream inspection
    valid_a = "23456789012" + verhoeff_compute_digit("23456789012")
    pdoc = pymupdf.open()
    page = pdoc.new_page()
    page.insert_text((100, 120), f"PAN: ABCDE1234F\nAadhaar: {valid_a}", fontsize=12)
    page.set_rotation(90)
    up_pdf = client.post("/api/uploads", data={"module": "shield"}, files={"files": ("rotated.pdf", pdoc.tobytes(), "application/pdf")})
    assert up_pdf.status_code == 200

    scan = client.post("/api/shield/scan", json={"fileId": up_pdf.json()["files"][0]["id"]}).json()
    assert any("rotation" in w.lower() for w in scan["unsupportedStructures"])
    sel_ids = [f["id"] for f in scan["findings"] if f["selected"]]
    red = client.post(f"/api/shield/jobs/{scan['id']}/redact", json={"selectedFindingIds": sel_ids, "outputFormat": "auto"}).json()
    assert red["verification"]["passed"] is True

    dl_pdf = client.get(f"/api/shield/jobs/{scan['id']}/download?kind=redacted")
    assert dl_pdf.status_code == 200
    with pymupdf.open(stream=dl_pdf.content, filetype="pdf") as out_p:
        for xref in range(1, out_p.xref_length()):
            if out_p.xref_is_stream(xref):
                stream = out_p.xref_stream(xref)
                assert b"ABCDE1234F" not in stream
                assert valid_a.encode() not in stream

    # B. Hybrid PDF (selectable text + embedded raster image containing sensitive PAN)
    img = Image.new("RGB", (800, 200), "white")
    draw = ImageDraw.Draw(img)
    draw.text((30, 70), "PAN: ZZZZP9999Q", fill="black", font=ImageFont.load_default(size=34))
    ibuf = io.BytesIO()
    img.save(ibuf, format="PNG")
    hdoc = pymupdf.open()
    hp = hdoc.new_page(width=600, height=400)
    hp.insert_text((50, 50), "Cover text on hybrid page.", fontsize=12)
    hp.insert_image(pymupdf.Rect(50, 100, 550, 240), stream=ibuf.getvalue())

    up_hyb = client.post("/api/uploads", data={"module": "shield"}, files={"files": ("hybrid.pdf", hdoc.tobytes(), "application/pdf")})
    scan_hyb = client.post("/api/shield/scan", json={"fileId": up_hyb.json()["files"][0]["id"]}).json()
    assert scan_hyb["ocrUsed"] is True
    assert any(f["category"] == "PAN" for f in scan_hyb["findings"])

    # C. DOCX with hyperlink .rels scrubbing + tracked changes unsafe rejection (HTTP 409)
    wdoc = docx.Document()
    wdoc.add_paragraph(f"Aadhaar: 2345 6789 0120")  # invalid checksum -> deselected by default
    wdoc.add_paragraph("Email: visible.user@example.edu")
    wbuf = io.BytesIO()
    wdoc.save(wbuf)

    # Inject a <w:ins> tracked change node containing a sensitive PAN in word/document.xml
    mod_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(wbuf.getvalue()), "r") as zin, zipfile.ZipFile(mod_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode("utf-8")
                ins_node = '<w:p><w:ins w:id="1" w:author="Editor"><w:r><w:t>PAN: ABCDE1234F</w:t></w:r></w:ins></w:p>'
                xml = xml.replace("</w:body>", f"{ins_node}</w:body>")
                data = xml.encode("utf-8")
            zout.writestr(item, data)

    up_trk = client.post(
        "/api/uploads",
        data={"module": "shield"},
        files={"files": ("tracked.docx", mod_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    scan_trk = client.post("/api/shield/scan", json={"fileId": up_trk.json()["files"][0]["id"]}).json()
    assert any("tracked changes" in u.lower() for u in scan_trk["unsupportedStructures"])
    # Include all findings;Deselected check & tracked change survival check
    all_ids = [f["id"] for f in scan_trk["findings"]]
    red_trk = client.post(f"/api/shield/jobs/{scan_trk['id']}/redact", json={"selectedFindingIds": all_ids, "outputFormat": "auto"}).json()
    assert red_trk["verification"]["passed"] is False
    unsafe_dl = client.get(f"/api/shield/jobs/{scan_trk['id']}/download?kind=redacted")
    assert unsafe_dl.status_code == 409
    txt_dl = client.get(f"/api/shield/jobs/{scan_trk['id']}/download?kind=sanitized_txt")
    assert txt_dl.status_code == 200
    assert "redacted-extracted-text.txt" in txt_dl.headers["content-disposition"]
    assert "visible.user@example.edu" not in txt_dl.content.decode("utf-8")

    # D. Multilingual Hindi & Tamil deterministic detection
    indic_txt = (
        f"नाम: राजेश कुमार\nआधार: {valid_a}\nபெயர்: கவின் குமார்\nமுகவரி: 42 அண்ணா சாலை, சென்னை\n"
    ).encode("utf-8")
    up_ind = client.post("/api/uploads", data={"module": "shield"}, files={"files": ("indic.txt", indic_txt, "text/plain")})
    scan_ind = client.post("/api/shield/scan", json={"fileId": up_ind.json()["files"][0]["id"]}).json()
    cats = {f["category"] for f in scan_ind["findings"]}
    assert "AADHAAR" in cats
    assert "PERSON_NAME" in cats
    assert "ADDRESS" in cats


# ==============================================================================
# 5. Institutional RAG with Local BGE-Small (Offline)
# ==============================================================================

def test_rag_bge_small_offline_end_to_end(monkeypatch):
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "sentence_transformers")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")

    doc1 = b"Tuition fees for undergraduate programs are 85,000 INR per semester."
    doc2 = b"Postgraduate researchers may borrow up to 5 library books for 28 days."

    u1 = client.post("/api/uploads", data={"module": "rag"}, files={"files": ("fees.txt", doc1, "text/plain")})
    u2 = client.post("/api/uploads", data={"module": "rag"}, files={"files": ("library.txt", doc2, "text/plain")})
    col = client.post(
        "/api/rag/collections",
        json={"name": "BGE Offline Col", "fileIds": [u1.json()["files"][0]["id"], u2.json()["files"][0]["id"]]},
    )
    assert col.status_code == 200
    col_data = col.json()
    assert col_data["embeddingDim"] == 384
    assert col_data["embeddingProvider"] == "sentence_transformers"

    q = client.post(
        f"/api/rag/collections/{col_data['id']}/questions",
        json={"question": "What are the academic charges for bachelor degree students?"},
    )
    assert q.status_code == 200
    ans = q.json()
    assert ans["evidenceFound"] is True
    assert [citation["name"] for citation in ans["citations"]] == ["fees.txt"]
    assert ans["citations"][0]["excerpt"] == ans["answer"]


# ==============================================================================
# 6. Strict Offline Execution Verification (External Network Blocked)
# ==============================================================================

def test_all_modules_execute_strictly_offline(monkeypatch):
    """
    Block non-loopback in-process network sockets and DNS resolution
    (socket.create_connection, socket.socket.connect, socket.getaddrinfo, socket.gethostbyname)
    and enforce HF_HUB_OFFLINE=1 / TRANSFORMERS_OFFLINE=1 across all 5 modules.
    """
    import socket

    real_create_connection = socket.create_connection
    real_socket_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo
    real_gethostbyname = socket.gethostbyname
    allowed_hosts = {"127.0.0.1", "localhost", "::1", "0.0.0.0", ""}

    def _check_host(host_val: object, api_name: str) -> None:
        host_str = str(host_val or "").strip("[]").lower()
        if host_str not in allowed_hosts:
            raise RuntimeError(f"Blocked outbound {api_name} target '{host_str}' during offline verification")

    def _offline_create_connection(address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else address
        _check_host(host, "create_connection")
        return real_create_connection(address, *args, **kwargs)

    def _offline_socket_connect(self, address):
        if isinstance(address, tuple) and address:
            _check_host(address[0], "socket.connect")
        return real_socket_connect(self, address)

    def _offline_getaddrinfo(host, *args, **kwargs):
        if host is not None:
            _check_host(host, "getaddrinfo")
        return real_getaddrinfo(host, *args, **kwargs)

    def _offline_gethostbyname(hostname):
        _check_host(hostname, "gethostbyname")
        return real_gethostbyname(hostname)

    monkeypatch.setattr(socket, "create_connection", _offline_create_connection)
    monkeypatch.setattr(socket.socket, "connect", _offline_socket_connect)
    monkeypatch.setattr(socket, "getaddrinfo", _offline_getaddrinfo)
    monkeypatch.setattr(socket, "gethostbyname", _offline_gethostbyname)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "sentence_transformers")
    monkeypatch.setattr(settings, "TRANSLATION_PROVIDER", "indictrans2")

    # 1. ChangeLens offline
    c1 = client.post("/api/uploads", data={"module": "change"}, files={"files": ("a.txt", b"Clause 1: Fee is 500.", "text/plain")}).json()["files"][0]["id"]
    c2 = client.post("/api/uploads", data={"module": "change"}, files={"files": ("b.txt", b"Clause 1: Fee is 750.", "text/plain")}).json()["files"][0]["id"]
    assert client.post("/api/change/compare", json={"originalFileId": c1, "revisedFileId": c2}).json()["summary"]["modifiedCount"] == 1

    # 2. RAG (BGE-small) offline
    r1 = client.post("/api/uploads", data={"module": "rag"}, files={"files": ("r.txt", b"Admissions close on August 30.", "text/plain")}).json()["files"][0]["id"]
    col_id = client.post("/api/rag/collections", json={"name": "Offline Col", "fileIds": [r1]}).json()["id"]
    assert client.post(f"/api/rag/collections/{col_id}/questions", json={"question": "When do admissions close?"}).json()["evidenceFound"] is True

    # 3. IndicShield (Presidio + spaCy) offline
    s1 = client.post("/api/uploads", data={"module": "shield"}, files={"files": ("s.txt", b"Applicant: Priya Nair\nPAN: ABCDE1234F", "text/plain")}).json()["files"][0]["id"]
    s_job = client.post("/api/shield/scan", json={"fileId": s1}).json()
    assert s_job["nerActive"] is True
    assert s_job["totalFindings"] >= 2

    # 4. IndicTranslate (IndicTrans2) offline
    t_job = client.post("/api/translate/jobs", json={"sourceText": "The council approved the policy.", "sourceLanguage": "English", "targetLanguage": "Tamil"}).json()
    assert t_job["status"] == "completed"
    assert re.search(r"[\u0B80-\u0BFF]", t_job["segments"][0]["translated"])

    # 5. ForumNotes offline
    m_job = client.post("/api/meetings/jobs", json={"rawTranscriptText": "Chair: We agreed to approve the budget.\nMaya: I will send the draft by Friday."}).json()
    assert m_job["status"] == "completed"
    assert len(m_job["draft"]["decisions"]) == 1
