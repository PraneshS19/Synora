import re
import regex
import threading
from dataclasses import dataclass
from typing import Optional

from app.config import settings
from app.models.schemas import CustomPatternRule

# Verhoeff algorithm tables (official dihedral D5 checksum used for Aadhaar validation)
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_VERHOEFF_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_validate(number: str) -> bool:
    """Validate a digit string using the Verhoeff checksum algorithm."""
    digits = re.sub(r"\D", "", number)
    if len(digits) != 12 or digits[0] in ("0", "1"):
        return False
    c = 0
    for i, item in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(item)]]
    return c == 0


def verhoeff_compute_digit(partial_digits: str) -> str:
    """Compute the Verhoeff check digit for an 11-digit base (used in unit tests)."""
    c = 0
    for i, item in enumerate(reversed(partial_digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[(i + 1) % 8][int(item)]]
    return str(_VERHOEFF_INV[c])


def luhn_validate(number: str) -> bool:
    """Validate payment card digit string using the Luhn mod-10 algorithm."""
    digits = re.sub(r"\D", "", number)
    if not (13 <= len(digits) <= 19) or digits[0] == "0":
        return False
    if len(set(digits)) == 1:
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


CATEGORY_LABELS: dict[str, str] = {
    "AADHAAR": "Aadhaar-like Identifier",
    "PAN": "PAN Number",
    "INDIAN_MOBILE": "Indian Mobile Number",
    "EMAIL": "Email Address",
    "PASSPORT": "Passport Number",
    "BANK_ACCOUNT": "Bank Account Number",
    "IFSC": "IFSC Code",
    "CARD_NUMBER": "Payment Card Number",
    "PERSON_NAME": "Personal Name",
    "ADDRESS": "Residential Address",
    "DOB": "Date of Birth",
    "STUDENT_REG_NO": "Student Registration No.",
    "EMPLOYEE_ID": "Employee ID",
    "CUSTOM_PATTERN": "Custom Institutional Identifier",
}

DEFAULT_CATEGORIES: list[str] = list(CATEGORY_LABELS.keys())

_CATEGORY_PRIORITY: dict[str, int] = {
    "AADHAAR": 100,
    "CARD_NUMBER": 95,
    "PAN": 95,
    "IFSC": 90,
    "PASSPORT": 90,
    "EMAIL": 88,
    "BANK_ACCOUNT": 85,
    "INDIAN_MOBILE": 82,
    "STUDENT_REG_NO": 78,
    "EMPLOYEE_ID": 78,
    "DOB": 75,
    "CUSTOM_PATTERN": 72,
    "ADDRESS": 65,
    "PERSON_NAME": 60,
}

_NER_STOP_WORDS = {
    "contact", "section", "page", "table", "paragraph", "header", "footer",
    "aadhaar", "pan", "ifsc", "passport", "mobile", "phone", "email", "address",
    "dob", "date", "birth", "account", "bank", "student", "employee", "reg",
    "roll", "university", "institute", "college", "department", "council",
    "india", "indian", "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
}


def mask_sensitive_value(value: str, category: str) -> str:
    """Return a masked preview so full sensitive values are not unnecessarily exposed."""
    val = (value or "").strip()
    if not val:
        return "****"
    if category == "EMAIL" and "@" in val:
        local, domain = val.split("@", 1)
        head = local[:2] if len(local) > 2 else local[:1]
        return f"{head}***@{domain}"
    if category in ("AADHAAR", "CARD_NUMBER", "BANK_ACCOUNT", "INDIAN_MOBILE"):
        digits = re.sub(r"\D", "", val)
        if len(digits) >= 8:
            return f"{'*' * (len(digits) - 4)}{digits[-4:]}"
    if len(val) <= 4:
        return "*" * len(val)
    if len(val) <= 8:
        return f"{val[:1]}{'*' * (len(val) - 2)}{val[-1:]}"
    return f"{val[:2]}{'*' * min(len(val) - 4, 10)}{val[-2:]}"


def build_masked_context(block_text: str, start: int, end: int, masked: str) -> str:
    """Build a short context snippet around a match with the matched value replaced by masked."""
    ctx_start = max(0, start - 28)
    ctx_end = min(len(block_text), end + 28)
    prefix = ("..." if ctx_start > 0 else "") + block_text[ctx_start:start]
    suffix = block_text[end:ctx_end] + ("..." if ctx_end < len(block_text) else "")
    snippet = f"{prefix}{masked}{suffix}"
    return re.sub(r"\s+", " ", snippet).strip()


@dataclass
class RawDetection:
    category: str
    raw_value: str
    block_index: int
    start_offset: int
    end_offset: int
    location: str
    page: Optional[int]
    detection_method: str
    validation_status: str
    risk_level: str
    note: Optional[str] = None


_NER_LOCK = threading.Lock()
_NER_ENGINE = None
_NER_STATUS: tuple[bool, str] = (False, "none")
_NER_INIT_ATTEMPTED = False


def get_local_ner_analyzer():
    """
    Lazily initialize Microsoft Presidio AnalyzerEngine backed strictly by local spaCy
    (en_core_web_sm) so it never attempts network model downloads at runtime.
    """
    global _NER_ENGINE, _NER_STATUS, _NER_INIT_ATTEMPTED
    if settings.SHIELD_NER_PROVIDER == "none":
        return None, (False, "disabled")

    with _NER_LOCK:
        if _NER_INIT_ATTEMPTED:
            return _NER_ENGINE, _NER_STATUS
        _NER_INIT_ATTEMPTED = True
        try:
            import spacy
            from presidio_analyzer import AnalyzerEngine
            from presidio_analyzer.nlp_engine import NlpEngineProvider

            if not spacy.util.is_package("en_core_web_sm"):
                _NER_STATUS = (False, "pattern_only (en_core_web_sm not installed)")
                return None, _NER_STATUS

            cfg = {
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
            }
            nlp_engine = NlpEngineProvider(nlp_configuration=cfg).create_engine()
            _NER_ENGINE = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
            _NER_STATUS = (True, "presidio+spacy(en_core_web_sm)")
        except Exception as exc:
            _NER_ENGINE = None
            _NER_STATUS = (False, f"pattern_only ({type(exc).__name__})")
        return _NER_ENGINE, _NER_STATUS


class HybridPIIDetector:
    """
    Four-layer local PII detector:
      1) Context-aware regex patterns
      2) Algorithmic validation (Verhoeff, Luhn, PAN/IFSC/phone normalization)
      3) Optional local Presidio + spaCy NER
      4) Overlap resolution, deduplication, and deterministic risk classification
    """

    _AADHAAR_RE = re.compile(r"(?<!\d)(?<![\d\-])([2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4})(?![ \-]*\d)")
    _PAN_STRICT_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z])(?![A-Z0-9])")
    _PAN_CTX_RE = re.compile(r"(?:\bPAN\b|permanent\s+account\s+number)(?:[\s:#.\-]+|\s+(?:is|no\.?|number|card)\b[\s:#.\-]*)+([A-Z]{5}\d{4}[A-Z])(?![A-Z0-9])", re.IGNORECASE)
    _IFSC_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{4}0[A-Z0-9]{6})(?![A-Z0-9])")
    _EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
    _MOBILE_RE = re.compile(r"(?<!\d)((?:\+91[ \-]?|0)?[6-9]\d{4}[ \-]?\d{5})(?!\d)")
    _CARD_RE = re.compile(r"(?<!\d)((?:\d[ \-]?){12,18}\d)(?!\d)")
    _PASSPORT_CTX_RE = re.compile(
        r"(?:passport(?:\s*(?:no|number|num|#))?|pp\s*no)[:\s.\-]*([A-Z][1-9]\d\s?\d{4}[1-9])\b",
        re.IGNORECASE,
    )
    _BANK_CTX_RE = re.compile(
        r"(?:bank\s*(?:a/c|ac|account|acct)|(?:savings|current|beneficiary)\s*(?:a/c|account)|a/c\s*(?:no|number)?|account\s*(?:no|number))[:\s#.\-]*(\d{9,18})\b",
        re.IGNORECASE,
    )
    _DOB_CTX_RE = re.compile(
        r"(?:d\.?o\.?b\.?|date\s+of\s+birth|birth\s*date|born\s+on)[:\s\-]*(\d{1,2}[\/\-.]\d{1,2}[\/\-.]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{4})\b",
        re.IGNORECASE,
    )
    _STUDENT_REG_RE = re.compile(
        r"(?:reg(?:istration)?\s*(?:no|number|id)|roll\s*(?:no|number)|enroll?ment\s*(?:no|number|id)|usn|prn|hall\s*ticket(?:\s*no)?|student\s*id)[:\s#.\-]*([A-Z0-9][A-Z0-9\-\/]{4,20})\b",
        re.IGNORECASE,
    )
    _EMP_ID_RE = re.compile(
        r"(?:emp(?:loyee)?\s*(?:id|code|no|number)|staff\s*(?:id|no|code)|pf\s*(?:no|number)|uan|esi\s*(?:no|number))[:\s#.\-]*([A-Z0-9][A-Z0-9\-\/]{3,20})\b",
        re.IGNORECASE,
    )
    _ADDRESS_CTX_RE = re.compile(
        r"(?:residential\s+address|permanent\s+address|correspondence\s+address|address|residing\s+at)[:\s\-]+([^\n]{10,160})",
        re.IGNORECASE,
    )
    _ADDRESS_PIN_RE = re.compile(
        r"([A-Za-z0-9#/\-., ]{6,90},\s*[A-Za-z0-9\-., ]{3,60}\b[1-9]\d{5}\b)"
    )
    _NAME_CTX_RE = re.compile(
        r"(?:(?:Applicant|Student|Candidate|Employee|Customer|Beneficiary|Patient|Name|Signed\s+by)\s*[:\-]\s*|(?:Shri|Smt\.|Kumari|Dr\.|Prof\.|Mr\.|Mrs\.|Ms\.)\s+)([A-Z][a-z]{1,25}(?:\s+[A-Z]\.?|\s+[A-Z][a-z]{1,25}){0,3})"
    )
    _INDIC_NAME_CTX_RE = re.compile(
        r"(?:नाम|आवेदक|छात्र|कर्मचारी|पता|பெயர்|விண்ணப்பதாரர்|மாணவர்|முகவரி)\s*[:\-]\s*([^\n,;]{2,80})"
    )

    def detect(
        self,
        blocks: list[dict],
        categories: Optional[list[str]] = None,
        custom_patterns: Optional[list[CustomPatternRule]] = None,
    ) -> tuple[list[RawDetection], bool, str]:
        enabled = set(c.upper() for c in (categories or DEFAULT_CATEGORIES))
        candidates: list[RawDetection] = []

        ner_engine = None
        ner_active = False
        ner_provider = "none"
        if "PERSON_NAME" in enabled or "ADDRESS" in enabled:
            ner_engine, (ner_active, ner_provider) = get_local_ner_analyzer()

        compiled_custom: list[tuple[str, regex.Pattern, str]] = []
        if "CUSTOM_PATTERN" in enabled and custom_patterns:
            for rule in custom_patterns:
                try:
                    pat = regex.compile(rule.pattern)
                    risk = rule.riskLevel if rule.riskLevel in ("high", "medium", "low") else "medium"
                    compiled_custom.append((rule.name, pat, risk))
                except regex.error as exc:
                    raise ValueError(f"Invalid custom regex pattern '{rule.name}': {exc}") from exc

        for blk_idx, blk in enumerate(blocks):
            text: str = blk["text"]
            location: str = blk["location"]
            page: Optional[int] = blk.get("page")
            if not text.strip():
                continue

            # 1. Aadhaar (Layer 1 + Verhoeff Layer 2)
            if "AADHAAR" in enabled:
                for m in self._AADHAAR_RE.finditer(text):
                    raw = m.group(1).strip()
                    valid = verhoeff_validate(raw)
                    candidates.append(RawDetection(
                        category="AADHAAR",
                        raw_value=raw,
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+checksum",
                        validation_status="checksum_valid" if valid else "checksum_invalid",
                        risk_level="high" if valid else "low",
                        note=(
                            "Matches 12-digit Aadhaar format and passed Verhoeff checksum (does not prove identity)."
                            if valid
                            else "Matches 12-digit spacing pattern but failed Verhoeff checksum."
                        ),
                    ))

            # 2. Card numbers (Layer 1 + Luhn Layer 2)
            if "CARD_NUMBER" in enabled:
                for m in self._CARD_RE.finditer(text):
                    raw = m.group(1).strip()
                    digits = re.sub(r"\D", "", raw)
                    if not (13 <= len(digits) <= 19):
                        continue
                    ctx_window = text[max(0, m.start(1) - 40) : min(len(text), m.end(1) + 40)].lower()
                    has_card_ctx = any(k in ctx_window for k in ("card", "visa", "mastercard", "rupay", "debit", "credit", "amex"))
                    valid = luhn_validate(raw)
                    if valid and (len(digits) in (15, 16) or has_card_ctx):
                        candidates.append(RawDetection(
                            category="CARD_NUMBER",
                            raw_value=raw,
                            block_index=blk_idx,
                            start_offset=m.start(1),
                            end_offset=m.end(1),
                            location=location,
                            page=page,
                            detection_method="pattern+checksum",
                            validation_status="checksum_valid",
                            risk_level="high",
                            note="Passed Luhn mod-10 checksum validation.",
                        ))
                    elif has_card_ctx and not valid:
                        candidates.append(RawDetection(
                            category="CARD_NUMBER",
                            raw_value=raw,
                            block_index=blk_idx,
                            start_offset=m.start(1),
                            end_offset=m.end(1),
                            location=location,
                            page=page,
                            detection_method="pattern+context",
                            validation_status="checksum_invalid",
                            risk_level="low",
                            note="Near card keyword but failed Luhn checksum.",
                        ))

            # 3. PAN (strict Indian entity-code PAN or context-labeled PAN)
            if "PAN" in enabled:
                pan_spans: set[tuple[int, int]] = set()
                for m in self._PAN_STRICT_RE.finditer(text):
                    pan_spans.add((m.start(1), m.end(1)))
                    candidates.append(RawDetection(
                        category="PAN",
                        raw_value=m.group(1),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+format",
                        validation_status="format_valid",
                        risk_level="high",
                        note="Matches Indian PAN format (10-char alphanumeric with valid holder code).",
                    ))
                for m in self._PAN_CTX_RE.finditer(text):
                    span = (m.start(1), m.end(1))
                    if span in pan_spans:
                        continue
                    val = m.group(1).upper()
                    valid_holder = val[3] in "ABCFGHLJPT"
                    candidates.append(RawDetection(
                        category="PAN",
                        raw_value=m.group(1),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+context",
                        validation_status="format_valid" if valid_holder else "contextual",
                        risk_level="high",
                        note="Matches PAN-labeled 10-character alphanumeric identifier.",
                    ))

            # 4. IFSC
            if "IFSC" in enabled:
                for m in self._IFSC_RE.finditer(text):
                    candidates.append(RawDetection(
                        category="IFSC",
                        raw_value=m.group(1),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+format",
                        validation_status="format_valid",
                        risk_level="medium",
                    ))

            # 5. Email
            if "EMAIL" in enabled:
                for m in self._EMAIL_RE.finditer(text):
                    candidates.append(RawDetection(
                        category="EMAIL",
                        raw_value=m.group(1),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern",
                        validation_status="format_valid",
                        risk_level="medium",
                    ))

            # 6. Indian Mobile
            if "INDIAN_MOBILE" in enabled:
                for m in self._MOBILE_RE.finditer(text):
                    raw = m.group(1).strip()
                    digits = re.sub(r"\D", "", raw)[-10:]
                    candidates.append(RawDetection(
                        category="INDIAN_MOBILE",
                        raw_value=raw,
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+normalize",
                        validation_status="format_valid",
                        risk_level="high",
                        note=f"Matched Indian mobile (+91-{mask_sensitive_value(digits, 'INDIAN_MOBILE')}).",
                    ))

            # 7. Context-guided identifiers
            if "PASSPORT" in enabled:
                for m in self._PASSPORT_CTX_RE.finditer(text):
                    candidates.append(RawDetection(
                        category="PASSPORT",
                        raw_value=m.group(1).strip(),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+context",
                        validation_status="format_valid",
                        risk_level="high",
                    ))

            if "BANK_ACCOUNT" in enabled:
                for m in self._BANK_CTX_RE.finditer(text):
                    candidates.append(RawDetection(
                        category="BANK_ACCOUNT",
                        raw_value=m.group(1).strip(),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+context",
                        validation_status="contextual",
                        risk_level="high",
                    ))

            if "DOB" in enabled:
                for m in self._DOB_CTX_RE.finditer(text):
                    candidates.append(RawDetection(
                        category="DOB",
                        raw_value=m.group(1).strip(),
                        block_index=blk_idx,
                        start_offset=m.start(1),
                        end_offset=m.end(1),
                        location=location,
                        page=page,
                        detection_method="pattern+context",
                        validation_status="contextual",
                        risk_level="medium",
                    ))

            if "STUDENT_REG_NO" in enabled:
                for m in self._STUDENT_REG_RE.finditer(text):
                    val = m.group(1).strip()
                    if any(ch.isdigit() for ch in val):
                        candidates.append(RawDetection(
                            category="STUDENT_REG_NO",
                            raw_value=val,
                            block_index=blk_idx,
                            start_offset=m.start(1),
                            end_offset=m.end(1),
                            location=location,
                            page=page,
                            detection_method="pattern+context",
                            validation_status="contextual",
                            risk_level="medium",
                        ))

            if "EMPLOYEE_ID" in enabled:
                for m in self._EMP_ID_RE.finditer(text):
                    val = m.group(1).strip()
                    if any(ch.isdigit() for ch in val):
                        candidates.append(RawDetection(
                            category="EMPLOYEE_ID",
                            raw_value=val,
                            block_index=blk_idx,
                            start_offset=m.start(1),
                            end_offset=m.end(1),
                            location=location,
                            page=page,
                            detection_method="pattern+context",
                            validation_status="contextual",
                            risk_level="medium",
                        ))

            if "ADDRESS" in enabled:
                for pat in (self._ADDRESS_CTX_RE, self._ADDRESS_PIN_RE):
                    for m in pat.finditer(text):
                        matched = m.group(1)
                        val = matched.strip(" .,;")
                        start_offset = m.start(1) + len(matched) - len(matched.lstrip(" .,;"))
                        if len(val) >= 10:
                            candidates.append(RawDetection(
                                category="ADDRESS",
                                raw_value=val,
                                block_index=blk_idx,
                                start_offset=start_offset,
                                end_offset=start_offset + len(val),
                                location=location,
                                page=page,
                                detection_method="pattern+context",
                                validation_status="contextual",
                                risk_level="medium",
                            ))

            if "PERSON_NAME" in enabled:
                for m in self._NAME_CTX_RE.finditer(text):
                    val = m.group(1).strip()
                    if val.lower() not in _NER_STOP_WORDS and len(val) >= 3:
                        candidates.append(RawDetection(
                            category="PERSON_NAME",
                            raw_value=val,
                            block_index=blk_idx,
                            start_offset=m.start(1),
                            end_offset=m.end(1),
                            location=location,
                            page=page,
                            detection_method="pattern+context",
                            validation_status="contextual",
                            risk_level="medium",
                        ))
            if enabled.intersection({"PERSON_NAME", "ADDRESS"}):
                for m in self._INDIC_NAME_CTX_RE.finditer(text):
                    val = m.group(1).strip()
                    label_prefix = text[m.start(0) : m.start(1)]
                    is_addr = ("पता" in label_prefix) or ("முகவரி" in label_prefix)
                    target_cat = "ADDRESS" if is_addr else "PERSON_NAME"
                    if target_cat in enabled and len(val) >= 2:
                        candidates.append(RawDetection(
                            category=target_cat,
                            raw_value=val,
                            block_index=blk_idx,
                            start_offset=m.start(1),
                            end_offset=m.end(1),
                            location=location,
                            page=page,
                            detection_method="pattern+context",
                            validation_status="contextual",
                            risk_level="medium",
                            note="Detected via Unicode Hindi/Tamil context label.",
                        ))

            # 8. Custom patterns
            for rule_name, pat, risk in compiled_custom:
                for m in pat.finditer(text, timeout=0.1):
                    group = 1 if m.lastindex and m.group(1) is not None else 0
                    matched = m.group(group)
                    val = matched.strip()
                    s_off = m.start(group) + len(matched) - len(matched.lstrip())
                    e_off = s_off + len(val)
                    if val.strip():
                        candidates.append(RawDetection(
                            category="CUSTOM_PATTERN",
                            raw_value=val,
                            block_index=blk_idx,
                            start_offset=s_off,
                            end_offset=e_off,
                            location=location,
                            page=page,
                            detection_method="custom",
                            validation_status="pattern_matched",
                            risk_level=risk,
                            note=f"Matched custom rule '{rule_name}'.",
                        ))

            # 9. Layer 3 Local NER (Presidio + spaCy restricted to PERSON/LOCATION)
            if ner_engine is not None and len(text) <= 25000:
                ner_entities = []
                if "PERSON_NAME" in enabled:
                    ner_entities.append("PERSON")
                if "ADDRESS" in enabled:
                    ner_entities.append("LOCATION")
                if ner_entities:
                    try:
                        ner_results = ner_engine.analyze(text=text, language="en", entities=ner_entities)
                        for r in ner_results:
                            if r.score < 0.65:
                                continue
                            val = text[r.start:r.end].strip()
                            if len(val) < 3 or val.lower() in _NER_STOP_WORDS:
                                continue
                            if any(ch.isdigit() for ch in val) and r.entity_type == "PERSON":
                                continue
                            cat = "PERSON_NAME" if r.entity_type == "PERSON" else "ADDRESS"
                            if cat == "ADDRESS" and len(val) < 6:
                                continue
                            candidates.append(RawDetection(
                                category=cat,
                                raw_value=val,
                                block_index=blk_idx,
                                start_offset=r.start,
                                end_offset=r.end,
                                location=location,
                                page=page,
                                detection_method="ner_spacy",
                                validation_status="ner_detected",
                                risk_level="medium" if cat == "PERSON_NAME" else "low",
                                note="Detected by local Presidio + spaCy NER; verify before redacting.",
                            ))
                    except Exception:
                        pass

        consolidated = self._consolidate(candidates)
        return consolidated, ner_active, ner_provider

    @staticmethod
    def _consolidate(candidates: list[RawDetection]) -> list[RawDetection]:
        """Deduplicate and resolve overlapping spans deterministically."""
        # Deduplicate exact spans by keeping highest priority
        best_exact: dict[tuple[int, int, int, str], RawDetection] = {}
        for det in candidates:
            key = (det.block_index, det.start_offset, det.end_offset, det.category)
            existing = best_exact.get(key)
            if not existing or _CATEGORY_PRIORITY.get(det.category, 0) > _CATEGORY_PRIORITY.get(existing.category, 0):
                best_exact[key] = det

        # Sort by block, checksum validity, priority desc, span length desc, then start offset
        ordered = sorted(
            best_exact.values(),
            key=lambda d: (
                d.block_index,
                0 if d.validation_status == "checksum_valid" else (2 if d.validation_status == "checksum_invalid" else 1),
                -_CATEGORY_PRIORITY.get(d.category, 0),
                -(d.end_offset - d.start_offset),
                d.start_offset,
            ),
        )

        accepted_by_block: dict[int, list[RawDetection]] = {}
        final_list: list[RawDetection] = []
        for det in ordered:
            blk_accepted = accepted_by_block.setdefault(det.block_index, [])
            overlaps = any(
                not (det.end_offset <= other.start_offset or det.start_offset >= other.end_offset)
                for other in blk_accepted
            )
            if overlaps:
                continue
            blk_accepted.append(det)
            final_list.append(det)

        final_list.sort(key=lambda d: (d.block_index, d.start_offset))
        return final_list
