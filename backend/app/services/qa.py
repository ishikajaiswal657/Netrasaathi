from dataclasses import dataclass, field
import logging
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models.document import Document
from backend.app.schemas.document import CitationItem

logger = logging.getLogger("netrasaathi.qa")
settings = get_settings()

NO_PROCESSED_CONTENT_MSG = (
    "This document has no processed content yet. Please re-process or re-upload it."
)
NOT_FOUND_MSG = "I cannot find that in your document."


class PassageChunk:
    """Represents a searchable passage from an uploaded study document."""

    def __init__(
        self,
        page_number: int,
        block_type: str,
        title: str,
        text: str,
        block_index: int | None = None,
    ):
        self.page_number = page_number
        self.block_type = block_type
        self.title = title
        self.text = text.strip()
        self.block_index = block_index

    def to_search_text(self) -> str:
        return f"{self.title}. {self.text}".strip()

    def citation_label(self) -> str:
        if self.block_index is not None:
            return f"Page {self.page_number}, Block {self.block_index} ({self.title})"
        return f"Page {self.page_number} ({self.title})"


@dataclass
class QAResult:
    """Structured Q&A response returned by QAService."""

    answer: str
    grounded: bool
    citations: list[CitationItem] = field(default_factory=list)
    reason: str = ""

    @property
    def relevant_pages(self) -> list[int]:
        return sorted(list({c.page for c in self.citations}))


class QAService:
    """
    Intelligent Grounded Q&A Service for Netrasaathi.
    Combines intent resolution (summary, type-scoped, block/page navigation) with
    strict TF-IDF retrieval across document passages and grounded synthesis.
    """

    @classmethod
    def extract_document_passages(cls, document: Document) -> list[PassageChunk]:
        """Collects searchable text passages across all pages and explanation blocks of the document."""
        passages: list[PassageChunk] = []

        sorted_pages = sorted(document.pages or [], key=lambda p: p.page_number)
        for page in sorted_pages:
            # Add blocks if present
            if page.blocks:
                sorted_blocks = sorted(page.blocks, key=lambda b: b.order_index)
                for b in sorted_blocks:
                    if b.explanation_text and b.explanation_text.strip():
                        passages.append(
                            PassageChunk(
                                page_number=page.page_number,
                                block_type=b.block_type,
                                title=b.title or f"{b.block_type.capitalize()} Section {b.order_index}",
                                text=b.explanation_text,
                                block_index=b.order_index,
                            )
                        )
            # Add raw page text if blocks were not yet generated
            elif page.ocr_text and page.ocr_text.strip():
                paragraphs = [p.strip() for p in page.ocr_text.split("\n\n") if p.strip()]
                for idx, para in enumerate(paragraphs, start=1):
                    passages.append(
                        PassageChunk(
                            page_number=page.page_number,
                            block_type="text",
                            title=f"Page {page.page_number} Section {idx}",
                            text=para,
                            block_index=None,
                        )
                    )

        return passages

    @classmethod
    def retrieve_relevant_passages(
        cls,
        passages: list[PassageChunk],
        query: str,
        top_k: int = 3,
        threshold: float = 0.04,
    ) -> list[tuple[PassageChunk, float]]:
        """
        Calculates TF-IDF cosine similarity between the student query and all document passages.
        Returns top matching passages above the minimum relevance threshold.
        """
        if not passages or not query.strip():
            return []

        search_corpus = [p.to_search_text() for p in passages]

        try:
            vectorizer = TfidfVectorizer(
                stop_words="english",
                ngram_range=(1, 2),
                token_pattern=r"(?u)\b\w+\b",
            )
            tfidf_matrix = vectorizer.fit_transform(search_corpus)
            query_vec = vectorizer.transform([query])
            similarities = cosine_similarity(query_vec, tfidf_matrix).flatten()

            # Rank by score descending
            ranked_indices = similarities.argsort()[::-1]

            results: list[tuple[PassageChunk, float]] = []
            for idx in ranked_indices:
                score = float(similarities[idx])
                if score >= threshold:
                    results.append((passages[idx], score))
                    if len(results) >= top_k:
                        break

            return results
        except Exception as exc:
            logger.warning(f"TF-IDF retrieval fallback due to error: {exc}")
            q_terms = set(re.findall(r"\w+", query.lower()))
            fallback_results: list[tuple[PassageChunk, float]] = []
            for p in passages:
                p_lower = p.text.lower()
                matches = sum(1 for term in q_terms if term in p_lower)
                if matches > 0:
                    fallback_results.append((p, float(matches)))
            fallback_results.sort(key=lambda x: x[1], reverse=True)
            return fallback_results[:top_k]

    @classmethod
    def _build_citations(cls, passages: list[PassageChunk]) -> list[CitationItem]:
        """Builds deduplicated CitationItem records preserving reading order."""
        seen: set[tuple[int, int | None]] = set()
        citations: list[CitationItem] = []
        for p in passages:
            key = (p.page_number, p.block_index)
            if key not in seen:
                seen.add(key)
                citations.append(CitationItem(page=p.page_number, block_index=p.block_index))
        return citations

    @classmethod
    def _resolve_intent(
        cls,
        passages: list[PassageChunk],
        question: str,
        page_number: int | None,
        block_index: int | None,
    ) -> tuple[str | None, list[PassageChunk], QAResult | None]:
        """
        Lightweight intent resolver executed BEFORE TF-IDF retrieval.
        Returns (intent_reason, selected_passages, immediate_failure_result).
        """
        q_lower = question.lower().strip()
        all_pages = sorted({p.page_number for p in passages})
        default_page = page_number if page_number is not None else all_pages[0]

        page_match = re.search(r"\bpage\s*(?:#|no\.?\s*)?(\d+)\b", q_lower)
        explicit_page = int(page_match.group(1)) if page_match else None

        block_match = re.search(r"\bblock\s*(?:#|no\.?\s*)?(\d+)\b", q_lower)
        explicit_block = int(block_match.group(1)) if block_match else None

        # 1. Explicit block navigation ("explain block 2 again", "repeat block 3", etc.)
        if explicit_block is not None:
            target_page = explicit_page if explicit_page is not None else default_page
            page_passages = [p for p in passages if p.page_number == target_page]
            if not page_passages:
                return (
                    None,
                    [],
                    QAResult(
                        answer=(
                            f"Page {target_page} was not found in this document. "
                            f"This document has {len(all_pages)} page{'s' if len(all_pages) != 1 else ''}."
                        ),
                        grounded=False,
                        citations=[],
                        reason="page_not_found",
                    ),
                )

            matching = [p for p in page_passages if p.block_index == explicit_block]
            if not matching:
                total_blocks = len(page_passages)
                noun = "block" if total_blocks == 1 else "blocks"
                return (
                    None,
                    [],
                    QAResult(
                        answer=f"Block {explicit_block} does not exist on Page {target_page}. This page has only {total_blocks} {noun}.",
                        grounded=False,
                        citations=[],
                        reason="block_not_found",
                    ),
                )
            return "intent_block_navigation", matching, None

        # 2. Current / active block repeat ("this block", "current block", "again", "repeat")
        is_current_block_request = bool(
            re.search(r"\b(this block|current block|repeat this|say that again|read again)\b", q_lower)
            or q_lower.strip(" .?!,") in {"again", "repeat", "repeat please", "explain again"}
        )
        if is_current_block_request:
            target_page = explicit_page if explicit_page is not None else default_page
            page_passages = [p for p in passages if p.page_number == target_page]
            if not page_passages:
                return (
                    None,
                    [],
                    QAResult(
                        answer=(
                            f"Page {target_page} was not found in this document. "
                            f"This document has {len(all_pages)} page{'s' if len(all_pages) != 1 else ''}."
                        ),
                        grounded=False,
                        citations=[],
                        reason="page_not_found",
                    ),
                )

            target_block = block_index if block_index is not None else (page_passages[0].block_index or 1)
            matching = [p for p in page_passages if p.block_index == target_block]
            if not matching:
                matching = [page_passages[0]]
            return "intent_block_repeat", matching, None

        # 3. Explicit page navigation ("read page 2", "what is on page 3", "summarize page 2")
        if explicit_page is not None:
            page_passages = [p for p in passages if p.page_number == explicit_page]
            if not page_passages:
                return (
                    None,
                    [],
                    QAResult(
                        answer=(
                            f"Page {explicit_page} was not found in this document. "
                            f"This document has {len(all_pages)} page{'s' if len(all_pages) != 1 else ''}."
                        ),
                        grounded=False,
                        citations=[],
                        reason="page_not_found",
                    ),
                )
            return "intent_page_navigation", page_passages[:6], None

        # 4. Title-scoped request ("Explain <block title>" from dynamic sample chips)
        if page_number is not None:
            scoped = [p for p in passages if p.page_number == page_number]
        else:
            scoped = passages
        for p in scoped:
            clean_title = (p.title or "").strip().lower()
            if len(clean_title) >= 4 and clean_title in q_lower:
                return "intent_block_title", [p], None

        # 5. Summary / overview requests
        summary_patterns = (
            r"\bsummari[sz]e\b",
            r"\bsummary\b",
            r"\boverview\b",
            r"\bmain idea\b",
            r"\bcore concept",
            r"\bkey points?\b",
            r"\bwhat is this (page|section|document) about\b",
            r"\bexplain this (page|section)\b",
        )
        if any(re.search(pat, q_lower) for pat in summary_patterns):
            target_passages = [p for p in passages if p.page_number == page_number] if page_number is not None else []
            if not target_passages:
                target_passages = passages
            return "intent_summary", target_passages[:6], None

        # 6. Type-scoped requests (flowchart, chart/graph, formula, diagram, table)
        type_aliases = {
            "flowchart": ("flowchart", "flowchart"),
            "chart": ("graph", "chart"),
            "graph": ("graph", "graph"),
            "formula": ("formula", "formula"),
            "diagram": ("diagram", "diagram"),
            "table": ("table", "table"),
        }
        detected_alias = None
        for keyword, mapped in type_aliases.items():
            if re.search(rf"\b{keyword}s?\b", q_lower):
                detected_alias = mapped
                break

        if detected_alias:
            target_type, label = detected_alias
            is_type_intent = bool(
                re.search(
                    r"\b(this|the|explain|describe|summari[sz]e|read|mean|meaning|axes|trends|steps|practical|show)\b",
                    q_lower,
                )
            )
            if is_type_intent:
                scoped_matches = (
                    [p for p in passages if p.page_number == page_number and p.block_type == target_type]
                    if page_number is not None
                    else []
                )
                if not scoped_matches:
                    scoped_matches = [p for p in passages if p.block_type == target_type]
                if scoped_matches:
                    return f"intent_type_{target_type}", scoped_matches[:4], None

                scope_msg = f"Page {page_number} or your document" if page_number is not None else "your document"
                return (
                    None,
                    [],
                    QAResult(
                        answer=f"No {label} block was found on {scope_msg}.",
                        grounded=False,
                        citations=[],
                        reason="block_type_not_found",
                    ),
                )

        return None, [], None

    @classmethod
    def _synthesize_answer(
        cls,
        selected_passages: list[PassageChunk],
        question: str,
        intent_reason: str,
    ) -> QAResult:
        """Synthesizes a concise, voice-friendly grounded answer from selected passages only."""
        citations = cls._build_citations(selected_passages)

        api_key = settings.OPENAI_API_KEY
        if api_key and api_key not in ["mock", "test", ""] and not api_key.startswith("your_openai"):
            try:
                from openai import OpenAI

                client = OpenAI(api_key=api_key)
                context_blocks_str = "\n\n".join(
                    [f"[{p.citation_label()}]: {p.text}" for p in selected_passages]
                )
                system_prompt = (
                    "You are Netrasaathi, a friendly and accessible tutor answering a student's question "
                    "about their study material.\n"
                    "Rules:\n"
                    "1. Answer strictly using ONLY the provided excerpts below.\n"
                    "2. Explain in clear, easy-to-understand spoken words without difficult jargon.\n"
                    "3. Always mention the page number and block number if shown (e.g., 'According to Page 1, Block 2...').\n"
                    f"4. If the excerpt does not contain the answer, say exactly: '{NOT_FOUND_MSG}'\n"
                    "5. Do not use outside knowledge or speculate beyond the provided text.\n"
                    "6. Keep the explanation concise and voice-friendly (2-4 sentences)."
                )
                response = client.chat.completions.create(
                    model=settings.MODEL_NAME,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": (
                                f"Document excerpts:\n\n{context_blocks_str}\n\n"
                                f"Student Question: {question}"
                            ),
                        },
                    ],
                    max_tokens=400,
                    temperature=0.1,
                )
                answer_text = (response.choices[0].message.content or "").strip()
                if answer_text:
                    lower_ans = answer_text.lower()
                    if "cannot find that in your document" in lower_ans or "cannot find that information in your uploaded document" in lower_ans:
                        return QAResult(
                            answer=NOT_FOUND_MSG,
                            grounded=False,
                            citations=[],
                            reason="not_found_in_document",
                        )
                    return QAResult(
                        answer=answer_text,
                        grounded=True,
                        citations=citations,
                        reason=intent_reason,
                    )
            except Exception as exc:
                logger.warning(f"OpenAI Q&A generation failed ({exc}); falling back to deterministic synthesis.")

        # Deterministic Grounded Synthesis Fallback (Offline / Tests)
        if intent_reason.startswith("intent_") and len(selected_passages) > 1:
            parts: list[str] = []
            for p in selected_passages[:3]:
                first_sent = next(
                    (s.strip() for s in re.split(r"[.\n]+", p.text) if s.strip()),
                    p.text[:140],
                )
                parts.append(f"{p.citation_label()}: {first_sent}.")
            return QAResult(
                answer=" ".join(parts),
                grounded=True,
                citations=citations,
                reason=intent_reason,
            )

        top_passage = selected_passages[0]
        if intent_reason.startswith("intent_"):
            excerpt = top_passage.text.strip()
            if not excerpt.endswith((".", "!", "?")):
                excerpt += "."
            return QAResult(
                answer=f"According to {top_passage.citation_label()}: {excerpt}",
                grounded=True,
                citations=citations,
                reason=intent_reason,
            )

        sentences = [s.strip() for s in re.split(r"[.\n]+", top_passage.text) if s.strip()]
        q_words = set(re.findall(r"\w+", question.lower()))
        best_sentences: list[str] = []
        for s in sentences:
            s_words = set(re.findall(r"\w+", s.lower()))
            if len(q_words & s_words) > 0:
                best_sentences.append(s)

        if not best_sentences:
            best_sentences = sentences[:2]

        excerpt = ". ".join(best_sentences[:2])
        if excerpt and not excerpt.endswith((".", "!", "?")):
            excerpt += "."

        return QAResult(
            answer=f"According to {top_passage.citation_label()}: {excerpt}",
            grounded=True,
            citations=citations,
            reason=intent_reason,
        )

    @classmethod
    def ask_question_detailed(
        cls,
        document: Document,
        question: str,
        db: Session,
        page_number: int | None = None,
        block_index: int | None = None,
    ) -> QAResult:
        """
        Answers the student's question using intent resolution first, then strict TF-IDF retrieval.
        Returns structured QAResult with answer, grounded flag, citations, and reason.
        """
        clean_q = (question or "").strip()
        if not clean_q:
            return QAResult(
                answer="Please speak or type a clear question about your study material.",
                grounded=False,
                citations=[],
                reason="empty_question",
            )

        passages = cls.extract_document_passages(document)
        if not passages:
            return QAResult(
                answer=NO_PROCESSED_CONTENT_MSG,
                grounded=False,
                citations=[],
                reason="no_processed_content",
            )

        # 1. Intent handling before TF-IDF
        intent_reason, intent_passages, failure_result = cls._resolve_intent(
            passages=passages,
            question=clean_q,
            page_number=page_number,
            block_index=block_index,
        )
        if failure_result is not None:
            return failure_result
        if intent_reason and intent_passages:
            return cls._synthesize_answer(intent_passages, clean_q, intent_reason)

        # 2. Strict TF-IDF retrieval (stop_words='english', ngram_range=(1, 2), top_k=3, threshold=0.04)
        matched_passages = cls.retrieve_relevant_passages(
            passages, clean_q, top_k=3, threshold=0.04
        )
        if not matched_passages:
            return QAResult(
                answer=NOT_FOUND_MSG,
                grounded=False,
                citations=[],
                reason="not_found_in_document",
            )

        return cls._synthesize_answer(
            [p for p, _ in matched_passages],
            clean_q,
            "tfidf_retrieval",
        )

    @classmethod
    def answer_question(
        cls,
        document: Document,
        question: str,
        db: Session,
        page_number: int | None = None,
        block_index: int | None = None,
    ) -> tuple[str, list[int]]:
        """
        Backwards-compatible wrapper returning (spoken_answer, list_of_relevant_page_numbers).
        """
        result = cls.ask_question_detailed(
            document=document,
            question=question,
            db=db,
            page_number=page_number,
            block_index=block_index,
        )
        return result.answer, result.relevant_pages
