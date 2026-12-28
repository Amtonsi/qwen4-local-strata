"""Resume a plain streamed turn across llama.cpp context boundaries."""
import json
import time
import urllib.request

from serve.turn_window import fit

# A single user-visible reply, not an unbounded background loop.
TOTAL_LIMIT = 131072
MAX_PARTS = 32
MARGIN = 96
LEVELS = {'minimal':'low','low':'low','medium':'high','high':'high','max':'xhigh','xhigh':'xhigh'}


def configure(body):
    enabled = body.pop('enable_thinking',None)
    level = body.pop('reasoning_effort',None)
    if enabled is False or level in ('none','off'):
        body.pop('reasoning_budget_tokens',None)
        return False
    if level in LEVELS or enabled or body.get('reasoning_budget_tokens'):
        body['chat_template_kwargs'] = dict(enable_thinking=True,reasoning_effort=LEVELS.get(level,'high'))
        body['reasoning_format']='deepseek'
        return True
    return False


def eligible(body):
    return (body.get('stream') and body.get('n',1)==1 and
            not any(k in body for k in ('tools','tool_choice','grammar','json_schema','response_format',
                                        'chat_template_kwargs','logprobs','strata_mcp','strata_web_search',
                                        'max_completion_tokens','n_predict')) and
            body['messages'][-1]['role']=='user' and
            all(m['role'] in ('user','assistant','system','developer') and
                isinstance(m.get('content'),str) and not m.get('tool_calls') for m in body['messages']))


def request_events(http, base, body):
    request=urllib.request.Request(base+'/v1/chat/completions',json.dumps(body).encode(),
                                   {'Content-Type':'application/json'})
    with http.open(request,timeout=900) as stream:
        for line in stream:
            if not line.startswith(b'data:'):
                continue
            data=line[5:].strip()
            if data==b'[DONE]':
                return
            if data:
                event=json.loads(data)
                if event.get('error'):
                    raise RuntimeError('Движок прервал генерацию.')
                yield event
    raise RuntimeError('Поток модели прерван до завершения.')


def roll(body, capacity, count, backend, segment=None,source=None,packed=None,staged=False):
    original=body['messages']
    source=source or original
    limit=body.get('max_tokens') or TOTAL_LIMIT
    if type(limit) is not int or limit < -1:
        raise ValueError('Некорректный лимит ответа.')
    limit=min(limit,TOTAL_LIMIT) if limit>0 else TOTAL_LIMIT
    want_usage=bool((body.get('stream_options') or {}).get('include_usage'))
    kwargs=body.get('chat_template_kwargs',{})
    budget=body.get('reasoning_budget_tokens',-1)
    messages=original
    ident=None
    prior=''
    reason=answer=''
    turns=used_out=used_in=cache=0
    prompt_ms=decode_ms=0
    resumes=[]
    finish='length'
    while turns<MAX_PARTS and used_out<limit:
        thinking=bool(kwargs.get('enable_thinking')) and not answer and budget!=0
        # Qwen puts reasoning effort near the start of the system template.
        # Preserve it even after </think> or the whole prefix changes.
        options=kwargs if thinking or (reason and answer) else {}
        started=time.monotonic()
        if turns:
            messages,used,mode,exact=fit(source,capacity,count,options,
                                          reason if thinking or answer else '',answer,thinking,
                                          packed=packed)
            if mode=='packed' and exact and messages[-1]['role']=='assistant':
                packed=messages[:-1]
            yield dict(ident,choices=[],strata_context=dict(used=used,total=capacity,
                threshold=capacity,rolls=turns,thinking=thinking,history_mode=mode,
                draft_exact=exact,occupied=prompt+n,previous_prompt=prompt,generated=n,
                cached=cached,compact_ms=round((time.monotonic()-started)*1000,2)))
        else:
            used=count(messages,options)
        cap=min(segment or capacity,capacity-used,limit-used_out)
        if cap<=0:
            raise ValueError('Для продолжения не хватает места в окне. Сократите исходное сообщение.')
        payload=dict(body,messages=messages,max_tokens=cap,stream_options=dict(include_usage=True))
        if turns:
            # Only llama-server knows the token boundary and recurrent state.
            # Reuse an unchanged token prefix when requested, never transplant KV.
            payload['cache_prompt']=(body.get('cache_prompt') is True or
                                     (staged and turns==1 and mode=='packed' and exact))
        if not thinking:
            if not options:
                payload.pop('chat_template_kwargs',None)
            for key in ('reasoning_format','reasoning_budget_tokens'):
                payload.pop(key,None)
        elif budget>0:
            payload['reasoning_budget_tokens']=budget
        part_reason=[]
        part_text=[]
        stats={}
        usage={}
        finish=None
        for e in backend(payload):
            if ident is None:
                ident=dict(id=e['id'],model=e.get('model',body['model']),created=e.get('created',int(time.time())),
                           object='chat.completion.chunk')
            stats=e.get('timings') or stats
            usage=e.get('usage') or usage
            for choice in e.get('choices') or []:
                finish=choice.get('finish_reason') or finish
                delta=dict(choice.get('delta') or {})
                if turns:
                    delta.pop('role',None)
                if delta.get('reasoning_content'):
                    part_reason.append(delta['reasoning_content'])
                if delta.get('content'):
                    part_text.append(delta['content'])
                if delta:
                    yield dict(ident,choices=[dict(index=0,delta=delta,finish_reason=None)])
        if not ident or finish is None:
            raise RuntimeError('Движок не сообщил причину остановки.')
        n=usage.get('completion_tokens',stats.get('predicted_n',0))
        used_out+=n
        prompt=usage.get('prompt_tokens',stats.get('prompt_n',used))
        cached=usage.get('prompt_tokens_details',{}).get('cached_tokens',stats.get('cache_n',0))
        if turns:
            resumes.append(dict(input=prompt,cached=cached,read_ms=stats.get('prompt_ms')))
        used_in+=prompt
        cache+=cached
        prompt_ms+=stats.get('prompt_ms',0)
        decode_ms+=stats.get('predicted_ms',0)
        turns+=1
        chunk_reason=''.join(part_reason)
        chunk_text=''.join(part_text)
        chunk=chunk_reason+chunk_text
        if (finish!='length' or used_out>=limit or turns>=MAX_PARTS or n<=0 or
                not chunk.strip() or chunk==prior or '<|' in chunk):
            break
        prior=chunk
        if thinking and budget>0:
            budget=max(0,budget-n)
        reason+=chunk_reason
        answer+=chunk_text
    if ident is None:
        raise RuntimeError('Пустой ответ движка.')
    timing=dict(prompt_n=used_in,predicted_n=used_out,cache_n=cache,prompt_ms=round(prompt_ms,3),
                predicted_ms=round(decode_ms,3),strata_rolls=turns-1,strata_resume=resumes)
    if decode_ms:
        timing['predicted_per_second']=round(used_out*1000/decode_ms,2)
    yield dict(ident,choices=[dict(index=0,delta={},finish_reason=finish)],timings=timing)
    if want_usage:
        yield dict(ident,choices=[],usage=dict(prompt_tokens=used_in,completion_tokens=used_out,
                   total_tokens=used_out+used_in,prompt_tokens_details=dict(cached_tokens=cache)))


def send(handler,body,capacity,count,backend,segment=None,source=None,packed=None,staged=False):
    frames=roll(body,capacity,count,backend,segment=segment,source=source,packed=packed,staged=staged)
    first=next(frames)
    handler.send_response(200)
    handler.send_header('Content-Type','text/event-stream')
    handler.send_header('Cache-Control','no-cache')
    handler.end_headers()
    handler.close_connection=True
    def emit(event):
        handler.wfile.write(b'data: '+json.dumps(event,ensure_ascii=False).encode()+b'\n\n')
        handler.wfile.flush()
    try:
        emit(first)
        for event in frames:
            emit(event)
    except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):
        return
    except (RuntimeError,ValueError,OSError,KeyError,TypeError):
        emit(dict(error=dict(message='Продолжение прервано. Уже полученный текст сохранён в чате.')))
    finally:
        frames.close()
    handler.wfile.write(b'data: [DONE]\n\n')
    handler.wfile.flush()
