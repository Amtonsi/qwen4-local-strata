from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'))


class FieldTests(unittest.TestCase):
    def plan(self, question='Какой код проекта Берег теперь? Только число.', lines=None, **options):
        from serve.field_completion import plan_field
        return plan_field(question, ['П: '+s for s in (lines or [
            'Код проекта Берег — 438.', 'Исправление: 859 вместо 438.'])], options)

    def test_unambiguous_correction_and_generic_shape(self):
        plan = self.plan()
        self.assertNotIn('438',plan.prompt)
        self.assertEqual(plan.superseded,('438',))
        self.assertIn('859',plan.prompt)
        self.assertEqual(plan.expected,'859')
        self.assertNotIn('859',plan.grammar)
        self.assertIsNone(self.plan('Какой код проекта Берег был в начале? Только число.'))
        self.assertIsNone(self.plan(lines=['Код проекта Берег — 0005.']))
        self.assertIsNone(self.plan(lines=['Код проекта Берег — 245.', 'Если согласуют.']))
        self.assertIsNone(self.plan(lines=['Код проекта Берег — 123.', 'Исправление: 217 вместо 269.']))

    def test_calendar_keeps_zone_and_declines_partial_moves(self):
        q = 'Когда в итоге встреча по Волге? Только дата и время.'
        lines = ['Встреча по проекту Волга в среду 5 июня в 09:00.',
                 'Переносим на пятницу 7 июня в 18:15 по Москве.']
        plan = self.plan(q, lines)
        self.assertEqual(plan.expected,'7 июня 18:15 МСК')
        self.assertNotIn('18:15',plan.grammar)
        self.assertEqual(plan.superseded,('среду 5 июня в 09:00',))
        self.assertIsNone(self.plan('Во сколько в итоге встреча по Волге? Только время.', lines[:1]))
        self.assertIsNone(self.plan(q, lines[:1]+['Переносим на 18:15.']))
        self.assertIsNone(self.plan(q, lines[:1]+['Переносим на пятницу в 18:15, если решат.']))

    def test_respect_caller_options(self):
        for opt in [dict(temperature=.7),dict(tools=[]),dict(stream_options={'include_obfuscation': True}),
                    dict(grammar='custom'),dict(max_tokens=2),dict(logprobs=True),dict(response_format={}),
                    dict(reasoning_effort='high'),dict(stop=['!']),dict(n=2),dict(top_p=.5)]:
            self.assertIsNone(self.plan(**opt),opt)

    def test_only_verified_backend_output_can_leave_server(self):
        from serve.field_completion import generate_field
        plan = self.plan()
        body = dict(model='test',max_tokens=24,temperature=0,seed=321,cache_prompt=False)
        response = dict(id='abc',model='test',created=5,usage={'completion_tokens':4},
                        timings=dict(cache_n=0,prompt_n=12,predicted_n=4))
        for value,reason,ok in [('859','stop',True),('859','length',False),('438','stop',False),
                                ('859.','stop',False),('','stop',False)]:
            post = Mock(return_value=dict(response,choices=[dict(index=0,text=value,finish_reason=reason)]))
            reply = generate_field(plan,body,post)
            self.assertEqual(reply is not None,ok)
            self.assertEqual(post.call_args.args[0],'/v1/completions')
            self.assertIs(post.call_args.args[1]['cache_prompt'],False)
            self.assertEqual(post.call_args.args[1]['max_tokens'],24)
            if ok:
                self.assertIs(reply['choices'][0]['message']['content'],value)
                self.assertEqual(reply['timings'],response['timings'])
        for bad in [{},OSError('offline'),{'choices':[]}]:
            self.assertIsNone(generate_field(plan,body,Mock(side_effect=[bad])))

    def test_stream_only_after_validation_and_usage_once(self):
        import json
        from serve.field_completion import stream_events
        result=dict(id='sample',model='qwen4-heretic',created=0,timings={'predicted_n':5},
                    usage={'completion_tokens':5},
                    choices=[dict(message=dict(role='assistant',content='Г-27'))])
        for usage in (True,False):
            lines=list(stream_events(result,usage))
            self.assertEqual(lines[-1], b'data: [DONE]\n\n')
            events=[json.loads(line[6:]) for line in lines[:-1]]
            self.assertEqual(events[0]['choices'][0]['delta']['content'],'Г-27')
            self.assertEqual(events[1]['choices'][0]['finish_reason'],'stop')
            self.assertEqual(events[1]['timings'],result['timings'])
            self.assertEqual(sum('usage' in e for e in events),int(usage))

    def test_route_ignores_non_user_fragments_and_custom_client(self):
        from serve.field_completion import plan_field
        q='Какой код проекта Берег теперь? Только число.'
        self.assertIsNone(plan_field(q,['А: Код проекта Берег — 438.'],{}))
        self.assertIsNone(self.plan(lines=['Код проекта Ветер — 438.']))
        self.assertIsNone(self.plan(lines=['Код проекта Берег — 438.', 'Отмена.']))
        self.assertIsNone(self.plan(lines=['Код проекта Берег — 438.', 'Поменять на 321.']))
        self.assertIsNone(self.plan(lines=['Код проекта Берег — 438.'],strata_mcp=True))

    def test_strict_total_rejects_partial_deceptively_fast_outputs(self):
        if not (ROOT/'tools/bench-long.py').exists():
            self.skipTest('benchmark is packaged with repository')
        import runpy
        check=runpy.run_path(str(ROOT/'tools/bench-long.py'))['meets_target']
        row=dict(correct=True,finish='stop',done=True,generated=4,total_s=.999999,
                 cached=0,index_hit=False,origin='retrieval')
        self.assertTrue(check([row]*15))
        self.assertFalse(check([row]*14))
        for bad in (dict(finish='length'),dict(done=False),dict(generated=0),dict(cached=1),
                    dict(total_s=1),dict(index_hit=True),dict(correct=False)):
            self.assertFalse(check([row]*14+[dict(row,**bad)]))
