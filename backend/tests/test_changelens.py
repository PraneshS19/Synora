import io
import json
import docx
import pymupdf
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")


def _upload_change_doc(filename: str, content: bytes, mime: str = "text/plain") -> str:
    res = client.post(
        "/api/uploads",
        data={"module": "change"},
        files={"files": (filename, content, mime)},
    )
    assert res.status_code == 200, res.text
    return res.json()["files"][0]["id"]


def _make_docx_bytes(paragraphs: list[tuple[str, str]], table_rows: list[list[str]] | None = None) -> bytes:
    doc = docx.Document()
    for kind, text in paragraphs:
        if kind == "h1":
            doc.add_heading(text, level=1)
        elif kind == "bullet":
            doc.add_paragraph(text, style="List Bullet")
        else:
            doc.add_paragraph(text)
    if table_rows:
        tbl = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_i, row in enumerate(table_rows):
            for c_i, val in enumerate(row):
                tbl.rows[r_i].cells[c_i].text = val
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_pdf_bytes(pages: list[str], password: str | None = None) -> bytes:
    doc = pymupdf.open()
    for page_txt in pages:
        page = doc.new_page()
        if page_txt:
            page.insert_text((72, 72), page_txt, fontsize=11)
    if password:
        perm = pymupdf.PDF_PERM_ACCESSIBILITY
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw=password, user_pw=password, permissions=perm)
    return doc.tobytes()


def test_changelens_identical_documents_zero_changes():
    text = (
        "Academic Policy Circular 2026\n\n"
        "All examinations commence on 10 November 2026.\n\n"
        "Fee payment deadline is 30 October 2026."
    ).encode("utf-8")
    f1 = _upload_change_doc("v1.txt", text)
    f2 = _upload_change_doc("v2.txt", text)

    res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": f2})
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "completed"
    s = data["summary"]
    assert s["addedCount"] == 0
    assert s["removedCount"] == 0
    assert s["modifiedCount"] == 0
    assert s["movedCount"] == 0
    assert s["wordsAdded"] == 0
    assert s["wordsRemoved"] == 0
    assert s["similarityPercent"] == 100.0
    assert all(it["changeType"] == "unchanged" for it in data["items"])


def test_changelens_added_removed_modified_numbers_dates_unicode():
    orig = (
        "Section 1: Admissions Schedule\n\n"
        "The portal opens on 15 July 2026 with an application fee of Rs. 500.\n\n"
        "Old legacy clause that will be removed in the revised circular.\n\n"
        "தமிழ் அறிவிப்பு: மாணவர் சேர்க்கை ஜூலை மாதம் தொடங்கும்."
    ).encode("utf-8")
    rev = (
        "Section 1: Admissions Schedule\n\n"
        "The portal opens on 20 July 2026 with an application fee of Rs. 750.\n\n"
        "தமிழ் அறிவிப்பு: மாணவர் சேர்க்கை ஆகஸ்ட் மாதம் தொடங்கும்.\n\n"
        "New clause: Late submissions incur a Rs. 200 surcharge."
    ).encode("utf-8")
    f1 = _upload_change_doc("orig.txt", orig)
    f2 = _upload_change_doc("rev.txt", rev)

    res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": f2})
    assert res.status_code == 200
    job = res.json()
    s = job["summary"]
    assert s["addedCount"] == 1
    assert s["removedCount"] == 1
    assert s["modifiedCount"] == 2
    assert s["unchangedCount"] == 1
    assert s["similarityPercent"] < 100.0

    # Check word-level tokens highlight numeric & date changes + Tamil script changes
    mod_items = [it for it in job["items"] if it["changeType"] == "modified"]
    all_tok_text = [(t["type"], t["text"]) for it in mod_items for t in it["tokens"]]
    assert ("removed", "15") in all_tok_text
    assert ("added", "20") in all_tok_text
    assert ("removed", "500.") in all_tok_text or any(tp == "removed" and "500" in tx for tp, tx in all_tok_text)
    assert ("added", "750.") in all_tok_text or any(tp == "added" and "750" in tx for tp, tx in all_tok_text)
    assert any(tp == "removed" and "ஜூலை" in tx for tp, tx in all_tok_text)
    assert any(tp == "added" and "ஆகஸ்ட்" in tx for tp, tx in all_tok_text)


def test_changelens_movement_detection():
    orig = (
        "Clause Alpha: Institutional data must remain within local servers.\n\n"
        "Clause Beta: Annual audits are conducted every March by the committee.\n\n"
        "Clause Gamma: All notices require registrar sign-off."
    ).encode("utf-8")
    rev = (
        "Clause Beta: Annual audits are conducted every March by the committee.\n\n"
        "Clause Gamma: All notices require registrar sign-off.\n\n"
        "Clause Alpha: Institutional data must remain within local servers."
    ).encode("utf-8")
    f1 = _upload_change_doc("order_v1.txt", orig)
    f2 = _upload_change_doc("order_v2.txt", rev)

    res = client.post(
        "/api/change/compare",
        json={"originalFileId": f1, "revisedFileId": f2, "detectMoves": True},
    )
    assert res.status_code == 200
    data = res.json()
    s = data["summary"]
    assert s["movedCount"] >= 1
    assert s["addedCount"] == 0
    assert s["removedCount"] == 0


def test_changelens_docx_tables_headings_and_cross_format_reports():
    docx_v1 = _make_docx_bytes(
        [("h1", "Hostel Fee Policy"), ("p", "Annual hostel maintenance fee is 12000 INR.")],
        table_rows=[["Room Type", "Fee"], ["Single", "12000"]],
    )
    docx_v2 = _make_docx_bytes(
        [("h1", "Hostel Fee Policy"), ("p", "Annual hostel maintenance fee is 14500 INR.")],
        table_rows=[["Room Type", "Fee"], ["Single", "14500"]],
    )
    f1 = _upload_change_doc("policy_v1.docx", docx_v1, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    f2 = _upload_change_doc("policy_v2.docx", docx_v2, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": f2})
    assert res.status_code == 200
    job = res.json()
    job_id = job["id"]
    assert job["summary"]["modifiedCount"] == 2  # paragraph + table row

    # Persistence check
    get_res = client.get(f"/api/change/jobs/{job_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == job_id

    # Export JSON
    json_dl = client.get(f"/api/change/jobs/{job_id}/download?format=json")
    assert json_dl.status_code == 200
    parsed = json.loads(json_dl.content.decode("utf-8"))
    assert parsed["summary"]["modifiedCount"] == 2

    # Export TXT
    txt_dl = client.get(f"/api/change/jobs/{job_id}/download?format=txt")
    assert txt_dl.status_code == 200
    txt_body = txt_dl.content.decode("utf-8")
    assert "12000" in txt_body and "14500" in txt_body

    # Export DOCX
    docx_dl = client.get(f"/api/change/jobs/{job_id}/download?format=docx")
    assert docx_dl.status_code == 200
    rep_doc = docx.Document(io.BytesIO(docx_dl.content))
    rep_text = "\n".join(p.text for p in rep_doc.paragraphs)
    assert "12000" in rep_text and "14500" in rep_text

    # Cross-format comparison: DOCX vs TXT
    txt_id = _upload_change_doc("policy_v2.txt", b"Hostel Fee Policy\n\nAnnual hostel maintenance fee is 14500 INR.")
    cross_res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": txt_id})
    assert cross_res.status_code == 200
    assert any("Cross-format" in lim for lim in cross_res.json()["limitations"])

    # Delete job
    del_res = client.delete(f"/api/change/jobs/{job_id}")
    assert del_res.status_code == 200
    assert client.get(f"/api/change/jobs/{job_id}").status_code == 404


def test_changelens_pdf_and_error_cases():
    pdf1 = _make_pdf_bytes(["Section 1: Leave Policy\nFaculty receive 12 days casual leave."])
    pdf2 = _make_pdf_bytes(["Section 1: Leave Policy\nFaculty receive 15 days casual leave."])
    f1 = _upload_change_doc("leave_v1.pdf", pdf1, "application/pdf")
    f2 = _upload_change_doc("leave_v2.pdf", pdf2, "application/pdf")

    res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": f2})
    assert res.status_code == 200
    assert res.json()["summary"]["modifiedCount"] >= 1

    # Password-protected PDF fails explicitly
    enc_pdf = _make_pdf_bytes(["Secret policy"], password="secret123")
    f_enc = _upload_change_doc("locked.pdf", enc_pdf, "application/pdf")
    enc_res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": f_enc})
    assert enc_res.status_code == 400
    assert "password" in enc_res.json()["detail"].lower() or "encrypt" in enc_res.json()["detail"].lower()

    # Scanned image-only / blank PDF fails explicitly
    blank_pdf = _make_pdf_bytes([""])
    f_blank = _upload_change_doc("scanned.pdf", blank_pdf, "application/pdf")
    blank_res = client.post("/api/change/compare", json={"originalFileId": f1, "revisedFileId": f_blank})
    assert blank_res.status_code == 400
