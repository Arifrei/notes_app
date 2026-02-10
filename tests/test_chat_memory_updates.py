import os
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

from models.database import close_db, init_db
from models.note import Note
from services.ai.chat_service import ChatService


class BaseChatTestCase(unittest.TestCase):
    def setUp(self):
        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db_path = db_path

        self.app = Flask(__name__)
        self.app.config.update(
            DATABASE_PATH=self.db_path,
            CHAT_MODEL="gpt-4o-mini",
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


class ChatMemoryAndUpdateTests(BaseChatTestCase):
    def test_conversation_remembers_selected_note_for_follow_up_update(self):
        note_id = Note.create(
            raw_text="Paymo review",
            note_type="general",
            display_text="Paymo review",
        )

        initial = ChatService.process_message("help", context={"note_id": note_id})
        conversation_id = initial.get("conversation_id")
        self.assertTrue(conversation_id)

        with patch.object(
            ChatService,
            "_classify_intent",
            return_value={"intent": "update_note", "update_instruction": "add no offline mode"},
        ):
            follow_up = ChatService.process_message(
                "also add no offline mode",
                context={"conversation_id": conversation_id},
            )

        self.assertEqual(follow_up["action"], "note_updated")
        self.assertEqual(follow_up.get("conversation_id"), conversation_id)

        updated = Note.get_by_id(note_id)
        self.assertIn("Update requested: add no offline mode", updated["display_text"])

    def test_await_content_flow_uses_follow_up_message_without_repeating_intent(self):
        with patch.object(
            ChatService,
            "_classify_intent",
            side_effect=[
                {"intent": "create_note", "note_type": "general", "content": ""},
                {"intent": "general_chat"},
            ],
        ), patch("services.ai.chat_service.NoteService.create_note") as create_mock:
            create_mock.return_value = {
                "status": "created",
                "note": {"id": 77, "type": "general", "suggested_title": "Follow-up note"},
            }

            first = ChatService.process_message("create a note")
            self.assertEqual(first["action"], "await_content")
            conversation_id = first.get("conversation_id")

            second = ChatService.process_message(
                "Captured from follow-up content",
                context={"conversation_id": conversation_id},
            )

        self.assertEqual(second["action"], "note_created")
        create_mock.assert_called_once_with("Captured from follow-up content", note_type="general")

    def test_update_note_with_selected_context(self):
        note_id = Note.create(
            raw_text="Meeting recap",
            note_type="meeting",
            display_text="Meeting recap",
        )

        with patch.object(
            ChatService,
            "_classify_intent",
            return_value={"intent": "update_note", "update_instruction": "append action item: send proposal"},
        ):
            result = ChatService.process_message("update this note", context={"note_id": note_id})

        self.assertEqual(result["action"], "note_updated")
        self.assertEqual(result["data"]["note"]["id"], note_id)

        updated = Note.get_by_id(note_id)
        self.assertIn("action item: send proposal", updated["display_text"])


if __name__ == "__main__":
    unittest.main()
