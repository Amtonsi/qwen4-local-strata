from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
import io

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'),
              str(ROOT/'QwenLocal/desk'),str(ROOT/'lab/verification-1227/freefall-tuning/context/cold/compute')]
from serve import gpu_monitor as gpu
from serve import shared_runtime
import actual
import inference
import context_builder as ctx

class UpdateTests(unittest.TestCase):
    def test_telemetry(self):
        with patch.object(gpu.subprocess,'check_output',return_value='77, 3710, 4096'):
            data=gpu.sample()
        self.assertEqual(gpu.policy(data),'light')
        self.assertEqual(gpu.policy(data,True),'cooling')
        self.assertEqual(gpu.policy(dict(data,celsius=83)),'cooling')
        self.assertEqual(gpu.policy(dict(data,used_mib=4000,celsius=60)),'cooling')
        self.assertEqual(gpu.policy(dict(data,used_mib=3000,celsius=70),True),'normal')
        with patch.object(gpu.subprocess,'check_output',return_value='N/A,0,4096'):
            self.assertIsNone(gpu.sample())

    def test_accuracy_and_percentiles(self):
        with patch.object(actual,'health',return_value={'model_id':'test','busy':False,'loaded':True}), \
             patch.object(actual,'cool'),patch.object(actual,'gpu_temperature',return_value=55), \
             patch.object(actual.m,'stream',return_value=({},'141')),patch.object(actual.m,'cache_n',0,create=True), \
             redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(AssertionError,'unexpected answer'):
                actual.run('test',['math'])
        self.assertEqual(actual.summary(range(1,21)),{'n':20,'median':10.5,'p95':19})

    def test_session_isolation(self):
        self.assertNotIn('X-Session-Id',inference.headers_for())
        self.assertNotEqual(inference.headers_for('один'),inference.headers_for('два'))
        self.assertEqual(inference.headers_for('один'),inference.headers_for('один'))
        self.assertNotIn('один',str(inference.headers_for('один')))
        self.assertEqual(shared_runtime.prepare_messages('qwen-local',[]),[])

    def test_desk_does_not_start_a_summary_completion(self):
        rows=[dict(id=i,role='assistant' if i%2 else 'user',content='message '+str(i)) for i in range(40)]
        with patch.object(ctx.mem,'recent_messages',return_value=rows), \
             patch.object(ctx.projects,'visible',side_effect=lambda rows,*a: rows), \
             patch.object(ctx,'find_sources',return_value=[]),patch.object(ctx.mem,'get_messages',return_value=[]), \
             patch.object(ctx.mem,'search',return_value=[]),patch.object(ctx.inference,'count_tokens',return_value=32), \
             patch.object(ctx.inference,'chat',side_effect=AssertionError('extra completion')):
            msgs,_=ctx.build('test','auto','Вопрос',[],[],None,shared=True)
        self.assertEqual(msgs[1]['content'],'message 0')
        self.assertEqual(msgs[-1]['content'],'Вопрос')
