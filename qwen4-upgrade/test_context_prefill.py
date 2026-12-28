from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0,str(Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve.context_prefill import Prefill, history_only
from serve.library import Library
from serve.russian import apply_russian

class PrefillTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Library(Path(tmp.name)/'warm.db')
        self.data=[dict(role='user',content='a'*640),dict(role='assistant',content='ok')]
        self.calls=[]
        self.db.save_chat(dict(id='a',messages=self.data))

    def rpc(self,path,data):
        if path=='/apply-template':
            return dict(prompt=''.join(m['content'] for m in data['messages']))
        return dict(tokens=list(data['content'].encode()))

    def worker(self,send=None,temperature=None):
        p=Prefill(self.db,self.rpc,send or self.calls.append,lambda m:True,8192,256,temperature)
        self.addCleanup(p.close)
        return p

    def wait(self,p,stage):
        with p.guard:
            self.assertTrue(p.guard.wait_for(lambda:p.stage==stage,timeout=3),p.status())

    def test_draft_changes_never_enter_prefix_and_no_writes(self):
        p=self.worker()
        p.schedule('a','m',self.data+[dict(role='user',content='DRAFT')])
        self.wait(p,'ready')
        self.assertEqual(bytes(self.calls[-1]),b'a'*640+b'ok')
        self.assertEqual(p.schedule('a','m',self.data+[dict(role='user',content='OTHER')]),'ready')
        self.assertEqual(len(self.calls),3)
        with self.db.connection() as db:
            self.assertFalse(db.execute('select count(*) from context_notes').fetchone()[0])
        self.assertEqual(self.db.get_chat('a')['messages'],self.data)

    def test_compression_is_not_committed_by_prefill(self):
        from serve.context_background import Background
        self.db.background=Background(self.db)
        self.addCleanup(self.db.background.close)
        data=self.data*12
        self.db.save_chat(dict(id='a',messages=data))
        p=self.worker()
        p.schedule('a','m',data)
        self.wait(p,'ready')
        self.assertLess(len(self.calls[-1]),5735)
        with self.db.connection() as db:
            self.assertFalse(db.execute('select count(*) from context_notes').fetchone()[0])

    def test_cancel_does_not_wait_for_read(self):
        gate=threading.Event()
        entered=threading.Event()
        def send(ids):
            self.calls.append(ids)
            entered.set()
            gate.wait(4)
        p=self.worker(send)
        self.addCleanup(gate.set)
        p.schedule('a','m',self.data)
        self.assertTrue(entered.wait(2))
        p.cancel('a')
        self.assertEqual(p.status()['stage'],'idle')
        gate.set()
        p.close()
        self.assertEqual(len(self.calls),1)

    def test_history_and_model_edits(self):
        p=self.worker()
        p.schedule('a','m',self.data)
        self.wait(p,'ready')
        self.assertEqual(p.schedule('a','other',self.data),'queued')
        self.wait(p,'ready')
        self.assertEqual(p.schedule('a','other',self.data+[dict(role='assistant',content='edit')]),'queued')
        p.cancel('b')
        self.assertEqual(p.stage,'queued')
        p.cancel('a')
        self.assertEqual(p.stage,'idle')

    def test_no_prefill_for_tools_or_images(self):
        for msg in [dict(role='tool',content='ok'),dict(role='user',content=[]),
                    dict(role='assistant',tool_calls=[{}],content='ok')]:
            self.assertFalse(history_only(self.data+[msg]))
        self.assertFalse(history_only([dict(role='user',content='only draft')]))

    def test_small_batches_and_unknown_sensor(self):
        p=self.worker()
        p.telemetry=lambda:{'mode':'light'}
        p.schedule('a','m',self.data)
        self.wait(p,'ready')
        self.assertEqual(len(self.calls[0]),128)
        self.assertEqual(bytes(self.calls[-1]),b'a'*640+b'ok')
        p.cancel()
        self.calls.clear()
        p.telemetry=lambda:None
        p.schedule('a','m',self.data)
        self.wait(p,'idle')
        self.assertFalse(self.calls)

    def test_hot_gpu_cancels_without_waiting(self):
        p=self.worker(temperature=lambda:89)
        p.schedule('a','m',self.data)
        import time
        for _ in range(30):
            if p.status()['stage']=='cooling':break
            time.sleep(.03)
        self.assertEqual(p.status()['stage'],'cooling')
        p.cancel()
        p.close()
        self.assertFalse(self.calls)

    def test_previous_generation_is_not_reprocessed(self):
        p=self.worker()
        p.remember('a','m',self.data[:-1])
        p.schedule('a','m',self.data)
        self.wait(p,'reused')
        self.assertFalse(self.calls)

    def test_identifier_questions_and_development_are_distinct(self):
        def system(question):
            return apply_russian([dict(role='user',content=question)])[0]['content']
        self.assertEqual(system('Напомни код заказа'),system('Добрый день'))
        self.assertEqual(system('Какой номер проекта мы выбрали?'),system('Добрый день'))
        self.assertIn('Системная разработка',system('Покажи исходный код проекта'))
        self.assertIn('Системная разработка',system('Какой код ошибки выдал скрипт?'))
