from pathlib import Path
import time,subprocess,sys
import llama,bench
from serve import russian
import json
base=llama.d.parent.parent
models={'h3':next((base/'models/qwen4-heretic-iq3_xxs').glob('*.gguf')),'h2':next((base/'models/qwen4-heretic-iq2_xs').glob('*.gguf')),'g3':next((base/'qwen4-upgrade/strata/4gbVramStrata-data/models/qwen4-gsq-rco-iq3_xxs').glob('*00001*.gguf')),'q4':next((base/'QwenLocal/models/Qwen4-OpenUncensored').glob('Qwen4*Uncensored*.gguf'))}
bench.url='http://127.0.0.1:18082'
d=llama.d
for key in sys.argv[1:]:
    print(key,flush=True)
    llama.weights=models[key]
    args=llama.args()
    args[args.index('--alias')+1]=key
    start=time.monotonic()
    with (d/(key+'.log')).open('w') as log:
        proc=subprocess.Popen(args,cwd=llama.exe.parent,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(200):
            if proc.poll()!=None:raise RuntimeError(proc.returncode)
            try:
                if bench.call('/health')['status']=='ok':break
            except Exception:time.sleep(1)
        print('ready',time.monotonic()-start)
        out=[]
        for k,q in bench.cases:
            start=time.monotonic()
            r=bench.call('/v1/chat/completions',{'messages':russian.apply_russian(q if isinstance(q,list) else [{'role':'user','content':q}]),'temperature':0,'max_tokens':96 if k=='text' else 48,'stream':False})
            out.append({'case':k,'s':round(time.monotonic()-start,2),'text':r['choices'][0]['message']['content'],'usage':r['usage'],'finish':r['choices'][0]['finish_reason']})
            print(k,out[-1]['s'],out[-1]['text'][:100],flush=True)
            (d/('llama-'+key+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
            if time.monotonic()-start>75: break
    except Exception as e: print(str(e),flush=True)
    finally:
        if proc.poll()==None:proc.terminate();proc.wait()
