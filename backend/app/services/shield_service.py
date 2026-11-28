import json
import logging
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional
from fastapi import HTTPException

from app.config import settings
from app.models.schemas import (
    CustomPatternRule,
    ShieldCategorySummary,
    ShieldFinding,
    ShieldJobResponse,
    ShieldRedactResponse,
    ShieldVerificationReport,
)
from app.services.shield_detector import (
    CATEGORY_LABELS,
    HybridPIIDetector,
    mask_sensitive_value,
)
from app.services.shield_redactor import extract_shield_blocks, redact_and_verify_document
from app.services.storage import storage_service


logger = logging.getLogger(__name__)


class ShieldService:
    def __init__(self):
        self.storage = storage_service
        self.detector = HybridPIIDetector()
        self.export_lock = threading.Lock()

    def scan_document(
        self,
        file_id: str,
        categories: Optional[list[str]] = None,
        custom_patterns: Optional[list[CustomPatternRule]] = None,
    ) -> ShieldJobResponse:
        rec = self.storage.get_file_record(file_id, expected_module="shield")
        if not rec:
            raise HTTPException(status_code=404, detail=f"Uploaded file '{file_id}' not found.")
        file_path = self.storage.get_file_path(file_id)
        if not file_path or not file_path.exists():
            raise HTTPException(status_code=404, detail="Uploaded document is missing on disk.")

        ext = Path(rec["original_name"]).suffix.lower()
        job_id = str(uuid.uuid4())

        try:
            extracted = extract_shield_blocks(file_path)
            blocks = extracted["blocks"]
            detections, ner_active, ner_provider = self.detector.detect(
                blocks, categories=categories, custom_patterns=custom_patterns
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="IndicShield could not scan the document. Check its format and protection settings.") from exc

        findings_public: list[ShieldFinding] = []
        raw_findings_map: dict[str, dict] = {}
        cat_counts: dict[str, dict[str, int]] = {}

        for idx, det in enumerate(detections, start=1):
            fid = f"pii-{idx}"
            masked = mask_sensitive_value(det.raw_value, det.category)
            label = CATEGORY_LABELS.get(det.category, det.category)

            # Default select high/medium findings; deselect invalid checksums by default
            default_selected = det.validation_status != "checksum_invalid"

            finding_obj = ShieldFinding(
                id=fid,
                category=det.category,
                categoryLabel=label,
                maskedPreview=masked,
                contextSnippet=masked,
                location=det.location,
                page=det.page,
                blockIndex=det.block_index,
                startOffset=det.start_offset,
                endOffset=det.end_offset,
                detectionMethod=det.detection_method,
                validationStatus=det.validation_status,
                riskLevel=det.risk_level,
                selected=default_selected,
                note=None if det.category == "CUSTOM_PATTERN" else det.note,
            )
            findings_public.append(finding_obj)
            raw_findings_map[fid] = {
                "id": fid,
                "category": det.category,
                "rawValue": det.raw_value,
                "blockIndex": det.block_index,
                "startOffset": det.start_offset,
                "endOffset": det.end_offset,
                "location": det.location,
            }

            bucket = cat_counts.setdefault(det.category, {"count": 0, "high": 0})
            bucket["count"] += 1
            if det.risk_level == "high":
                bucket["high"] += 1

        category_summary = [
            ShieldCategorySummary(
                category=cat,
                label=CATEGORY_LABELS.get(cat, cat),
                count=counts["count"],
                highRiskCount=counts["high"],
            )
            for cat, counts in sorted(cat_counts.items(), key=lambda x: -x[1]["count"])
        ]

        limitations = [
            "Automated PII detection and redaction verification are NOT an absolute privacy guarantee. Visually inspect exported documents before sharing.",
            "Checksum or format validation verifies identifier structure only and is not proof of identity or legal authenticity.",
            "Original uploaded files are never modified; redactions are written to a separate sanitized export.",
        ]
        if ner_active:
            limitations.append(
                f"Local NER ({ner_provider}) covers English contextual names/locations; non-Latin Indian scripts rely on pattern rules and manual redaction."
            )
        else:
            limitations.append(
                "Local spaCy NER model is unavailable; contextual names rely on salutation/label patterns. Install en_core_web_sm for full NER."
            )
        if extracted["ocr_used"]:
            limitations.append(
                f"Scanned PDF page(s) were processed using local OCR ({extracted['ocr_provider']}); verify OCR detections before redaction."
            )

        internal_payload = {
            "blocks": blocks,
            "rawFindings": raw_findings_map,
            "publicFindings": [f.model_dump() for f in findings_public],
            "categorySummary": [c.model_dump() for c in category_summary],
            "nerActive": ner_active,
            "nerProvider": ner_provider,
            "ocrUsed": extracted["ocr_used"],
            "ocrProvider": extracted["ocr_provider"],
            "unsupportedStructures": extracted["unsupported"],
            "limitations": limitations,
        }

        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO shield_jobs (
                    id, status, file_id, file_name, file_ext, scan_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (job_id, "scanned", file_id, rec["original_name"], ext, json.dumps(internal_payload)),
            )
            conn.commit()

        return self.get_job(job_id)

    def get_job(self, job_id: str) -> Optional[ShieldJobResponse]:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shield_jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if not row or not row["scan_json"]:
                return None

        scan_data = json.loads(row["scan_json"])
        verification = None
        if row["verification_json"]:
            verification = ShieldVerificationReport(**json.loads(row["verification_json"]))

        redacted_path = Path(row["redacted_path"]) if row["redacted_path"] else None
        sanitized_txt_path = Path(row["sanitized_txt_path"]) if row["sanitized_txt_path"] else None

        public_findings = [ShieldFinding(**finding) for finding in scan_data.get("publicFindings", [])]
        for finding in public_findings:
            # Old scans may still have unmasked surrounding text on disk.
            finding.contextSnippet = finding.maskedPreview
            if finding.category == "CUSTOM_PATTERN":
                finding.note = None
        return ShieldJobResponse(
            id=row["id"],
            status=row["status"],
            fileId=row["file_id"],
            fileName=f"document{row['file_ext']}",
            fileExt=row["file_ext"],
            findings=public_findings,
            categorySummary=[ShieldCategorySummary(**c) for c in scan_data.get("categorySummary", [])],
            totalFindings=len(scan_data.get("publicFindings", [])),
            nerActive=scan_data.get("nerActive", False),
            nerProvider=scan_data.get("nerProvider", "none"),
            ocrUsed=scan_data.get("ocrUsed", False),
            ocrProvider=scan_data.get("ocrProvider", "none"),
            unsupportedStructures=scan_data.get("unsupportedStructures", []),
            limitations=scan_data.get("limitations", []),
            redactionApplied=row["status"] == "redacted",
            redactedAvailable=bool(redacted_path and redacted_path.exists()),
            sanitizedTxtAvailable=bool(sanitized_txt_path and sanitized_txt_path.exists()),
            verification=verification,
            error=row["error"],
            createdAt=row["created_at"],
        )

    def redact_job(
        self,
        job_id: str,
        selected_finding_ids: list[str],
        manual_terms: list[str],
        output_format: str = "auto",
    ) -> ShieldRedactResponse:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shield_jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if not row or not row["scan_json"]:
                raise HTTPException(status_code=404, detail="IndicShield scan job not found.")

        scan_data = json.loads(row["scan_json"])
        source_path = self.storage.get_file_path(row["file_id"])
        if not source_path or not source_path.exists():
            raise HTTPException(status_code=404, detail="Original uploaded document is no longer available on disk.")

        raw_map: dict[str, dict] = scan_data.get("rawFindings", {})
        if set(selected_finding_ids) - raw_map.keys():
            raise HTTPException(status_code=400, detail="One or more selected findings do not belong to this scan.")
        selected_raw = [raw_map[fid] for fid in selected_finding_ids if fid in raw_map]
        clean_manual = [t.strip() for t in manual_terms if t and t.strip()]

        if not selected_raw and not clean_manual:
            raise HTTPException(
                status_code=400,
                detail="Select at least one detected finding or specify a manual term to redact.",
            )

        # Update selected flags in publicFindings and report deselected items explicitly
        selected_set = set(selected_finding_ids)
        deselected_count = 0
        for pf in scan_data.get("publicFindings", []):
            pf["selected"] = pf["id"] in selected_set
            if not pf["selected"]:
                deselected_count += 1

        artifact_id = str(uuid.uuid4())
        try:
            redacted_path, sanitized_txt_path, verification = redact_and_verify_document(
                source_path=source_path,
                blocks=scan_data["blocks"],
                selected_findings=selected_raw,
                manual_terms=clean_manual,
                output_format=output_format.lower(),
                redacted_dir=settings.REDACTED_DIR,
                job_id=artifact_id,
            )
            if row["file_ext"] == ".docx" and output_format.lower() == "auto" and scan_data.get("unsupportedStructures"):
                verification.passed = False
                verification.summary = "Original DOCX export is blocked because the document contains unsupported structures."
                verification.warnings.extend(scan_data["unsupportedStructures"])
            if deselected_count > 0:
                verification.warnings.append(
                    f"{deselected_count} detected finding(s) were not selected for redaction (e.g. deselected or invalid checksum) and remain unredacted."
                )
        except Exception as exc:
            self._delete_artifacts(settings.REDACTED_DIR.glob(f"{artifact_id}_*"))
            raise HTTPException(status_code=400, detail="IndicShield could not create a redacted export.") from exc

        if not verification.passed and redacted_path and redacted_path != sanitized_txt_path:
            self._delete_artifacts([redacted_path])
            redacted_path = None
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE shield_jobs
                SET status = 'redacted',
                    scan_json = ?,
                    redaction_json = ?,
                    verification_json = ?,
                    redacted_path = ?,
                    sanitized_txt_path = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    json.dumps(scan_data),
                    json.dumps({"selectedFindingIds": selected_finding_ids, "manualCount": len(clean_manual)}),
                    verification.model_dump_json(),
                    str(redacted_path) if redacted_path else None,
                    str(sanitized_txt_path) if sanitized_txt_path else None,
                    job_id,
                ),
            )
            conn.commit()

        self._delete_artifacts(Path(row[column]) for column in ("redacted_path", "sanitized_txt_path") if row[column])
        updated_job = self.get_job(job_id)
        return ShieldRedactResponse(job=updated_job, verification=verification)

    def get_verification(self, job_id: str) -> ShieldVerificationReport:
        job = self.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="IndicShield job not found.")
        if not job.verification:
            raise HTTPException(status_code=400, detail="Redaction has not been applied to this job yet.")
        return job.verification

    def get_download_artifact(self, job_id: str, kind: str = "redacted") -> tuple[bytes, str, str]:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shield_jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="IndicShield job not found.")

        job = self.get_job(job_id)

        if kind == "report":
            report_obj = {
                "generatedAt": datetime.now().isoformat(),
                "job": job.model_dump(),
            }
            return json.dumps(report_obj, indent=2).encode("utf-8"), "application/json; charset=utf-8", "shield-report.json"

        if kind == "sanitized_txt":
            txt_path = Path(row["sanitized_txt_path"]) if row["sanitized_txt_path"] else None
            if not txt_path or not txt_path.exists():
                raise HTTPException(status_code=404, detail="Sanitized text export is not available yet.")
            return txt_path.read_bytes(), "text/plain; charset=utf-8", "redacted-extracted-text.txt"

        # Default: redacted document in original format (reject unsafe original export if verification failed)
        if not job.verification:
            raise HTTPException(status_code=400, detail="Redaction has not been applied yet.")
        if not job.verification.passed or (
            job.verification.outputFormat == "docx" and job.unsupportedStructures
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Original-format redaction could not verify complete removal of all selected values. "
                    "Download the clearly labelled sanitized plain-text export (kind=sanitized_txt) instead."
                ),
            )
        red_path = Path(row["redacted_path"]) if row["redacted_path"] else None
        if not red_path or not red_path.exists():
            raise HTTPException(status_code=404, detail="Redacted file is unavailable.")

        out_ext = red_path.suffix.lower()
        if out_ext == ".pdf":
            mime = "application/pdf"
        elif out_ext == ".docx":
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            mime = "text/plain; charset=utf-8"

        fname = "redacted-extracted-text.txt" if out_ext == ".txt" else f"redacted{out_ext}"
        return red_path.read_bytes(), mime, fname

    def delete_job(self, job_id: str) -> bool:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT redacted_path, sanitized_txt_path FROM shield_jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if not row:
                return False
            for artifact in {Path(row[column]) for column in ("redacted_path", "sanitized_txt_path") if row[column]}:
                try:
                    artifact.unlink(missing_ok=True)
                except OSError as exc:
                    raise HTTPException(status_code=500, detail="Could not remove an IndicShield export.") from exc
            cursor.execute("DELETE FROM shield_jobs WHERE id = ?", (job_id,))
            conn.commit()
        return True

    @staticmethod
    def _delete_artifacts(paths):
        for path in set(paths):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove a superseded IndicShield export.")


shield_service = ShieldService()
