from pathlib import Path
from unittest import TestCase,mock
import sys
sys.path.insert(0,str(Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve import shared_runtime as rt,russian

class ComputeTests(TestCase):
    def mode(self,ram,commit,fast=True,vision=False):
        with mock.patch.object(rt.win32api,'GlobalMemoryStatusEx',return_value={
                'AvailPhys':ram*1024**2,'AvailPageFile':commit*1024**2}):
            return rt.expert_load_mode(fast,vision)
    def test_fast_auto_only_with_memory(self):
        self.assertEqual(self.mode(19500,26000),'auto')
        self.assertEqual(self.mode(13000,26000),'mmap')
        self.assertEqual(self.mode(22000,16000),'mmap')
        self.assertEqual(self.mode(19500,27000,False),'mmap')
        self.assertEqual(self.mode(18500,26000,vision=True),'mmap')
        self.assertEqual(self.mode(21000,26000,vision=True),'auto')
    def test_memory_query_fallback(self):
        with mock.patch.object(rt.win32api,'GlobalMemoryStatusEx',side_effect=OSError):
            self.assertEqual(rt.expert_load_mode(True),'mmap')
    def test_task_system_prompt_and_question_survive(self):
        src=[dict(role='system',content='Дай ответ в метрах.'),dict(role='user',content='Сколько будет 2+3?')]
        result=russian.apply_russian(src)
        self.assertTrue(result[0]['content'].endswith(src[0]['content']))
        self.assertEqual(result[1:],src[1:])
        self.assertIn('сомнен',result[0]['content'])
        self.assertIn('формат',result[0]['content'])
        self.assertIn('чат',result[0]['content'])
