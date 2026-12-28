import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
sys.path.insert(0, str(ROOT))

from serve import magnitude_bridge


class MagnitudeBridgeTests(unittest.TestCase):
    def test_streaming_reaches_client_before_upstream_closes(self):
        release = threading.Event()

        class Upstream(magnitude_bridge.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n')
                self.wfile.flush()
                release.wait(10)
                self.wfile.write(b'data: [DONE]\n\n')
                self.wfile.flush()

        upstream = magnitude_bridge.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        upstream_thread.start()
        bridge = magnitude_bridge.ThreadingHTTPServer(("127.0.0.1", 0), magnitude_bridge.Handler)
        bridge_thread = threading.Thread(target=bridge.serve_forever, daemon=True)
        previous_base = magnitude_bridge.BASE
        magnitude_bridge.BASE = f"http://127.0.0.1:{upstream.server_port}/inference"
        bridge_thread.start()
        client = http.client.HTTPConnection("127.0.0.1", bridge.server_port, timeout=2)
        try:
            client.request("POST", "/v1/chat/completions",
                           body=json.dumps({"messages": [], "stream": True}),
                           headers={"Content-Type": "application/json"})
            response = client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn(b'"content":"ok"', response.readline())
        except TimeoutError:
            self.fail("The bridge buffered the stream until the upstream connection closed")
        finally:
            release.set()
            client.close()
            magnitude_bridge.BASE = previous_base
            bridge.shutdown()
            bridge.server_close()
            upstream.shutdown()
            upstream.server_close()
            bridge_thread.join(timeout=5)
            upstream_thread.join(timeout=5)

    def test_bridge_can_be_launched_directly(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "serve" / "magnitude_bridge.py"), "--help"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--port", result.stdout)

    @mock.patch.object(magnitude_bridge,"cli_json",return_value={"models":[
        {"modelId": magnitude_bridge.MODEL, "presentation":{"sourceLabel":"heretic","variantLabel":"IQ3_XXS"}}]})
    def test_local_library_and_access_endpoints(self, cli):
        server = magnitude_bridge.ThreadingHTTPServer(("127.0.0.1", 0), magnitude_bridge.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with urllib.request.urlopen(base + "/", timeout=10) as response:
                page = response.read().decode("utf-8")
                self.assertTrue(response.headers.get("Content-Type", "").startswith("text/html"))
            self.assertIn("Qwen 4 — Strata", page)
            with urllib.request.urlopen(base + "/api/access", timeout=10) as response:
                self.assertIn("mode", json.load(response))
            with urllib.request.urlopen(base + "/api/library", timeout=10) as response:
                payload = json.load(response)
            self.assertIn("chats", payload)
            self.assertIn("stats", payload)
            with urllib.request.urlopen(base + "/api/models", timeout=60) as response:
                models = json.load(response)["models"]
            self.assertTrue(any(item["id"] == magnitude_bridge.MODEL for item in models))
            heretic = next(item for item in models if "heretic" in item["id"] or item["id"].startswith("local:export-iq3_xxs"))
            self.assertIn("Heretic", heretic["display_name"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_health_is_compatible_with_strata_chat(self):
        loaded = {"models": [{"id": magnitude_bridge.MODEL, "status": "loaded",
                              "current": True, "context": 4096}]}
        with mock.patch.object(magnitude_bridge, "models_payload", return_value=loaded):
            payload = magnitude_bridge.health_payload()
        self.assertIn("Qwen4", payload["model"])
        self.assertEqual(payload["max_context"], 4096)
        self.assertTrue(payload["loaded"])
        self.assertFalse(payload["images"])

    def test_ready_residency_is_exposed_as_loaded(self):
        sample = {"models": [{
            "modelId": "local:export-iq3_xxs:3798184e90aa",
            "presentation": {"displayName": "Export", "variantLabel": "IQ3_XXS",
                             "sourceLabel": "qwen4-heretic-iq3_xxs"},
            "acquisitionState": {"residencyState": {"_tag": "Ready"}},
        }]}
        with mock.patch.object(magnitude_bridge, "cli_json", return_value=sample):
            item = magnitude_bridge.models_payload()["models"][0]
        self.assertEqual(item["status"], "loaded")
        self.assertTrue(item["current"])

    def test_stopped_residency_is_exposed_as_unloaded(self):
        sample = {"models": [{
            "modelId": "local:export-iq3_xxs:3798184e90aa",
            "presentation": {"displayName": "Export", "variantLabel": "IQ3_XXS",
                             "sourceLabel": "qwen4-heretic-iq3_xxs"},
            "acquisitionState": {"residencyState": {"_tag": "Stopped"}},
        }]}
        with mock.patch.object(magnitude_bridge, "cli_json", return_value=sample):
            item = magnitude_bridge.models_payload()["models"][0]
        self.assertEqual(item["status"], "unloaded")
        self.assertFalse(item["current"])

    def test_startup_restores_the_ready_model(self):
        ready = {"models": [{"id": "local:export-iq2_xs:c1b317276e58", "status": "loaded",
                             "current": True, "context": 4096}]}
        previous = magnitude_bridge.MODEL
        magnitude_bridge.MODEL = "local:export-iq3_xxs:3798184e90aa"
        try:
            with mock.patch.object(magnitude_bridge, "models_payload", return_value=ready):
                magnitude_bridge.restore_active_model()
            self.assertEqual(magnitude_bridge.MODEL, "local:export-iq2_xs:c1b317276e58")
        finally:
            magnitude_bridge.MODEL = previous

    def test_health_names_the_selected_heretic_model(self):
        previous = magnitude_bridge.MODEL
        magnitude_bridge.MODEL = "local:export-iq3_xxs:3798184e90aa"
        loaded = {"models": [{"id": magnitude_bridge.MODEL, "status": "loaded",
                              "current": True, "context": 4096}]}
        try:
            with mock.patch.object(magnitude_bridge, "models_payload", return_value=loaded):
                payload = magnitude_bridge.health_payload()
        finally:
            magnitude_bridge.MODEL = previous
        self.assertIn("Heretic", payload["model"])

    def test_run_config_is_exposed_by_the_bridge(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "strata-test.json"
            config.write_text('{"model_name": "qwen4-test"}', encoding="utf-8")
            previous = magnitude_bridge.CONFIG_PATH
            magnitude_bridge.CONFIG_PATH = config
            server = magnitude_bridge.ThreadingHTTPServer(("127.0.0.1", 0), magnitude_bridge.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/api/config", timeout=10) as response:
                    payload = json.load(response)
                self.assertEqual(payload["file"], "strata-test.json")
                self.assertIn("keys", payload)
                with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/config", timeout=10) as response:
                    self.assertEqual(json.load(response)["file"], "strata-test.json")
            finally:
                magnitude_bridge.CONFIG_PATH = previous
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_health_names_iq2_heretic(self):
        previous = magnitude_bridge.MODEL
        magnitude_bridge.MODEL = "local:export-iq2_xs:c1b317276e58"
        loaded = {"models": [{"id": magnitude_bridge.MODEL, "status": "loaded",
                              "current": True, "context": 4096}]}
        try:
            with mock.patch.object(magnitude_bridge, "models_payload", return_value=loaded):
                payload = magnitude_bridge.health_payload()
        finally:
            magnitude_bridge.MODEL = previous
        self.assertIn("Heretic IQ2_XS", payload["model"])

    def test_health_includes_server_capabilities(self):
        loaded = {"models": [{"id": magnitude_bridge.MODEL, "status": "loaded",
                              "current": True, "context": 4096}]}
        with mock.patch.object(magnitude_bridge, "models_payload", return_value=loaded):
            payload = magnitude_bridge.health_payload()
        self.assertEqual(payload["status"], "ok")
        self.assertFalse(payload["image_generation"])
        self.assertFalse(payload["api_monitor"])
        self.assertFalse(payload["api_key"])
        self.assertEqual(payload["service"], "magnitude")

    @mock.patch("serve.freefall_tools.list_tools",return_value=[{"name":"freefall_tasks"}])
    def test_mcp_payload_includes_local_and_ide_servers(self, freefall):
        with mock.patch.object(magnitude_bridge.tool_api.hub, "template_tools", return_value=[{"name": "run_tests"}, {"name": "ide_call"}]), \
             mock.patch.object(magnitude_bridge.ide_tools, "detect", return_value={"mcp_running": True}), \
             mock.patch.object(magnitude_bridge.ide_tools, "list_tools", return_value=["open_file_in_editor"]), \
             mock.patch.object(magnitude_bridge, "freefall_running", return_value=True):
            payload = magnitude_bridge.mcp_status_payload()
        names = {server["name"] for server in payload["servers"]}
        self.assertIn("Local PC tools", names)
        self.assertIn("PyCharm MCP", names)
        self.assertIn("Freefall MCP", names)
        self.assertEqual(payload["tools"], 4)
        freefall.assert_called_once_with()

    def test_health_rejects_a_failed_model(self):
        failed = {"models": [{"id": magnitude_bridge.MODEL, "status": "failed",
                              "current": False, "context": 4096}]}
        with mock.patch.object(magnitude_bridge, "models_payload", return_value=failed):
            payload = magnitude_bridge.health_payload()
        self.assertFalse(payload["loaded"])

    def test_openai_request_is_forwarded(self):
        messages = magnitude_bridge.forward_chat_body({"model": "local", "messages": []})
        self.assertIn("messages", messages)
        self.assertEqual(messages["model"], magnitude_bridge.MODEL)
        self.assertIn("export-iq3_xxs", messages["model"])
        self.assertEqual(messages["reasoning_effort"], "none")


if __name__ == "__main__":
    unittest.main()
