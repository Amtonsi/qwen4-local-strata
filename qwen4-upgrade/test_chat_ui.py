import unittest
from pathlib import Path

CHAT_JS = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/web/chat.js")


class ChatUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = CHAT_JS.read_text(encoding="utf-8")
        cls.index = CHAT_JS.with_name("index.html").read_text(encoding="utf-8")

    def test_reasoning_does_not_reopen_and_steal_scroll(self):
        self.assertIn("!state.extras.autoCollapseThink", self.source)
        self.assertNotIn("if (!turn.think.dataset.touched) turn.think.open = true;", self.source)

    def test_stream_progress_is_saved_periodically(self):
        self.assertIn("lastProgressSave", self.source)
        self.assertIn("saveChats(c);", self.source)

    def test_saving_is_scoped_to_chat_and_supports_keepalive(self):
        self.assertIn("saveChatTimers", self.source)
        self.assertIn("new Map()", self.source)
        self.assertIn("saveServerChat(chat, keepalive", self.source)
        self.assertIn("keepalive", self.source)

    def test_chat_switch_saves_the_previous_conversation(self):
        self.assertIn("const previous = active(); saveChats(previous);", self.source)

    def test_each_chat_has_an_independent_generation_job(self):
        self.assertIn("jobs: new Map()", self.source)
        self.assertIn("state.jobs.has(c.id)", self.source)
        self.assertIn("state.jobs.get(state.activeId)", self.source)

    def test_chat_switch_is_not_disabled_during_generation(self):
        self.assertIn("refs.sessions.disabled = false", self.source)
        self.assertNotIn("refs.sessions.disabled = on", self.source)

    def test_returning_to_a_chat_reattaches_its_live_stream(self):
        self.assertIn("attachActiveJob", self.source)
        self.assertIn("job.view", self.source)

    def test_closing_saves_every_active_generation(self):
        self.assertIn("state.jobs.values()", self.source)

    def test_agent_sidebar_has_working_chat_navigation(self):
        self.assertIn("agent-chat-list", self.index)
        self.assertIn("agent-new-chat", self.index)
        self.assertIn("data-chat-id", self.source)
        self.assertIn("function selectChat", self.source)


if __name__ == "__main__":
    unittest.main()
