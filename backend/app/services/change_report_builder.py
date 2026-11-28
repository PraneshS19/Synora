import io
from datetime import datetime
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from app.models.schemas import ChangeJobResponse
from app.utils import safe_download_filename


def _set_cell_bg(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    tc_pr.append(shd)


def build_change_report(job: ChangeJobResponse, out_format: str) -> tuple[bytes, str, str]:
    """
    Build a ChangeLens comparison report in 'json', 'txt', or 'docx'.
    Returns (file_bytes, content_type, safe_filename).
    """
    fmt = out_format.lower().lstrip(".")
    orig_stem = job.originalFileName.rsplit(".", 1)[0] if "." in job.originalFileName else job.originalFileName
    rev_stem = job.revisedFileName.rsplit(".", 1)[0] if "." in job.revisedFileName else job.revisedFileName
    base_name = safe_download_filename(f"changelens_{orig_stem}_vs_{rev_stem}", fallback="changelens_report")

    if fmt == "json":
        payload = job.model_dump_json(indent=2).encode("utf-8")
        return payload, "application/json; charset=utf-8", f"{base_name}.json"

    if fmt == "docx":
        return _build_docx_report(job), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", f"{base_name}.docx"

    return _build_txt_report(job), "text/plain; charset=utf-8", f"{base_name}.txt"


def _build_txt_report(job: ChangeJobResponse) -> bytes:
    s = job.summary
    lines: list[str] = [
        "SYNORA ChangeLens — Document Comparison Report",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"Original Version: {job.originalFileName}",
        f"Revised Version:  {job.revisedFileName}",
        "",
    ]
    if s:
        lines.extend([
            "Summary",
            "-------",
            f"Similarity: {s.similarityPercent}%",
            f"Blocks (Original -> Revised): {s.totalBlocksOriginal} -> {s.totalBlocksRevised}",
            f"Unchanged: {s.unchangedCount} | Added: {s.addedCount} | Removed: {s.removedCount} | Modified: {s.modifiedCount} | Moved: {s.movedCount}",
            f"Word Delta: +{s.wordsAdded} added / -{s.wordsRemoved} removed",
            "",
        ])

    lines.append("Detailed Changes")
    lines.append("----------------")
    changed_items = [it for it in job.items if it.changeType != "unchanged"]
    if not changed_items:
        lines.append("No substantive differences detected. Documents match.")
    else:
        for it in changed_items:
            tag = it.changeType.upper()
            loc_o = it.originalLocation or "—"
            loc_r = it.revisedLocation or "—"
            lines.append(f"[{tag}] ({it.blockType}) Original: {loc_o} | Revised: {loc_r}")
            if it.changeType == "added":
                lines.append(f"  + {it.revisedText or ''}")
            elif it.changeType == "removed":
                lines.append(f"  - {it.originalText or ''}")
            elif it.changeType == "moved":
                lines.append(f"  -> Moved content: {it.revisedText or it.originalText or ''}")
            elif it.changeType == "modified":
                inline = "".join(
                    f"[+{t.text}+]" if t.type == "added" else (f"[-{t.text}-]" if t.type == "removed" else t.text)
                    for t in it.tokens
                )
                lines.append(f"  ~ Inline Diff: {inline}")
            lines.append("")

    return "\n".join(lines).encode("utf-8")


def _build_docx_report(job: ChangeJobResponse) -> bytes:
    doc = docx.Document()
    for section in doc.sections:
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    title_p = doc.add_paragraph()
    title_run = title_p.add_run("SYNORA ChangeLens — Document Comparison Report")
    title_run.bold = True
    title_run.font.size = Pt(16)
    title_run.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

    meta_p = doc.add_paragraph()
    meta_run = meta_p.add_run(
        f"Original: {job.originalFileName}   |   Revised: {job.revisedFileName}   |   Generated: {datetime.now().strftime('%d %B %Y %H:%M')}"
    )
    meta_run.font.size = Pt(9.5)
    meta_run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    if job.summary:
        s = job.summary
        doc.add_heading("Comparison Summary", level=1)
        tbl = doc.add_table(rows=2, cols=6)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.style = "Table Grid"
        headers = ["Similarity", "Added", "Removed", "Modified", "Moved", "Words (+/-)"]
        vals = [
            f"{s.similarityPercent}%",
            str(s.addedCount),
            str(s.removedCount),
            str(s.modifiedCount),
            str(s.movedCount),
            f"+{s.wordsAdded} / -{s.wordsRemoved}",
        ]
        for idx, h in enumerate(headers):
            c = tbl.rows[0].cells[idx]
            _set_cell_bg(c, "F3F4F6")
            r = c.paragraphs[0].add_run(h)
            r.bold = True
            r.font.size = Pt(9.5)
        for idx, v in enumerate(vals):
            r = tbl.rows[1].cells[idx].paragraphs[0].add_run(v)
            r.font.size = Pt(9.5)

    doc.add_heading("Detected Changes", level=1)
    changed_items = [it for it in job.items if it.changeType != "unchanged"]
    if not changed_items:
        p = doc.add_paragraph("No differences were detected between the two documents.")
        p.runs[0].font.size = Pt(10.5)
    else:
        for it in changed_items:
            hdr = doc.add_paragraph()
            hdr.paragraph_format.space_before = Pt(6)
            hdr.paragraph_format.space_after = Pt(2)
            badge = hdr.add_run(f"[{it.changeType.upper()}] ")
            badge.bold = True
            badge.font.size = Pt(10)
            if it.changeType == "added":
                badge.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)
            elif it.changeType == "removed":
                badge.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
            elif it.changeType == "modified":
                badge.font.color.rgb = RGBColor(0xB4, 0x53, 0x09)
            else:
                badge.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)

            loc_str = f"Original: {it.originalLocation or '—'} → Revised: {it.revisedLocation or '—'}"
            loc_run = hdr.add_run(loc_str)
            loc_run.font.size = Pt(9)
            loc_run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

            body = doc.add_paragraph()
            body.paragraph_format.space_after = Pt(4)
            if it.changeType == "added":
                r = body.add_run(it.revisedText or "")
                r.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)
                r.font.size = Pt(10)
            elif it.changeType == "removed":
                r = body.add_run(it.originalText or "")
                r.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
                r.font.strike = True
                r.font.size = Pt(10)
            elif it.changeType == "moved":
                r = body.add_run(it.revisedText or it.originalText or "")
                r.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
                r.font.size = Pt(10)
            elif it.changeType == "modified":
                for tok in it.tokens:
                    r = body.add_run(tok.text)
                    r.font.size = Pt(10)
                    if tok.type == "added":
                        r.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)
                        r.bold = True
                    elif tok.type == "removed":
                        r.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
                        r.font.strike = True

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
