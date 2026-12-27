from benchmark import call,stream,time
sid='test-v2'
ch=call('api/library/read',{'id':sid},sid)['chat']
m=ch['messages']
assert len(m)==21
m.extend([dict(role='assistant',content='714'),dict(role='user',content='Следующий этап назовём Лес. '+('Погода облачная. '*205)),dict(role='assistant',content='Принято.'),dict(role='user',content='Верни номер проекта Маяк и название следующего этапа. Только число и слово.')])
call('api/library/chat',ch,sid)
time.sleep(.25)
print(call('api/context',{'messages':m,'model':'local'},sid))
meta,out=stream(m,sid)
assert '714' in out and 'лес' in out.lower() and meta['origin']=='background'
assert call('api/library/read',{'id':sid},sid)['chat']==ch
print("OK")
