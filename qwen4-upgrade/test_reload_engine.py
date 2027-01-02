"""Repeat-load policy on a Windows bridge. No CUDA installation needed."""
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
from unittest import TestCase, mock

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "strata/4gbVramStrata-v0.2.0-windows-x64"))
from serve import lookup_template, shared_runtime as rt


class ReloadTests(TestCase):
    key = "qwen4-heretic"

    def setUp(self):
        self.engine = rt.SharedEngine()
        self.engine.selected = self.key
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(mock.patch.object(rt, "CONFIG", self.root / "models.json"))
        self.enterContext(mock.patch.object(rt, "RELOAD_ENGINE", self.root / "optional.exe"))
        rt.RELOAD_ENGINE.touch()

    def test_only_recent_successful_release(self):
        e = self.engine
        self.assertFalse(e.can_reload(self.key))
        e.release("manual")
        self.assertFalse(e.can_reload(self.key))
        e.process = proc = mock.Mock()
        proc.poll.return_value = None
        e.state = "loaded"
        e.release("idle")
        proc.wait.assert_called_once_with(timeout=20)
        self.assertIsNone(e.process)
        self.assertTrue(e.can_reload(self.key))
        self.assertFalse(e.can_reload("qwen4-standard"))
        when = e.last_release
        e.release("manual")
        self.assertEqual(e.last_release, when)
        with mock.patch.object(rt.time, "monotonic", return_value=when[1]+rt.RELOAD_SECONDS):
            self.assertFalse(e.can_reload(self.key))
        flag = self.root / "no-reload-engine.local.flag"
        flag.touch()
        self.assertFalse(e.can_reload(self.key))
        flag.unlink()
        rt.RELOAD_ENGINE.unlink()
        self.assertFalse(e.can_reload(self.key))

    def test_previous_gpu_reading_and_recheck(self):
        profile = self.engine.profiles[self.key]
        recent = dict(total_mib=4096, used_mib=150)
        with mock.patch("serve.gpu_monitor.sample", return_value=None) as sample:
            self.assertEqual(rt.compute_profile(self.key, profile, "auto", recent), "resident")
            sample.assert_not_called()
            for current in [dict(recent, used_mib=400), None]:
                self.assertEqual(rt.compute_profile(self.key, profile, "auto", current), "stock")
            self.assertEqual(sample.call_count, 2)

    def test_launch_failure_retries_original_before_downgrading(self):
        e = self.engine
        e.last_release = self.key, rt.time.monotonic()
        with mock.patch.object(Path, "is_file", return_value=True), \
             mock.patch.object(rt, "compute_profile", return_value="resident"), \
             mock.patch.object(rt, "PORT", 0), \
             mock.patch.object(rt, "LOG", self.root / "qa.log"), \
             mock.patch.object(rt.subprocess, "Popen", side_effect=RuntimeError("test")) as start:
            with self.assertRaisesRegex(RuntimeError, "test"):
                e.load(self.key)
            paths = [call.args[0][0] for call in start.call_args_list]
            self.assertEqual(paths[0], str(rt.RELOAD_ENGINE))
            self.assertTrue(all(path == str(rt.ENGINE) for path in paths[1:]))
            self.assertIn("--n-cpu-moe", start.call_args_list[1].args[0])
            self.assertTrue(e.reload_failed)
            self.assertFalse(e.can_reload(self.key))

    def test_template_cache_rechecks_replaced_model(self):
        path = self.root / "fake.gguf"
        content = b"fixture"
        header = b"GGUF" + lookup_template.MARKER + struct.pack("<Q", len(content))
        path.write_bytes(header + content)
        expected = lookup_template.hashlib.sha256(content).hexdigest()
        with mock.patch.object(lookup_template, "DIGEST", expected), \
             mock.patch.object(lookup_template, "wrap_header", return_value="verified") as wrap:
            for _ in range(2):
                self.assertEqual(lookup_template.read_template(path), "verified")
            wrap.assert_called_once()
            path.write_bytes(header + b"bad")
            self.assertIsNone(lookup_template.read_template(path))

    def test_installer_does_not_replace_base_or_accept_bad_archive(self):
        spec = importlib.util.spec_from_file_location("fetch_reload", ROOT / "fetch_reload.py")
        fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fetch)
        base = self.root / "cuda-runtime"
        base.mkdir()
        (base / "llama-server.exe").write_bytes(b"old")
        archive = self.root / "untrusted.zip"
        archive.write_bytes(b"test")
        with mock.patch.object(fetch, "CUDA", {}), mock.patch.object(fetch, "SIZE", 4):
            with self.assertRaises(ValueError):
                fetch.install(self.root, archive)
        self.assertFalse((self.root / "cuda-reload-b13909").exists())
        self.assertEqual((base / "llama-server.exe").read_bytes(), b"old")
