from stress import api
sid='trial-01'
chat=api('api/library/read',dict(id=sid))['chat']
msg=chat['messages']
body=dict(model='local',messages=msg,temperature=0,max_tokens=42)
reuse=api('api/context',body)
print('reuse after restart',reuse,flush=True)
assert reuse['covered']==12 and reuse['used']==5111
assert not api('api/context',body,'different')['covered']
old=msg[0]['content']
msg[0]['content']='Другая история'
assert not api('api/context',body)['covered']
msg[0]['content']=old
msg.extend([dict(role='assistant',content='714'),dict(role='user',content='Следующий этап назовём Лес. '+('Погода облачная. '*205)),dict(role='assistant',content='Принято.'),dict(role='user',content='Верни номер проекта Маяк и название следующего этапа. Только число и слово.')])
api('api/library/chat',chat)
print('growth',api('api/context',body),flush=True)
r=api('v1/chat/completions',body)
result=r['choices'][0]['message']['content']
print(result,api('api/context',body),flush=True)
assert '714' in result and 'лес' in result.lower()
assert api('api/library/read',dict(id=sid))['chat']==chat
