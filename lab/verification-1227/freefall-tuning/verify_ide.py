from pathlib import Path
import json,urllib.request,sys,time
root=Path('F:/LocalAI/projects/Strata')
def api(path,data=None):
    req=urllib.request.Request('http://127.0.0.1:18080/'+path,data=json.dumps(data).encode() if data else None,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=75) as r:return json.load(r)
def check():
    for m in api('mcp')['servers']:print(m['name'],m['status'],len(m['tools']))
    print('mode',api('api/access')['mode'])
    args={'projectPath':str(root)}
    for tool,fields in [('get_project_modules',{}),('get_file_text_by_path',{'pathInProject':'strata_ui.py','maxLinesCount':140}),('get_file_problems',{'filePath':'strata_ui.py','errorsOnly':True,'timeout':30000})]:
        r=api('api/tools/call',{'name':'ide_call','arguments':{'tool':tool,'arguments':{**args,**fields}}})
        print(tool, r.get('ok'),r.get('needs_approval'),str(r.get('text'))[:160], 'strata-models.json' in str(r))
        if r.get('needs_approval'): break
if __name__=='__main__':check()
