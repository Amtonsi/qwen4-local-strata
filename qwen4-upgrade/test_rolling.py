from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'))


class RollingTests(unittest.TestCase):
    def run_parts(self, parts, **options):
        from serve.rolling import roll
        self.sent=[]
        def count(messages,kwargs):
            return 80+sum(len(x['content'])+len(x.get('reasoning_content','')) for x in messages)//3
        def backend(body):
            self.sent.append(body)
            reason,text,finish,n = parts[len(self.sent)-1]
            yield dict(id=str(len(self.sent)),model='test',created=7,
                       choices=[dict(delta=dict(role='assistant',reasoning_content=reason,content=text))])
            yield dict(choices=[dict(delta={},finish_reason=finish)],timings=dict(
                predicted_n=n,prompt_n=100,cache_n=0,predicted_ms=50,prompt_ms=300))
            yield dict(choices=[],usage=dict(completion_tokens=n,prompt_tokens=100))
        body=dict(stream=True,model='test',messages=[
            dict(role='system',content='Кратко.'),dict(role='user',content='Старый запрос'),
            dict(role='assistant',content='Код 902.'),dict(role='user',content='Текущая задача')],
            stream_options=dict(include_usage=True),**options)
        return list(roll(body,8192,count,backend,segment=32))

    def test_keeps_task_and_channels_across_two_rolls(self):
        events=self.run_parts([('начало '*600,'','length',32),('продолжение','один ','length',32),
                               ('','два','stop',4)],chat_template_kwargs={'enable_thinking':True})
        self.assertEqual(len(self.sent),3)
        second=self.sent[1]['messages']
        self.assertEqual(second[0]['content'],'Кратко.')
        self.assertEqual(second[-2]['content'],'Текущая задача')
        self.assertLess(len(second[-1]['reasoning_content']),4200)
        self.assertTrue(second[-1]['reasoning_content'].endswith('начало '))
        self.assertEqual(self.sent[2]['messages'][-1]['content'],'один ')
        self.assertTrue(all(x['cache_prompt'] is False for x in self.sent[1:]))
        self.assertEqual(len([e for e in events if 'strata_context' in e]),2)
        choices=[e['choices'][0] for e in events if e['choices']]
        self.assertEqual(''.join(x['delta'].get('content','') for x in choices),'один два')
        self.assertEqual([x.get('finish_reason') for x in choices if x.get('finish_reason')],['stop'])
        self.assertEqual(events[-1]['usage']['completion_tokens'],68)
        self.assertEqual(len(set(e['id'] for e in events)),1)

    def test_explicit_total_is_not_reset(self):
        events=self.run_parts([('','первая','length',32),('','вторая','length',8)],max_tokens=40)
        self.assertEqual([b['max_tokens'] for b in self.sent],[32,8])
        self.assertEqual(events[-2]['choices'][0]['finish_reason'],'length')

    def test_normal_stop_no_restart(self):
        self.assertFalse(any('strata_context' in e for e in self.run_parts([('','Готово','stop',3)])))

    def test_empty_length_stops(self):
        events=self.run_parts([('','','length',1)])
        self.assertEqual(len(self.sent),1)
        self.assertEqual(events[-2]['choices'][0]['finish_reason'],'length')

    def test_repeating_segment_is_bounded(self):
        self.run_parts([('','зацикливание','length',32)]*3)
        self.assertLessEqual(len(self.sent),3)

    def test_full_window_is_recounted_and_compacted_repeatedly(self):
        from serve.rolling import roll
        sizes=[]
        parts=[]
        def count(ms,opts):
            n=sum(len(x.get('reasoning_content',''))+len(x['content']) for x in ms)+80
            sizes.append(n)
            return n
        def backend(b):
            self.assertLessEqual(sizes[-1]+b['max_tokens'],8192-96)
            parts.append(b)
            n=b['max_tokens'] if len(parts)<3 else 2
            delta=({'reasoning_content':str(len(parts))*n} if len(parts)<3 else {'content':'OK'})
            yield dict(id='id',choices=[dict(delta=delta,finish_reason='length' if len(parts)<3 else 'stop')],
                       timings={'predicted_n':n,'prompt_n':sizes[-1]})
        body=dict(model='test',stream=True,stream_options={'include_usage':True},
                  chat_template_kwargs={'enable_thinking':True},
                  messages=[dict(role='user',content='старая запись. '*215),dict(role='assistant',content='Да.'),
                            dict(role='user',content='задача')])
        frames=list(roll(body,8192,count,backend))
        self.assertEqual(len(parts),3)
        self.assertGreater(frames[-1]['usage']['completion_tokens'],8192)
        self.assertEqual(len([e for e in frames if 'strata_context' in e]),2)
        self.assertEqual(parts[-1]['messages'][-2]['content'],'задача')

    def test_supported_thinking_levels_and_exclusions(self):
        from serve.rolling import configure,eligible
        for source,target in [('medium','high'),('minimal','low'),('xhigh','xhigh')]:
            body=dict(reasoning_effort=source,stream=True,messages=[dict(role='user',content='задача')])
            self.assertTrue(eligible(body))
            self.assertFalse(eligible(dict(body,tools=[])))
            self.assertFalse(eligible(dict(body,stream=False)))
            self.assertTrue(configure(body))
            self.assertEqual(body['chat_template_kwargs']['reasoning_effort'],target)
            self.assertNotIn('reasoning_effort',body)
        self.assertFalse(configure(dict(reasoning_effort='none')))
