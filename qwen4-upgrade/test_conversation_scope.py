import sys
import unittest
from pathlib import Path

APP = (Path(__file__).resolve().parents[1] / "QwenLocal")
sys.path[:0] = [str(APP / "desk"), str(APP / "packages")]

import context_builder as ctx
import inference


class ConversationScopeTests(unittest.TestCase):
    def setUp(self):
        self.mem_calls = []
        self.semantic_calls = []
        ctx.mem.search = self.fake_mem_search
        ctx.semantic.search = self.fake_semantic_search
        ctx.projects.recall = lambda *args, **kwargs: []
        ctx.projects.project_chats = lambda *args, **kwargs: []
        ctx.projects.visible = lambda rows, *args: rows
        ctx.catalog.cards = lambda: {}

    def fake_mem_search(self, query, limit, chat_id=None, chat_ids=None):
        self.mem_calls.append({"query": query, "chat_id": chat_id, "chat_ids": chat_ids})
        return []

    def fake_semantic_search(self, query, **kwargs):
        self.semantic_calls.append(kwargs)
        return []

    def global_mem_calls(self):
        return [call for call in self.mem_calls if call["chat_id"] is None and call["chat_ids"] is None]

    def test_ordinary_question_does_not_read_other_chats(self):
        ctx.find_sources("Как оптимизировать CUDA?", "qwen:current", None, set())
        self.assertEqual(self.global_mem_calls(), [])
        self.assertEqual(self.semantic_calls[0]["chat_ids"], ["qwen:current"])

    def test_previous_question_means_current_conversation(self):
        ctx.find_sources("Что я спросил в предыдущем вопросе?", "qwen:current", None, set())
        self.assertEqual(self.global_mem_calls(), [])
        self.assertEqual(self.semantic_calls[0]["chat_ids"], ["qwen:current"])

    def test_explicit_archive_request_can_search_archive(self):
        ctx.find_sources("Найди в старых чатах настройку CUDA", "qwen:current", None, set())
        self.assertNotEqual(self.global_mem_calls(), [])

    def test_long_current_history_is_compressed(self):
        history = [
            {"id": index, "role": "user" if index % 2 else "assistant",
             "content": f"событие текущего разговора {index}", "created": ""}
            for index in range(20)
        ]
        ctx.mem.recent_messages = lambda *args: history
        ctx.mem.get_messages = lambda *args, **kwargs: []
        self.addCleanup(setattr, ctx, "find_sources", ctx.find_sources)
        self.addCleanup(setattr, ctx.skill_catalog, "instructions", ctx.skill_catalog.instructions)
        ctx.find_sources = lambda *args: []
        ctx.skill_catalog.instructions = lambda *args: ""
        ctx.inference.active_context = 8192
        ctx.inference.count_tokens = lambda text: max(1, len(text) // 4)
        prompts = []

        def summary_chat(messages, **kwargs):
            prompts.extend(messages)
            yield "Краткая сводка ранних событий"

        ctx.inference.chat = summary_chat
        messages, _ = ctx.build("qwen:current", "auto", "новый вопрос", [], [], None)
        self.assertTrue(any("Краткая сводка ранних событий" in message["content"] for message in messages))
        self.assertTrue(any("событие текущего разговора 1" in message["content"] for message in prompts))

    def test_context_is_large_enough_for_a_conversation(self):
        self.assertGreaterEqual(inference.CONTEXT_SIZE, 8192)
        self.assertEqual(inference.active_context, inference.CONTEXT_SIZE)


if __name__ == "__main__":
    unittest.main()
