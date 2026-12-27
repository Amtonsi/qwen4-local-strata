import sys
import unittest
from pathlib import Path

ROOT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
sys.path.insert(0, str(ROOT))

from serve import subagents


class SubagentTests(unittest.TestCase):
    def test_subagent_can_be_queued_and_cancelled(self):
        manager = subagents.SubagentManager(start_worker=False)
        task = manager.start("Проверь проект", role="coder", workspace=str(ROOT))
        self.assertEqual(task["status"], "queued")
        self.assertEqual(task["role"], "coder")
        self.assertEqual(manager.status(task["id"])["status"], "queued")
        manager.cancel(task["id"])
        self.assertEqual(manager.status(task["id"])["status"], "cancelled")

    def test_subagent_tools_are_registered(self):
        manager = subagents.SubagentManager(start_worker=False)
        names = set(manager.routes())
        for expected in ("subagent_start", "subagent_list", "subagent_status", "subagent_cancel"):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
