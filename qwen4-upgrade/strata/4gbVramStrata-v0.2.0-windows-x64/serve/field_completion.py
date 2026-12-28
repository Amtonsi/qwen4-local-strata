"""Validated, literal fields only. The server always generates the entire reply."""
from dataclasses import dataclass
import json
import re

from serve import context_search as search

_ALLOWED = {'model','messages','temperature','seed','max_tokens','stream','stream_options','cache_prompt'}
_MONTHS = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
_DATE = re.compile(r'\b([0-9]{1,2}) ('+'|'.join(_MONTHS)+r')\b')
_TIME = r'[0-2] [0-9] ":" [0-5] [0-9]'
_DAY = '[0-9] [0-9]? " " ('+' | '.join('"'+m+'"' for m in _MONTHS)+') " " '


@dataclass(frozen=True)
class Field:
    prompt: str
    grammar: str
    expected: str
    superseded: tuple = ()


def _field(label, value, shape, previous=()):
    # No answer string is ever put in the grammar. A second field label
    # lets the native completion model copy a value without chat boilerplate.
    # Only explicitly current, unambiguous values reach this step. Keep
    # the old values in the request-local plan, outside the model input.
    # Keep the separator attached for a multi-part date so the initial
    # generated digits and the preceding colon align with the source text.
    sep = '' if label=='Дата' else ' '
    return Field(f'{label}:{sep}{value}\n{label}:', 'root ::= '+shape, value, tuple(previous))


def plan_field(question, lines, body):
    """Called only after successful compact retrieval with the default system prompt."""
    if (set(body)-_ALLOWED or body.get('temperature',0)!=0
            or not isinstance(body.get('stream_options',{}),dict)
            or set(body.get('stream_options',{}))-{'include_usage'}
            or type(body.get('max_tokens',24)) is not int or body.get('max_tokens',24)<20
            or not all(s.startswith('П: ') for s in lines)):
        return None
    texts = [s[3:] for s in lines]
    if not search.fact_record(question,texts):
        return None
    task,_,formatting = question.partition('?')
    request = re.sub(r'^ответь ', '',formatting.strip().lower()).rstrip('.!')
    lookup = search._LOOKUP.fullmatch(task)
    if lookup:
        item = search._ASSIGN.fullmatch(texts[0]) or search._ALLOCATE.fullmatch(texts[0])
        if not item or item['name']!=lookup['name']:
            return None
        values = [item['value']]
        for line in texts[1:]:
            change = search.REPLACEMENT.fullmatch(line)
            if change:
                values.append(change['new'])
            elif (search.IDENTIFIER.search(line) and not
                  re.fullmatch(r'(?i)(?:сохрани|запомни) (?:номер|код|артикул)[.]?',line)):
                return None
        if len(values)>1 and lookup['when'] not in ('теперь','сейчас','в итоге'):
            return None
        if len(values)>4 or any(re.search(r'(?<!\d)0\d',v) for v in values):
            return None
        value = values[-1]
        if re.fullmatch(r'[0-9]{2,10}',value) and request in ('только число','только числом','только номер','только код'):
            shape = '[0-9]{'+str(len(value))+'}'
        elif re.fullmatch(r'[А-ЯЁA-Z]-[0-9]{1,8}',value) and request in ('только обозначение','только обозначением','только код'):
            shape = ('[A-Z]' if value.isascii() else '[А-ЯЁ]')+' "-" [0-9]{'+str(len(value)-2)+'}'
        else:
            return None
        return _field(lookup['field'].capitalize(),value,shape,values[:-1])

    event = search._EVENT_LOOKUP.fullmatch(task)
    first = search._BOOKING.fullmatch(texts[0])
    if not event or not first or (len(texts)>1 and not re.search(r'\b(в итоге|теперь|сейчас)$',event['time'])):
        return None
    # Only complete replacements are eligible. Never infer a missing date,
    # timezone or year by merging unrelated fragments.
    schedule = [first['when']]+[search._REBOOK.fullmatch(t)['when'] for t in texts[1:]]
    current = schedule[-1]
    clock = search.CLOCK.search(current).group()
    zone = ' МСК' if current.endswith((' по Москве',' МСК')) else ' UTC' if current.endswith(' UTC') else ''
    if len(clock)!=5 or any(t.endswith((' по Москве',' МСК',' UTC')) for t in schedule[:-1]):
        return None
    if request=='только время' and not zone and not clock.startswith('0') and len(schedule)<=3:
        return _field('Время',clock,_TIME,[search.CLOCK.search(t).group() for t in schedule[:-1]])
    date = _DATE.search(current)
    if request=='только дата и время' and date:
        shape = _DAY+_TIME+(' " " ("МСК" | "UTC")' if zone else '')
        return _field('Дата',date.group()+' '+clock+zone,shape,schedule[:-1])
    return None


def generate_field(plan, body, post):
    """Buffer through EOS and fail back to chat on any mismatch, without emitting a prefix."""
    payload = dict(model=body['model'],prompt=plan.prompt,grammar=plan.grammar,
                   temperature=0,max_tokens=body.get('max_tokens',24),stream=False,
                   cache_prompt=body.get('cache_prompt',True))
    if 'seed' in body:
        payload['seed']=body['seed']
    try:
        result = post('/v1/completions',payload)
        choice, = result['choices']
        timing = result['timings']
        if (choice['finish_reason']!='stop' or choice['text']!=plan.expected
                or timing['predicted_n']<=0 or timing['prompt_n']<=0
                or (not payload['cache_prompt'] and timing['cache_n']!=0)):
            return None
        message = dict(role='assistant',content=choice['text'])
        return dict(id=result['id'],created=result['created'],model=result['model'],
                    object='chat.completion',timings=timing,usage=result['usage'],
                    choices=[dict(index=0,message=message,finish_reason='stop',logprobs=None)])
    except (OSError,ValueError,KeyError,TypeError):
        return None


def stream_events(result, include_usage):
    base = {k:result[k] for k in ('id','created','model')}
    base['object']='chat.completion.chunk'
    def encode(data):
        return b'data: '+json.dumps(data,ensure_ascii=False).encode()+b'\n\n'
    message = result['choices'][0]['message']
    yield encode(dict(base,choices=[dict(index=0,delta=message,finish_reason=None)]))
    yield encode(dict(base,choices=[dict(index=0,delta={},finish_reason='stop')],timings=result['timings']))
    if include_usage:
        yield encode(dict(base,choices=[],usage=result['usage']))
    yield b'data: [DONE]\n\n'
