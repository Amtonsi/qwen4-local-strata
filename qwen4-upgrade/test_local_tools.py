import sys
import tempfile
import unittest
from pathlib import Path

ROOT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
sys.path.insert(0, str(ROOT))

from serve import access
from serve import local_tools


class LocalToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT.parent)
        root = Path(self.temp.name)
        self.access_file = root / "access.json"
        self.work = root / "work"
        self.work.mkdir()
        (self.work / "hello.txt").write_text("Привет", encoding="utf-8")
        self.access = access.AccessManager(self.access_file)
        self.tools = local_tools.LocalToolHub(self.access)

    def tearDown(self):
        self.temp.cleanup()

    def test_no_access_blocks_tools(self):
        self.access.set_mode("none")
        result = self.tools.call("read_file", {"path": str(self.work / "hello.txt")})
        self.assertFalse(result["ok"])
        self.assertIn("запрещ", result["text"].lower())

    def test_full_access_reads_file(self):
        self.access.set_mode("full")
        result = self.tools.call("read_file", {"path": str(self.work / "hello.txt")})
        self.assertTrue(result["ok"])
        self.assertIn("Привет", result["text"])

    def test_approval_is_one_time(self):
        self.access.set_mode("ask")
        target = self.work / "new.txt"
        result = self.tools.call("write_file", {"path": str(target), "text": "Новый текст"})
        self.assertTrue(result["needs_approval"])
        action = result["action_id"]
        self.access.approve(action, self.tools._execute)
        self.assertEqual(target.read_text(encoding="utf-8"), "Новый текст")
        with self.assertRaises(ValueError):
            self.access.approve(action, self.tools._execute)

    def test_rattle_source_check(self):
        self.access.set_mode("full")
        source = self.work / "main.rt"
        source.write_text("fn main() { let value = 1; }", encoding="utf-8")
        result = self.tools.call("rattle_check", {"path": str(source)})
        self.assertTrue(result["ok"])
        self.assertIn("Rattle", result["text"])

    def test_programming_document_and_video_tools_are_registered(self):
        self.access.set_mode("full")
        names = set(self.tools.routes())
        for expected in ("run_command", "run_python", "run_tests", "git", "document_read", "document_create",
                         "video_info", "video_convert", "video_frame", "screenshot", "process_list",
                         "rust_check", "rust_test", "rustfmt", "clippy", "dotnet_build", "dotnet_test",
                         "csharp_format", "code_check", "format_code", "rattle_check", "rattle_build",
                         "rattle_test", "rattle_format"):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
