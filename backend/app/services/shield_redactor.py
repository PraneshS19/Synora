import io
import re
import shutil
import threading
import zipfile
from pathlib import Path
from typing import Optional

import docx
from defusedxml.ElementTree import fromstring
from docx.oxml.ns import qn

from app.config import settings
from app.models.schemas import ShieldVerificationReport
from app.services.extractor import DocumentExtractor
from app.services.shield_detector import mask_sensitive_value

_OCR_LOCK = threading.Lock()
_RAPID_OCR = None


def _get_rapid_ocr():
    global _RAPID_OCR
    with _OCR_LOCK:
        if _RAPID_OCR is None:
            from rapidocr_onnxruntime import RapidOCR
            _RAPID_OCR = RapidOCR()
        return _RAPID_OCR


def _run_local_ocr_on_pixmap(pix) -> tuple[list[tuple[list[list[float]], str]], str]:
    """
    Run local OCR on a PyMuPDF Pixmap.
    Returns ([(bbox_4pts, text), ...], provider_name).
    """
    if settings.SHIELD_OCR_PROVIDER == "none":
        return [], "none"

    # Prefer pytesseract if Tesseract binary is installed and configured (or auto), else RapidOCR
    if settings.SHIELD_OCR_PROVIDER in ("auto", "tesseract") and shutil.which("tesseract"):
        try:
            import pytesseract
            from PIL import Image

            img = Image.open(io.BytesIO(pix.tobytes("png")))
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            lines_map: dict[tuple[int, int, int], list[tuple[int, int, int, int, str]]] = {}
            n = len(data["text"])
            for i in range(n):
                txt = (data["text"][i] or "").strip()
                if not txt:
                    continue
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
                lines_map.setdefault(key, []).append((x, y, x + w, y + h, txt))
            entries = []
            for words in lines_map.values():
                x0 = min(w[0] for w in words)
                y0 = min(w[1] for w in words)
                x1 = max(w[2] for w in words)
                y1 = max(w[3] for w in words)
                line_txt = " ".join(w[4] for w in words)
                entries.append(([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], line_txt))
            return entries, "tesseract"
        except Exception:
            if settings.SHIELD_OCR_PROVIDER == "tesseract":
                return [], "tesseract_failed"

    if settings.SHIELD_OCR_PROVIDER in ("auto", "rapidocr"):
        try:
            ocr = _get_rapid_ocr()
            result, _ = ocr(pix.tobytes("png"))
            if not result:
                return [], "rapidocr"
            return [(item[0], item[1]) for item in result if item[1]], "rapidocr"
        except Exception:
            return [], "rapidocr_failed"

    return [], "none"


def extract_shield_blocks(file_path: Path) -> dict:
    """
    Extract text blocks + source locations + structural warnings for IndicShield.
    For PDFs with image-only pages, uses local OCR when available.
    """
    ext = file_path.suffix.lower()
    blocks: list[dict] = []
    unsupported: list[str] = []
    ocr_used = False
    ocr_provider = "none"

    if ext == ".txt":
        passages = DocumentExtractor.extract_from_path(file_path)
        for idx, p in enumerate(passages, start=1):
            blocks.append({
                "text": p.text,
                "location": p.section or f"Paragraph {idx}",
                "page": None,
                "kind": "paragraph",
            })
        return {
            "blocks": blocks,
            "unsupported": unsupported,
            "ocr_used": False,
            "ocr_provider": "none",
        }

    if ext == ".docx":
        doc = docx.Document(str(file_path))
        with zipfile.ZipFile(file_path, "r") as zf:
            names = set(zf.namelist())
            tags: set[str] = set()
            has_external_links = False
            has_custom_content = False
            for name in names:
                if name.startswith("word/") and name.endswith(".xml"):
                    tags.update(node.tag for node in fromstring(zf.read(name)).iter())
                if name.endswith(".rels"):
                    has_external_links |= any(
                        node.get("TargetMode") == "External" for node in fromstring(zf.read(name)).iter()
                    )
                if name.startswith("customXml/") and name.endswith(".xml"):
                    root = fromstring(zf.read(name))
                    empty_bibliography = (
                        root.tag == "{http://schemas.openxmlformats.org/officeDocument/2006/bibliography}Sources"
                        and not len(root) and not (root.text or "").strip()
                        and root.attrib == {"SelectedStyle": "/APA.XSL", "StyleName": "APA"}
                    )
                    properties = root.tag == "{http://schemas.openxmlformats.org/officeDocument/2006/customXml}datastoreItem"
                    has_custom_content |= not (empty_bibliography or properties)
            if any(name.startswith("word/comments") for name in names):
                unsupported.append("DOCX comments detected.")
            if tags.intersection(qn(f"w:{tag}") for tag in ("ins", "del", "moveFrom", "moveTo")):
                unsupported.append("Tracked changes detected.")
            if qn("w:txbxContent") in tags:
                unsupported.append("Floating text boxes detected.")
            if qn("w:vanish") in tags or qn("w:webHidden") in tags:
                unsupported.append("Hidden text formatting detected.")
            if has_custom_content or any(name.startswith(("word/embeddings/", "word/media/")) for name in names):
                unsupported.append("Embedded objects, images or custom XML detected.")
            if has_external_links:
                unsupported.append("External links or linked resources detected.")

        para_idx = 0
        for p in doc.paragraphs:
            if p.text.strip():
                para_idx += 1
                blocks.append({
                    "text": p.text,
                    "location": f"Paragraph {para_idx}",
                    "page": None,
                    "kind": "paragraph",
                })
        for t_idx, tbl in enumerate(doc.tables, start=1):
            for r_idx, row in enumerate(tbl.rows, start=1):
                for c_idx, cell in enumerate(row.cells, start=1):
                    if cell.text.strip():
                        blocks.append({
                            "text": cell.text,
                            "location": f"Table {t_idx} [R{r_idx}, C{c_idx}]",
                            "page": None,
                            "kind": "table_cell",
                        })
        for s_idx, sec in enumerate(doc.sections, start=1):
            for hf_label, hf in (
                (f"Header {s_idx}", sec.header),
                (f"Footer {s_idx}", sec.footer),
                (f"First-Page Header {s_idx}", sec.first_page_header),
                (f"First-Page Footer {s_idx}", sec.first_page_footer),
            ):
                if hf is None:
                    continue
                for p in hf.paragraphs:
                    if p.text.strip():
                        blocks.append({
                            "text": p.text,
                            "location": hf_label,
                            "page": None,
                            "kind": "header_footer",
                        })

        if not blocks:
            raise RuntimeError(f"No readable text could be extracted from DOCX '{file_path.name}'.")
        return {
            "blocks": blocks,
            "unsupported": unsupported,
            "ocr_used": False,
            "ocr_provider": "none",
        }

    if ext == ".pdf":
        import pymupdf

        with pymupdf.open(str(file_path)) as doc:
            if doc.needs_pass:
                raise RuntimeError(f"PDF '{file_path.name}' is password-protected or encrypted and cannot be scanned.")
            if len(doc) > settings.MAX_PDF_PAGES:
                raise RuntimeError(f"PDF '{file_path.name}' exceeds page limit of {settings.MAX_PDF_PAGES} pages.")

            if doc.embfile_names():
                unsupported.append("PDF file attachments detected; attachments will be stripped on redaction.")
            if any(len(list(page.widgets() or [])) > 0 for page in doc):
                unsupported.append("Interactive PDF form fields (widgets) detected; form field data may require flattening.")

            for page_idx, page in enumerate(doc, start=1):
                txt = (page.get_text("text") or "").strip()
                if page.rotation:
                    unsupported.append(f"Page {page_idx} has {page.rotation}° rotation; bounding-box redactions mapped in rotated coordinates.")
                page_images = page.get_images(full=True)
                if txt:
                    blocks.append({
                        "text": txt,
                        "location": f"Page {page_idx}",
                        "page": page_idx,
                        "kind": "pdf_text",
                    })
                    if page_images:
                        unsupported.append(
                            f"Page {page_idx} contains {len(page_images)} embedded image(s) alongside text; running OCR check on embedded image layer."
                        )
                        pix = page.get_pixmap(dpi=200)
                        ocr_lines, prov = _run_local_ocr_on_pixmap(pix)
                        if ocr_lines:
                            ocr_used = True
                            ocr_provider = prov
                            # Only append OCR lines that introduce tokens absent from extracted text
                            novel_lines = [lt for _, lt in ocr_lines if lt.strip() and lt.strip() not in txt]
                            if novel_lines:
                                blocks.append({
                                    "text": "\n".join(novel_lines),
                                    "location": f"Page {page_idx} (Embedded Image OCR)",
                                    "page": page_idx,
                                    "kind": "pdf_ocr",
                                })
                else:
                    # Scanned page: attempt local OCR
                    pix = page.get_pixmap(dpi=200)
                    ocr_lines, prov = _run_local_ocr_on_pixmap(pix)
                    if ocr_lines:
                        ocr_used = True
                        ocr_provider = prov
                        joined = "\n".join(line_txt for _, line_txt in ocr_lines)
                        blocks.append({
                            "text": joined,
                            "location": f"Page {page_idx} (OCR)",
                            "page": page_idx,
                            "kind": "pdf_ocr",
                        })

        if not blocks:
            raise RuntimeError(
                f"No readable text could be extracted from PDF '{file_path.name}' "
                "even after local OCR fallback."
            )
        return {
            "blocks": blocks,
            "unsupported": unsupported,
            "ocr_used": ocr_used,
            "ocr_provider": ocr_provider,
        }

    raise ValueError(f"Unsupported format for IndicShield: {ext}")


def _replace_paragraph_spans_preserving_runs(paragraph, targets: list[tuple[str, str]]) -> int:
    """
    Replace target strings inside a python-docx paragraph even when split across multiple
    formatting runs or hyperlink children, preserving surrounding run formatting.
    Returns count of replacements made.
    """
    full_text = paragraph.text
    if not full_text:
        return 0

    spans: list[tuple[int, int, str]] = []
    for raw, repl in targets:
        if not raw:
            continue
        start = 0
        while True:
            idx = full_text.find(raw, start)
            if idx == -1:
                break
            spans.append((idx, idx + len(raw), repl))
            start = idx + len(raw)
    if not spans:
        return 0

    # Merge/remove overlapping spans keeping earlier/longer ones
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    merged: list[tuple[int, int, str]] = []
    for s in spans:
        if not merged or s[0] >= merged[-1][1]:
            merged.append(s)

    # Collect all <w:t> elements inside the paragraph (including hyperlinks) in document order
    t_elements = list(paragraph._element.xpath(".//w:t"))
    if not t_elements:
        return 0

    # Map character positions to (t_element_index, local_char_index)
    t_ranges: list[tuple[int, int, object]] = []
    cursor = 0
    for t_el in t_elements:
        t_val = t_el.text or ""
        t_ranges.append((cursor, cursor + len(t_val), t_el))
        cursor += len(t_val)

    # Apply replacements from right to left so indices remain valid
    for s_start, s_end, repl in reversed(merged):
        placed = False
        for r_start, r_end, t_el in t_ranges:
            if r_end <= s_start or r_start >= s_end:
                continue
            t_val = t_el.text or ""
            local_start = max(0, s_start - r_start)
            local_end = min(len(t_val), s_end - r_start)
            if not placed:
                t_el.text = t_val[:local_start] + repl + t_val[local_end:]
                placed = True
            else:
                t_el.text = t_val[:local_start] + t_val[local_end:]
            if t_el.text and (t_el.text[0].isspace() or t_el.text[-1].isspace()):
                t_el.set(qn("xml:space"), "preserve")

    return len(merged)


def build_sanitized_txt(
    blocks: list[dict],
    selected_findings: list[dict],
    manual_terms: list[str],
    out_path: Path,
) -> int:
    """Write a UTF-8 sanitized plain-text file replacing selected spans and manual terms."""
    by_block: dict[int, list[tuple[int, int, str]]] = {}
    for f in selected_findings:
        b_idx = f["blockIndex"]
        label = f["category"]
        by_block.setdefault(b_idx, []).append((f["startOffset"], f["endOffset"], f"[REDACTED:{label}]"))

    out_lines: list[str] = []
    replacements = 0

    for idx, blk in enumerate(blocks):
        txt = blk["text"]
        spans = list(by_block.get(idx, []))

        for term in manual_terms:
            t = term.strip()
            if not t:
                continue
            pos = 0
            while True:
                found = txt.find(t, pos)
                if found == -1:
                    break
                spans.append((found, found + len(t), "[REDACTED:MANUAL]"))
                pos = found + len(t)

        # Merge overlapping spans before replacement so neither target leaves a fragment.
        spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
        clean_spans: list[tuple[int, int, str]] = []
        for sp in spans:
            if not clean_spans or sp[0] >= clean_spans[-1][1]:
                clean_spans.append(sp)
            else:
                start, end, marker = clean_spans[-1]
                clean_spans[-1] = (start, max(end, sp[1]), marker)

        for s_start, s_end, marker in reversed(clean_spans):
            txt = txt[:s_start] + marker + txt[s_end:]
            replacements += 1

        out_lines.append(f"--- {blk['location']} ---")
        out_lines.append(txt)
        out_lines.append("")

    out_path.write_text("\n".join(out_lines), encoding="utf-8")
    return replacements


def redact_and_verify_document(
    source_path: Path,
    blocks: list[dict],
    selected_findings: list[dict],
    manual_terms: list[str],
    output_format: str,
    redacted_dir: Path,
    job_id: str,
) -> tuple[Optional[Path], Optional[Path], ShieldVerificationReport]:
    """
    Apply true redaction to a copy of the source document (never mutating source_path),
    always produce a sanitized TXT fallback if needed, and verify the exported output.
    """
    ext = source_path.suffix.lower()
    raw_targets: list[tuple[str, str]] = []
    seen_raw: set[str] = set()

    for f in selected_findings:
        raw_val = f["rawValue"]
        if raw_val and raw_val not in seen_raw:
            seen_raw.add(raw_val)
            raw_targets.append((raw_val, f"[REDACTED:{f['category']}]"))
    for term in manual_terms:
        t = term.strip()
        if t and t not in seen_raw:
            seen_raw.add(t)
            raw_targets.append((t, "[REDACTED:MANUAL]"))

    # Longer strings first so substrings don't break longer phrases
    raw_targets.sort(key=lambda pair: len(pair[0]), reverse=True)
    selected_values = [pair[0] for pair in raw_targets]

    sanitized_txt_path = redacted_dir / f"{job_id}_sanitized.txt"
    txt_repl_count = build_sanitized_txt(blocks, selected_findings, manual_terms, sanitized_txt_path)
    text_report = verify_redacted_file(
        sanitized_txt_path,
        selected_values=selected_values,
        selected_count=len(selected_values),
        redacted_count=txt_repl_count,
        unmapped_count=0,
        output_format="txt",
        extra_warnings=[],
    )
    if not text_report.passed:
        sanitized_txt_path.unlink()
        sanitized_txt_path = None

    if output_format == "txt" or ext == ".txt":
        return sanitized_txt_path, sanitized_txt_path, text_report

    if ext == ".docx":
        out_docx_path = redacted_dir / f"{job_id}_redacted.docx"
        warnings: list[str] = []
        redacted_count = 0

        doc = docx.Document(str(source_path))
        for p in doc.paragraphs:
            redacted_count += _replace_paragraph_spans_preserving_runs(p, raw_targets)
        for tbl in doc.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        redacted_count += _replace_paragraph_spans_preserving_runs(p, raw_targets)
        for sec in doc.sections:
            for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
                if hf is None:
                    continue
                for p in hf.paragraphs:
                    redacted_count += _replace_paragraph_spans_preserving_runs(p, raw_targets)

        # Scrub document core metadata
        cp = doc.core_properties
        cp.author = ""
        cp.last_modified_by = ""
        cp.comments = ""
        cp.keywords = ""
        cp.subject = ""
        cp.title = ""

        # Check for tracked changes / textboxes / comments in saved archive
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        with zipfile.ZipFile(buf, "r") as zin, zipfile.ZipFile(out_docx_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "word/comments.xml":
                    warnings.append("Removed word/comments.xml from exported DOCX.")
                    continue
                data = zin.read(item.filename)
                if item.filename.endswith(".rels"):
                    rels_str = data.decode("utf-8", errors="ignore")
                    for raw, marker in raw_targets:
                        if raw in rels_str:
                            rels_str = rels_str.replace(raw, marker)
                            redacted_count += 1
                    data = rels_str.encode("utf-8")
                elif item.filename == "word/document.xml":
                    xml_str = data.decode("utf-8", errors="ignore")
                    if "<w:ins " in xml_str or "<w:del " in xml_str:
                        warnings.append("Document contains tracked changes; verify revision history is clean or use sanitized TXT.")
                    if "<w:txbxContent" in xml_str:
                        warnings.append("Document contains floating text boxes; verify text box content or use sanitized TXT.")
                    if "<w:vanish" in xml_str:
                        warnings.append("Document contains hidden text runs (<w:vanish/>); verify raw XML or use sanitized TXT.")
                zout.writestr(item, data)

        report = verify_redacted_file(
            out_docx_path,
            selected_values=selected_values,
            selected_count=len(selected_values),
            redacted_count=redacted_count,
            unmapped_count=0,
            output_format="docx",
            extra_warnings=warnings,
        )
        return out_docx_path, sanitized_txt_path, report

    if ext == ".pdf":
        import pymupdf

        out_pdf_path = redacted_dir / f"{job_id}_redacted.pdf"
        warnings: list[str] = []
        redacted_hits = 0
        unmapped_terms: list[str] = []
        mapped_terms: set[str] = set()

        with pymupdf.open(str(source_path)) as doc:
            for page in doc:
                page_txt = (page.get_text("text") or "").strip()
                page_rects: list[tuple[pymupdf.Rect, str]] = []

                if page_txt:
                    for raw, marker in raw_targets:
                        rects = page.search_for(raw)
                        if not rects and len(raw.split()) > 1:
                            norm_raw = re.sub(r"\s+", " ", raw)
                            rects = page.search_for(norm_raw)
                        for r in rects:
                            page_rects.append((r, marker))
                            mapped_terms.add(raw)
                    if page.get_images(full=True):
                        pix = page.get_pixmap(dpi=200)
                        ocr_lines, _ = _run_local_ocr_on_pixmap(pix)
                        scale_x = page.rect.width / pix.width
                        scale_y = page.rect.height / pix.height
                        for bbox, line_txt in ocr_lines:
                            for raw, marker in raw_targets:
                                if raw in line_txt:
                                    xs = [pt[0] for pt in bbox]
                                    ys = [pt[1] for pt in bbox]
                                    rect = pymupdf.Rect(
                                        min(xs) * scale_x,
                                        min(ys) * scale_y,
                                        max(xs) * scale_x,
                                        max(ys) * scale_y,
                                    )
                                    page_rects.append((rect, marker))
                                    mapped_terms.add(raw)
                else:
                    # Scanned page OCR bounding-box redaction
                    pix = page.get_pixmap(dpi=200)
                    ocr_lines, _ = _run_local_ocr_on_pixmap(pix)
                    scale_x = page.rect.width / pix.width
                    scale_y = page.rect.height / pix.height
                    for bbox, line_txt in ocr_lines:
                        for raw, marker in raw_targets:
                            if raw in line_txt:
                                xs = [pt[0] for pt in bbox]
                                ys = [pt[1] for pt in bbox]
                                rect = pymupdf.Rect(
                                    min(xs) * scale_x,
                                    min(ys) * scale_y,
                                    max(xs) * scale_x,
                                    max(ys) * scale_y,
                                )
                                page_rects.append((rect, marker))
                                mapped_terms.add(raw)

                for rect, marker in page_rects:
                    page.add_redact_annot(rect, text="[REDACTED]", fill=(0, 0, 0), text_color=(1, 1, 1))
                    redacted_hits += 1

                if page_rects:
                    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)

                # Clear non-redaction annotations on page
                for annot in list(page.annots() or []):
                    page.delete_annot(annot)

            # Remove embedded files and scrub metadata
            attachments = list(doc.embfile_names())
            for emb_name in attachments:
                doc.embfile_del(emb_name)
            if attachments:
                warnings.append(f"Removed {len(attachments)} embedded file(s).")

            doc.set_metadata({})
            doc.del_xml_metadata()
            doc.scrub(
                metadata=True,
                xml_metadata=True,
                attached_files=True,
                embedded_files=True,
                hidden_text=True,
            )
            doc.set_metadata({"producer": f"PyMuPDF {pymupdf.version[0]} / MuPDF"})

            doc.save(str(out_pdf_path), garbage=4, deflate=True, clean=True)

        for val in selected_values:
            if val not in mapped_terms:
                unmapped_terms.append(val)

        if unmapped_terms:
            warnings.append(
                f"{len(unmapped_terms)} selected item(s) could not be mapped to PDF coordinates; "
                "use the sanitized TXT export or inspect PDF manually."
            )

        report = verify_redacted_file(
            out_pdf_path,
            selected_values=selected_values,
            selected_count=len(selected_values),
            redacted_count=redacted_hits,
            unmapped_count=len(unmapped_terms),
            output_format="pdf",
            extra_warnings=warnings,
        )
        return out_pdf_path, sanitized_txt_path, report

    raise ValueError(f"Unsupported document format for redaction: {ext}")


def verify_redacted_file(
    exported_path: Path,
    selected_values: list[str],
    selected_count: int,
    redacted_count: int,
    unmapped_count: int,
    output_format: str,
    extra_warnings: list[str],
) -> ShieldVerificationReport:
    """
    Reopen the exported sanitized file, re-extract searchable text, check metadata,
    and verify selected sensitive values are absent.
    """
    warnings = list(extra_warnings)
    metadata_cleared = True
    extracted_text = ""

    if output_format == "txt":
        extracted_text = exported_path.read_text(encoding="utf-8", errors="replace")
    elif output_format == "docx":
        doc = docx.Document(str(exported_path))
        parts: list[str] = [p.text for p in doc.paragraphs]
        for tbl in doc.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    parts.append(cell.text)
        for sec in doc.sections:
            for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
                if hf:
                    parts.extend(p.text for p in hf.paragraphs)
        extracted_text = "\n".join(parts)
        cp = doc.core_properties
        if any([cp.author, cp.last_modified_by, cp.comments, cp.keywords]):
            metadata_cleared = False
            warnings.append("Some DOCX core properties metadata remained populated.")
        # Also inspect raw DOCX XML (tracked changes, hidden text, textboxes, rels)
        with zipfile.ZipFile(exported_path, "r") as zf:
            for member in zf.namelist():
                if member.endswith(".xml") or member.endswith(".rels"):
                    raw_xml = zf.read(member).decode("utf-8")
                    extracted_text += "\n" + re.sub(r"<[^>]+>", " ", raw_xml)
    elif output_format == "pdf":
        import pymupdf
        with pymupdf.open(str(exported_path)) as doc:
            pages_txt: list[str] = []
            for page in doc:
                t = (page.get_text("text") or "").strip()
                if t:
                    pages_txt.append(t)
                if (not t) or page.get_images(full=True):
                    pix = page.get_pixmap(dpi=200)
                    ocr_lines, provider = _run_local_ocr_on_pixmap(pix)
                    if provider == "none" or provider.endswith("_failed"):
                        unmapped_count += 1
                        warnings.append("An exported image layer could not be checked with OCR. Original-format export is blocked.")
                    if ocr_lines:
                        pages_txt.append("\n".join(lt for _, lt in ocr_lines))
            # Inspect decompressed PDF content streams directly for residual leaked text
            for xref in range(1, doc.xref_length()):
                if doc.xref_is_stream(xref):
                    stream_bytes = doc.xref_stream(xref)
                    if stream_bytes:
                        pages_txt.append(stream_bytes.decode("latin-1", errors="ignore"))
            extracted_text = "\n".join(pages_txt)
            meta = doc.metadata or {}
            non_empty_meta = {
                key: value for key, value in meta.items()
                if value and key not in ("format", "encryption")
                and not (key == "producer" and value == f"PyMuPDF {pymupdf.version[0]} / MuPDF")
            }
            if non_empty_meta:
                metadata_cleared = False
                warnings.append("Some PDF metadata fields remained populated.")

    norm_extracted = re.sub(r"\s+", " ", extracted_text)
    residual_masked: list[str] = []
    for val in selected_values:
        norm_val = re.sub(r"\s+", " ", val.strip())
        if norm_val and (val in extracted_text or norm_val in norm_extracted):
            residual_masked.append(mask_sensitive_value(val, "CUSTOM_PATTERN"))

    # Re-run deterministic pattern detector on exported text (excluding [REDACTED:...] markers)
    cleaned_for_rescan = re.sub(r"\[REDACTED(?::[A-Z_]+)?\]", " ", extracted_text)
    from app.services.shield_detector import HybridPIIDetector

    rescan_detector = HybridPIIDetector()
    residual_dets, _, _ = rescan_detector.detect(
        [{"text": cleaned_for_rescan, "location": "Exported Output", "page": None}],
        categories=["AADHAAR", "PAN", "IFSC", "INDIAN_MOBILE", "EMAIL", "CARD_NUMBER"],
    )

    passed = (
        len(residual_masked) == 0
        and unmapped_count == 0
        and (selected_count == 0 or redacted_count > 0)
    )

    if passed:
        summary = (
            f"Verification passed for {output_format.upper()} export: all {selected_count} selected "
            f"sensitive value(s) are absent from extracted text"
            + (" and supported metadata was cleared." if metadata_cleared else ".")
            + " Automated checks cover supported text/OCR/metadata only and are not an absolute privacy guarantee; visually inspect before release."
        )
    else:
        summary = (
            f"Verification flagged unresolved risk(s) in {output_format.upper()} export: "
            f"{len(residual_masked)} residual value(s) and {unmapped_count} unmapped term(s). "
            "Automated checks cover supported text/metadata only and are not an absolute privacy guarantee; use sanitized TXT or inspect the original file."
        )

    if residual_dets:
        warnings.append(
            f"{len(residual_dets)} unselected or newly matched pattern(s) remain in the exported document."
        )

    return ShieldVerificationReport(
        passed=passed,
        selectedCount=selected_count,
        redactedCount=redacted_count,
        unmappedCount=unmapped_count,
        residualSelectedMatches=residual_masked,
        residualPatternDetections=len(residual_dets),
        metadataCleared=metadata_cleared,
        outputFormat=output_format,
        warnings=warnings,
        summary=summary,
    )
