from pathlib import Path
import sys
import tempfile
from unittest import TestCase, mock

ROOT = Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'
sys.path.insert(0, str(ROOT))
from serve import shared_runtime as rt, russian

class TokenSpeedTests(TestCase):
    @mock.patch.object(rt,'compute_profile',return_value='stock')
    def test_missing_mtp_does_not_disable_fast_profile(self,plan):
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

    def test_resident_requires_known_model_and_headroom(self):
        engine=rt.SharedEngine()
        key='qwen4-heretic'
        profile=engine.profiles[key]
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(rt,'CONFIG',Path(folder)/'models.json'), \
             mock.patch('serve.gpu_monitor.sample') as sample:
            sample.return_value=dict(total_mib=4096,used_mib=200)
            self.assertEqual(rt.compute_profile(key,profile,'auto'),'resident')
            for mode,desc in [('none',profile), ('auto',dict(profile,vision='image')),
                              ('auto',dict(profile,weights='other.gguf'))]:
                self.assertEqual(rt.compute_profile(key,desc,mode),'stock')
            with mock.patch.object(rt.win32api,'GlobalMemoryStatusEx') as memory:
                for physical,commit,selected in [(19000,14000,'resident'),(17000,15000,'stock'),
                                                 (18000,10000,'stock')]:
                    memory.return_value=dict(AvailPhys=physical*1024**2,AvailPageFile=commit*1024**2)
                    self.assertEqual(rt.compute_profile(key,profile,'mmap'),selected)
            for data in (None,dict(total_mib=4096,used_mib=850)):
                sample.return_value=data
                self.assertEqual(rt.compute_profile(key,profile,'auto'),'stock')
            sample.return_value=dict(total_mib=4096,used_mib=200)
            for value,expected in [('stock','stock'),('invalid','stock'),('k6','stock'),('resident','resident')]:
                (Path(folder)/'strata-compute.local.txt').write_text(value,encoding='utf8')
                self.assertEqual(rt.compute_profile(key,profile,'auto'),expected)

    def test_resident_oom_retries_stock_with_mtp(self):
        engine=rt.SharedEngine()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(Path,'is_file',return_value=True), \
             mock.patch.object(rt,'PORT',0), mock.patch.object(rt,'LOG',Path(folder)/'run.log'), \
             mock.patch.object(rt,'compute_profile',return_value='resident'), \
             mock.patch.object(rt.subprocess,'Popen',side_effect=RuntimeError('oom')) as start:
            with self.assertRaisesRegex(RuntimeError,'oom'):
                engine.load('qwen4-heretic')
            first,retry,*_= [call.args[0] for call in start.call_args_list]
            self.assertEqual(first[first.index('--n-cpu-moe')+1],'39')
            self.assertNotIn('--cpu-moe',first)
            self.assertNotIn('--override-kv',first)
            self.assertEqual(first[first.index('--cache-ram')+1],'160')
            self.assertEqual(retry[retry.index('--cache-ram')+1],'256')
            self.assertIn('--cpu-moe',retry)
            self.assertIn('draft-mtp',retry)
            self.assertEqual(engine.health()['compute'],'stock')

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
