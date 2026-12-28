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
        self.assertEqual(second[-1]['reasoning_content'],'начало '*600)
        self.assertTrue(second[-1]['reasoning_content'].endswith('начало '))
        self.assertEqual(self.sent[2]['messages'][-1]['content'],'один ')
        self.assertEqual(self.sent[2]['chat_template_kwargs'],self.sent[0]['chat_template_kwargs'])
        self.assertEqual(self.sent[2]['messages'][-1]['reasoning_content'],'начало '*600+'продолжение')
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
            self.assertEqual(count(b['messages'],{})+b['max_tokens'],8192)
            parts.append(b)
            n=b['max_tokens'] if len(parts)<3 else 2
            delta=({'reasoning_content':str(len(parts))*n} if len(parts)<3 else {'content':'OK'})
            yield dict(id='id',choices=[dict(delta=delta,finish_reason='length' if len(parts)<3 else 'stop')],
                       timings={'predicted_n':n,'prompt_n':sizes[-1]})
        body=dict(model='test',stream=True,stream_options={'include_usage':True},
                  chat_template_kwargs={'enable_thinking':True},
                  messages=[dict(role='user',content='старая запись. '*150),dict(role='assistant',content='Да.'),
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

    def test_real_slot_size_before_any_checkpoint(self):
        from serve.rolling import roll
        from serve.turn_window import prepare
        rows=[dict(role='user',content='Журнал '+str(i)) for i in range(64)]
        rows.append(dict(role='user',content='Вопрос'))
        body=dict(model='test',messages=rows,chat_template_kwargs={'enable_thinking':True})
        def count(ms,opts):
            self.assertTrue(opts['enable_thinking'])
            return 8191 if len(ms)>=65 else 720
        info=prepare(body,8192,count)
        self.assertEqual(info['used'],8191)
        self.assertIs(body['messages'],rows)
        calls=[]
        def backend(b):
            calls.append(b)
            first=len(calls)==1
            if first:
                self.assertEqual(b['max_tokens'],1)
            else:
                self.assertEqual(b['messages'][-1].get('reasoning_content'),'черновик')
                self.assertFalse(any('черновик' in m['content'] for m in b['messages']))
            yield dict(id='id',choices=[dict(delta=({'reasoning_content':'черновик'} if first
                       else {'content':'OK'}),finish_reason='length' if first else 'stop')],
                       usage=dict(prompt_tokens=8191 if first else 720,completion_tokens=1))
        frames=list(roll(body,8192,count,backend))
        change=next(e['strata_context'] for e in frames if 'strata_context' in e)
        self.assertEqual(change['occupied'],8192)
        self.assertEqual(change['history_mode'],'excerpts')
        self.assertTrue(change['draft_exact'])

    def test_lossless_lines_preserve_values_roles_and_exceptions(self):
        from serve.turn_window import pack_lines,expand_lines
        text='\n'.join('Строка '+i+' — подтверждена сверка по журналу №17.' for i in
                         ('005','005','102','9','01'))+'\nИсключение №9 отменено.\n'
        self.assertLess(len(pack_lines(text)),len(text))
        self.assertEqual(expand_lines(pack_lines(text)),text)
        self.assertEqual(pack_lines('one\ntwo\nthree'),'one\ntwo\nthree')

    def test_no_room_for_system_and_user(self):
        from serve.turn_window import prepare
        with self.assertRaises(ValueError):
            prepare(dict(messages=[dict(role='user',content='вопрос')],chat_template_kwargs={}),
                    8192,lambda ms,kwargs:8192)

    def test_oversized_history_keeps_middle_and_correction(self):
        from serve.turn_window import prepare
        rows=[dict(role='user',content=f'Запись журнала отгрузки {i}.') for i in range(320)]
        rows[160]=dict(role='user',content='Проект «Берилл» отправлен в Омск, номер 847.')
        rows[-1]=dict(role='user',content='Исправление по проекту «Берилл». Теперь номер 739 вместо 847.')
        task=dict(role='user',content='Какой номер и город у проекта «Берилл»?')
        source=[dict(role='system',content='Точно.')]+rows+[task]
        body=dict(messages=source,chat_template_kwargs={'enable_thinking':True})
        info=prepare(body,8192,lambda ms,opts:sum(len(m['content'])+10 for m in ms))
        self.assertEqual(info['method'],'excerpts')
        self.assertIn('Омск',body['messages'][1]['content'])
        self.assertIn('739 вместо 847',body['messages'][1]['content'])
        self.assertIs(body['messages'][-1],task)
        self.assertIs(body['messages'][0],source[0])
        self.assertEqual(len(source),322)

    def test_oversized_records_are_packed_before_extraction(self):
        from serve.turn_window import prepare,expand_lines
        log='\n'.join(f'Запись {i}. Контроль качества пройден.' for i in range(300))
        task=dict(role='user',content='Проверь.')
        source=[dict(role='user',content=log),dict(role='assistant',content='OK'),task]
        body=dict(messages=source,chat_template_kwargs={'enable_thinking':True})
        info=prepare(body,8192,lambda ms,opts:sum(len(m['content'])+10 for m in ms))
        self.assertEqual(info['method'],'packed')
        self.assertEqual(expand_lines(body['messages'][0]['content']),log)
        self.assertEqual(source[0]['content'],log)
        self.assertEqual(body['messages'][1:],source[1:])

    def test_long_immutable_task_can_still_make_progress(self):
        from serve.turn_window import fit
        source=[dict(role='user',content='вопрос')]
        ms,n,mode,exact=fit(source,8192,lambda ms,opts:7780,{},'часть')
        self.assertEqual((n,mode,exact),(7780,'full',True))
        self.assertEqual(ms[0],source[0])
        self.assertEqual(ms[1]['reasoning_content'],'часть')

    def test_packed_conversation_round_trip_and_exceptions(self):
        from serve.turn_window import pack_history,expand_history
        history=[]
        for n in range(12):
            history.extend([dict(role='user',content='\n'.join(
                f'Строка журнала {n}-{i} с данными, у которых совпадают все поля кроме номера.'
                for i in range(8))),dict(role='assistant',content='Отмена.' if n==5 else 'Да.')])
        history[17]['name']='reviewer'
        packed=pack_history(history)
        self.assertLess(len(packed),len(history))
        self.assertEqual(expand_history(packed),history)
        self.assertIn(history[11],packed)
        self.assertIn(history[17],packed)
        self.assertEqual(len(history),24)

    def test_early_packing_preserves_original_and_budget(self):
        from serve.turn_window import prepare
        journal='\n'.join(f'Запись {i}. Контроль качества пройден.' for i in range(165))
        rows=[dict(role='system',content='источник'),dict(role='user',content=journal),
              dict(role='assistant',content='да'),dict(role='user',content='проверь')]
        def count(ms,options):
            return sum(len(m['content']) for m in ms)
        body=dict(messages=rows,chat_template_kwargs={})
        self.assertTrue(5734<count(rows,{})<8192)
        info=prepare(body,8192,count)
        self.assertEqual(info['method'],'packed')
        self.assertIs(body['messages'][0],rows[0])
        self.assertIs(body['messages'][-1],rows[-1])
        self.assertEqual(rows[1]['content'],journal)
        raw=dict(messages=rows,chat_template_kwargs={})
        self.assertEqual(prepare(raw,8192,count,early=False)['method'],'full')
        self.assertIs(raw['messages'],rows)

    def test_resume_respects_kv_choice_and_reports_real_hits(self):
        for opt in (True,False):
            events=self.run_parts([('часть','','length',32),('далее','ok','stop',7)],
                                  chat_template_kwargs={'enable_thinking':True},cache_prompt=opt)
            self.assertEqual(self.sent[1]['cache_prompt'],opt)
            hit=events[-2]['timings']['strata_resume'][0]
            self.assertEqual(hit['cached'],0)
            self.assertEqual(hit['input'],100)

    def test_compact_history_must_be_unambiguous(self):
        from serve.turn_window import pack_history
        for marker in ('⟦по сообщениям 1…5⟧','⟦по порядку 8,9⟧','⟦ответ на каждое⟧ '):
            rows=[dict(role='user',content=marker+'\n'+'запись\n'*10)]
            self.assertIs(pack_history(rows),rows)

    def test_reuse_measures_only_the_stable_candidate(self):
        from serve.turn_window import fit
        original=[dict(role='user',content='данные'),dict(role='user',content='вопрос')]
        packed=[dict(role='user',content='ряд'),original[-1]]
        checks=[]
        def count(ms,opts):
            checks.append(ms)
            return 500
        ms,used,mode,exact=fit(original,8192,count,{},'шаг',packed=packed)
        self.assertEqual((used,mode,exact),(500,'packed',True))
        self.assertEqual(checks,[ms])
        self.assertEqual(ms[:-1],packed)
        self.assertEqual(len(packed),2)

    def test_full_slot_prepares_lossless_prefix_with_no_draft(self):
        from serve.turn_window import stage_resume
        calls=[]
        def post(path,payload):
            calls.append((path,payload))
            return dict(usage=dict(prompt_tokens=650,completion_tokens=1,
                                    prompt_tokens_details={'cached_tokens':0}))
        body=dict(model='test',chat_template_kwargs={'enable_thinking':True},max_tokens=256,
                  messages=[dict(role='system',content='Правило'),
                            dict(role='user',content='\n'.join(f'Проверка записи {i}. Есть отметка.' for i in range(100))),
                            dict(role='assistant',content='Да'),dict(role='user',content='Задача')])
        info=dict(used=8161,total=8192,method='full')
        packed=stage_resume(body,info,lambda ms,opts:650,post)
        self.assertIs(packed[0],body['messages'][0])
        self.assertIs(packed[-1],body['messages'][-1])
        self.assertEqual(info['staged']['input'],650)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][1]['max_tokens'],1)
        self.assertFalse(calls[0][1]['cache_prompt'])
        self.assertEqual(calls[0][1]['messages'],packed)
        for small in (dict(info,used=200),dict(info,method='packed')):
            self.assertIsNone(stage_resume(body,small,lambda *a:650,post))
        self.assertIsNone(stage_resume(dict(body,max_tokens=30),info,lambda *a:650,post))
        self.assertIsNone(stage_resume(body,info,lambda *a:8190,post))
        self.assertEqual(len(calls),1)
        def unavailable(*args):
            raise OSError('unavailable')
        self.assertIsNone(stage_resume(body,info,lambda *a:650,unavailable))
        self.assertEqual(info['staged']['status'],'failed')

    def test_checkpoint_plans_preserve_the_original_prefix_and_task(self):
        from serve.turn_window import stage_resume,expand_history
        fixed=[dict(role='system',content='Стиль'),dict(role='developer',content='Задача')]
        history=[]
        for n in range(16):
            history.extend([dict(role='user',content='\n'.join(
                f'Запись {n}. Число {j}. Итог сверили.' for j in range(8))),
                dict(role='assistant',content='Да')])
        task=dict(role='user',content='Сравни')
        body=dict(messages=fixed+history+[task],chat_template_kwargs={},max_tokens=512)
        info=dict(used=8161,total=8192,method='full')
        calls=[]
        def count(ms,opts):
            calls.append(ms)
            return 6000+100*next(i for i,m in enumerate(ms[2:]) if '⟦' in m['content'])
        def unexpected(*args):
            self.fail('Extra inference during planning')
        plan=stage_resume(body,info,count,unexpected,checkpoints=True)
        self.assertEqual(plan[:12],body['messages'][:12])
        self.assertIs(plan[-1],task)
        self.assertEqual(expand_history(plan[2:-1]),history)
        self.assertEqual((info['staged']['unchanged'],info['staged']['input']),(10,7000))
        self.assertEqual(info['staged']['discarded'],0)
        self.assertLessEqual(len(calls),5)
        self.assertIsNone(stage_resume(body,dict(info),lambda *_:7140,unexpected,checkpoints=True))
        self.assertIsNone(stage_resume(body,dict(info,used=7000),unexpected,unexpected,checkpoints=True))

    def test_checkpoint_skips_ambiguous_markers_and_plain_or_unmeasured_text(self):
        from serve.turn_window import stage_resume
        def unexpected(*args):
            self.fail('Unexpected request')
        info=dict(used=8191,total=8192,method='full')
        body=dict(messages=[dict(role='user',content='Письмо'),dict(role='assistant',content='Ок'),
                            dict(role='user',content='Проверка')],chat_template_kwargs={})
        self.assertIsNone(stage_resume(body,info,unexpected,unexpected,checkpoints=True))
        body['messages'][0]['content']='Строка 1\nСтрока 2\nСтрока 3\nСтрока 4'
        body['messages'][1]['content']='⟦по порядку 1,2⟧'
        self.assertIsNone(stage_resume(body,info,unexpected,unexpected,checkpoints=True))
        body['messages'][1]['content']='Ок'
        self.assertIsNone(stage_resume(body,info,lambda *_:0,unexpected,checkpoints=True))
        self.assertEqual(info['staged']['status'],'failed')

    def test_resume_cache_only_after_first_pass(self):
        parts=[('фрагмент','','length',32),('далее','ок','stop',8)]
        self.run_parts(parts,cache_prompt=False,chat_template_kwargs={'enable_thinking':True})
        self.assertFalse(any(p['cache_prompt'] for p in self.sent))

    def test_staged_turn_reuses_prefix_only_on_continuation(self):
        from serve.rolling import roll
        source=[dict(role='user',content='журнал'),dict(role='assistant',content='да'),
                dict(role='user',content='результат')]
        prefix=[dict(role='user',content='ряд'),source[-1]]
        def count(ms,kwargs):
            return 8161 if ms==source else 875
        calls=[]
        def backend(body):
            calls.append(body)
            first=len(calls)==1
            yield dict(id='id',choices=[dict(delta={'reasoning_content':'часть'} if first
                       else {'reasoning_content':'далее','content':'ответ'},
                       finish_reason='length' if first else 'stop')],
                       usage=dict(prompt_tokens=8161 if first else 875,
                                  completion_tokens=31 if first else 4,
                                  prompt_tokens_details=dict(cached_tokens=0 if first else 844)))
        request=dict(model='test',messages=source,max_tokens=128,cache_prompt=False,
                     stream_options=dict(include_usage=True),chat_template_kwargs={'enable_thinking':True})
        result=list(roll(request,8192,count,backend,packed=prefix,staged=True))
        self.assertEqual([b['cache_prompt'] for b in calls],[False,True])
        self.assertEqual([b['max_tokens'] for b in calls],[31,97])
        self.assertEqual(calls[1]['messages'][:-1],prefix)
        self.assertEqual(calls[1]['messages'][-1]['reasoning_content'],'часть')
        self.assertEqual(result[-1]['usage']['completion_tokens'],35)
        self.assertEqual(result[-2]['timings']['strata_resume'][0]['cached'],844)
        self.assertEqual(next(e['strata_context']['occupied'] for e in result
                              if 'strata_context' in e),8192)

    def test_ui_full_window_is_optional(self):
        js=(Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64/serve/web/chat.js').read_text('utf8')
        self.assertIn('fullWindow: false',js)
        self.assertIn('data-extra="fullWindow"',js)
        self.assertIn('body.strata_full_window = true',js)
