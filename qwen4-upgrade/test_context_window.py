from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve.context_window import Window, PREFIX
from serve.library import Library
from serve.context_background import Background, extract


class ContextTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Library(Path(tmp.name)/'trial.db')
        self.calls = []
        self.messages = [{'role':'system','content':'system'}] + [
            {'role':'user' if i%2==0 else 'assistant','content':str(i).zfill(2)+'x'*358} for i in range(18)
        ] + [{'role':'user','content':'latest'}]
        self.messages[1]["content"]="Код проекта 714. "+self.messages[1]["content"][17:]
        self.db.save_chat({'id':'a','messages':self.messages[1:]})

    def rpc(self,path,body):
        if path=='/apply-template':
            return {'prompt':''.join(m['content'] for m in body['messages'])}
        if path=='/tokenize':
            return {'tokens':range(len(body['content']))}
        self.calls.append(deepcopy(body))
        self.fail("Context processing should never start generation: "+path)

    def run_window(self, messages=None, key='a', preview=False):
        body={'messages':deepcopy(self.messages if messages is None else messages),'model':'qwen4-standard'}
        meta=Window(self.db,self.rpc).prepare(body,key,preview)
        return body['messages'],meta

    def test_threshold_and_protected_tail(self):
        for n,changed in [(5734,False),(5735,True)]:
            data=deepcopy(self.messages)
            data[1]['content']=''
            data=data[:15]+[data[-1]]
            data[1]['content']='y'*(n-sum(len(m['content']) for m in data))
            out,meta=self.run_window(data,key='')
            self.assertEqual(meta['changed'],changed)
            self.assertEqual(meta['before'],n)
            self.assertEqual(out[0],data[0])
            self.assertEqual(out[-13:],data[-13:])

    def test_reuse_growth_edit_isolation_delete(self):
        out,meta=self.run_window(preview=True)
        self.assertFalse(self.calls)
        self.assertEqual(meta['covered'],0)
        out,meta=self.run_window()
        self.assertEqual(meta['kept'],12)
        self.assertEqual(out[1]['role'],'user')
        self.assertTrue(out[1]['content'].startswith(PREFIX))
        self.assertIn('714',out[1]['content'])
        self.assertEqual(out[-13:],self.messages[-13:])
        self.assertEqual(self.db.get_chat('a')['messages'],self.messages[1:])
        self.db=Library(self.db.path)
        self.run_window()
        self.assertEqual(len(self.calls),0)
        self.assertEqual(self.run_window(key='other',preview=True)[1]['covered'],0)
        edited=deepcopy(self.messages)
        edited[1]['content']='changed'
        self.assertEqual(self.run_window(edited,preview=True)[1]['covered'],0)
        grown=self.messages[:-1]+self.messages[1:7]+[self.messages[-1]]
        self.assertTrue(self.run_window(grown)[1]['changed'])
        self.assertIn('714',self.run_window(grown)[0][1]['content'])
        self.db.delete_chat('a')
        self.assertEqual(self.run_window(grown,preview=True)[1]['covered'],0)

    def test_oversize_current_turn_does_not_get_cut(self):
        with self.assertRaises(ValueError):
            self.run_window([{'role':'user','content':'a'*10000}])
        self.assertFalse(self.calls)

    def test_tool_sequence_untouched(self):
        self.messages[2]['tool_calls']=[{'id':'one'}]
        out,info=self.run_window()
        self.assertFalse(info['changed'])
        self.assertEqual(out,self.messages)

    def test_extractive_fallback(self):
        real=self.rpc
        def patched(path,body):
            if path=='/v1/chat/completions':
                raise TimeoutError
            return real(path,body)
        self.rpc=patched
        out,meta=self.run_window()
        self.assertEqual(meta['method'],'extract')
        self.assertEqual(out[-1],self.messages[-1])

    def test_mixed_content_and_saved_attachments(self):
        item={'role':'user','content':[{'type':'text','text':'x'}, {'type':'image_url','image_url':{'url':'data:image/png;base64,AQ=='}}]}
        out,info=self.run_window([item],preview=True)
        self.assertTrue(info['estimated'])
        self.assertGreaterEqual(info['used'],560)
        self.assertEqual(out,[item])
        record={'role':'user','content':'original','attachments':[{'dataUrl':'abc'}]}
        self.db.save_chat({'id':'test','messages':[record]})
        self.assertEqual(self.db.get_chat('test')['messages'],[record])

    def background(self,build=extract):
        work=Background(self.db,build)
        self.db.background=work
        self.addCleanup(work.close)
        return work

    def wait_ready(self,work):
        with work.guard:
            self.assertTrue(work.guard.wait_for(lambda: not work.pending and work.current is None,timeout=4))

    def test_background_does_not_occupy_generation_slot(self):
        work=self.background()
        self.db.save_chat({'id':'a','messages':self.messages[1:-1]})
        self.wait_ready(work)
        original,meta=self.run_window(preview=True)
        self.assertEqual(original,self.messages)
        self.assertTrue(meta['prepared'])
        self.assertEqual(meta['covered'],0)
        self.rpc=lambda *args:self.fail('Prepared input unexpectedly repeated tokenizer or inference')
        out,meta=self.run_window()
        self.assertEqual(meta['origin'],'background')
        self.assertIn('714',out[1]['content'])
        self.assertEqual(out[-13:],self.messages[-13:])
        self.assertTrue(meta['changed'])

    def test_submit_while_worker_blocked(self):
        gate,entered=threading.Event(),threading.Event()
        def waiting(*args):
            entered.set()
            gate.wait(4)
            return 'outdated'
        work=self.background(waiting)
        self.addCleanup(gate.set)
        work.submit('a')
        self.assertTrue(entered.wait(2))
        start=time.monotonic()
        out,meta=self.run_window()
        self.assertLess(time.monotonic()-start,1)
        self.assertEqual(meta['origin'],'immediate')
        self.assertIn('714',out[1]['content'])
        self.db.delete_chat('a')
        gate.set()
        self.wait_ready(work)
        self.assertNotIn('a',work.ready)
        self.assertIsNone(self.db.get_chat('a'))

    def test_changed_prefix_or_different_session_cannot_reuse_candidate(self):
        work=self.background()
        work.submit('a')
        self.wait_ready(work)
        m=deepcopy(self.messages)
        m[1]['content']=m[1]['content'].replace('714','926')
        out,meta=self.run_window(m)
        self.assertEqual(meta['origin'],'immediate')
        self.assertIn('926',out[1]['content'])
        self.assertNotIn('714',out[1]['content'])
        self.assertEqual(self.run_window(key='idle')[1]['origin'],'immediate')

    def test_cumulative_decision_and_pending_work(self):
        key='Путь F:/LocalAI/desk. Номер 714.'
        rows=[dict(role='user',content='Теперь номер 927 вместо 714. Осталось проверить файл.'),
              dict(role='assistant',content='Проверка ещё не выполнена.')]
        for quick in [True,False]:
            summary=extract(key,rows,quick=quick)
            for field in ['F:/LocalAI/desk','927 вместо 714','Осталось проверить файл']:
                self.assertIn(field,summary)
            self.assertLessEqual(len(summary),1700)

    def test_no_background_work_for_partial_assistant(self):
        work=self.background()
        rows=deepcopy(self.messages[1:-1])
        rows[-1]['state']='streaming'
        self.db.save_chat({'id':'a','messages':rows})
        self.wait_ready(work)
        self.assertNotIn('a',work.ready)

    def test_ephemeral_preview_not_saved(self):
        work=self.background()
        self.run_window(preview=True)
        self.wait_ready(work)
        with self.db.connection() as db:
            self.assertEqual(db.execute('select count(*) from context_notes').fetchone()[0],0)
        self.assertEqual(self.db.get_chat('a')['messages'],self.messages[1:])
