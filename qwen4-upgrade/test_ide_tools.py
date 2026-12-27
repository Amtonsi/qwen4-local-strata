import unittest
from pathlib import Path

ROOT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
import sys
sys.path.insert(0, str(ROOT))

from serve import ide_tools
from serve import local_tools
from serve import russian


class IdeToolsTests(unittest.TestCase):
    def test_installed_pycharm_is_detected(self):
        info = ide_tools.detect()
        self.assertIn("pycharm", info)
        if not info["pycharm"]: self.skipTest("PyCharm not installed")
        self.assertTrue(Path(info["pycharm"]).is_file())
        self.assertEqual(info["mcp_url"], "http://127.0.0.1:64342/sse")

    def test_mcp_lists_ide_tools(self):
        try:
            tools = ide_tools.list_tools()
        except ConnectionRefusedError:
            self.skipTest("PyCharm MCP is not running")
        self.assertIn("open_file_in_editor", tools)
        self.assertIn("get_file_problems", tools)

    def test_local_hub_exposes_ide_actions_on_demand(self):
        names = {tool["name"] for tool in local_tools.SCHEMAS}
        self.assertIn("ide_detect", names)
        self.assertIn("ide_open_project", names)
        self.assertIn("ide_open_file", names)
        self.assertIn("ide_call", names)

    def test_ide_requests_select_the_jetbrains_skill(self):
        messages = russian.apply_russian([{"role": "user", "content": "Открой файл в PyCharm через MCP"}])
        self.assertIn("JetBrains", messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
