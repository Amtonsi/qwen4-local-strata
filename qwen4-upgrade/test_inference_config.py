import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

HOME = Path(__file__).resolve().parents[1]
DESK = HOME / "QwenLocal/desk"
SPEC = importlib.util.spec_from_file_location("desk_inference_test", DESK / "inference.py")

class InferenceConfigTests(unittest.TestCase):
    def setUp(self):
        self.app = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(self.app)
        self.config = json.loads((HOME/"config/strata-models.json").read_text(encoding="utf-8-sig"))

    def test_qwenlocal_uses_the_selected_shared_profile(self):
        self.assertEqual(self.app.BASE, "http://127.0.0.1:18080")
        self.assertEqual(set(self.config), {"qwen4-standard", "qwen4-heretic"})
        models = [{"id":key,"display_name":info["label"]} for key,info in self.config.items()]
        for key in self.config:
            with self.subTest(key=key), patch.object(self.app,"call") as call:
                health = dict(service="llama.cpp CUDA", max_context=8192, model_id=key, loaded=True)
                call.side_effect = [health, {"ok":True}, health, {"models":models}]
                self.assertTrue(self.app.select_model(key)["ok"])
                self.assertEqual([c.args[0] for c in call.call_args_list],
                                 ["/health","/api/models/load","/health","/api/models"])
                self.assertEqual(call.call_args_list[1].args[1], {"model":key})
                self.assertEqual(self.app.active_profile,key)
                self.assertEqual(self.app.active_context,8192)
                self.assertEqual(self.app.profiles,models)

    def test_heretic_cannot_be_used_for_images(self):
        with patch.object(self.app, "ensure_bridge", return_value={"images":False}), \
             self.assertRaisesRegex(ValueError,"GSQ-RCO"):
            self.app.start(vision=True)

    def test_ui_labels_and_context_match_qwen4(self):
        index = (DESK/"web/index.html").read_text(encoding="utf-8")
        script = (DESK/"web/app.js").read_text(encoding="utf-8")
        context = (DESK/"context_builder.py").read_text(encoding="utf-8")
        self.assertIn('<span class="version">4</span>',index)
        self.assertIn("s.models",script)
        self.assertIn("display_name",script)
        self.assertIn("inference.active_context-answer_reserve",context)
        self.assertIn("if max_input<minimum_input:",context)
        for old in ("Q4_K_M", "Q3_K_M", "Q2_K"):
            self.assertNotIn(old, script + index + (DESK/"inference.py").read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
