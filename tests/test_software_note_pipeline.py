import os
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

from models.database import init_db, close_db
from models.note import Note
from services.note_service import NoteService
from services.ai import software_processor as sp


class BaseAppTestCase(unittest.TestCase):
    def setUp(self):
        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db_path = db_path

        self.app = Flask(__name__)
        self.app.config.update(
            DATABASE_PATH=self.db_path,
            CHAT_MODEL="gpt-4o-mini",
            SOFTWARE_SHORT_NOTE_MAX_LINES=8,
            SOFTWARE_SHORT_NOTE_MAX_CHARS=600,
            SOFTWARE_LINE_CONFIDENCE_THRESHOLD=0.85,
            OPENAI_API_KEY=None,
        )
        self.ctx = self.app.app_context()
        self.ctx.push()
        init_db()

    def tearDown(self):
        close_db()
        self.ctx.pop()
        if os.path.exists(self.db_path):
            os.remove(self.db_path)


class SoftwareParserRegressionTests(BaseAppTestCase):
    def test_does_not_drop_descriptive_first_clause(self):
        text = "Clean UI, fast performance, no integrations yet"
        lines = sp._extract_note_lines(text)
        self.assertEqual([x["text"] for x in lines], ["Clean UI", "fast performance", "no integrations yet"])

    def test_explicit_name_extraction_only(self):
        self.assertEqual(sp._extract_explicit_software_name("Product: Teamwork"), "Teamwork")
        self.assertEqual(sp._extract_explicit_software_name("# ProofHub\nBad UI"), "ProofHub")
        self.assertIsNone(sp._extract_explicit_software_name("Only yearly billing, no monthly option"))

    def test_short_mode_uses_density_signals(self):
        longish = (
            "Aronium POS\n"
            "UI is weak and dense for first-time staff.\n"
            "Feature set is decent for products and checkout.\n"
            "Stock tracking is only in paid tier.\n"
            "Reporting is very good.\n"
            "Seems more geared toward restaurants than retail.\n"
            "Integrations are unclear and API docs are hard to find.\n"
        )
        line_items = sp._extract_note_lines(longish)
        self.assertFalse(sp._is_short_note(longish, line_items))

        short_quick = "GoodDay PM, very weak ui display, extremely busy sidebar, no obvious way to create forms, no sub-subtasks"
        quick_items = sp._extract_note_lines(short_quick)
        self.assertTrue(sp._is_short_note(short_quick, quick_items))

    def test_forced_topic_can_be_overridden_by_stronger_topic_cues(self):
        text = "UI: clean and simple, but reporting is limited"
        line_items = sp._extract_note_lines(text)
        results = [sp._infer_topic_and_text(item["text"], item.get("forced_topic")) for item in line_items]
        self.assertIn(("ui", "clean and simple"), [(topic, txt) for topic, txt in results])
        self.assertIn(("reporting", "reporting is limited"), [(topic, txt) for topic, txt in results])

    def test_negation_fragments_are_classified_and_merged_as_constraints(self):
        result = sp._classify_line_rules("not projects")
        self.assertIsNotNone(result)
        self.assertEqual(result["label"], "con")

        merged = sp._merge_topic_entries([
            {"text": "forms can only create tasks", "label": "con"},
            {"text": "not projects", "label": "con"},
        ], "features")
        self.assertEqual(len(merged), 1)
        self.assertIn("not projects", merged[0]["text"])

    def test_paymo_style_short_note_is_rewritten_and_split_cleanly(self):
        text = "paymo PM: no sub-subtasks, very weak ui, not intuitive projects display at all. no obviuos client collaboration"
        result = sp.process_software_note(text)

        sections = {section["type"]: section["content"] for section in result.get("sections", [])}
        self.assertIn("ui", sections)
        self.assertIn("features", sections)

        ui_lines = [line.strip("- ").strip() for line in sections["ui"].splitlines() if line.startswith("- ")]
        feature_lines = [line.strip("- ").strip() for line in sections["features"].splitlines() if line.startswith("- ")]

        self.assertTrue(any("UI is very weak" in line for line in ui_lines))
        self.assertTrue(any("Project display is not intuitive at all" in line for line in ui_lines))

        self.assertTrue(any("No sub-subtasks" in line for line in feature_lines))
        self.assertTrue(any("No obvious client collaboration" in line for line in feature_lines))

    def test_user_feedback_prefix_does_not_force_pricing_topic(self):
        text = "User feedback on Paymo PM: no sub-subtasks"
        result = sp.process_software_note(text)
        sections = {section["type"]: section["content"] for section in result.get("sections", [])}
        self.assertIn("features", sections)
        self.assertNotIn("pricing", sections)
        self.assertNotIn("User feedback on", sections["features"])
        self.assertIn("No sub-subtasks", sections["features"])


class SoftwareEditRoundTripTests(BaseAppTestCase):
    def test_first_meaningful_save_of_new_note_triggers_classification_and_processing(self):
        self.app.config["OPENAI_API_KEY"] = "test-key"
        note_id = Note.create(
            raw_text="# New Note\n\n",
            note_type="general",
            display_text="# New Note\n\n",
        )

        with patch("services.note_service.classify_note") as classify_mock, patch.object(NoteService, "_process_by_type") as process_mock, patch.object(NoteService, "_generate_embeddings"):
            classify_mock.return_value = {
                "type": "software_eval",
                "confidence": 0.94,
                "reasoning": "Looks like software evaluation",
            }
            process_mock.return_value = {}
            NoteService.update_note(
                note_id,
                content="Paymo has a clean UI but missing sub-subtasks",
                regenerate_embeddings=False,
            )

        updated = Note.get_by_id(note_id)
        self.assertEqual(updated["raw_text"], "Paymo has a clean UI but missing sub-subtasks")
        self.assertEqual(updated["type"], "software_eval")
        self.assertEqual(updated["suggested_type"], "software_eval")
        classify_mock.assert_called_once()
        process_mock.assert_called_once()
        called_args = process_mock.call_args[0]
        self.assertEqual(called_args[0], note_id)
        self.assertEqual(called_args[1], "Paymo has a clean UI but missing sub-subtasks")
        self.assertEqual(called_args[2], "software_eval")

    def test_first_meaningful_save_respects_explicit_type_without_classification(self):
        self.app.config["OPENAI_API_KEY"] = "test-key"
        note_id = Note.create(
            raw_text="# New Note\n\n",
            note_type="software_eval",
            display_text="# New Note\n\n",
        )

        with patch("services.note_service.classify_note") as classify_mock, patch.object(NoteService, "_process_by_type") as process_mock, patch.object(NoteService, "_generate_embeddings"):
            process_mock.return_value = {}
            NoteService.update_note(
                note_id,
                content="Teamwork has strong reporting but no API access",
                regenerate_embeddings=False,
            )

        updated = Note.get_by_id(note_id)
        self.assertEqual(updated["raw_text"], "Teamwork has strong reporting but no API access")
        self.assertEqual(updated["type"], "software_eval")
        classify_mock.assert_not_called()
        process_mock.assert_called_once()
        called_args = process_mock.call_args[0]
        self.assertEqual(called_args[0], note_id)
        self.assertEqual(called_args[1], "Teamwork has strong reporting but no API access")
        self.assertEqual(called_args[2], "software_eval")

    def test_software_edit_clears_stale_sections_and_line_classification(self):
        note_id = Note.create(
            raw_text="Teamwork, forms can only create tasks",
            note_type="software_eval",
            display_text="Original generated view",
        )
        Note.set_sections(note_id, [
            {"type": "features", "title": "Features", "content": "- forms can only create tasks"}
        ])
        Note.set_line_classification(note_id, [
            {"line_number": 1, "text": "forms can only create tasks", "label": "con", "confidence": 0.95}
        ])

        NoteService.update_note(note_id, content="User edited canonical software note", regenerate_embeddings=False)
        updated = Note.get_by_id(note_id)

        self.assertEqual(updated["display_text"], "User edited canonical software note")
        self.assertEqual(updated["sections"], [])
        self.assertEqual(updated["line_classification"], [])

    def test_reprocess_uses_display_text_when_sections_are_empty(self):
        note_id = Note.create(
            raw_text="Raw software note",
            note_type="software_eval",
            display_text="Edited display text is canonical",
        )

        with patch.object(NoteService, "_process_by_type") as process_mock, patch.object(NoteService, "_generate_embeddings"):
            process_mock.return_value = {}
            NoteService.reprocess_note(note_id)

        self.assertTrue(process_mock.called)
        _, called_content, called_type = process_mock.call_args[0]
        self.assertEqual(called_type, "software_eval")
        self.assertEqual(called_content, "Edited display text is canonical")


if __name__ == "__main__":
    unittest.main()
