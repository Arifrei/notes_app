import unittest
from unittest.mock import patch

from services.ai.chat_service import ChatService


class ChatDuplicateResolutionTests(unittest.TestCase):
    def test_create_new_uses_pending_content_not_reply_text(self):
        pending = {
            "pending_content": "paymo PM: no sub-subtasks, very weak ui",
            "pending_type": "software_eval",
            "duplicates": {
                "high": [
                    {"note": {"id": 11, "type": "software_eval", "suggested_title": "Paymo PM"}, "score": 0.96}
                ],
                "medium": [],
            },
        }

        with patch("services.ai.chat_service.NoteService.create_note") as create_mock:
            create_mock.return_value = {
                "status": "created",
                "note": {"id": 22, "type": "software_eval", "suggested_title": "Paymo PM"},
            }
            result = ChatService.process_message("create new", context={"pending_duplicate": pending})

        self.assertEqual(result["action"], "note_created")
        self.assertEqual(result["data"]["note"]["id"], 22)
        self.assertTrue(result["data"]["clear_pending_duplicate"])
        create_mock.assert_called_once_with(
            "paymo PM: no sub-subtasks, very weak ui",
            note_type="software_eval",
            force_create=True
        )

    def test_open_existing_from_pending_duplicate(self):
        pending = {
            "pending_content": "some note content",
            "pending_type": "general",
            "duplicates": {
                "high": [
                    {"note": {"id": 7, "type": "general", "suggested_title": "Existing Note"}, "score": 0.93}
                ],
                "medium": [],
            },
        }

        result = ChatService.process_message("open existing", context={"pending_duplicate": pending})

        self.assertEqual(result["action"], "open_note")
        self.assertEqual(result["data"]["note"]["id"], 7)
        self.assertTrue(result["data"]["clear_pending_duplicate"])

    def test_create_note_pattern_without_colon_is_parsed(self):
        parsed = ChatService._classify_intent("create a new software note for paymo: weak ui, no sub-subtasks")
        self.assertEqual(parsed["intent"], "create_note")
        self.assertEqual(parsed["note_type"], "software_eval")
        self.assertIn("paymo", parsed["content"].lower())

    def test_generic_confirmation_not_treated_as_note_content(self):
        response = ChatService._handle_create("create new", {"content": "new", "note_type": "general"})
        self.assertEqual(response["action"], "await_content")

    def test_create_content_wrapper_is_normalized(self):
        cleaned = ChatService._normalize_create_content("User feedback on Paymo PM: no sub-subtasks")
        self.assertEqual(cleaned, "Paymo PM: no sub-subtasks")


if __name__ == "__main__":
    unittest.main()
