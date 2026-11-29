"""Reproducible synthetic retrieval benchmark: 32 questions, eight policy sources.

This measures source retrieval rather than linguistic quality or real-world
institutional accuracy. Live generation is evaluated separately against these
same sources without adding model downloads to CI.
"""
import json

import pytest

from app.providers.embeddings import LocalEmbeddingProvider
from app.services.enhanced_rag import hybrid_candidates
from app.services.grounding import question_has_support

DOCUMENTS = {
    "admissions": "Policy ADM-2026. Applications close on 15 July 2026. The application fee is 500 rupees. Late applications are not accepted. The admissions office is in Block A.",
    "library": "Policy LIB-2026. The library opens at 8 AM and closes at 8 PM. Students may borrow four books for 14 days. A lost library card costs 100 rupees.",
    "travel": "Policy FIN-2026. Travel claims must be submitted within 30 days. Original receipts are required. The travel budget is 12000 rupees. Kavya Raman approves travel claims.",
    "research": "Policy RES-2026. The research ethics committee meets on the first Tuesday. Arun Kumar chairs the committee. Research grants have a budget of 18000 rupees. Ethics clearance is required before data collection.",
    "hostel": "Policy HOS-2026. Hostel quiet hours begin at 10 PM. Visitors must leave by 7 PM. The hostel deposit is 3000 rupees. Hostel maintenance requests go to Maya Rao.",
    "exams": "Policy EXM-2026. Examination registration closes on 20 August 2026. Students must bring their identity card. Examination results are published within 21 days. The examination fee is 750 rupees.",
    "hindi": "पुस्तकालय सूचना: पुस्तकालय रविवार को बंद रहता है। हिंदी सहायता के लिए कमरा 12 में संपर्क करें।",
    "tamil": "கல்வி அறிவிப்பு: தமிழ் உதவி மையம் அறை 14 இல் உள்ளது. மாணவர் உதவி நேரம் காலை 9 மணி.",
}

# A separate hard-reference fixture avoids the ceiling effect of distinct
# policy topics. All circulars differ only in their opaque code and duration.
REFERENCE_DOCUMENTS = {
    f"ZXQ-2026-{index:03d}":
        f"Circular ZXQ-2026-{index:03d}: Travel reimbursement requires original receipts. "
        f"The submission period is {index - 91} days."
    for index in range(101, 121)
}

CASES = [
    ("When do applications close?", ["admissions"]),
    ("What is the application fee?", ["admissions"]),
    ("Are late applications accepted?", ["admissions"]),
    ("Where is the admissions office?", ["admissions"]),
    ("When does the library open?", ["library"]),
    ("How many books may students borrow?", ["library"]),
    ("How long can students borrow books?", ["library"]),
    ("What does a lost library card cost?", ["library"]),
    ("When must travel claims be submitted?", ["travel"]),
    ("What receipts are required for travel?", ["travel"]),
    ("Who approves travel claims?", ["travel"]),
    ("What is the travel budget?", ["travel"]),
    ("When does the research ethics committee meet?", ["research"]),
    ("Who chairs the research ethics committee?", ["research"]),
    ("What is the research grant budget?", ["research"]),
    ("When is ethics clearance required?", ["research"]),
    ("When do hostel quiet hours begin?", ["hostel"]),
    ("When must hostel visitors leave?", ["hostel"]),
    ("How much is the hostel deposit?", ["hostel"]),
    ("Who receives hostel maintenance requests?", ["hostel"]),
    ("When does examination registration close?", ["exams"]),
    ("What must students bring for examinations?", ["exams"]),
    ("When are examination results published?", ["exams"]),
    ("What is the examination fee?", ["exams"]),
    ("पुस्तकालय रविवार को खुला रहता है?", ["hindi"]),
    ("தமிழ் உதவி மையம் எந்த அறையில் உள்ளது?", ["tamil"]),
    ("What are the application fee and examination fee?", ["admissions", "exams"]),
    ("Compare the travel budget and research grant budget.", ["travel", "research"]),
    ("What is the total of the travel budget and research grant budget?", ["travel", "research"]),
    ("What is the submarine parking policy?", []),
    ("Who approves lunar mining permits?", []),
    ("What is the atmospheric pressure on Mars?", []),
]


def benchmark_rows(provider):
    return [{"id": key, "text": text, "embedding_json": json.dumps(vector)}
            for (key, text), vector in zip(DOCUMENTS.items(), provider.embed_documents(list(DOCUMENTS.values())))]


@pytest.mark.parametrize("question,expected", CASES)
def test_hybrid_retrieves_required_policy_sources(question, expected):
    provider = LocalEmbeddingProvider()
    rows = benchmark_rows(provider)
    retrieved = hybrid_candidates(question, rows, provider)
    # Negative cases evaluate refusal during synthesis, not a claim that
    # character hashing can classify arbitrary out-of-domain questions.
    if expected:
        assert set(expected) <= {row["id"] for row in retrieved[:4]}
    assert question_has_support(question, [row["text"] for row in retrieved]) == bool(expected)
    assert len(retrieved) <= 8
