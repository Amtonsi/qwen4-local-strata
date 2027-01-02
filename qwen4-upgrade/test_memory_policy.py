"""No running VM, CUDA, occupied port or real ten-minute wait required."""
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest import TestCase, mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64"))
from serve import memory_policy as policy, shared_runtime as rt
from serve.context_prefill import Prefill


class MemoryTests(TestCase):
    def setUp(self):
        self.now = 0.0
        engine = self.engine = rt.SharedEngine()
        engine.memory = policy.MemoryPolicy(clock=lambda: self.now)
        self.load(engine.selected)

    def load(self, key, **_):
        if _.get('prefix') == 'prepare' and not self.engine.awaiting_chat.is_set():
            self.engine.startup = {'prefix_tokens':rt.prepare_prefix(rt.backend_post)}
        self.engine.process = mock.Mock()
        self.engine.process.poll.return_value = None
        self.engine.state = "loaded"
        self.engine.selected = key
        self.engine.memory.touch()

    def test_vm_worker_and_not_just_ui(self):
        # Mock the documented Tool Help calling convention, including CloseHandle.
        kernel = mock.Mock()
        kernel.CreateToolhelp32Snapshot.return_value = 42
        def first(handle, entry):
            entry._obj.name = "vmware.exe"
            return True
        def following(handle, entry):
            entry._obj.name = "VMware-VMX.exe"
            return True
        kernel.Process32FirstW.side_effect = first
        kernel.Process32NextW.side_effect = following
        with mock.patch.object(policy.c, "WinDLL", return_value=kernel):
            self.assertTrue(policy.vmware_running())
        kernel.Process32NextW.assert_called_once()
        kernel.CloseHandle.assert_called_once_with(42)

    def test_idle_is_not_extended_by_health_or_models(self):
        engine = self.engine
        process = engine.process
        for moment in (0, 10, 599.99):
            self.now = moment
            self.assertEqual(engine.health()["memory_policy"]["idle_seconds"], int(moment))
            engine.models()
            self.assertFalse(engine.release_if_idle())
        self.now = 600
        self.assertTrue(engine.release_if_idle())
        process.terminate.assert_called_once()
        self.assertEqual(engine.health()["memory_policy"]["last_unload"], "idle")
        self.assertFalse(engine.release_if_idle())

    def test_vmware_changes_threshold_but_leaves_active_requests_alone(self):
        engine = self.engine
        engine.memory.vmware = True
        self.now = 59.99
        self.assertFalse(engine.release_if_idle())
        self.now = 60
        engine.busy = 1
        self.assertFalse(engine.release_if_idle())
        with self.assertRaises(RuntimeError):
            engine.change("/api/models/unload", {})
        engine.busy = 0
        engine.memory.vmware = False
        self.assertFalse(engine.release_if_idle())
        engine.memory.vmware = True
        self.assertTrue(engine.release_if_idle())
        self.assertEqual(engine.health()["memory_policy"]["last_unload"], "vmware")
        self.assertFalse(engine.health()["loaded"])

    def test_cancelled_background_batch_is_busy_until_return(self):
        engine = self.engine
        started = threading.Event()
        finish = threading.Event()
        def build(*_):
            started.set()
            finish.wait(3)
            return "idle"
        prefill = engine.prefill = Prefill(None, None, None, None, 8192)
        self.addCleanup(prefill.close)
        self.addCleanup(finish.set)
        prefill.build = build
        self.now = 601
        with prefill.guard:
            prefill.schedule("s", engine.selected, [{"role":"user","content":"hi"},
                                                     {"role":"assistant","content":"hello"}])
            self.assertFalse(engine.release_if_idle())
        self.assertTrue(started.wait(2))
        prefill.cancel()
        self.assertTrue(engine.health()["busy"])
        self.assertFalse(engine.release_if_idle())
        with self.assertRaises(RuntimeError):
            engine.change("/api/models/unload", {})
        finish.set()
        with prefill.guard:
            self.assertTrue(prefill.guard.wait_for(lambda: not prefill.is_busy(), timeout=2))
        self.assertTrue(engine.release_if_idle())

    def test_preload_is_skipped_when_vmware_is_active(self):
        from importlib.util import spec_from_file_location, module_from_spec
        spec = spec_from_file_location("test_supervisor", ROOT/"scripts/supervise.py")
        supervisor = module_from_spec(spec)
        spec.loader.exec_module(supervisor)
        with mock.patch.object(supervisor, "health", return_value={
                  "status":"unloaded", "memory_policy":{"vmware":True}}), \
                mock.patch.object(supervisor, "sample") as sample, \
                mock.patch.object(supervisor.HTTP, "open") as post:
            supervisor.warm()
        sample.assert_not_called()
        post.assert_not_called()

    def test_prepare_only_starts_selected_profile_once_and_never_extends_idle(self):
        e = self.engine
        key = e.selected
        e.release("manual")
        enough = dict(AvailPhys=12*1024**3, AvailPageFile=15*1024**3)
        with mock.patch.object(rt.win32api, "GlobalMemoryStatusEx", return_value=enough), \
                mock.patch.object(rt, "prepare_prefix", return_value=63) as warm, \
                mock.patch.object(e, "load", side_effect=self.load) as load, \
                mock.patch.object(Path, "exists", return_value=False):
            with self.assertRaises(ValueError):
                e.prepare({"model":"other"})
            with self.assertRaises(ValueError):
                e.prepare({"text":"unsubmitted"})
            load.assert_not_called()
            self.assertEqual(e.prepare({}), {"ok": True, "prefix_tokens":63})
            self.now = 9
            self.assertTrue(e.prepare({})["ok"])
            self.assertEqual(e.memory.snapshot()["idle_seconds"], 9)
            load.assert_called_once_with(key, prefix='prepare')
            warm.assert_called_once()

    def test_prepare_respects_opt_out_memory_and_pending_requests(self):
        e = self.engine
        e.release("manual")
        info = dict(AvailPhys=8*1024**3, AvailPageFile=15*1024**3)
        def requested(key, **kwargs):
            self.load(key)
            e.awaiting_chat.set()
        with mock.patch.object(rt.win32api, "GlobalMemoryStatusEx", return_value=info), \
                mock.patch.object(rt, "prepare_prefix") as warm, \
                mock.patch.object(e, "load", side_effect=requested) as load, \
                mock.patch.object(Path, "exists", return_value=False) as exists:
            self.assertFalse(e.prepare({})["ok"])
            info["AvailPhys"] = 12 * 1024**3
            exists.return_value = True
            self.assertFalse(e.prepare({})["ok"])
            exists.return_value = False
            e.busy = 1
            self.assertFalse(e.prepare({})["ok"])
            load.assert_not_called()
            e.busy = 0
            self.assertTrue(e.prepare({})["ok"])
            warm.assert_not_called()

    def test_chat_admission_does_not_lose_another_waiter(self):
        e = self.engine
        e.release('manual')
        with e.admit(True):
            with e.admit(True):
                self.assertEqual(e.pending_count, 2)
            self.assertTrue(e.awaiting_chat.is_set())
            with mock.patch.object(e, 'load') as start:
                self.assertFalse(e.prepare({})['ok'])
                start.assert_not_called()
        self.assertFalse(e.awaiting_chat.is_set())

    def test_startup_prefix_has_only_public_instructions(self):
        from serve.russian import DEFAULT_CHAT
        def post(path, payload):
            if path == "/apply-template":
                self.assertEqual(len(payload["messages"]), 2)
                self.assertEqual(payload["messages"][0]["content"], DEFAULT_CHAT)
                return {"prompt": DEFAULT_CHAT+" USER "+payload["messages"][1]["content"]+" end"}
            if path == "/tokenize":
                self.assertEqual(payload["content"], DEFAULT_CHAT+" USER ")
                return {"tokens":[1,2,3]}
            self.assertEqual(path, "/completion")
            self.assertEqual(payload["prompt"], [1,2,3])
            self.assertTrue(payload["cache_prompt"])
        self.assertEqual(rt.prepare_prefix(post), 3)
        self.assertEqual(rt.prepare_prefix(lambda *_: {"prompt":"unsupported"}), 0)

    def test_real_handlers_use_on_demand_load_but_not_for_polling(self):
        engine = self.engine
        self.now = 1000
        self.assertTrue(engine.release_if_idle())
        db = mock.Mock()
        prefill = db.prefill
        prefill.is_busy.return_value = False
        case = self

        class Server:
            def __init__(self, address, handler):
                self.handler = handler

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def serve_forever(self):
                h = self.handler()
                h.headers = {}
                h._own_page = lambda _: True
                h.json = lambda status, body: (status, body)
                h._body = lambda: json.dumps({"model":"qwen-local",
                    "messages":[{"role":"user","content":"example"}]})
                h.path = "/health"
                case.assertFalse(h.do_GET()[1]["loaded"])
                h.path = "/api/context"
                case.assertFalse(h.do_POST()[1]["loaded"])
                engine.load.assert_not_called()
                h.path = "/v1/chat/completions"
                def answer(*args, **kwargs):
                    case.now += 650
                    case.assertFalse(engine.release_if_idle())
                    return "ok"
                h.proxy = answer
                case.assertEqual(h.do_POST(), "ok")
                engine.load.assert_called_once_with(engine.selected)
                case.assertEqual(engine.health()["memory_policy"]["idle_seconds"], 0)
                h._body = lambda: json.dumps({"model":engine.selected})
                h.path = "/api/models/unload"
                case.assertTrue(h.do_POST()[1]["ok"])
                case.assertEqual(engine.memory.last_unload, "manual")

        with mock.patch("http.server.ThreadingHTTPServer", Server), \
                mock.patch.object(rt, "SharedEngine", return_value=engine), \
                mock.patch.object(engine, "load", side_effect=self.load), \
                mock.patch.object(engine.memory, "start"), mock.patch.object(engine.memory, "close"), \
                mock.patch("serve.library.shared", return_value=db), \
                mock.patch("serve.context_background.Background"), \
                mock.patch("serve.gpu_monitor.Monitor"), \
                mock.patch("serve.context_prefill.Prefill", return_value=prefill):
            rt.serve_shared(SimpleNamespace(Handler=object), 0)
