import sys
import unittest
from pathlib import Path

ROOT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
sys.path.insert(0, str(ROOT))

from serve import kimi_skills


@unittest.skipUnless(kimi_skills.entries(), "Optional external Kimi catalogue not imported")
class KimiSkillsTests(unittest.TestCase):
    def test_full_kimi_catalog_is_imported(self):
        entries = kimi_skills.entries()
        self.assertGreaterEqual(len(entries), 50)
        self.assertTrue(any(item["id"].endswith("kimi-pdf") for item in entries))
        self.assertTrue(any(item["id"].endswith("systematic-debugging") for item in entries))

    def test_kimi_skill_is_selected_by_task(self):
        selected = kimi_skills.select("Создай PDF отчёт")
        self.assertIsNotNone(selected)
        self.assertEqual(selected["id"], "kimi-pdf__kimi-pdf")


if __name__ == "__main__":
    unittest.main()
