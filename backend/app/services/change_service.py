import difflib
import json
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from fastapi import HTTPException

from app.models.schemas import (
    ChangeItem,
    ChangeJobResponse,
    ChangeSummary,
    DiffToken,
)
from app.services.extractor import DocumentExtractor
from app.services.storage import storage_service
from app.utils import sanitize_error_message


@dataclass
class ComparisonUnit:
    text: str
    norm_text: str
    location: str
    block_type: str


def _normalize_text(text: str, ignore_whitespace: bool = True) -> str:
    """Normalize Unicode NFC and optionally collapse redundant whitespace without altering numbers/punctuation."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = (
        normalized.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00a0", " ")
    )
    if ignore_whitespace:
        normalized = re.sub(r"[ \t]+", " ", normalized)
        normalized = re.sub(r"\r\n|\r", "\n", normalized)
        normalized = "\n".join(line.strip() for line in normalized.splitlines() if line.strip())
    return normalized.strip()


def _tokenize_for_word_diff(text: str) -> list[str]:
    """Split text into word/number/punctuation/whitespace tokens preserving Unicode scripts."""
    return re.findall(r"\S+|\s+", text)


def compute_word_diff(old_text: str, new_text: str) -> tuple[list[DiffToken], int, int]:
    """Compute token-level diff using SequenceMatcher and count words added/removed."""
    old_tokens = _tokenize_for_word_diff(old_text)
    new_tokens = _tokenize_for_word_diff(new_text)
    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    diff_tokens: list[DiffToken] = []
    words_added = 0
    words_removed = 0

    def _count_words(toks: list[str]) -> int:
        return sum(1 for t in toks if t.strip())

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            joined = "".join(old_tokens[i1:i2])
            if joined:
                diff_tokens.append(DiffToken(type="equal", text=joined))
        elif tag == "delete":
            removed_slice = old_tokens[i1:i2]
            joined = "".join(removed_slice)
            if joined:
                diff_tokens.append(DiffToken(type="removed", text=joined))
                words_removed += _count_words(removed_slice)
        elif tag == "insert":
            added_slice = new_tokens[j1:j2]
            joined = "".join(added_slice)
            if joined:
                diff_tokens.append(DiffToken(type="added", text=joined))
                words_added += _count_words(added_slice)
        elif tag == "replace":
            removed_slice = old_tokens[i1:i2]
            added_slice = new_tokens[j1:j2]
            rem_str = "".join(removed_slice)
            add_str = "".join(added_slice)
            if rem_str:
                diff_tokens.append(DiffToken(type="removed", text=rem_str))
                words_removed += _count_words(removed_slice)
            if add_str:
                diff_tokens.append(DiffToken(type="added", text=add_str))
                words_added += _count_words(added_slice)

    return diff_tokens, words_added, words_removed


def _count_non_ws_words(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


class ChangeService:
    def __init__(self):
        self.storage = storage_service

    @staticmethod
    def extract_comparison_units(file_path: Path, ignore_whitespace: bool = True) -> list[ComparisonUnit]:
        """Extract ordered structural units with page/section/paragraph/table locations."""
        ext = file_path.suffix.lower()
        units: list[ComparisonUnit] = []

        if ext == ".docx":
            blocks = DocumentExtractor.extract_structured_docx(file_path)
            current_section = "Document Body"
            para_counter = 0
            i = 0
            n = len(blocks)
            while i < n:
                blk = blocks[i]
                if blk.block_type == "heading":
                    current_section = blk.text[:60]
                    units.append(ComparisonUnit(
                        text=blk.text,
                        norm_text=_normalize_text(blk.text, ignore_whitespace),
                        location=f"Heading {blk.block_level or 1} · {current_section}",
                        block_type="heading",
                    ))
                    i += 1
                elif blk.block_type == "table_cell":
                    tbl_idx = blk.table_index
                    rows_map: dict[int, list[str]] = {}
                    while i < n and blocks[i].block_type == "table_cell" and blocks[i].table_index == tbl_idx:
                        r_idx = blocks[i].row_index or 0
                        rows_map.setdefault(r_idx, []).append(blocks[i].text.strip())
                        i += 1
                    for r_idx in sorted(rows_map.keys()):
                        row_text = " | ".join(c for c in rows_map[r_idx] if c)
                        if row_text:
                            units.append(ComparisonUnit(
                                text=row_text,
                                norm_text=_normalize_text(row_text, ignore_whitespace),
                                location=f"{current_section} · Table {(tbl_idx or 0) + 1} Row {r_idx + 1}",
                                block_type="table_row",
                            ))
                else:
                    para_counter += 1
                    units.append(ComparisonUnit(
                        text=blk.text,
                        norm_text=_normalize_text(blk.text, ignore_whitespace),
                        location=f"{current_section} · Paragraph {para_counter}",
                        block_type="bullet" if blk.block_type == "bullet" else "paragraph",
                    ))
                    i += 1
        elif ext == ".pdf":
            passages = DocumentExtractor.extract_from_path(file_path)
            for p in passages:
                page_label = f"Page {p.page}" if p.page else (p.section or "Document")
                # Split page text into paragraphs/lines cleanly
                raw_paras = [seg.strip() for seg in re.split(r"\n\s*\n", p.text) if seg.strip()]
                if len(raw_paras) == 1 and "\n" in raw_paras[0]:
                    # Split multi-line pages by logical lines when double-newlines weren't emitted by pypdf
                    lines = [ln.strip() for ln in raw_paras[0].splitlines() if ln.strip()]
                    raw_paras = lines
                for idx, para in enumerate(raw_paras, start=1):
                    units.append(ComparisonUnit(
                        text=para,
                        norm_text=_normalize_text(para, ignore_whitespace),
                        location=f"{page_label} · Block {idx}",
                        block_type="paragraph",
                    ))
        else:
            passages = DocumentExtractor.extract_from_path(file_path)
            for idx, p in enumerate(passages, start=1):
                lines_or_para = p.text.strip()
                is_heading = bool(re.match(r"^(?:#{1,6}\s+|\d+\.\s+[A-Z]|Section\s+\d+)", lines_or_para))
                units.append(ComparisonUnit(
                    text=lines_or_para,
                    norm_text=_normalize_text(lines_or_para, ignore_whitespace),
                    location=p.section or f"Paragraph {idx}",
                    block_type="heading" if is_heading else "paragraph",
                ))

        return [u for u in units if u.norm_text]

    def compare_documents(
        self,
        original_file_id: str,
        revised_file_id: str,
        ignore_whitespace: bool = True,
        detect_moves: bool = True,
    ) -> ChangeJobResponse:
        orig_rec = self.storage.get_file_record(original_file_id, expected_module="change")
        if not orig_rec:
            raise HTTPException(status_code=404, detail=f"Original file '{original_file_id}' not found.")
        rev_rec = self.storage.get_file_record(revised_file_id, expected_module="change")
        if not rev_rec:
            raise HTTPException(status_code=404, detail=f"Revised file '{revised_file_id}' not found.")

        orig_path = self.storage.get_file_path(original_file_id)
        rev_path = self.storage.get_file_path(revised_file_id)
        if not orig_path or not orig_path.exists():
            raise HTTPException(status_code=404, detail=f"Original file '{orig_rec['original_name']}' is missing on disk.")
        if not rev_path or not rev_path.exists():
            raise HTTPException(status_code=404, detail=f"Revised file '{rev_rec['original_name']}' is missing on disk.")

        job_id = str(uuid.uuid4())
        try:
            orig_units = self.extract_comparison_units(orig_path, ignore_whitespace=ignore_whitespace)
            rev_units = self.extract_comparison_units(rev_path, ignore_whitespace=ignore_whitespace)
        except Exception as exc:
            err = sanitize_error_message(str(exc))
            raise HTTPException(status_code=400, detail=err)

        orig_norms = [u.norm_text for u in orig_units]
        rev_norms = [u.norm_text for u in rev_units]

        matcher = difflib.SequenceMatcher(None, orig_norms, rev_norms, autojunk=False)
        raw_items: list[dict] = []

        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                for oi, rj in zip(range(i1, i2), range(j1, j2)):
                    raw_items.append({
                        "changeType": "unchanged",
                        "orig_idx": oi,
                        "rev_idx": rj,
                        "orig": orig_units[oi],
                        "rev": rev_units[rj],
                        "similarity": 1.0,
                    })
            elif tag == "delete":
                for oi in range(i1, i2):
                    raw_items.append({
                        "changeType": "removed",
                        "orig_idx": oi,
                        "rev_idx": None,
                        "orig": orig_units[oi],
                        "rev": None,
                        "similarity": 0.0,
                    })
            elif tag == "insert":
                for rj in range(j1, j2):
                    raw_items.append({
                        "changeType": "added",
                        "orig_idx": None,
                        "rev_idx": rj,
                        "orig": None,
                        "rev": rev_units[rj],
                        "similarity": 0.0,
                    })
            elif tag == "replace":
                # Pair most similar blocks within the replace hunk as 'modified'
                old_indices = list(range(i1, i2))
                new_indices = list(range(j1, j2))
                pairs: list[tuple[float, int, int]] = []
                for oi in old_indices:
                    old_words = set(re.findall(r"\w+", orig_units[oi].norm_text.lower()))
                    for rj in new_indices:
                        new_words = set(re.findall(r"\w+", rev_units[rj].norm_text.lower()))
                        char_ratio = difflib.SequenceMatcher(
                            None, orig_units[oi].norm_text, rev_units[rj].norm_text, autojunk=False
                        ).ratio()
                        union_len = len(old_words | new_words)
                        word_jaccard = (len(old_words & new_words) / union_len) if union_len else 0.0
                        if char_ratio >= 0.55 and (word_jaccard >= 0.25 or char_ratio >= 0.72):
                            pairs.append((char_ratio, oi, rj))
                pairs.sort(key=lambda x: x[0], reverse=True)

                matched_old: set[int] = set()
                matched_new: set[int] = set()
                hunk_entries: list[tuple[int, int, dict]] = []
                for ratio, oi, rj in pairs:
                    if oi in matched_old or rj in matched_new:
                        continue
                    matched_old.add(oi)
                    matched_new.add(rj)
                    hunk_entries.append((
                        oi,
                        rj,
                        {
                            "changeType": "modified",
                            "orig_idx": oi,
                            "rev_idx": rj,
                            "orig": orig_units[oi],
                            "rev": rev_units[rj],
                            "similarity": round(ratio, 3),
                        },
                    ))
                for oi in old_indices:
                    if oi not in matched_old:
                        hunk_entries.append((
                            oi,
                            10**9,
                            {
                                "changeType": "removed",
                                "orig_idx": oi,
                                "rev_idx": None,
                                "orig": orig_units[oi],
                                "rev": None,
                                "similarity": 0.0,
                            },
                        ))
                for rj in new_indices:
                    if rj not in matched_new:
                        hunk_entries.append((
                            10**9,
                            rj,
                            {
                                "changeType": "added",
                                "orig_idx": None,
                                "rev_idx": rj,
                                "orig": None,
                                "rev": rev_units[rj],
                                "similarity": 0.0,
                            },
                        ))
                hunk_entries.sort(key=lambda t: (t[0], t[1]))
                raw_items.extend(entry for _, _, entry in hunk_entries)

        # Optional passage movement detection across removed/added entries
        if detect_moves:
            removed_indices = [idx for idx, it in enumerate(raw_items) if it["changeType"] == "removed"]
            added_indices = [idx for idx, it in enumerate(raw_items) if it["changeType"] == "added"]
            move_candidates: list[tuple[float, int, int]] = []
            for r_pos in removed_indices:
                o_unit: ComparisonUnit = raw_items[r_pos]["orig"]
                if len(o_unit.norm_text) < 12:
                    continue
                for a_pos in added_indices:
                    n_unit: ComparisonUnit = raw_items[a_pos]["rev"]
                    if len(n_unit.norm_text) < 12:
                        continue
                    if o_unit.norm_text == n_unit.norm_text:
                        move_candidates.append((1.0, r_pos, a_pos))
                    else:
                        ratio = difflib.SequenceMatcher(
                            None, o_unit.norm_text, n_unit.norm_text, autojunk=False
                        ).ratio()
                        if ratio >= 0.90:
                            move_candidates.append((ratio, r_pos, a_pos))
            move_candidates.sort(key=lambda x: x[0], reverse=True)
            used_rem: set[int] = set()
            used_add: set[int] = set()
            drop_indices: set[int] = set()
            for ratio, r_pos, a_pos in move_candidates:
                if r_pos in used_rem or a_pos in used_add:
                    continue
                used_rem.add(r_pos)
                used_add.add(a_pos)
                # Convert the added slot into a 'moved' item (in revised order) and drop the old removed slot
                raw_items[a_pos] = {
                    "changeType": "moved",
                    "orig_idx": raw_items[r_pos]["orig_idx"],
                    "rev_idx": raw_items[a_pos]["rev_idx"],
                    "orig": raw_items[r_pos]["orig"],
                    "rev": raw_items[a_pos]["rev"],
                    "similarity": round(ratio, 3),
                }
                drop_indices.add(r_pos)
            if drop_indices:
                raw_items = [it for idx, it in enumerate(raw_items) if idx not in drop_indices]

        items: list[ChangeItem] = []
        unchanged_count = 0
        added_count = 0
        removed_count = 0
        modified_count = 0
        moved_count = 0
        words_added = 0
        words_removed = 0

        for idx, entry in enumerate(raw_items, start=1):
            ctype = entry["changeType"]
            orig_u: Optional[ComparisonUnit] = entry["orig"]
            rev_u: Optional[ComparisonUnit] = entry["rev"]
            tokens: list[DiffToken] = []

            if ctype == "unchanged":
                unchanged_count += 1
            elif ctype == "added":
                added_count += 1
                if rev_u:
                    words_added += _count_non_ws_words(rev_u.text)
                    tokens = [DiffToken(type="added", text=rev_u.text)]
            elif ctype == "removed":
                removed_count += 1
                if orig_u:
                    words_removed += _count_non_ws_words(orig_u.text)
                    tokens = [DiffToken(type="removed", text=orig_u.text)]
            elif ctype == "modified":
                modified_count += 1
                if orig_u and rev_u:
                    tokens, wa, wr = compute_word_diff(orig_u.text, rev_u.text)
                    words_added += wa
                    words_removed += wr
            elif ctype == "moved":
                moved_count += 1
                if orig_u and rev_u and orig_u.norm_text != rev_u.norm_text:
                    tokens, wa, wr = compute_word_diff(orig_u.text, rev_u.text)
                    words_added += wa
                    words_removed += wr

            items.append(ChangeItem(
                id=f"chg-{idx}",
                changeType=ctype,
                originalText=orig_u.text if orig_u else None,
                revisedText=rev_u.text if rev_u else None,
                originalLocation=orig_u.location if orig_u else None,
                revisedLocation=rev_u.location if rev_u else None,
                blockType=(rev_u or orig_u).block_type if (rev_u or orig_u) else "paragraph",
                tokens=tokens,
                similarity=entry["similarity"],
            ))

        full_orig = "\n".join(orig_norms)
        full_rev = "\n".join(rev_norms)
        if full_orig == full_rev:
            overall_sim = 100.0
        else:
            overall_sim = round(
                difflib.SequenceMatcher(None, full_orig, full_rev, autojunk=False).ratio() * 100.0,
                1,
            )

        summary = ChangeSummary(
            totalBlocksOriginal=len(orig_units),
            totalBlocksRevised=len(rev_units),
            unchangedCount=unchanged_count,
            addedCount=added_count,
            removedCount=removed_count,
            modifiedCount=modified_count,
            movedCount=moved_count,
            wordsAdded=words_added,
            wordsRemoved=words_removed,
            similarityPercent=overall_sim,
        )

        limitations = [
            "Comparison evaluates extracted text blocks, headings, and tables. Purely visual styling (fonts, colors, embedded images) is not compared."
        ]
        if Path(orig_rec["original_name"]).suffix.lower() != Path(rev_rec["original_name"]).suffix.lower():
            limitations.append(
                f"Cross-format comparison ({Path(orig_rec['original_name']).suffix.lower()} vs {Path(rev_rec['original_name']).suffix.lower()}) compares normalized structural text blocks."
            )

        response = ChangeJobResponse(
            id=job_id,
            status="completed",
            originalFileId=original_file_id,
            revisedFileId=revised_file_id,
            originalFileName=orig_rec["original_name"],
            revisedFileName=rev_rec["original_name"],
            ignoreWhitespace=ignore_whitespace,
            detectMoves=detect_moves,
            summary=summary,
            items=items,
            limitations=limitations,
        )

        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO change_jobs (id, status, original_file_id, revised_file_id, original_name, revised_name, result_json, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    "completed",
                    original_file_id,
                    revised_file_id,
                    orig_rec["original_name"],
                    rev_rec["original_name"],
                    response.model_dump_json(),
                    None,
                ),
            )
            conn.commit()

        return self.get_job(job_id) or response

    def get_job(self, job_id: str) -> Optional[ChangeJobResponse]:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM change_jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if not row or not row["result_json"]:
                return None
            data = json.loads(row["result_json"])
            data["createdAt"] = row["created_at"]
            return ChangeJobResponse(**data)

    def delete_job(self, job_id: str) -> bool:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM change_jobs WHERE id = ?", (job_id,))
            if not cursor.fetchone():
                return False
            cursor.execute("DELETE FROM change_jobs WHERE id = ?", (job_id,))
            conn.commit()
        return True


change_service = ChangeService()
