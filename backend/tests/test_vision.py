import base64
import json
import os
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["TESTING"] = "true"
os.environ["OPENAI_API_KEY"] = "mock"
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base
from backend.app.models.document import Block, Document, Page, PageExplanation
from backend.app.models.user import User
from backend.app.services.vision import (
    PageAnalysisSchema,
    StageAItem,
    StageAPageExtraction,
    StageBBlock,
    StageBExplanation,
    VisionService,
    VisualBlockSchema,
    format_block_spoken_text,
)


class TestVisionService(unittest.TestCase):
    """
    Unit tests for FIX A: Two-stage visual explanation pipeline.
    Stage A: Language-neutral verbatim extraction via Vision model.
    Stage B: Pedagogical explanation in target language via Text model.
    Includes coverage checking, copy checking, caching, and grounded fallbacks.
    """

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.test_path = Path(self.test_dir)

        # In-memory SQLite database
        self.engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.db = self.SessionLocal()

        # Seed student user
        self.user = User(
            email="vision_student@example.com",
            password_hash="test_hash",
            role="student",
        )
        self.db.add(self.user)
        self.db.commit()
        self.db.refresh(self.user)

        # Seed document
        self.document = Document(
            user_id=self.user.id,
            filename="diagrams.pdf",
            file_path="mock_path",
            status="processed",
            page_count=1,
        )
        self.db.add(self.document)
        self.db.commit()
        self.db.refresh(self.document)

        # Seed test page with raster PNG
        self.image_path = self.test_path / "page_1_redacted.png"
        img = Image.new("RGB", (300, 200), color=(240, 240, 240))
        img.save(self.image_path, "PNG")

        self.page = Page(
            document_id=self.document.id,
            page_number=1,
            image_path=str(self.image_path),
            ocr_text="System Architecture Diagram\n\nFlowchart: Start -> Decision -> End\n\nF = m * a",
            pii_items_found=0,
        )
        self.db.add(self.page)
        self.db.commit()
        self.db.refresh(self.page)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # ----------------------------------------------------------------------
    # 1. SCHEMA VALIDATION TESTS
    # ----------------------------------------------------------------------
    def test_stage_a_schema_valid_and_invalid(self):
        """Stage A schema must accept valid item types and reject invalid types."""
        valid_item = StageAItem(
            id="item-1",
            item_type="diagram_node",
            content="Primary database node with replication factor 3.",
        )
        self.assertEqual(valid_item.item_type, "diagram_node")

        # Invalid item type should raise ValidationError
        with self.assertRaises(ValidationError):
            StageAItem(
                id="item-2",
                item_type="unsupported_type",  # type: ignore
                content="Invalid element",
            )

    def test_stage_b_spoken_text_formatting_with_extra_help(self):
        """Spoken text must clearly announce the Extra Help disclaimer label."""
        block = StageBBlock(
            order_index=1,
            block_type="text",
            title="Database Sharding",
            one_line_summary="Splits large databases horizontally across multiple servers.",
            from_notes_text="Sharding divides rows into distinct partition ranges.",
            extra_help_text="Think of dividing a large library encyclopedia into separate volumes A-M and N-Z.",
            covered_item_ids=["item-1"],
        )
        spoken_en = format_block_spoken_text(block, "en-IN")
        self.assertIn("Extra help (not from your notes):", spoken_en)
        self.assertIn("library encyclopedia", spoken_en)

        spoken_hi = format_block_spoken_text(block, "hi-IN")
        self.assertIn("अतिरिक्त सहायता (आपके नोट्स से बाहर):", spoken_hi)

    # ----------------------------------------------------------------------
    # 2. STAGE A ONCE PER PAGE (NEVER RERUN IF SAVED)
    # ----------------------------------------------------------------------
    def test_stage_a_runs_once_and_reuses_saved_json(self):
        """Stage A must save to page.stage_a_json and never call vision API again for the same page."""
        cached_stage_a = StageAPageExtraction(
            page_topic="Precomputed Stage A Topic",
            items=[
                StageAItem(id="item-10", item_type="paragraph", content="Saved Stage A Content.")
            ],
        )
        self.page.stage_a_json = cached_stage_a.model_dump_json()
        self.db.commit()

        # Calling process_page_blocks should not call OpenAI Vision because stage_a_json is populated
        with patch("backend.app.services.vision.VisionService.extract_stage_a") as mock_extract:
            blocks = VisionService.process_page_blocks(self.page, self.db)
            mock_extract.assert_not_called()
            self.assertGreaterEqual(len(blocks), 1)

    # ----------------------------------------------------------------------
    # 3. STAGE B COVERAGE CHECK
    # ----------------------------------------------------------------------
    def test_stage_b_coverage_check_detects_and_fills_missing_items(self):
        """At Detailed level, every Stage A item must be covered. Omitted items must be recovered."""
        stage_a = StageAPageExtraction(
            page_topic="Networking",
            items=[
                StageAItem(id="item-1", item_type="paragraph", content="Concept 1"),
                StageAItem(id="item-2", item_type="paragraph", content="Concept 2"),
                StageAItem(id="item-3", item_type="paragraph", content="Concept 3"),
            ],
        )

        # Simulate first call omitting item-3
        partial_explanation = StageBExplanation(
            page_topic="Networking",
            one_line_summary="Overview of networking",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="Concept 1 and 2",
                    one_line_summary="Basics of network communication.",
                    from_notes_text="Explains concepts 1 and 2.",
                    extra_help_text=None,
                    covered_item_ids=["item-1", "item-2"],
                )
            ],
            all_covered_item_ids=["item-1", "item-2"],
        )

        # Gap fill response covering item-3
        gap_fill = StageBExplanation(
            page_topic="Networking",
            one_line_summary="Concept 3 summary",
            blocks=[
                StageBBlock(
                    order_index=2,
                    block_type="text",
                    title="Concept 3",
                    one_line_summary="Advanced routing details.",
                    from_notes_text="Explains concept 3.",
                    extra_help_text=None,
                    covered_item_ids=["item-3"],
                )
            ],
            all_covered_item_ids=["item-3"],
        )

        with patch("backend.app.services.vision.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = "sk-valid-key"
            mock_settings.TEXT_MODEL = "gpt-4o-mini"
            with patch("openai.OpenAI") as mock_openai_cls:
                mock_client = MagicMock()
                mock_openai_cls.return_value = mock_client

                # First call returns partial, second returns gap fill
                first_completion = MagicMock()
                first_completion.choices = [MagicMock(message=MagicMock(parsed=partial_explanation))]
                first_completion.usage = MagicMock(prompt_tokens=100, completion_tokens=50, total_tokens=150)

                second_completion = MagicMock()
                second_completion.choices = [MagicMock(message=MagicMock(parsed=gap_fill))]
                second_completion.usage = MagicMock(prompt_tokens=50, completion_tokens=30, total_tokens=80)

                mock_client.beta.chat.completions.parse.side_effect = [first_completion, second_completion]

                result, is_success, reason = VisionService.generate_stage_b_explanation(
                    stage_a=stage_a,
                    language="en-IN",
                    detail_level="detailed",
                    page_number=1,
                )

                self.assertTrue(is_success)
                self.assertEqual(len(result.blocks), 2)
                self.assertIn("item-3", result.all_covered_item_ids)

    # ----------------------------------------------------------------------
    # 4. STAGE B COPY CHECK
    # ----------------------------------------------------------------------
    def test_stage_b_copy_check_rejects_mostly_copied_text(self):
        """If >60% of sentences are verbatim copied from page text, copy check must trigger a retry."""
        raw_text = "This is a very long sentence that was copied verbatim from the student's handwritten study notes."
        stage_a = StageAPageExtraction(
            page_topic="Copy Test",
            items=[StageAItem(id="item-1", item_type="paragraph", content=raw_text)],
        )

        copied_explanation = StageBExplanation(
            page_topic="Copy Test",
            one_line_summary="Copy Test",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="Section 1",
                    one_line_summary="Copied summary",
                    from_notes_text=raw_text,  # Verbatim copy
                    extra_help_text=None,
                    covered_item_ids=["item-1"],
                )
            ],
            all_covered_item_ids=["item-1"],
        )

        is_copied = VisionService._is_mostly_copied(copied_explanation, stage_a)
        self.assertTrue(is_copied)

    # ----------------------------------------------------------------------
    # 5. CACHING IN PAGE_EXPLANATIONS TABLE
    # ----------------------------------------------------------------------
    def test_stage_b_caching_in_database(self):
        """Repeated requests for same (page, language, detail_level) must read from DB cache without calling OpenAI."""
        stage_a = StageAPageExtraction(
            page_topic="Cache Test",
            items=[StageAItem(id="item-1", item_type="paragraph", content="Sample content.")],
        )
        self.page.stage_a_json = stage_a.model_dump_json()

        # Seed pre-existing explanation cache
        cached_record = PageExplanation(
            page_id=self.page.id,
            language="hi-IN",
            detail_level="standard",
            one_line_summary="हिंदी संक्षेप",
            page_topic="हिंदी विषय",
            blocks_json=json.dumps([
                {
                    "order_index": 1,
                    "block_type": "text",
                    "title": "हिंदी शीर्षक",
                    "one_line_summary": "हिंदी संक्षेप",
                    "from_notes_text": "हिंदी में व्याख्या।",
                    "extra_help_text": None,
                    "original_text": "Sample content.",
                    "covered_item_ids": ["item-1"],
                }
            ]),
        )
        self.db.add(cached_record)
        self.db.commit()

        # Calling process_page_blocks with hi-IN and standard should hit cache directly
        with patch("backend.app.services.vision.VisionService.generate_stage_b_explanation") as mock_stage_b:
            blocks = VisionService.process_page_blocks(
                self.page,
                self.db,
                language="hi-IN",
                detail_level="standard",
            )
            mock_stage_b.assert_not_called()
            self.assertEqual(len(blocks), 1)
            self.assertEqual(blocks[0].title, "हिंदी शीर्षक")
            self.assertEqual(blocks[0].one_line_summary, "हिंदी संक्षेप")

    # ----------------------------------------------------------------------
    # 6. GROUNDED FALLBACK ON OPENAI FAILURE
    # ----------------------------------------------------------------------
    def test_failed_openai_call_produces_raw_text_only(self):
        """A failed OpenAI call with OCR text must set page to failed and produce raw text labeled block."""
        with patch("backend.app.services.vision.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = ""
            created_blocks = VisionService.process_page_blocks(self.page, self.db)

        self.assertEqual(self.page.status, "failed")
        self.assertIsNotNone(self.page.error_message)
        self.assertGreaterEqual(len(created_blocks), 1)
        self.assertIn("Page 1", created_blocks[0].title)

    def test_different_text_for_different_language_and_level(self):
        """Different language and detail level requests must produce distinct localized content."""
        stage_a = StageAPageExtraction(
            page_topic="Cybersecurity Cryptography",
            items=[
                StageAItem(id="item-1", item_type="definition", content="Diffie-Hellman Key Exchange allows two parties to establish a shared secret."),
                StageAItem(id="item-2", item_type="formula", content="g^a mod p"),
            ],
        )
        self.page.stage_a_json = stage_a.model_dump_json()

        exp_en_short = StageBExplanation(
            page_topic="Diffie-Hellman Key Exchange",
            one_line_summary="Shared key agreement over public channels.",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="Key Exchange Overview",
                    one_line_summary="Shared key agreement.",
                    from_notes_text="Diffie-Hellman enables secure key exchange.",
                    extra_help_text=None,
                    covered_item_ids=["item-1"],
                )
            ],
            all_covered_item_ids=["item-1"],
        )

        exp_hi_detailed = StageBExplanation(
            page_topic="डिफी-हेलमैन कुंजी विनिमय",
            one_line_summary="सार्वजनिक माध्यम पर सुरक्षित कुंजी विनिमय।",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="डिफी-हेलमैन विधि (Diffie-Hellman)",
                    one_line_summary="दो पक्ष सुरक्षित कुंजी साझा करते हैं।",
                    from_notes_text="डिफी-हेलमैन (Diffie-Hellman) तकनीक दो उपयोगकर्ताओं को साझा गुप्त कुंजी बनाने की अनुमति देती है।",
                    extra_help_text="यह दो रंगों को मिलाने जैसा है जिसे कोई तीसरा अलग नहीं कर सकता।",
                    covered_item_ids=["item-1", "item-2"],
                )
            ],
            all_covered_item_ids=["item-1", "item-2"],
        )

        with patch("backend.app.services.vision.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = "sk-valid-key"
            mock_settings.TEXT_MODEL = "gpt-4o-mini"
            with patch("openai.OpenAI") as mock_openai_cls:
                mock_client = MagicMock()
                mock_openai_cls.return_value = mock_client

                # First call: EN short
                first_comp = MagicMock()
                first_comp.choices = [MagicMock(message=MagicMock(parsed=exp_en_short))]
                first_comp.usage = MagicMock(prompt_tokens=80, completion_tokens=40, total_tokens=120)

                # Second call: HI detailed
                second_comp = MagicMock()
                second_comp.choices = [MagicMock(message=MagicMock(parsed=exp_hi_detailed))]
                second_comp.usage = MagicMock(prompt_tokens=90, completion_tokens=70, total_tokens=160)

                mock_client.beta.chat.completions.parse.side_effect = [first_comp, second_comp]

                res_en, _, _ = VisionService.generate_stage_b_explanation(
                    stage_a=stage_a, language="en-IN", detail_level="short", page_number=1
                )
                res_hi, _, _ = VisionService.generate_stage_b_explanation(
                    stage_a=stage_a, language="hi-IN", detail_level="detailed", page_number=1
                )

                self.assertNotEqual(res_en.blocks[0].from_notes_text, res_hi.blocks[0].from_notes_text)
                self.assertIn("Diffie-Hellman", res_en.blocks[0].from_notes_text)
                self.assertIn("कुंजी", res_hi.blocks[0].from_notes_text)
                self.assertIsNotNone(res_hi.blocks[0].extra_help_text)

    def test_encode_image_to_base64(self):
        """Image encoding must return valid base64 decodable to the original bytes."""
        b64_str = VisionService.encode_image_to_base64(self.image_path)
        self.assertIsInstance(b64_str, str)
        self.assertGreater(len(b64_str), 50)

        decoded_bytes = base64.b64decode(b64_str)
        with open(self.image_path, "rb") as f:
            original_bytes = f.read()
        self.assertEqual(decoded_bytes, original_bytes)

    def test_supported_languages_strictly_seven_without_spanish_or_en_us(self):
        """Backend language list must have exact 7 approved languages and no Spanish or en-US."""
        from backend.app.services.languages import SUPPORTED_LANGUAGE_CODES
        from backend.app.services.vision import EXTRA_HELP_LABELS

        self.assertEqual(len(SUPPORTED_LANGUAGE_CODES), 7)
        self.assertEqual(
            list(SUPPORTED_LANGUAGE_CODES),
            ["en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "mr-IN", "ml-IN"],
        )
        self.assertNotIn("es", SUPPORTED_LANGUAGE_CODES)
        self.assertNotIn("es-ES", SUPPORTED_LANGUAGE_CODES)
        self.assertNotIn("en-US", SUPPORTED_LANGUAGE_CODES)
        self.assertNotIn("es-ES", EXTRA_HELP_LABELS)
        self.assertNotIn("en-US", EXTRA_HELP_LABELS)
        self.assertIn("ml-IN", EXTRA_HELP_LABELS)

    def test_ocr_language_resolution_falls_back_to_eng_when_missing(self):
        """OCR language resolution uses installed packs, prioritizes preferred language, and falls back to eng."""
        from backend.app.services.reader import resolve_ocr_languages

        # Only 'eng' installed on host -> falls back cleanly to 'eng'
        with patch("backend.app.services.reader.pytesseract.get_languages", return_value=["eng"]):
            self.assertEqual(resolve_ocr_languages(), "eng")
            self.assertEqual(resolve_ocr_languages(preferred_language="ml-IN"), "eng")

        # Missing all configured languages -> falls back cleanly to 'eng'
        with patch("backend.app.services.reader.pytesseract.get_languages", return_value=["osd"]):
            self.assertEqual(resolve_ocr_languages(), "eng")

        # When hin and eng are installed and user selects Hindi -> hin comes first with eng included
        with patch("backend.app.services.reader.pytesseract.get_languages", return_value=["eng", "hin", "tam"]):
            resolved = resolve_ocr_languages(preferred_language="hi-IN")
            self.assertTrue(resolved.startswith("hin+eng"))

    def test_malayalam_tts_uses_gpt4o_mini_tts_with_instructions(self):
        """Malayalam and Indian regional TTS uses gpt-4o-mini-tts with native pronunciation instructions."""
        from fastapi.testclient import TestClient
        from backend.app.main import app

        client = TestClient(app)
        with patch("backend.app.routers.audio.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = "sk-valid-key"
            mock_settings.OPENAI_TTS_MODEL = "tts-1"
            mock_settings.OPENAI_TTS_VOICE = "nova"
            with patch("openai.OpenAI") as mock_openai_cls:
                mock_client = MagicMock()
                mock_openai_cls.return_value = mock_client
                mock_resp = MagicMock()
                mock_resp.content = b"FAKE_MP3_BYTES_MALAYALAM"
                mock_client.audio.speech.create.return_value = mock_resp

                res = client.post(
                    "/api/v1/audio/tts",
                    json={"text": "ഫോട്ടോസിന്തസിസ് പ്രക്രിയ സസ്യങ്ങൾ ഭക്ഷണം ഉണ്ടാക്കുന്ന രീതിയാണ്", "lang": "ml-IN", "speed": 1.0},
                )
                self.assertEqual(res.status_code, 200)
                call_kwargs = mock_client.audio.speech.create.call_args.kwargs
                self.assertEqual(call_kwargs["model"], "gpt-4o-mini-tts")
                self.assertIn("Malayalam", call_kwargs["instructions"])

    def test_stage_b_retries_and_heals_when_model_returns_english_for_malayalam(self):
        """If Stage B returns English for ml-IN, script check must retry in Malayalam and heal wrong-script DB cache."""
        stage_a = StageAPageExtraction(
            page_topic="Photosynthesis",
            items=[StageAItem(id="item-1", item_type="paragraph", content="Plants convert light energy into food.")],
        )
        self.page.stage_a_json = stage_a.model_dump_json()

        wrong_english = StageBExplanation(
            page_topic="Photosynthesis",
            one_line_summary="Plants make food using sunlight.",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="Photosynthesis Process",
                    one_line_summary="Plants make food.",
                    from_notes_text="Plants use sunlight and chlorophyll to produce food.",
                    extra_help_text=None,
                    covered_item_ids=["item-1"],
                )
            ],
            all_covered_item_ids=["item-1"],
        )
        proper_malayalam = StageBExplanation(
            page_topic="പ്രകാശസംശ്ലേഷണം (Photosynthesis)",
            one_line_summary="സസ്യങ്ങൾ സൂര്യപ്രകാശം ഉപയോഗിച്ച് ആഹാരം നിർമ്മിക്കുന്നു.",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="പ്രകാശസംശ്ലേഷണ പ്രക്രിയ (Photosynthesis)",
                    one_line_summary="സസ്യങ്ങൾ ഭക്ഷണം ഉണ്ടാക്കുന്നു.",
                    from_notes_text="സസ്യങ്ങൾ സൂര്യപ്രകാശവും ഹരിതകവും ഉപയോഗിച്ച് ഭക്ഷണം നിർമ്മിക്കുന്ന പ്രക്രിയയാണിത്.",
                    extra_help_text=None,
                    covered_item_ids=["item-1"],
                )
            ],
            all_covered_item_ids=["item-1"],
        )

        with patch("backend.app.services.vision.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = "sk-valid-key"
            mock_settings.TEXT_MODEL = "gpt-4o-mini"
            with patch("openai.OpenAI") as mock_openai_cls:
                mock_client = MagicMock()
                mock_openai_cls.return_value = mock_client

                c1 = MagicMock()
                c1.choices = [MagicMock(message=MagicMock(parsed=wrong_english))]
                c1.usage = MagicMock(prompt_tokens=50, completion_tokens=30, total_tokens=80)

                c2 = MagicMock()
                c2.choices = [MagicMock(message=MagicMock(parsed=proper_malayalam))]
                c2.usage = MagicMock(prompt_tokens=60, completion_tokens=40, total_tokens=100)

                mock_client.beta.chat.completions.parse.side_effect = [c1, c2]

                res, ok, _ = VisionService.generate_stage_b_explanation(
                    stage_a=stage_a, language="ml-IN", detail_level="detailed", page_number=1
                )
                self.assertTrue(ok)
                self.assertTrue(VisionService._has_expected_script(res, "ml-IN"))
                self.assertIn("സസ്യങ്ങൾ", res.blocks[0].from_notes_text)

    def test_stage_b_repairs_partially_translated_blocks_and_gap_fill(self):
        """If block 1 is Malayalam but block 2 (or gap-fill) stays in English, _has_expected_script rejects it and repairs block 2."""
        stage_a = StageAPageExtraction(
            page_topic="Photosynthesis",
            items=[
                StageAItem(id="item-1", item_type="paragraph", content="Plants convert light energy into food."),
                StageAItem(id="item-2", item_type="diagram_node", content="Diagram showing sunlight, CO2, water, and oxygen."),
            ],
        )

        partial_ml = StageBExplanation(
            page_topic="പ്രകാശസംശ്ലേഷണം",
            one_line_summary="സസ്യങ്ങൾ സൂര്യപ്രകാശം ഉപയോഗിച്ച് ആഹാരം നിർമ്മിക്കുന്നു.",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="പ്രകാശസംശ്ലേഷണം (Photosynthesis)",
                    one_line_summary="സസ്യങ്ങൾ ഭക്ഷണം ഉണ്ടാക്കുന്നു.",
                    from_notes_text="സസ്യങ്ങൾ സൂര്യപ്രകാശവും ഹരിതകവും ഉപയോഗിച്ച് ഭക്ഷണം നിർമ്മിക്കുന്ന പ്രക്രിയയാണിത്.",
                    extra_help_text=None,
                    covered_item_ids=["item-1"],
                ),
                StageBBlock(
                    order_index=2,
                    block_type="diagram",
                    title="Photosynthesis Diagram Overview",
                    one_line_summary="The diagram illustrates the key components and processes involved in photosynthesis.",
                    from_notes_text="The diagram shows various elements related to photosynthesis, including light, water, carbon dioxide, and oxygen.",
                    extra_help_text="Think of photosynthesis as a recipe where plants use sunlight and water to cook food.",
                    covered_item_ids=["item-2"],
                ),
            ],
            all_covered_item_ids=["item-1", "item-2"],
        )

        self.assertFalse(VisionService._has_expected_script(partial_ml, "ml-IN"))

        repaired_block_2 = StageBExplanation(
            page_topic="പ്രകാശസംശ്ലേഷണം",
            one_line_summary="സസ്യങ്ങൾ സൂര്യപ്രകാശം ഉപയോഗിച്ച് ആഹാരം നിർമ്മിക്കുന്നു.",
            blocks=[
                StageBBlock(
                    order_index=2,
                    block_type="diagram",
                    title="പ്രകാശസംശ്ലേഷണ ചിത്രത്തിന്റെ അവലോകനം (Photosynthesis Diagram)",
                    one_line_summary="പ്രകാശസംശ്ലേഷണത്തിലെ പ്രധാന ഘടകങ്ങളെ ചിത്രം കാണിക്കുന്നു.",
                    from_notes_text="സൂര്യപ്രകാശം, ജലം, കാർബൺ ഡയോക്സൈഡ്, ഓക്സിജൻ എന്നിവ ചിത്രത്തിൽ കാണിച്ചിരിക്കുന്നു.",
                    extra_help_text="സസ്യങ്ങൾ സൂര്യപ്രകാശവും ജലവും ഉപയോഗിച്ച് ഭക്ഷണം പാകം ചെയ്യുന്നതുപോലെയാണിത്.",
                    covered_item_ids=["item-2"],
                )
            ],
            all_covered_item_ids=["item-2"],
        )

        with patch("backend.app.services.vision.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = "sk-valid-key"
            mock_settings.TEXT_MODEL = "gpt-4o-mini"
            mock_settings.MODEL_NAME = "gpt-4o-mini"
            with patch("openai.OpenAI") as mock_openai_cls:
                mock_client = MagicMock()
                mock_openai_cls.return_value = mock_client

                c1 = MagicMock()
                c1.choices = [MagicMock(message=MagicMock(parsed=partial_ml))]
                c1.usage = MagicMock(prompt_tokens=80, completion_tokens=60, total_tokens=140)

                # Retry also partially translated (still 1 translated block, no gain)
                c2 = MagicMock()
                c2.choices = [MagicMock(message=MagicMock(parsed=partial_ml))]
                c2.usage = MagicMock(prompt_tokens=80, completion_tokens=60, total_tokens=140)

                # Per-block repair converts block 2 into Malayalam
                c3 = MagicMock()
                c3.choices = [MagicMock(message=MagicMock(parsed=repaired_block_2))]
                c3.usage = MagicMock(prompt_tokens=50, completion_tokens=50, total_tokens=100)

                mock_client.beta.chat.completions.parse.side_effect = [c1, c2, c3]

                res, ok, _ = VisionService.generate_stage_b_explanation(
                    stage_a=stage_a, language="ml-IN", detail_level="detailed", page_number=1
                )
                self.assertTrue(ok)
                self.assertTrue(VisionService._has_expected_script(res, "ml-IN"))
                self.assertIn("പ്രകാശസംശ്ലേഷണ", res.blocks[1].title)
                self.assertIn("സൂര്യപ്രകാശം", res.blocks[1].from_notes_text)
                self.assertIn("സസ്യങ്ങൾ", res.blocks[1].extra_help_text)

    def test_stage_b_single_block_json_fallback_when_parse_fails(self):
        """If structured repair batch fails, single-block JSON object fallback must translate remaining English blocks."""
        stage_a = StageAPageExtraction(
            page_topic="Photosynthesis",
            items=[StageAItem(id="item-1", item_type="paragraph", content="Plants convert light energy into food.")],
        )
        english_only = StageBExplanation(
            page_topic="Photosynthesis",
            one_line_summary="Plants make food.",
            blocks=[
                StageBBlock(
                    order_index=1,
                    block_type="text",
                    title="Elements of Photosynthesis",
                    one_line_summary="Each element in the diagram plays a crucial role.",
                    from_notes_text="The diagram shows various elements related to photosynthesis.",
                    extra_help_text="Think of photosynthesis like a recipe.",
                    covered_item_ids=["item-1"],
                )
            ],
            all_covered_item_ids=["item-1"],
        )

        with patch("backend.app.services.vision.settings") as mock_settings:
            mock_settings.OPENAI_API_KEY = "sk-valid-key"
            mock_settings.TEXT_MODEL = "gpt-4o-mini"
            with patch("openai.OpenAI") as mock_openai_cls:
                mock_client = MagicMock()
                mock_openai_cls.return_value = mock_client

                c1 = MagicMock()
                c1.choices = [MagicMock(message=MagicMock(parsed=english_only))]
                c1.usage = MagicMock(prompt_tokens=50, completion_tokens=30, total_tokens=80)

                # Initial parse + script retry return English, then batch structured parse fails
                mock_client.beta.chat.completions.parse.side_effect = [
                    c1,
                    c1,
                    RuntimeError("Structured repair error"),
                ]

                json_fallback = MagicMock()
                json_fallback.choices = [
                    MagicMock(
                        message=MagicMock(
                            content=json.dumps(
                                {
                                    "title": "പ്രകാശസംശ്ലേഷണ ഘടകങ്ങൾ (Elements of Photosynthesis)",
                                    "one_line_summary": "ചിത്രത്തിലെ ഓരോ ഘടകവും പ്രധാനമാണ്.",
                                    "from_notes_text": "പ്രകാശസംശ്ലേഷണവുമായി ബന്ധപ്പെട്ട ഘടകങ്ങൾ ചിത്രത്തിൽ കാണിക്കുന്നു.",
                                    "extra_help_text": "സസ്യങ്ങൾ ഭക്ഷണം പാകം ചെയ്യുന്നതുപോലെയാണ് ഇത്.",
                                },
                                ensure_ascii=False,
                            )
                        )
                    )
                ]
                mock_client.chat.completions.create.return_value = json_fallback

                res, ok, _ = VisionService.generate_stage_b_explanation(
                    stage_a=stage_a, language="ml-IN", detail_level="detailed", page_number=1
                )
                self.assertTrue(ok)
                self.assertTrue(VisionService._has_expected_script(res, "ml-IN"))
                self.assertIn("പ്രകാശസംശ്ലേഷണ", res.blocks[0].title)
                self.assertIn("ചിത്രത്തിൽ", res.blocks[0].from_notes_text)


if __name__ == "__main__":
    unittest.main()
