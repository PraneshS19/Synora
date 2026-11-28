"""Small reproducible retrieval set; not a general accuracy benchmark."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


DOCUMENTS = {
    "admissions.txt": "Undergraduate applications close on 15 July 2026. The admissions application fee is 500 rupees. Late applications are not accepted.",
    "library.txt": "The library opens at 8 AM from Monday to Friday. Library borrowing is limited to four books per student. Lost library cards cost 100 rupees to replace.",
    "finance.txt": "Travel reimbursement claims must be submitted within 30 days. Finance reimbursements require original receipts.",
    "research.txt": "The research ethics committee meets on the first Tuesday of each month. Dr Kavya Raman chairs the research ethics committee.",
}


@pytest.fixture(scope="module")
def collection():
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        files = []
        collection_id = None
        try:
            for name, text in DOCUMENTS.items():
                uploaded = client.post("/api/uploads", data={"module": "rag"}, files={"files": (name, text.encode())})
                assert uploaded.status_code == 200
                files.append(uploaded.json()["files"][0]["id"])
            created = client.post("/api/rag/collections", json={"name": "Retrieval evaluation", "fileIds": files})
            assert created.status_code == 200
            collection_id = created.json()["id"]
            yield client, collection_id
        finally:
            if collection_id:
                client.delete(f"/api/rag/collections/{collection_id}")
            for file_id in files:
                client.delete(f"/api/uploads/{file_id}")


@pytest.mark.parametrize("question, source, expected", [
    ("When do undergraduate applications close?", "admissions.txt", "15 July 2026"),
    ("What is the admissions application fee?", "admissions.txt", "500 rupees"),
    ("Are late applications accepted?", "admissions.txt", "not accepted"),
    ("When does the library open?", "library.txt", "8 AM"),
    ("What is the library borrowing limit?", "library.txt", "four books"),
    ("How much do lost library cards cost?", "library.txt", "100 rupees"),
    ("When must travel reimbursement claims be submitted?", "finance.txt", "30 days"),
    ("What do finance reimbursements require?", "finance.txt", "original receipts"),
    ("Who chairs the research ethics committee?", "research.txt", "Kavya Raman"),
    ("When does the research ethics committee meet?", "research.txt", "first Tuesday"),
    ("What is the atmospheric pressure on Mars?", None, None),
    ("Where is the telescope storage facility?", None, None),
])
def test_retrieval_and_verbatim_citation_support(collection, question, source, expected):
    client, collection_id = collection
    response = client.post(f"/api/rag/collections/{collection_id}/questions", json={"question": question})
    assert response.status_code == 200
    result = response.json()
    if source is None:
        assert not result["evidenceFound"]
        assert result["citations"] == []
    else:
        assert result["evidenceFound"]
        assert expected in result["answer"]
        assert any(citation["name"] == source and expected in citation["excerpt"] for citation in result["citations"])
        for citation in result["citations"]:
            assert citation["excerpt"] in DOCUMENTS[citation["name"]]
