import sys
import tempfile
import unittest
from pathlib import Path

ROOT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
sys.path.insert(0, str(ROOT))

from serve import library
from serve import russian


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT.parent)
        self.db = library.Library(Path(self.temp.name) / "library.sqlite3")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_chat_round_trip_and_delete(self):
        chat = {"id": "qwen:test", "title": "Тест", "source": "qwen", "updated": "2026-12-21",
                "messages": [{"role": "user", "content": "Привет"}, {"role": "assistant", "content": "Здравствуйте"}]}
        self.db.save_chat(chat)
        loaded = self.db.list_chats()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["messages"][1]["content"], "Здравствуйте")
        self.db.delete_chat(chat["id"])
        self.assertEqual(self.db.list_chats(), [])

    def test_archive_search_is_available(self):
        self.db.save_chat({"id": "codex:1", "title": "CUDA", "source": "codex", "updated": "2026-12-20",
                           "messages": [{"role": "user", "content": "Настройка CUDA на ноутбуке"}]})
        rows = self.db.search("CUDA", 5)
        self.assertEqual(rows[0]["chat_id"], "codex:1")

    def test_russian_skill_selection(self):
        messages = russian.apply_russian([{"role": "user", "content": "Исправь ошибку в коде"}], library=self.db)
        system = messages[0]["content"]
        self.assertIn("Отвечай на русском", system)
        self.assertIn("ошиб", system.lower())
        self.assertIn("Системная разработка", system)


if __name__ == "__main__":
    unittest.main()
