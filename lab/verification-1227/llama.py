from pathlib import Path
import subprocess,time,json,sys,urllib.request
import bench
d=Path(__file__).parent
exe=d.parent/'staging/cuda-runtime/llama-server.exe'
weights=next((d.parent/'strata/4gbVramStrata-data/models/qwen4-gsq-rco-q2_k_xl').glob('*00001*.gguf'))
def args():
    return [str(exe),'-m',str(weights),'--host','127.0.0.1','--port','18082','--alias',bench.ids['g2'],'--device','CUDA0','--fit','on','--fit-target','800','-c','4096','-t','5','-tb','6','--parallel','1','--batch-size','256','--ubatch-size','128','--reasoning','off','--cache-ram','128','--load-mode','mmap','--lazy-mode','on','--cpu-moe','--offline','--no-ui','--no-warmup']
if __name__=='__main__':
    bench.url='http://127.0.0.1:18082'
    t=time.monotonic()
    with (d/'llama.log').open('w') as f:
        proc=subprocess.Popen(args(),cwd=exe.parent,stdout=f,stderr=f,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(240):
            if proc.poll()!=None: raise RuntimeError(proc.returncode)
            try:
                if bench.call('/health')['status']=='ok':break
            except Exception:time.sleep(1)
        print('ready',time.monotonic()-t)
        from serve import russian
        out=[]
        for k,q in bench.cases:
            start=time.monotonic()
            r=bench.call('/v1/chat/completions',{'messages':russian.apply_russian(q if isinstance(q,list) else [{'role':'user','content':q}]),'temperature':0,'max_tokens':96 if k=='text' else 48,'stream':False})
            out.append({'case':k,'s':round(time.monotonic()-start,2),'text':r['choices'][0]['message']['content'],'usage':r['usage'],'finish':r['choices'][0]['finish_reason']})
            print(out[-1],flush=True)
            (d/'llama-g2.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    finally:
        if proc.poll()==None:proc.terminate();proc.wait()
