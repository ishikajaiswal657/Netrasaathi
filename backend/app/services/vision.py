import base64
import json
import logging
import re
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models.document import Block, Page, PageExplanation
from backend.app.services.languages import get_language_prompt_name

logger = logging.getLogger("netrasaathi.vision")
settings = get_settings()

# Cost per 1M tokens (gpt-4o-mini as of OpenAI official pricing):
# Input: $0.150 per 1M tokens ($0.00000015 / token)
# Output: $0.600 per 1M tokens ($0.00000060 / token)
TOKEN_PRICING = {
    "gpt-4o-mini": {"input": 0.150 / 1_000_000, "output": 0.600 / 1_000_000},
    "gpt-4o": {"input": 2.50 / 1_000_000, "output": 10.00 / 1_000_000},
}


# ==========================================
# STAGE A SCHEMAS: Verbatim, Language-Neutral Extraction
# ==========================================

class StageAItem(BaseModel):
    """An individual verbatim element extracted directly from the page image."""
    id: str = Field(description="Unique identifier, e.g. 'item-1', 'item-2'")
    item_type: Literal[
        "paragraph", "bullet", "definition", "example", "step",
        "formula", "table_row", "diagram_node", "diagram_link", "graph_value"
    ] = Field(description="Type of content element")
    content: str = Field(description="Exact content as visible on the page. If blurry or unclear, state 'unclear'")


class KeyTerm(BaseModel):
    """Key technical or subject term defined on the page."""
    term: str = Field(description="The key term in original language/spelling")
    definition: str = Field(description="The definition or statement about this term as given on the page")


class DiagramElement(BaseModel):
    """Visual diagram component extracted from the page."""
    element_type: Literal["node", "arrow", "label", "container"] = Field(
        description="Type of diagram element"
    )
    label: str = Field(description="Text or symbol label on this element")
    source: str | None = Field(default=None, description="Starting component name if an arrow/connector")
    target: str | None = Field(default=None, description="Target component name if an arrow/connector")
    description: str = Field(description="Where it is positioned and how it connects")


class GraphData(BaseModel):
    """Visual graph extracted from the page."""
    graph_type: str = Field(description="Type of graph (e.g. line, bar, scatter, pie) or 'none'")
    x_axis: str = Field(default="", description="X-axis label and units if visible")
    y_axis: str = Field(default="", description="Y-axis label and units if visible")
    trend: str = Field(default="", description="Trend described strictly from visible data")
    key_values: list[str] = Field(default_factory=list, description="Notable data points, peaks, or values")


class TableData(BaseModel):
    """Tabular data extracted from the page."""
    headers: list[str] = Field(default_factory=list, description="Column headers in visual order")
    rows: list[list[str]] = Field(default_factory=list, description="Row values row by row")


class StageAPageExtraction(BaseModel):
    """Language-neutral structured extraction of all visible content on a single page."""
    page_topic: str = Field(description="Primary topic or heading of the page")
    is_unclear: bool = Field(default=False, description="True if any significant text or diagram is blurry")
    unclear_notes: str = Field(default="", description="Notes detailing any illegible or cropped sections")
    items: list[StageAItem] = Field(description="Ordered list of extracted items verbatim from the page")
    key_terms: list[KeyTerm] = Field(default_factory=list, description="Key terms defined on the page")
    diagrams: list[DiagramElement] = Field(default_factory=list, description="Diagram nodes, arrows, and labels")
    graphs: list[GraphData] = Field(default_factory=list, description="Graph data if present")
    tables: list[TableData] = Field(default_factory=list, description="Table data if present")


# ==========================================
# STAGE B SCHEMAS: Pedagogical Explanation in Target Language
# ==========================================

class StageBBlock(BaseModel):
    """One section or visual element explained for accessible audio and visual reading."""
    order_index: int = Field(description="1-based reading sequence order")
    block_type: Literal["text", "diagram", "flowchart", "graph", "table", "formula"] = Field(
        description="Classification of content element"
    )
    title: str = Field(description="Descriptive title of this section in the chosen language")
    one_line_summary: str = Field(
        description="A real 1-line conceptual takeaway/summary for this section in the chosen language (not raw text)"
    )
    from_notes_text: str = Field(
        description="Explanation strictly faithful to what is in the student's notes, written in simple, clear teaching language."
    )
    extra_help_text: str | None = Field(
        default=None,
        description="Helpful intuitive analogy, simple real-world example, or intuitive explanation not directly from notes. Set to null if none needed."
    )
    original_text: str | None = Field(
        default=None,
        description="Verbatim text from the page for this section (optional reference)."
    )
    covered_item_ids: list[str] = Field(
        default_factory=list,
        description="List of Stage A item IDs covered in this block"
    )


class StageBExplanation(BaseModel):
    """Complete accessible explanation for a single page at a specific language and detail level."""
    page_topic: str = Field(description="Page topic translated/rendered in chosen language")
    one_line_summary: str = Field(
        description="A crisp, punchy one-line takeaway for the entire page in the chosen language"
    )
    blocks: list[StageBBlock] = Field(description="Ordered list of explanation blocks for the page")
    all_covered_item_ids: list[str] = Field(
        description="All Stage A item IDs covered across all blocks"
    )


# Backward-compatible schemas for existing endpoints and unit tests
class VisualBlockSchema(BaseModel):
    order_index: int
    block_type: Literal["text", "diagram", "flowchart", "graph", "table", "formula"]
    title: str
    explanation_text: str


class PageAnalysisSchema(BaseModel):
    page_summary: str
    blocks: list[VisualBlockSchema]


# ==========================================
# LOCALIZED LABELS FOR SPOKEN AUDIO
# ==========================================

EXTRA_HELP_LABELS = {
    "en": "Extra help (not from your notes)",
    "en-IN": "Extra help (not from your notes)",
    "hi": "अतिरिक्त सहायता (आपके नोट्स से बाहर)",
    "hi-IN": "अतिरिक्त सहायता (आपके नोट्स से बाहर)",
    "bn": "অতিরিক্ত সাহায্য (আপনার নোটের বাইরে)",
    "bn-IN": "অতিরিক্ত সাহায্য (আপনার নোটের বাইরে)",
    "ta": "கூடுதல் உதவி (உங்கள் குறிப்புகளில் இல்லை)",
    "ta-IN": "கூடுதல் உதவி (உங்கள் குறிப்புகளில் இல்லை)",
    "te": "అదనపు సహాయం (మీ నోట్స్ నుండి కాదు)",
    "te-IN": "అదనపు సహాయం (మీ నోట్స్ నుండి కాదు)",
    "mr": "अतिरिक्त मदत (तुमच्या नोट्समधून नाही)",
    "mr-IN": "अतिरिक्त मदत (तुमच्या नोट्समधून नाही)",
    "ml": "അധിക സഹായം (നിങ്ങളുടെ കുറിപ്പുകളിൽ നിന്നല്ല)",
    "ml-IN": "അധിക സഹായം (നിങ്ങളുടെ കുറിപ്പുകളിൽ നിന്നല്ല)",
}


def get_extra_help_label(lang_code: str) -> str:
    """Returns spoken disclaimer label for extra outside knowledge in target language."""
    clean = (lang_code or "en-IN").strip()
    return EXTRA_HELP_LABELS.get(clean) or EXTRA_HELP_LABELS.get(clean.split("-")[0]) or "Extra help (not from your notes)"


def format_block_spoken_text(block: StageBBlock, lang_code: str) -> str:
    """Combines notes explanation and extra help with an explicit auditory disclaimer."""
    spoken = block.from_notes_text.strip()
    if block.extra_help_text and block.extra_help_text.strip():
        label = get_extra_help_label(lang_code)
        spoken += f"\n\n{label}: {block.extra_help_text.strip()}"
    return spoken


# ==========================================
# SERVICE IMPLEMENTATION
# ==========================================

class VisionService:
    """
    Two-stage explanation pipeline for Netrasaathi:
    Stage A (once per page): Language-neutral structured extraction using Vision model.
    Stage B (per page, per language, per detail level): Pedagogical explanation using Text model.
    """

    @staticmethod
    def encode_image_to_base64(image_path: Path) -> str:
        """Reads image binary from disk and converts to base64 string."""
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode("utf-8")

    @classmethod
    def generate_fallback_stage_a(cls, ocr_text: str, page_number: int = 1) -> StageAPageExtraction:
        """
        Grounded fallback Stage A generator when OpenAI Vision is unavailable.
        Strict rule: Never invent synthetic diagrams or data.
        """
        raw_text = (ocr_text or "").strip()
        if not raw_text:
            return StageAPageExtraction(
                page_topic=f"Page {page_number}",
                is_unclear=True,
                unclear_notes="No text or visual elements could be extracted.",
                items=[],
            )

        paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
        items = [
            StageAItem(
                id=f"item-{idx}",
                item_type="paragraph",
                content=para,
            )
            for idx, para in enumerate(paragraphs, start=1)
        ]

        return StageAPageExtraction(
            page_topic=paragraphs[0][:60] if paragraphs else f"Page {page_number}",
            is_unclear=False,
            unclear_notes="",
            items=items,
            key_terms=[],
            diagrams=[],
            graphs=[],
            tables=[],
        )

    @classmethod
    def generate_fallback_blocks(cls, ocr_text: str, page_number: int = 1) -> PageAnalysisSchema:
        """
        Legacy fallback helper returning PageAnalysisSchema for backwards compatibility.
        """
        raw_text = (ocr_text or "").strip()
        if not raw_text:
            return PageAnalysisSchema(
                page_summary=f"Page {page_number}: No visual or textual content could be verified.",
                blocks=[],
            )

        return PageAnalysisSchema(
            page_summary=f"Page {page_number} raw extracted text without AI visual explanation.",
            blocks=[
                VisualBlockSchema(
                    order_index=1,
                    block_type="text",
                    title="Raw text, no AI explanation",
                    explanation_text=raw_text,
                )
            ],
        )

    # ----------------------------------------------------------------------
    # STAGE A: Language-Neutral Extraction via Vision AI
    # ----------------------------------------------------------------------
    @classmethod
    def extract_stage_a(
        cls,
        image_path: Path,
        ocr_text: str = "",
        page_number: int = 1,
    ) -> tuple[StageAPageExtraction, bool, str | None]:
        """
        Stage A: Analyzes the page image once using OPENAI_VISION_MODEL.
        Extracts verbatim text, key terms, diagrams, graphs, and tables into language-neutral JSON.
        Returns: (stage_a_extraction, is_success, error_reason).
        """
        api_key = settings.OPENAI_API_KEY
        if not api_key or api_key in ["mock", "test", ""] or api_key.startswith("your_openai"):
            reason = "OpenAI API key is not configured on the server."
            logger.warning(f"Page {page_number} Stage A: {reason}")
            return cls.generate_fallback_stage_a(ocr_text=ocr_text, page_number=page_number), False, reason

        if not image_path or not image_path.exists():
            reason = "Page image expired from disk, reading from saved text."
            logger.warning(f"Page {page_number} Stage A: {reason}")
            return cls.generate_fallback_stage_a(ocr_text=ocr_text, page_number=page_number), False, reason

        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)
            b64_image = cls.encode_image_to_base64(image_path)

            system_prompt = (
                "You are Netrasaathi's visual extraction engine (Stage A).\n"
                "Extract all content from this study page image into structured, language-neutral JSON.\n"
                "STRICT GROUNDING RULES:\n"
                "1. Describe ONLY what is visibly present on this page image. Add NO outside knowledge or unstated facts.\n"
                "2. Mark unclear, blurry, or cropped items explicitly as 'unclear' in content.\n"
                "3. Extract all text passages as items with verbatim content and an item_type from:\n"
                "   ['paragraph', 'bullet', 'definition', 'example', 'step', 'formula', 'table_row', 'diagram_node', 'diagram_link', 'graph_value'].\n"
                "4. For diagrams: extract every node, arrow, and label with their connections.\n"
                "5. For graphs: extract graph type, axes labels, general trend, and key values.\n"
                "6. For tables: extract column headers and row values.\n"
                "7. For key terms: list the exact terms and what the page states about them.\n"
                "Output strictly matches the StageAPageExtraction schema."
            )

            completion = client.beta.chat.completions.parse(
                model=settings.OPENAI_VISION_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    f"Extract all visual and textual elements from Page {page_number}.\n"
                                    f"Extracted OCR text for reference:\n{ocr_text}\n"
                                ),
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{b64_image}",
                                    "detail": "high",
                                },
                            },
                        ],
                    },
                ],
                response_format=StageAPageExtraction,
                temperature=0.1,
                max_tokens=4000,
            )

            # Log token usage and cost
            usage = getattr(completion, "usage", None)
            if usage:
                pricing = TOKEN_PRICING.get(settings.OPENAI_VISION_MODEL, TOKEN_PRICING["gpt-4o-mini"])
                cost = (usage.prompt_tokens * pricing["input"]) + (usage.completion_tokens * pricing["output"])
                logger.info(
                    f"Page {page_number} Stage A Usage: {usage.prompt_tokens} prompt tokens, "
                    f"{usage.completion_tokens} completion tokens ({usage.total_tokens} total). "
                    f"Cost: ${cost:.6f}"
                )

            parsed_result = completion.choices[0].message.parsed
            if parsed_result and parsed_result.items:
                return parsed_result, True, None

            reason = "OpenAI Vision returned an empty extraction for this page."
            return cls.generate_fallback_stage_a(ocr_text=ocr_text, page_number=page_number), False, reason

        except Exception as exc:
            reason = f"OpenAI Vision API call failed: {str(exc)}"
            logger.warning(f"Page {page_number} Stage A: {reason}")
            return cls.generate_fallback_stage_a(ocr_text=ocr_text, page_number=page_number), False, reason

    # ----------------------------------------------------------------------
    # STAGE B: Pedagogical Explanation via Text Model
    # ----------------------------------------------------------------------
    @classmethod
    def generate_stage_b_explanation(
        cls,
        stage_a: StageAPageExtraction,
        language: str = "en-IN",
        detail_level: str = "detailed",
        page_number: int = 1,
    ) -> tuple[StageBExplanation, bool, str | None]:
        """
        Stage B: Converts language-neutral Stage A JSON into accessible spoken explanations.
        Uses TEXT_MODEL (text only, never the image) for low latency and minimal cost.
        Applies coverage check (at Detailed level) and copy check (rejects verbatim copy).
        """
        api_key = settings.OPENAI_API_KEY
        if not api_key or api_key in ["mock", "test", ""] or api_key.startswith("your_openai"):
            # Offline fallback Stage B
            blocks = []
            for idx, item in enumerate(stage_a.items, start=1):
                blocks.append(
                    StageBBlock(
                        order_index=idx,
                        block_type=cls._map_item_to_block_type(item.item_type),
                        title=f"Section {idx} (Page {page_number})",
                        one_line_summary=item.content[:80] if len(item.content) > 10 else "Section notes",
                        from_notes_text=item.content,
                        extra_help_text=None,
                        original_text=item.content,
                        covered_item_ids=[item.id],
                    )
                )
            fallback = StageBExplanation(
                page_topic=stage_a.page_topic,
                one_line_summary=f"Notes for page {page_number}",
                blocks=blocks,
                all_covered_item_ids=[item.id for item in stage_a.items],
            )
            return fallback, False, "OpenAI API key is not configured on the server."

        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)
            model_name = getattr(settings, "TEXT_MODEL", "gpt-4o-mini")

            # Detail level guidelines
            level_instructions = {
                "short": (
                    "Detail Level: SHORT.\n"
                    "Provide a concise overview in a few sentences for the entire page. "
                    "Focus only on the high-level concepts and main takeaway. 1-2 blocks maximum."
                ),
                "standard": (
                    "Detail Level: STANDARD.\n"
                    "Explain each section or visual element in one clear, self-contained paragraph. "
                    "Cover major points without overwhelming detail."
                ),
                "detailed": (
                    "Detail Level: DETAILED (Default).\n"
                    "Explain EVERY item step-by-step in simple, accessible language. "
                    "Nothing may be skipped. For each difficult or abstract idea, provide a simple, intuitive example. "
                    "Every Stage A item id MUST be covered in the covered_item_ids field."
                ),
            }
            level_text = level_instructions.get(detail_level.lower(), level_instructions["detailed"])

            target_lang_desc = get_language_prompt_name(language)
            lang_example = cls._get_script_example(language)
            example_block = f"\nTARGET SCRIPT EXAMPLE:\n{lang_example}\n" if lang_example else ""
            system_prompt = (
                "You are Netrasaathi, an educational accessibility teacher for visually impaired students.\n"
                f"Your goal is to explain Page {page_number} study material clearly in target language: {target_lang_desc} (code: '{language}').\n\n"
                f"{level_text}\n\n"
                "PEDAGOGICAL & ACCESSIBILITY RULES:\n"
                f"1. Natural Language: Write ALL titles, one_line_summary, from_notes_text, and extra_help_text strictly in {target_lang_desc} in a natural, friendly, conversational teaching tone. "
                "Never keep the explanation in English or another regional language if a specific Indian language was requested.\n"
                "2. Technical Terms: Keep important technical terms in English in brackets alongside their explanation in the target script "
                "so the student can use them in exams.\n"
                "3. Faithful 'from_notes_text': The 'from_notes_text' field must ONLY explain concepts that are present in the provided Stage A notes. "
                "Do not copy sentences word-for-word; teach and explain them in clear, simple words.\n"
                "4. 'extra_help_text': If an analogy, real-world metaphor, or outside mental model would help the student understand, "
                "place it in 'extra_help_text'. If not needed, set it to null.\n"
                "5. 'one_line_summary': Provide a genuine 1-line conceptual takeaway for each block. NEVER just slice or repeat the first few words.\n"
                "6. Coverage: In covered_item_ids, list the Stage A item IDs explained in each block. "
                "In all_covered_item_ids, list all covered item IDs.\n"
                "7. Reading Order: Output blocks in natural reading order (1-based order_index), one block per section or visual element. "
                "Include the page number in titles where appropriate."
                f"{example_block}"
            )

            stage_a_payload = json.dumps(stage_a.model_dump(), indent=2)

            def _call_stage_b(additional_instruction: str = "") -> tuple[StageBExplanation, Any]:
                user_msg = (
                    f"Here is the Stage A structured extraction for Page {page_number}:\n\n"
                    f"{stage_a_payload}\n\n"
                    f"Explain this page strictly in {target_lang_desc} (language code '{language}') at detail level '{detail_level}'.\n"
                )
                if additional_instruction:
                    user_msg += f"\nATTENTION:\n{additional_instruction}\n"

                res = client.beta.chat.completions.parse(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_msg},
                    ],
                    response_format=StageBExplanation,
                    temperature=0.2,
                    max_tokens=8000,
                )
                return res.choices[0].message.parsed, getattr(res, "usage", None)

            explanation, usage = _call_stage_b()

            if usage:
                pricing = TOKEN_PRICING.get(model_name, TOKEN_PRICING["gpt-4o-mini"])
                cost = (usage.prompt_tokens * pricing["input"]) + (usage.completion_tokens * pricing["output"])
                logger.info(
                    f"Page {page_number} Stage B ({language}, {detail_level}) Usage: {usage.prompt_tokens} prompt, "
                    f"{usage.completion_tokens} completion ({usage.total_tokens} total). Cost: ${cost:.6f}"
                )

            # 1. TARGET SCRIPT CHECK: Ensure Indian regional explanation actually used target script (not English)
            bounds = cls._get_script_bounds(language)
            if bounds and not cls._has_expected_script(explanation, language):
                logger.warning(
                    f"Page {page_number} Stage B script check triggered for '{language}'. Retrying with strict script prompt."
                )
                retried_exp, retry_usage = _call_stage_b(
                    additional_instruction=(
                        f"CRITICAL SCRIPT REQUIREMENT: Your previous response left English text instead of {target_lang_desc}. "
                        f"You MUST translate and explain EVERY SINGLE block (title, one_line_summary, from_notes_text, extra_help_text) "
                        f"in {target_lang_desc} using its native script. "
                        "Do NOT leave sentences in English. Only keep brief technical terms in brackets when needed."
                    )
                )
                if retried_exp and retried_exp.blocks:
                    prev_count = cls._count_translated_blocks(explanation, bounds)
                    new_count = cls._count_translated_blocks(retried_exp, bounds)
                    if new_count > prev_count or not explanation.blocks:
                        explanation = retried_exp
                        usage = retry_usage

            # 2. COPY CHECK: Ensure model didn't just copy raw text verbatim
            if cls._is_mostly_copied(explanation, stage_a):
                logger.warning(f"Page {page_number} Stage B copy check triggered. Retrying with anti-copy prompt.")
                anti_copy_exp, anti_copy_usage = _call_stage_b(
                    additional_instruction=(
                        f"CRITICAL: Your previous response copied sentences verbatim from the notes. "
                        f"You must TEACH and EXPLAIN the ideas in {target_lang_desc} in your own clear words, not copy original text. "
                        "Original text may only appear in the optional 'original_text' field."
                    )
                )
                if anti_copy_exp and anti_copy_exp.blocks:
                    if not bounds or cls._count_translated_blocks(anti_copy_exp, bounds) >= cls._count_translated_blocks(explanation, bounds):
                        explanation = anti_copy_exp
                        usage = anti_copy_usage

            # 3. COVERAGE CHECK (At Detailed level): Ensure 100% item coverage
            if detail_level.lower() == "detailed" and stage_a.items:
                all_stage_a_ids = {item.id for item in stage_a.items}
                covered_ids = set(explanation.all_covered_item_ids)
                missing_ids = all_stage_a_ids - covered_ids

                if missing_ids:
                    logger.info(f"Page {page_number} Stage B coverage check: missing {len(missing_ids)} items. Fetching gap fill.")
                    missing_items = [item for item in stage_a.items if item.id in missing_ids]
                    gap_explanation = cls._fill_missing_stage_b_items(
                        client=client,
                        model_name=model_name,
                        missing_items=missing_items,
                        language=language,
                        page_number=page_number,
                        start_order_index=len(explanation.blocks) + 1,
                    )
                    if gap_explanation and gap_explanation.blocks:
                        explanation.blocks.extend(gap_explanation.blocks)
                        explanation.all_covered_item_ids.extend(gap_explanation.all_covered_item_ids)

            # 4. PER-BLOCK TRANSLATION ENFORCEMENT: Repair any individual blocks still left in English
            if bounds and explanation.blocks and not cls._has_expected_script(explanation, language):
                logger.warning(
                    f"Page {page_number} still has untranslated block(s) for '{language}'. Running per-block translation repair."
                )
                explanation = cls._repair_untranslated_blocks(
                    client=client,
                    model_name=model_name,
                    explanation=explanation,
                    language=language,
                    page_number=page_number,
                )

            return explanation, True, None

        except Exception as exc:
            reason = f"OpenAI Stage B explanation failed: {str(exc)}"
            logger.warning(f"Page {page_number} Stage B: {reason}")
            blocks = [
                StageBBlock(
                    order_index=idx,
                    block_type=cls._map_item_to_block_type(item.item_type),
                    title=f"Section {idx} (Page {page_number})",
                    one_line_summary=item.content[:80] if len(item.content) > 10 else "Section notes",
                    from_notes_text=item.content,
                    extra_help_text=None,
                    original_text=item.content,
                    covered_item_ids=[item.id],
                )
                for idx, item in enumerate(stage_a.items, start=1)
            ]
            fallback = StageBExplanation(
                page_topic=stage_a.page_topic,
                one_line_summary=f"Notes for page {page_number}",
                blocks=blocks,
                all_covered_item_ids=[item.id for item in stage_a.items],
            )
            return fallback, False, reason

    @classmethod
    def _get_script_bounds(cls, language: str) -> tuple[int, int] | None:
        """Returns Unicode block (low, high) for supported Indian regional scripts, or None for English."""
        canonical = (language or "en-IN").strip().replace("_", "-").lower()
        prefix = canonical.split("-")[0]
        if prefix == "en":
            return None

        script_ranges = {
            "hi": (0x0900, 0x097F),  # Devanagari
            "mr": (0x0900, 0x097F),  # Devanagari
            "bn": (0x0980, 0x09FF),  # Bengali
            "ta": (0x0B80, 0x0BFF),  # Tamil
            "te": (0x0C00, 0x0C7F),  # Telugu
            "ml": (0x0D00, 0x0D7F),  # Malayalam
        }
        return script_ranges.get(prefix)

    @classmethod
    def _text_has_expected_script(
        cls,
        text: str | None,
        bounds: tuple[int, int],
        min_ratio: float = 0.25,
    ) -> bool:
        """Checks whether a single text field is genuinely written in the expected regional script."""
        cleaned = (text or "").strip()
        if not cleaned:
            return True

        low, high = bounds
        target_chars = sum(1 for ch in cleaned if low <= ord(ch) <= high)
        latin_chars = sum(1 for ch in cleaned if ("a" <= ch <= "z") or ("A" <= ch <= "Z"))
        total_script_chars = target_chars + latin_chars
        if total_script_chars == 0:
            return True
        if latin_chars < 6 and target_chars == 0:
            # Allow very short pure acronyms/formulas like ATP, H2O, CO2
            return True
        return target_chars >= 3 and (target_chars / total_script_chars) >= min_ratio

    @classmethod
    def _block_has_expected_script(cls, block: StageBBlock, bounds: tuple[int, int]) -> bool:
        """Verifies all reader-facing text fields of one block use the target regional script."""
        if not cls._text_has_expected_script(block.from_notes_text, bounds, min_ratio=0.25):
            return False
        if not cls._text_has_expected_script(block.title, bounds, min_ratio=0.20):
            return False
        if not cls._text_has_expected_script(block.one_line_summary, bounds, min_ratio=0.20):
            return False
        if block.extra_help_text and not cls._text_has_expected_script(block.extra_help_text, bounds, min_ratio=0.25):
            return False
        return True

    @classmethod
    def _count_translated_blocks(
        cls,
        explanation: StageBExplanation | None,
        bounds: tuple[int, int] | None,
    ) -> int:
        """Counts how many blocks satisfy the target script requirement."""
        if not explanation or not explanation.blocks:
            return 0
        if not bounds:
            return len(explanation.blocks)
        return sum(1 for b in explanation.blocks if cls._block_has_expected_script(b, bounds))

    @classmethod
    def _has_expected_script(cls, explanation: StageBExplanation, language: str) -> bool:
        """
        Verifies that EVERY block in an Indian regional language explanation actually uses
        that language's native Unicode script rather than leaving blocks or paragraphs in English.
        """
        bounds = cls._get_script_bounds(language)
        if not bounds:
            return True
        if not explanation or not explanation.blocks:
            return False
        return all(cls._block_has_expected_script(block, bounds) for block in explanation.blocks)

    @classmethod
    def _get_script_example(cls, language: str) -> str:
        """Returns a short target-script formatting example to anchor structured outputs."""
        canonical = (language or "en-IN").strip().replace("_", "-").lower()
        prefix = canonical.split("-")[0]
        examples = {
            "hi": '{"title": "प्रकाश संश्लेषण (Photosynthesis)", "one_line_summary": "पौधे सूर्य के प्रकाश से भोजन बनाते हैं।", "from_notes_text": "पौधे सूर्य के प्रकाश, पानी और कार्बन डाइऑक्साइड का उपयोग करके भोजन बनाते हैं।"}',
            "mr": '{"title": "प्रकाशसंश्लेषण (Photosynthesis)", "one_line_summary": "वनस्पती सूर्यप्रकाशापासून अन्न तयार करतात.", "from_notes_text": "वनस्पती सूर्यप्रकाश, पाणी आणि कार्बन डायऑक्साइड वापरून अन्न तयार करतात."}',
            "bn": '{"title": "সালোকসংশ্লেষ (Photosynthesis)", "one_line_summary": "উদ্ভিদ সূর্যালোক ব্যবহার করে খাদ্য তৈরি করে।", "from_notes_text": "উদ্ভিদ সূর্যালোক, জল এবং কার্বন ডাই অক্সাইড ব্যবহার করে খাদ্য প্রস্তুত করে।"}',
            "ta": '{"title": "ஒளிச்சேர்க்கை (Photosynthesis)", "one_line_summary": "தாவரங்கள் சூரிய ஒளியைப் பயன்படுத்தி உணவு தயாரிக்கின்றன.", "from_notes_text": "தாவரங்கள் சூரிய ஒளி, நீர் மற்றும் கார்பன் டை ஆக்சைடைப் பயன்படுத்தி உணவை உருவாக்குகின்றன."}',
            "te": '{"title": "కిరణజన్య సంయోగక్రియ (Photosynthesis)", "one_line_summary": "మొక్కలు సూర్యకాంతిని ఉపయోగించి ఆహారాన్ని తయారు చేస్తాయి.", "from_notes_text": "మొక్కలు సూర్యకాంతి, నీరు మరియు కార్బన్ డయాక్సైడ్ ఉపయోగించి ఆహారాన్ని తయారు చేస్తాయి."}',
            "ml": '{"title": "പ്രകാശസംശ്ലേഷണം (Photosynthesis)", "one_line_summary": "സസ്യങ്ങൾ സൂര്യപ്രകാശം ഉപയോഗിച്ച് ആഹാരം നിർമ്മിക്കുന്നു.", "from_notes_text": "സസ്യങ്ങൾ സൂര്യപ്രകാശം, ജലം, കാർബൺ ഡയോക്സൈഡ് എന്നിവ ഉപയോഗിച്ച് ആഹാരം നിർമ്മിക്കുന്നു."}',
        }
        return examples.get(prefix, "")

    @classmethod
    def _repair_untranslated_blocks(
        cls,
        client: Any,
        model_name: str,
        explanation: StageBExplanation,
        language: str,
        page_number: int,
    ) -> StageBExplanation:
        """
        Translates only the individual blocks (in small batches) that were still left in English,
        with a single-block JSON object fallback if structured output fails or leaves English text.
        """
        bounds = cls._get_script_bounds(language)
        if not bounds:
            return explanation

        target_lang_desc = get_language_prompt_name(language)
        lang_example = cls._get_script_example(language)
        repair_model = model_name or "gpt-4o-mini"

        untranslated_indices = [
            idx
            for idx, block in enumerate(explanation.blocks)
            if not cls._block_has_expected_script(block, bounds)
        ]
        if not untranslated_indices:
            return explanation

        batch_size = 3
        for start in range(0, len(untranslated_indices), batch_size):
            batch_idxs = untranslated_indices[start : start + batch_size]
            batch_blocks = [explanation.blocks[i] for i in batch_idxs]
            payload = json.dumps(
                [
                    {
                        "order_index": b.order_index,
                        "block_type": b.block_type,
                        "title": b.title,
                        "one_line_summary": b.one_line_summary,
                        "from_notes_text": b.from_notes_text,
                        "extra_help_text": b.extra_help_text,
                        "covered_item_ids": b.covered_item_ids,
                    }
                    for b in batch_blocks
                ],
                ensure_ascii=False,
                indent=2,
            )
            try:
                res = client.beta.chat.completions.parse(
                    model=repair_model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                f"You are a precise bilingual accessibility translator for visually impaired students.\n"
                                f"Translate EVERY field (page_topic, one_line_summary, and every block's title, one_line_summary, "
                                f"from_notes_text, and extra_help_text) completely into natural, clear {target_lang_desc} (code: '{language}') "
                                "using its native Unicode script.\n"
                                "Do NOT keep full English sentences in title, one_line_summary, from_notes_text, or extra_help_text. "
                                "You may keep a short technical term in English inside parentheses if helpful for exams, "
                                "but every sentence MUST be in the target language.\n"
                                + (f"Output script style example: {lang_example}" if lang_example else "")
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Translate these {len(batch_blocks)} explanation block(s) for Page {page_number} strictly into {target_lang_desc} "
                                "and keep exact order_index and block_type values:\n\n"
                                f"{payload}"
                            ),
                        },
                    ],
                    response_format=StageBExplanation,
                    temperature=0.1,
                    max_tokens=4000,
                )
                repaired = res.choices[0].message.parsed
                if repaired and repaired.blocks:
                    by_order = {rb.order_index: rb for rb in repaired.blocks}
                    for pos, orig_idx in enumerate(batch_idxs):
                        orig = explanation.blocks[orig_idx]
                        candidate = by_order.get(orig.order_index)
                        if not candidate and pos < len(repaired.blocks):
                            candidate = repaired.blocks[pos]
                        if candidate:
                            orig.title = candidate.title
                            orig.one_line_summary = candidate.one_line_summary
                            orig.from_notes_text = candidate.from_notes_text
                            orig.extra_help_text = candidate.extra_help_text
                    if repaired.page_topic and cls._text_has_expected_script(repaired.page_topic, bounds, min_ratio=0.20):
                        explanation.page_topic = repaired.page_topic
                    if repaired.one_line_summary and cls._text_has_expected_script(repaired.one_line_summary, bounds, min_ratio=0.20):
                        explanation.one_line_summary = repaired.one_line_summary
            except Exception as exc:
                logger.warning(f"Page {page_number} block translation repair batch failed: {exc}")

            # Single-block JSON fallback for any block in this batch still missing native script
            for orig_idx in batch_idxs:
                orig = explanation.blocks[orig_idx]
                if cls._block_has_expected_script(orig, bounds):
                    continue
                try:
                    single_payload = json.dumps(
                        {
                            "title": orig.title,
                            "one_line_summary": orig.one_line_summary,
                            "from_notes_text": orig.from_notes_text,
                            "extra_help_text": orig.extra_help_text,
                        },
                        ensure_ascii=False,
                    )
                    fallback_res = client.chat.completions.create(
                        model=repair_model,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    f"Translate the JSON values into {target_lang_desc} using its native Unicode script ONLY. "
                                    "Return a valid JSON object with the exact same keys: "
                                    "title, one_line_summary, from_notes_text, extra_help_text (null if input was null). "
                                    "NO English sentences allowed in the translated output.\n"
                                    + (f"Example: {lang_example}" if lang_example else "")
                                ),
                            },
                            {"role": "user", "content": single_payload},
                        ],
                        response_format={"type": "json_object"},
                        temperature=0.1,
                        max_tokens=2000,
                    )
                    raw_json = fallback_res.choices[0].message.content or "{}"
                    translated_data = json.loads(raw_json)
                    for field in ("title", "one_line_summary", "from_notes_text", "extra_help_text"):
                        val = translated_data.get(field)
                        if isinstance(val, str) and val.strip():
                            setattr(orig, field, val.strip())
                except Exception as single_exc:
                    logger.warning(f"Page {page_number} single-block JSON translation failed: {single_exc}")

        return explanation

    @classmethod
    def _is_mostly_copied(cls, explanation: StageBExplanation, stage_a: StageAPageExtraction) -> bool:
        """
        Calculates whether >60% of sentences in from_notes_text are verbatim copies of page text.
        """
        all_raw_text = " ".join(item.content.lower() for item in stage_a.items)
        if not all_raw_text.strip():
            return False

        total_sentences = 0
        copied_sentences = 0

        for block in explanation.blocks:
            sentences = re.split(r"[.!?।]\s+", block.from_notes_text)
            for s in sentences:
                clean_s = s.strip().lower()
                if len(clean_s) >= 30:
                    total_sentences += 1
                    if clean_s in all_raw_text:
                        copied_sentences += 1

        if total_sentences > 0 and (copied_sentences / total_sentences) > 0.60:
            return True
        return False

    @classmethod
    def _fill_missing_stage_b_items(
        cls,
        client: Any,
        model_name: str,
        missing_items: list[StageAItem],
        language: str,
        page_number: int,
        start_order_index: int,
    ) -> StageBExplanation | None:
        """Prompts Stage B model once to generate explanations for uncovered Stage A items."""
        try:
            target_lang_desc = get_language_prompt_name(language)
            missing_payload = json.dumps([i.model_dump() for i in missing_items], indent=2)
            prompt = (
                f"The following Stage A items from Page {page_number} were omitted from the previous detailed explanation:\n\n"
                f"{missing_payload}\n\n"
                f"Explain these specific items strictly in {target_lang_desc} (language code '{language}') in simple, clear teaching language. "
                f"Start order_index at {start_order_index}."
            )
            res = client.beta.chat.completions.parse(
                model=model_name,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are Netrasaathi's coverage recovery engine. "
                            f"Write ALL fields (page_topic, title, one_line_summary, from_notes_text, extra_help_text) "
                            f"strictly in {target_lang_desc} (language code '{language}') using its native script. "
                            "Do NOT leave sentences in English. "
                            "Explain the missing items completely so visually impaired students do not miss any notes."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                response_format=StageBExplanation,
                temperature=0.2,
                max_tokens=2000,
            )
            return res.choices[0].message.parsed
        except Exception as exc:
            logger.warning(f"Failed to fill missing Stage B items: {exc}")
            return None

    @staticmethod
    def _map_item_to_block_type(
        item_type: str,
    ) -> Literal["text", "diagram", "flowchart", "graph", "table", "formula"]:
        """Maps Stage A item type to high-level reading block type."""
        mapping = {
            "formula": "formula",
            "table_row": "table",
            "diagram_node": "diagram",
            "diagram_link": "diagram",
            "graph_value": "graph",
        }
        return mapping.get(item_type, "text")

    # ----------------------------------------------------------------------
    # FULL PAGE PROCESSING & DATABASE CACHE MANAGEMENT
    # ----------------------------------------------------------------------
    @classmethod
    def process_page_blocks(
        cls,
        page: Page,
        db: Session,
        language: str = "en-IN",
        detail_level: str = "detailed",
    ) -> list[Block]:
        """
        Executes or retrieves the two-stage explanation for a page:
        1. Stage A: Checked from page.stage_a_json; if missing, extracted with Vision and saved.
        2. Stage B: Checked from page_explanations table for (page_id, language, detail_level).
           If missing, generated with Text model and cached in page_explanations.
        3. Synchronizes Block records for audio player and reading screen.
        """
        # Step 1: Stage A Language-Neutral Extraction (Never rerun if already cached)
        stage_a: StageAPageExtraction
        if page.stage_a_json:
            try:
                stage_a = StageAPageExtraction.model_validate_json(page.stage_a_json)
            except Exception:
                stage_a, is_success, reason = cls.extract_stage_a(
                    image_path=Path(page.image_path),
                    ocr_text=page.ocr_text or "",
                    page_number=page.page_number,
                )
                if is_success:
                    page.stage_a_json = stage_a.model_dump_json()
                    db.commit()
        else:
            stage_a, is_success, reason = cls.extract_stage_a(
                image_path=Path(page.image_path),
                ocr_text=page.ocr_text or "",
                page_number=page.page_number,
            )
            if is_success:
                page.stage_a_json = stage_a.model_dump_json()
                page.status = "ready"
                page.error_message = None
            else:
                page.status = "failed"
                page.error_message = reason
            db.commit()

        # Step 2: Stage B Explanation (Check cache per page, language, detail_level)
        cached_exp = db.query(PageExplanation).filter(
            PageExplanation.page_id == page.id,
            PageExplanation.language == language,
            PageExplanation.detail_level == detail_level,
        ).first()

        explanation: StageBExplanation
        if cached_exp:
            try:
                blocks_data = json.loads(cached_exp.blocks_json)
                if not blocks_data:
                    raise ValueError("Empty cached blocks")
                explanation = StageBExplanation(
                    page_topic=cached_exp.page_topic or stage_a.page_topic,
                    one_line_summary=cached_exp.one_line_summary or "",
                    blocks=[StageBBlock.model_validate(b) for b in blocks_data],
                    all_covered_item_ids=[],
                )
                if not cls._has_expected_script(explanation, language):
                    raise ValueError(f"Cached explanation for '{language}' is not in target script")
            except Exception:
                explanation, b_success, b_reason = cls.generate_stage_b_explanation(
                    stage_a=stage_a,
                    language=language,
                    detail_level=detail_level,
                    page_number=page.page_number,
                )
                if b_success and explanation.blocks and cls._has_expected_script(explanation, language):
                    cached_exp.blocks_json = json.dumps([b.model_dump() for b in explanation.blocks])
                    cached_exp.one_line_summary = explanation.one_line_summary
                    cached_exp.page_topic = explanation.page_topic
                    db.commit()
                else:
                    if b_success and explanation.blocks:
                        logger.warning(f"Page {page.page_number}: skipping DB cache update because '{language}' script check failed.")
                        db.delete(cached_exp)
                    else:
                        page.status = "failed"
                        page.error_message = b_reason or page.error_message
                    db.commit()
        else:
            explanation, b_success, b_reason = cls.generate_stage_b_explanation(
                stage_a=stage_a,
                language=language,
                detail_level=detail_level,
                page_number=page.page_number,
            )
            if b_success and explanation.blocks and cls._has_expected_script(explanation, language):
                new_exp = PageExplanation(
                    page_id=page.id,
                    language=language,
                    detail_level=detail_level,
                    one_line_summary=explanation.one_line_summary,
                    page_topic=explanation.page_topic,
                    blocks_json=json.dumps([b.model_dump() for b in explanation.blocks]),
                )
                db.add(new_exp)
                db.commit()
            elif not b_success:
                page.status = "failed"
                page.error_message = b_reason or page.error_message
                db.commit()

        # Step 3: Populate / Refresh Block records for this page
        db.query(Block).filter(Block.page_id == page.id).delete()
        db.commit()

        created_blocks: list[Block] = []
        for b in explanation.blocks:
            spoken_text = format_block_spoken_text(b, language)
            block_record = Block(
                page_id=page.id,
                order_index=b.order_index,
                block_type=b.block_type,
                title=b.title,
                one_line_summary=b.one_line_summary,
                explanation_text=spoken_text,
            )
            db.add(block_record)
            created_blocks.append(block_record)

        db.commit()
        db.refresh(page)
        for blk in created_blocks:
            db.refresh(blk)

        return created_blocks

    @classmethod
    def explain_page_image(
        cls,
        image_path: Path,
        ocr_text: str = "",
        page_number: int = 1,
    ) -> tuple[PageAnalysisSchema, bool, str | None]:
        """
        Backwards-compatible wrapper returning PageAnalysisSchema.
        Runs Stage A then default Stage B and adapts into PageAnalysisSchema.
        """
        stage_a, is_success, reason = cls.extract_stage_a(
            image_path=image_path,
            ocr_text=ocr_text,
            page_number=page_number,
        )
        if not is_success:
            return cls.generate_fallback_blocks(ocr_text=ocr_text, page_number=page_number), False, reason

        explanation, b_success, b_reason = cls.generate_stage_b_explanation(
            stage_a=stage_a,
            language="en-IN",
            detail_level="detailed",
            page_number=page_number,
        )

        blocks = [
            VisualBlockSchema(
                order_index=b.order_index,
                block_type=b.block_type,
                title=b.title,
                explanation_text=format_block_spoken_text(b, "en-IN"),
            )
            for b in explanation.blocks
        ]

        return PageAnalysisSchema(
            page_summary=explanation.one_line_summary,
            blocks=blocks,
        ), True, None
