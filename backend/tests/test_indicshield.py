import io
import json
import docx
import pymupdf
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

from app.main import app
from app.services.shield_detector import verhoeff_compute_digit, luhn_validate, verhoeff_validate

client = TestClient(app, base_url="http://127.0.0.1:8000")


def _make_valid_synthetic_aadhaar(base11: str = "23456789012") -> str:
    check = verhoeff_compute_digit(base11)
    full = base11 + check
    return f"{full[:4]} {full[4:8]} {full[8:]}"


def _make_invalid_synthetic_aadhaar(base11: str = "23456789012") -> str:
    check = verhoeff_compute_digit(base11)
    wrong_check = str((int(check) + 1) % 10)
    full = base11 + wrong_check
    return f"{full[:4]} {full[4:8]} {full[8:]}"


def _upload_shield_doc(filename: str, content: bytes, mime: str = "text/plain") -> str:
    res = client.post(
        "/api/uploads",
        data={"module": "shield"},
        files={"files": (filename, content, mime)},
    )
    assert res.status_code == 200, res.text
    return res.json()["files"][0]["id"]


def test_verhoeff_and_luhn_validators():
    valid_a = _make_valid_synthetic_aadhaar("34567890123")
    invalid_a = _make_invalid_synthetic_aadhaar("34567890123")
    assert verhoeff_validate(valid_a) is True
    assert verhoeff_validate(invalid_a) is False
    assert verhoeff_validate("123456789012") is False  # cannot start with 1

    # Synthetic Luhn valid vs invalid test card numbers (not real cards)
    assert luhn_validate("4111 1111 1111 1111") is True
    assert luhn_validate("4111 1111 1111 1112") is False


def test_indicshield_txt_detection_masking_redaction_and_verification():
    valid_aadhaar = _make_valid_synthetic_aadhaar("45678901234")
    invalid_aadhaar = _make_invalid_synthetic_aadhaar("45678901234")
    synthetic_pan = "ABCDE1234F"
    synthetic_ifsc = "SBIN0001234"
    synthetic_mobile = "+91 9876543210"
    synthetic_email = "applicant.test@example.edu"
    synthetic_reg = "REG2026CS042"
    synthetic_emp = "EMP-7781"
    synthetic_dob = "14/08/1998"
    synthetic_card = "4111 1111 1111 1111"

    doc_text = (
        f"Applicant: Aarav Sharma\n"
        f"Aadhaar: {valid_aadhaar}\n"
        f"Ref Number: {invalid_aadhaar}\n"
        f"PAN: {synthetic_pan}\n"
        f"Mobile: {synthetic_mobile}\n"
        f"Email: {synthetic_email}\n"
        f"Bank Account No: 123456789012\n"
        f"IFSC: {synthetic_ifsc}\n"
        f"Card: {synthetic_card}\n"
        f"Date of Birth: {synthetic_dob}\n"
        f"Reg No: {synthetic_reg}\n"
        f"Employee ID: {synthetic_emp}\n"
        f"Passport No: Z2345678\n"
        f"Address: 42 Anna Salai, Chennai 600002\n"
        f"Institutional Grant: GRANT-9912-IN\n"
    ).encode("utf-8")

    fid = _upload_shield_doc("synthetic_record.txt", doc_text)
    from app.services.storage import storage_service
    orig_path = storage_service.get_file_path(fid)
    orig_bytes_before = orig_path.read_bytes()

    scan_res = client.post(
        "/api/shield/scan",
        json={
            "fileId": fid,
            "customPatterns": [{"name": "Grant Code", "pattern": r"GRANT-\d{4}-[A-Z]{2}", "riskLevel": "high"}],
        },
    )
    assert scan_res.status_code == 200, scan_res.text
    job = scan_res.json()
    job_id = job["id"]
    cats = {f["category"] for f in job["findings"]}
    for expected in ("AADHAAR", "PAN", "IFSC", "INDIAN_MOBILE", "EMAIL", "BANK_ACCOUNT", "CARD_NUMBER", "DOB", "STUDENT_REG_NO", "EMPLOYEE_ID", "PASSPORT", "ADDRESS", "CUSTOM_PATTERN"):
        assert expected in cats, f"Missing category {expected} in {cats}"

    # Verify valid vs invalid Aadhaar distinction
    aadhaar_findings = [f for f in job["findings"] if f["category"] == "AADHAAR"]
    assert any(f["validationStatus"] == "checksum_valid" and f["riskLevel"] == "high" for f in aadhaar_findings)
    assert any(f["validationStatus"] == "checksum_invalid" and f["riskLevel"] == "low" for f in aadhaar_findings)

    # Verify full raw sensitive values are NOT exposed in maskedPreview, contextSnippet, or note
    for f in job["findings"]:
        combined_display = f"{f['maskedPreview']} {f['contextSnippet']} {f.get('note') or ''}"
        for raw_secret in (valid_aadhaar, synthetic_pan, synthetic_card, "9876543210", synthetic_ifsc, synthetic_email):
            assert raw_secret not in combined_display, f"Raw secret '{raw_secret}' leaked in finding display: {combined_display}"

    # Redact all selected findings + a manual term
    selected_ids = [f["id"] for f in job["findings"] if f["selected"]]
    redact_res = client.post(
        f"/api/shield/jobs/{job_id}/redact",
        json={"selectedFindingIds": selected_ids, "manualTerms": ["GRANT-9912-IN"], "outputFormat": "auto"},
    )
    assert redact_res.status_code == 200, redact_res.text
    ver = redact_res.json()["verification"]
    assert ver["passed"] is True
    assert ver["residualSelectedMatches"] == []

    # Download redacted TXT and verify sensitive values are absent
    dl_res = client.get(f"/api/shield/jobs/{job_id}/download?kind=redacted")
    assert dl_res.status_code == 200
    redacted_text = dl_res.content.decode("utf-8")
    for secret in (valid_aadhaar, synthetic_pan, synthetic_ifsc, synthetic_email, synthetic_card, "9876543210", "GRANT-9912-IN"):
        assert secret not in redacted_text, f"Secret '{secret}' leaked in redacted output!"

    # Original uploaded file remains completely unchanged
    assert orig_path.read_bytes() == orig_bytes_before


def test_indicshield_no_pii_document_truthful_result():
    clean_text = b"The academic council will review curriculum schedules during the spring semester."
    fid = _upload_shield_doc("clean_notice.txt", clean_text)
    res = client.post("/api/shield/scan", json={"fileId": fid})
    assert res.status_code == 200
    data = res.json()
    assert data["totalFindings"] == 0
    assert data["findings"] == []


def test_indicshield_docx_multi_run_tables_headers_metadata():
    doc = docx.Document()
    doc.core_properties.author = "Private Author Name"
    doc.core_properties.comments = "Internal confidential note"
    doc.sections[0].header.paragraphs[0].text = "Confidential Header Contact: header.user@example.org"

    # Split PAN across two formatting runs!
    p = doc.add_paragraph()
    r1 = p.add_run("Employee PAN is ABCDE")
    r1.bold = True
    r2 = p.add_run("1234F on file.")
    r2.italic = True

    tbl = doc.add_table(rows=1, cols=2)
    tbl.rows[0].cells[0].text = "Aadhaar"
    valid_a = _make_valid_synthetic_aadhaar("56789012345")
    tbl.rows[0].cells[1].text = valid_a

    buf = io.BytesIO()
    doc.save(buf)
    fid = _upload_shield_doc(
        "employee.docx",
        buf.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

    scan_res = client.post("/api/shield/scan", json={"fileId": fid})
    assert scan_res.status_code == 200
    job = scan_res.json()
    selected_ids = [f["id"] for f in job["findings"] if f["selected"]]
    assert len(selected_ids) >= 3  # header email, split-run PAN, table Aadhaar

    red_res = client.post(
        f"/api/shield/jobs/{job['id']}/redact",
        json={"selectedFindingIds": selected_ids, "outputFormat": "auto"},
    )
    assert red_res.status_code == 200
    assert red_res.json()["verification"]["passed"] is True
    assert red_res.json()["verification"]["metadataCleared"] is True

    dl_res = client.get(f"/api/shield/jobs/{job['id']}/download?kind=redacted")
    assert dl_res.status_code == 200
    out_doc = docx.Document(io.BytesIO(dl_res.content))
    full_out = "\n".join(
        [p.text for p in out_doc.paragraphs]
        + [c.text for t in out_doc.tables for r in t.rows for c in r.cells]
        + [p.text for p in out_doc.sections[0].header.paragraphs]
    )
    assert "ABCDE1234F" not in full_out
    assert valid_a not in full_out
    assert "header.user@example.org" not in full_out
    assert out_doc.core_properties.author == ""
    assert out_doc.core_properties.comments == ""


def test_indicshield_pdf_true_redaction_and_metadata_scrub():
    valid_a = _make_valid_synthetic_aadhaar("67890123456")
    doc = pymupdf.open()
    doc.set_metadata({"author": "Secret Admin", "title": "Confidential Salary Sheet"})
    page = doc.new_page()
    page.insert_text((72, 72), f"PAN: XYZAB9876K\nAadhaar: {valid_a}\nEmail: payroll@example.edu", fontsize=12)
    pdf_bytes = doc.tobytes()

    fid = _upload_shield_doc("salary.pdf", pdf_bytes, "application/pdf")
    scan_res = client.post("/api/shield/scan", json={"fileId": fid})
    assert scan_res.status_code == 200
    job = scan_res.json()
    selected_ids = [f["id"] for f in job["findings"] if f["selected"]]

    red_res = client.post(
        f"/api/shield/jobs/{job['id']}/redact",
        json={"selectedFindingIds": selected_ids, "outputFormat": "auto"},
    )
    assert red_res.status_code == 200
    ver = red_res.json()["verification"]
    assert ver["passed"] is True
    assert ver["metadataCleared"] is True

    dl_res = client.get(f"/api/shield/jobs/{job['id']}/download?kind=redacted")
    assert dl_res.status_code == 200
    with pymupdf.open(stream=dl_res.content, filetype="pdf") as out_pdf:
        extracted = "\n".join(p.get_text("text") for p in out_pdf)
        assert "XYZAB9876K" not in extracted
        assert valid_a not in extracted
        assert "payroll@example.edu" not in extracted
        assert not out_pdf.metadata.get("author")

    # Test audit report download & deletion
    rep_res = client.get(f"/api/shield/jobs/{job['id']}/download?kind=report")
    assert rep_res.status_code == 200
    rep_json = json.loads(rep_res.content.decode("utf-8"))
    assert rep_json["job"]["id"] == job["id"]

    del_res = client.delete(f"/api/shield/jobs/{job['id']}")
    assert del_res.status_code == 200
    assert client.get(f"/api/shield/jobs/{job['id']}").status_code == 404


def test_indicshield_scanned_pdf_ocr_detection_and_redaction():
    # Render a real image-only PDF containing a synthetic PAN so PyMuPDF text extraction sees 0 text
    from PIL import ImageFont

    img = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=36)
    draw.text((40, 100), "PAN: ABCDE1234F", fill="black", font=font)
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=450, height=150)
    page.insert_image(page.rect, stream=img_buf.getvalue())
    scanned_pdf_bytes = doc.tobytes()

    fid = _upload_shield_doc("scanned_pan.pdf", scanned_pdf_bytes, "application/pdf")
    scan_res = client.post("/api/shield/scan", json={"fileId": fid})
    assert scan_res.status_code == 200, scan_res.text
    job = scan_res.json()
    assert job["ocrUsed"] is True
    assert any(f["category"] == "PAN" for f in job["findings"])

    pan_ids = [f["id"] for f in job["findings"] if f["category"] == "PAN"]
    red_res = client.post(
        f"/api/shield/jobs/{job['id']}/redact",
        json={"selectedFindingIds": pan_ids, "outputFormat": "auto"},
    )
    assert red_res.status_code == 200
    ver = red_res.json()["verification"]
    assert ver["passed"] is True
    assert ver["residualSelectedMatches"] == []
