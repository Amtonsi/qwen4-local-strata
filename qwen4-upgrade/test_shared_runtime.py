import json
from pathlib import Path
from unittest import TestCase,mock
import sys
ROOT=Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'
sys.path.insert(0,str(ROOT))
from serve import russian,shared_runtime as rt

class SharedTests(TestCase):
    def test_only_selected_models_fit_the_installed_layout(self):
        engine=rt.SharedEngine()
        self.assertEqual(set(engine.profiles),{'qwen4-standard','qwen4-heretic'})
        if not all((rt.HOME / e["weights"]).is_file() for e in engine.profiles.values()):
            self.skipTest("Model files are downloaded separately")
        for key,entry in engine.profiles.items():
            self.assertTrue((rt.HOME/entry['weights']).is_file())
        files=engine.profiles['qwen4-standard']
        self.assertTrue((rt.HOME/files['weights'].replace('00001-of-', '00002-of-')).is_file())
        self.assertTrue((rt.HOME/files['vision']).is_file())
        self.assertNotIn('vision',engine.profiles['qwen4-heretic'])
        self.assertEqual(engine.health()['status'],'unloaded')

    def test_reject_unknown_model_before_unloading(self):
        engine=rt.SharedEngine()
        with mock.patch.object(engine,'stop') as stop,self.assertRaises(ValueError):
            engine.load('unknown')
        stop.assert_not_called()

    def test_busy_model_cannot_be_replaced(self):
        engine=rt.SharedEngine()
        engine.busy=1
        with self.assertRaises(RuntimeError):
            engine.load('qwen4-standard')
        with self.assertRaises(RuntimeError):
            engine.change('/api/models/unload',{})

    def test_dead_engine_not_reported_ready(self):
        engine=rt.SharedEngine()
        engine.state='loaded'
        engine.process=mock.Mock()
        engine.process.poll.return_value=1
        self.assertEqual(engine.health()['status'],'failed')
        self.assertFalse(any(m['current'] for m in engine.models()['models']))

    def test_no_archive_leak(self):
        db=mock.Mock()
        db.search.return_value=[]
        for question in ['Расскажи историю авиации','Что ты помнишь из этого диалога?', 'Не ищи в старых чатах, ответь сам', 'Проверь историю изменений файла']:
            russian.apply_russian([{'role':'user','content':question}],library=db)
        db.search.assert_not_called()
        russian.apply_russian([{'role':'user','content':'Найди в старых чатах настройку CUDA'}],library=db)
        db.search.assert_called_once()

    def test_project_prompt_not_in_every_chat(self):
        def system(text):return russian.apply_russian([{'role':'user','content':text}])[0]['content']
        self.assertLess(len(system('Привет')),450)
        self.assertIn('проект',system('Проверь проект в рабочей папке').lower())
