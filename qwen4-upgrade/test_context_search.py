from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve.context_search import HistorySearch, Index, split_history
from serve.context_window import Window


class ColdStartTests(unittest.TestCase):
    def setUp(self):
        self.search=HistorySearch()
        self.data=[dict(role='system',content='Сохрани стиль.')]
        for i in range(45):
            self.data.extend([dict(role='user',content=f'Поступление поставки {i} подтверждено.'),
                              dict(role='assistant',content='Принято.')])
        self.data[49]['content']='Отчёт по «Кедру» в среду в 14:00.'
        self.data[81]['content']='Переносим встречу по Кедру на четверг в 16:00.'
        self.data.append(dict(role='user',content='Когда встреча по Кедру?'))
        self.window=Window(None,None)
        self.window.tokens=lambda ms:sum(len(m['content']) for m in ms)

    def run_query(self, data=None, sid='a', preview=False):
        source=self.data if data is None else data
        body=dict(messages=deepcopy(source))
        info=dict(used=4000,estimated=False)
        changed=self.search.apply(self.window,source,body,sid,info,preview)
        return changed,body['messages'],info

    def test_preview_and_first_send(self):
        preview=self.data[:-1]
        enabled,out,meta=self.run_query(preview,preview=True)
        self.assertTrue(enabled)
        self.assertEqual(out,preview)
        self.assertEqual(meta['prefill'],'indexed')
        enabled,out,meta=self.run_query()
        self.assertTrue(enabled)
        self.assertTrue(meta['index_hit'])
        self.assertEqual(meta['origin'],'retrieval')
        self.assertEqual(out[0],self.data[0])
        self.assertEqual(out[-1],self.data[-1])
        self.assertIn('16:00',out[1]['content'])
        self.assertIn('14:00',out[1]['content'])
        self.assertLess(out[1]['content'].index('14:00'),out[1]['content'].index('16:00'))

    def test_middle_and_immediate_no_preview(self):
        self.data[43]['content']='Ячейка заказа Снегирь — Ж-192.'
        self.data[-1]['content']='Какая ячейка у заказа Снегирь?'
        enabled,out,meta=self.run_query()
        self.assertTrue(enabled)
        self.assertFalse(meta['index_hit'])
        self.assertIn('Ж-192',out[1]['content'])
        self.assertLess(meta['used'],meta['normal_tokens']//3)

    def test_correction_without_entity(self):
        self.data[-3]['content']='Исправление. Переносим на пятницу в 18:00.'
        self.assertIn('18:00',self.run_query()[1][1]['content'])

    def test_edit_delete_isolation(self):
        self.run_query()
        self.assertFalse(self.run_query(sid='b')[2]['index_hit'])
        self.data[81]['content']='Переносим встречу по Кедру на пятницу в 19:00.'
        _,out,meta=self.run_query(sid='b')
        self.assertFalse(meta['index_hit'])
        self.assertNotIn('16:00',out[1]['content'])
        self.assertIn('19:00',out[1]['content'])
        self.search.forget('b')
        self.assertIsNone(self.search.index)

    def test_preserve_full_analysis_and_instructions(self):
        for question in ('Сделай сводку диалога','Перескажи весь чат','Покажи полный контекст',
                         'Проанализируй встречу по Кедру','Продолжи','Переведи последнее сообщение'):
            self.data[-1]['content']=question
            enabled,out,_=self.run_query()
            self.assertFalse(enabled)
            self.assertEqual(out,self.data)

    def test_code_image_tool_skipped(self):
        for part in (dict(role='assistant',content='```python\nprint(1)\n```'),
                     dict(role='assistant',content='',tool_calls=[{}]),
                     dict(role='user',content=[dict(type='image_url')]),dict(role='tool',content='ok')):
            data=deepcopy(self.data)
            data[-2]=part
            self.assertFalse(self.run_query(data)[0])
        self.assertFalse(self.run_query(sid='')[0])

    def test_no_cache_of_drafts(self):
        self.run_query(preview=True)
        self.data[-1]['content']='Какой номер отчёта?'
        self.assertTrue(self.run_query(preview=True)[2]['index_hit'])
        self.assertNotIn('номер отчёта',str(self.search.index.rows))

    def test_constraints_and_duplicates(self):
        self.data[3]['content']='Никогда не удаляй исходный файл.'
        _,out,_=self.run_query()
        self.assertIn('Никогда не удаляй',out[1]['content'])
        self.assertLessEqual(out[1]['content'].count('Принято.'),1)

    def test_summary_skips_unused_index(self):
        self.data[-1]['content']='Сделай сводку диалога'
        self.assertFalse(self.run_query()[0])
        self.assertIsNone(self.search.index)

    def test_rescheduled_after_neutral_messages(self):
        self.data[49]['content']='Встреча по проекту Кедр назначена на среду в 14:00.'
        self.data[81]['content']='Первая поставка прибыла.'
        self.data[55]['content']='Переносим на четверг в 16:00.'
        self.data[-1]['content']='Во сколько в итоге встреча по Кедру? Только время.'
        self.assertIn('16:00',self.run_query()[1][1]['content'])
        self.data[53]['content']='Созвон по проекту Сосна назначен на пятницу в 12:30.'
        self.assertNotIn('16:00',self.run_query()[1][1]['content'])

    def test_explicit_identifier_correction_chain(self):
        self.data[7]['content']='Код проекта Маяк — 714.'
        self.data[29]['content']='Исправление: 927 вместо 714.'
        self.data[51]['content']='Исправление: 681 вместо 927.'
        self.data[61]['content']='Исправление: 114 вместо 715.'
        self.data[-1]['content']='Какой код проекта Маяк?'
        quote=self.run_query()[1][1]['content']
        self.assertIn('927 вместо 714',quote)
        self.assertIn('681 вместо 927',quote)
        self.assertNotIn('114 вместо',quote)
