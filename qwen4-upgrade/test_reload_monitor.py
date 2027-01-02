"""GPU telemetry for model placement, without a GPU or a live server."""
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).parent / "strata/4gbVramStrata-v0.2.0-windows-x64"
sys.path.insert(0, str(ROOT))
from serve import gpu_monitor


class ReloadMonitorTests(unittest.TestCase):
    def setUp(self):
        self.monitor = gpu_monitor.Monitor()
        self.values = dict(celsius=61, used_mib=150, total_mib=4096)
        self.clock = self.enterContext(mock.patch.object(gpu_monitor, "time"))
        self.sample = self.enterContext(mock.patch.object(gpu_monitor, "sample"))

    def poll_once(self, values, start=10.0, end=10.5):
        def measure():
            self.clock.monotonic.return_value = end
            return values

        self.clock.monotonic.return_value = start
        self.sample.side_effect = measure
        with mock.patch.object(self.monitor.stopped, "wait", side_effect=lambda _: self.monitor.stopped.set()):
            self.monitor.poll()
        self.monitor.stopped.clear()

    def test_recent_is_a_copy_without_ui_mode_and_does_not_run_a_command(self):
        self.assertIsNone(self.monitor.recent())
        self.poll_once(self.values)
        result = self.monitor.recent()
        self.assertEqual(result, self.values)
        result["used_mib"] = 4000
        self.assertEqual(self.monitor.recent()["used_mib"], 150)
        self.assertEqual(self.monitor.snapshot()["mode"], "normal")
        self.sample.assert_called_once_with()

    def test_process_exit_during_query_invalidates_reading(self):
        self.poll_once(self.values)
        self.assertEqual(self.monitor.recent(since=10), self.values)
        self.assertIsNone(self.monitor.recent(since=10.25))
        self.poll_once(self.values, 13.5, 14)
        self.assertEqual(self.monitor.recent(since=10.25), self.values)

    def test_age_starts_before_query_but_snapshot_retains_original_ttl(self):
        self.poll_once(self.values)
        self.clock.monotonic.return_value = 12.99
        self.assertEqual(self.monitor.recent(), self.values)
        self.clock.monotonic.return_value = 13
        self.assertIsNone(self.monitor.recent())
        self.clock.monotonic.return_value = 19.25
        self.assertEqual(self.monitor.snapshot()["used_mib"], 150)
        self.clock.monotonic.return_value = 19.5
        self.assertIsNone(self.monitor.snapshot())

    def test_failed_sample_only_invalidates_placement(self):
        self.poll_once(self.values)
        previous = self.monitor.snapshot()
        self.poll_once(None, 11, 11.5)
        self.assertIsNone(self.monitor.recent())
        self.assertEqual(self.monitor.snapshot(), previous)


if __name__ == "__main__":
    unittest.main()
