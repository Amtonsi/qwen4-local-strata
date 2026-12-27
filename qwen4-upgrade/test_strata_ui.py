import io
import sys
import unittest
from pathlib import Path
from unittest import mock

import strata_ui


class StrataUiTests(unittest.TestCase):
    def test_server_command_uses_local_config_and_port(self):
        command = strata_ui.server_command()
        self.assertEqual(Path(command[0]), Path(sys.executable))
        self.assertEqual(strata_ui.CONFIG, strata_ui.WORK.parent / "config" / "strata-models.json")
        self.assertIn(str(strata_ui.ROOT / "serve" / "magnitude_bridge.py"), command)
        self.assertIn(str(strata_ui.CONFIG), command)
        self.assertEqual(command[-2:], ["--port", "18080"])

    def test_browser_command_is_an_app_without_console(self):
        chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        command = strata_ui.browser_command(chrome)
        self.assertIn("--app=http://127.0.0.1:18080", command)
        self.assertIn("--user-data-dir=" + str(strata_ui.WORK.parent / "strata-ui-profile"), command)
        self.assertIn("--no-first-run", command)
    def test_cuda_dll_directory_is_in_server_environment(self):
        environment = strata_ui.server_environment()
        self.assertTrue(environment["PATH"].startswith(str(strata_ui.WORK / "staging" / "cuda-runtime")))

    def test_browser_is_found_on_this_pc(self):
        if not strata_ui.find_browser(): self.skipTest("No supported browser")
        self.assertIsNotNone(strata_ui.find_browser())

    def test_ready_accepts_model_selector_without_loaded_model(self):
        with mock.patch.object(strata_ui.HTTP, "open", return_value=io.BytesIO(b'{"data": []}')):
            self.assertTrue(strata_ui.ready())

    def test_first_model_load_has_enough_time(self):
        self.assertGreaterEqual(strata_ui.START_TIMEOUT, 600)


if __name__ == "__main__":
    unittest.main()
