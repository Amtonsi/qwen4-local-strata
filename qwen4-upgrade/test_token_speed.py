from pathlib import Path
import sys
import tempfile
from unittest import TestCase, mock

ROOT = Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'
sys.path.insert(0, str(ROOT))
from serve import shared_runtime as rt, russian

class TokenSpeedTests(TestCase):
    def test_missing_mtp_does_not_disable_fast_profile(self):
        engine=rt.SharedEngine()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(Path,'is_file',return_value=True), mock.patch.object(rt,'PORT',0), \
             mock.patch.object(rt,'LOG',Path(folder)/'run.log'), \
             mock.patch.object(rt.subprocess,'Popen',side_effect=RuntimeError('rejected')) as start:
            with self.assertRaisesRegex(RuntimeError,'rejected'):
                engine.load('qwen4-heretic')
            first,retry,conservative=[call.args[0] for call in start.call_args_list]
            self.assertIn('draft-mtp',first)
            self.assertEqual(first[first.index('--spec-draft-n-max')+1],'1')
            self.assertNotIn('--spec-type',retry)
            self.assertIn('--moe-cache-mib',retry)
            self.assertNotIn('--moe-cache-mib',conservative)
            for args in [first,retry,conservative]:
                self.assertEqual(args[args.index('-c')+1],'8192')
                self.assertIn('--offline',args)
            self.assertFalse(engine.health()['mtp'])

    def test_compact_prompt_preserves_existing_instructions(self):
        original=[{'role':'system','content':'Учитывай единицы измерения.'},
                  {'role':'user','content':'Сложи 1 и 2'}]
        msg=russian.apply_russian(original)
        self.assertIn('Отвечай на русском',msg[0]['content'])
        self.assertTrue(msg[0]['content'].endswith(original[0]['content']))
        self.assertIn('без Markdown',msg[0]['content'])
        self.assertLess(len(msg[0]['content']),310)
        self.assertEqual(msg[1],original[1])
        self.assertEqual(original[0]['content'],'Учитывай единицы измерения.')

    def test_chat_usage(self):
        web=(ROOT/'serve/web/chat.js').read_text('utf8')
        for key in ['include_usage: true','predicted_per_second','completion_tokens']:
            self.assertIn(key,web)
