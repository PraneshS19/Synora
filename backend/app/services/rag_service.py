import json
import re
import uuid
import numpy as np
from typing import Optional
from fastapi import HTTPException

from app.services.storage import storage_service
from app.services.extractor import DocumentExtractor
from app.providers.embeddings import get_embedding_provider
from app.providers.llm import get_llm_provider, LocalExtractiveLLMProvider
from app.utils import sanitize_error_message
from app.models.schemas import (
    CollectionResponse,
    QuestionResponse,
    Citation,
)

class RagService:
    def __init__(self):
        self.storage = storage_service

    @staticmethod
    def _split_long_text(text: str, max_chars: int = 800) -> list[str]:
        """Split long text along paragraph and sentence boundaries without losing content."""
        if len(text) <= max_chars:
            return [text]
        paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
        chunks: list[str] = []
        for para in paragraphs:
            if len(para) <= max_chars:
                chunks.append(para)
                continue
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
            buf = ""
            for sent in sentences:
                if len(sent) > max_chars:
                    if buf:
                        chunks.append(buf)
                        buf = ""
                    for i in range(0, len(sent), max_chars):
                        part = sent[i : i + max_chars].strip()
                        if part:
                            chunks.append(part)
                elif not buf:
                    buf = sent
                elif len(buf) + 1 + len(sent) <= max_chars:
                    buf = f"{buf} {sent}"
                else:
                    chunks.append(buf)
                    buf = sent
            if buf:
                chunks.append(buf)
        return chunks or [text[:max_chars]]

    def create_collection(self, name: str, file_ids: list[str]) -> CollectionResponse:
        collection_id = str(uuid.uuid4())
        
        # Verify files exist in storage and belong to 'rag' module
        valid_files = []
        for fid in file_ids:
            record = self.storage.get_file_record(fid, expected_module="rag")
            if not record:
                raise HTTPException(status_code=404, detail=f"Uploaded file '{fid}' not found.")
            valid_files.append(record)

        # Get active embedding provider early to record metadata
        embedding_provider = get_embedding_provider()

        # Record initial collection state with embedding metadata
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO rag_collections (id, name, status, embedding_provider, embedding_dim, embedding_model)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    collection_id,
                    name,
                    "indexing",
                    embedding_provider.provider_name,
                    embedding_provider.dimension,
                    embedding_provider.model_name
                )
            )
            for fid in file_ids:
                cursor.execute(
                    "INSERT INTO rag_collection_files (collection_id, file_id) VALUES (?, ?)",
                    (collection_id, fid)
                )
            conn.commit()

        try:
            chunks_to_insert = []
            chunk_texts = []
            
            for file_rec in valid_files:
                file_path = self.storage.get_file_path(file_rec["id"])
                if not file_path or not file_path.exists():
                    raise RuntimeError(f"File '{file_rec['original_name']}' is missing on disk.")

                passages = DocumentExtractor.extract_from_path(file_path)
                
                # Chunk passages if they are too long (> 800 characters)
                for passage in passages:
                    for sub in self._split_long_text(passage.text, max_chars=800):
                        chunk_id = str(uuid.uuid4())
                        chunks_to_insert.append({
                            "id": chunk_id,
                            "file_id": file_rec["id"],
                            "file_name": file_rec["original_name"],
                            "page_number": passage.page,
                            "section_title": passage.section,
                            "text": sub,
                        })
                        chunk_texts.append(sub)

            if not chunk_texts:
                raise RuntimeError("No readable text could be extracted from the selected documents.")

            # Generate embeddings
            embeddings = embedding_provider.embed_documents(chunk_texts)

            # Store chunks and embeddings in SQLite
            with self.storage._get_connection() as conn:
                cursor = conn.cursor()
                for idx, chunk in enumerate(chunks_to_insert):
                    emb_json = json.dumps(embeddings[idx])
                    cursor.execute(
                        """
                        INSERT INTO rag_chunks (id, collection_id, file_id, chunk_index, page_number, section_title, text, embedding_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            chunk["id"],
                            collection_id,
                            chunk["file_id"],
                            idx,
                            chunk["page_number"],
                            chunk["section_title"],
                            chunk["text"],
                            emb_json
                        )
                    )
                cursor.execute(
                    "UPDATE rag_collections SET status = 'ready' WHERE id = ?",
                    (collection_id,)
                )
                conn.commit()

            return CollectionResponse(
                id=collection_id,
                name=name,
                status="ready",
                fileCount=len(valid_files),
                chunkCount=len(chunks_to_insert),
                embeddingProvider=embedding_provider.provider_name,
                embeddingDim=embedding_provider.dimension
            )

        except Exception as e:
            with self.storage._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE rag_collections SET status = 'failed' WHERE id = ?", (collection_id,))
                conn.commit()
            raise HTTPException(status_code=400, detail=f"Failed to create collection: {sanitize_error_message(str(e))}")

    def list_collections(self) -> list[CollectionResponse]:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM rag_collections ORDER BY created_at DESC, rowid DESC")
            ids = [row["id"] for row in cursor.fetchall()]
        return [col for cid in ids if (col := self.get_collection(cid)) is not None]

    def delete_collection(self, collection_id: str) -> bool:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM rag_collections WHERE id = ?", (collection_id,))
            if not cursor.fetchone():
                return False
            cursor.execute("DELETE FROM rag_chunks WHERE collection_id = ?", (collection_id,))
            cursor.execute("DELETE FROM rag_collection_files WHERE collection_id = ?", (collection_id,))
            cursor.execute("DELETE FROM rag_collections WHERE id = ?", (collection_id,))
            conn.commit()
        return True

    def get_collection(self, collection_id: str) -> Optional[CollectionResponse]:
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM rag_collections WHERE id = ?", (collection_id,))
            col = cursor.fetchone()
            if not col:
                return None
            cursor.execute("SELECT COUNT(DISTINCT file_id) FROM rag_collection_files WHERE collection_id = ?", (collection_id,))
            file_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM rag_chunks WHERE collection_id = ?", (collection_id,))
            chunk_count = cursor.fetchone()[0]

            col_keys = col.keys()
            return CollectionResponse(
                id=col["id"],
                name=col["name"],
                status=col["status"],
                fileCount=file_count,
                chunkCount=chunk_count,
                embeddingProvider=col["embedding_provider"] if "embedding_provider" in col_keys else None,
                embeddingDim=col["embedding_dim"] if "embedding_dim" in col_keys else None
            )

    def answer_question(self, collection_id: str, question: str) -> QuestionResponse:
        col = self.get_collection(collection_id)
        if not col:
            raise HTTPException(status_code=404, detail="Collection not found.")
        if col.status != "ready":
            raise HTTPException(status_code=400, detail=f"Collection is not ready (status: {col.status}).")

        # Retrieve chunks for collection
        with self.storage._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT rc.id, rc.file_id, uf.original_name, rc.page_number, rc.section_title, rc.text,
                       rc.embedding_json, collections.embedding_model
                FROM rag_chunks rc
                JOIN uploaded_files uf ON rc.file_id = uf.id
                JOIN rag_collections collections ON rc.collection_id = collections.id
                WHERE rc.collection_id = ?
                """,
                (collection_id,)
            )
            rows = cursor.fetchall()

        if not rows:
            return QuestionResponse(
                answer="No documents or passages were indexed in this collection.",
                citations=[],
                evidenceFound=False
            )

        # Verify embedding model compatibility before calculating similarities
        embedding_provider = get_embedding_provider()
        stored_model = rows[0]["embedding_model"]
        if (
            (col.embeddingDim and embedding_provider.dimension != col.embeddingDim)
            or (stored_model and embedding_provider.model_name != stored_model)
            or (col.embeddingProvider and embedding_provider.provider_name != col.embeddingProvider)
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Embedding configuration mismatch: Collection '{col.name}' was indexed using "
                    f"'{col.embeddingProvider or 'unknown'}' ({col.embeddingDim}-dimensional vectors), "
                    f"but active provider is '{embedding_provider.provider_name}' ({embedding_provider.dimension}-dimensional vectors). "
                    f"Switch EMBEDDING_PROVIDER back to '{col.embeddingProvider}' or rebuild the collection index."
                )
            )

        # Calculate cosine similarity
        q_emb = np.array(embedding_provider.embed_query(question))

        chunk_data = []
        for row in rows:
            emb = np.array(json.loads(row["embedding_json"]))
            # Cosine similarity between normalized vectors
            sim = float(np.dot(q_emb, emb))
            chunk_data.append((sim, row))

        chunk_data.sort(key=lambda x: x[0], reverse=True)

        # Evidence threshold: reject clearly unrelated queries
        best_sim = chunk_data[0][0]
        sim_threshold = 0.62 if embedding_provider.provider_name == "sentence_transformers" else 0.08
        if best_sim < sim_threshold:
            return QuestionResponse(
                answer="No sufficient evidence was found in the private collection to answer this question.",
                citations=[],
                evidenceFound=False,
                providerUsed=embedding_provider.__class__.__name__
            )

        top_chunks = chunk_data[:4]
        llm_provider = get_llm_provider()
        if isinstance(llm_provider, LocalExtractiveLLMProvider):
            matches = llm_provider.extract(question, [row["text"] for _, row in top_chunks])
            if not matches and embedding_provider.provider_name == "sentence_transformers" and best_sim >= 0.65:
                matches = [(0, top_chunks[0][1]["text"])]
            answer = " ".join(sentence for _, sentence in matches) or llm_provider.NO_EVIDENCE
            return QuestionResponse(
                answer=answer,
                citations=[
                    Citation(
                        fileId=row["file_id"], name=row["original_name"], page=row["page_number"],
                        section=row["section_title"], excerpt=sentence,
                    )
                    for index, sentence in matches
                    for row in [top_chunks[index][1]]
                ],
                evidenceFound=bool(matches),
                providerUsed=llm_provider.__class__.__name__,
            )
        
        # Build citations
        citations: list[Citation] = []
        context_parts: list[str] = []
        for sim, row in top_chunks:
            excerpt = row["text"][:220].strip()
            if len(row["text"]) > 220:
                excerpt += "…"
            citations.append(Citation(
                fileId=row["file_id"],
                name=row["original_name"],
                page=row["page_number"],
                section=row["section_title"],
                excerpt=excerpt
            ))
            context_parts.append(f"[{row['original_name']} | Page {row['page_number'] or 'N/A'}]: {row['text']}")

        context_str = "\n\n".join(context_parts)
        prompt = f"Context:\n{context_str}\n\nQuestion: {question}"
        system_instruction = (
            "You are a strict institutional document assistant. Answer the question using ONLY the provided evidence. "
            "Do not guess or assume. If the context does not state the answer, reply that evidence is insufficient."
        )

        answer = llm_provider.generate(prompt, system_instruction=system_instruction)

        # Check if answer indicates lack of evidence
        is_evidence_found = bool(answer) and (
            "not contain sufficient evidence" not in answer.lower()
            and "no direct statement was found" not in answer.lower()
            and "no sufficient evidence" not in answer.lower()
            and "insufficient evidence" not in answer.lower()
        )

        return QuestionResponse(
            answer=answer,
            citations=citations if is_evidence_found else [],
            evidenceFound=is_evidence_found,
            providerUsed=llm_provider.__class__.__name__
        )

rag_service = RagService()
