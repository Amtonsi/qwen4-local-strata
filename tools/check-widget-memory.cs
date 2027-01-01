// Isolated WinForms checks. Compiled only by check-widget-memory.ps1.
using System;
using System.Drawing;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

sealed partial class OrbWindow {
    protected override bool ShowWithoutActivation {get{return true;}}

    sealed class FakeBackend : HttpMessageHandler {
        public bool vm,missing,active,reject,offline,loading,loaded=true;
        public string model="qwen4-standard";
        public string lastPost="";
        public int unloads, prepares;
        public string prepareBody;
        public TaskCompletionSource<HttpResponseMessage> preparing;
        public TaskCompletionSource<HttpResponseMessage> hold;
        public HttpResponseMessage stale;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request,CancellationToken ct){
            string path=request.RequestUri.AbsolutePath;
            var json=new JavaScriptSerializer();
            if(path=="/health"){
                if(offline)throw new HttpRequestException();
                var value=new {
                    service="llama.cpp CUDA",model_id=model,loaded=loaded,busy=active,status=loading?"loading":loaded?"ok":"unloaded",
                    memory_policy=missing?null:new {vmware=vm,timeout_seconds=vm?60:600},
                    gpu=missing?null:new {used_mib=3392,total_mib=4096,celsius=vm?76:63,mode=vm?"light":"normal"}
                };
                var response=new HttpResponseMessage{Content=new StringContent(json.Serialize(value))};
                if(hold!=null){stale=response;return await hold.Task;}
                return response;
            }
            if(path=="/api/models/prepare"&&request.Method==HttpMethod.Post){
                prepares++;
                prepareBody=await request.Content.ReadAsStringAsync();
                if(preparing!=null)return await preparing.Task;
                return new HttpResponseMessage(HttpStatusCode.ServiceUnavailable);
            }
            if(path=="/api/models/unload"&&request.Method==HttpMethod.Post){
                lastPost=await request.Content.ReadAsStringAsync();
                unloads++;
                if(reject)return new HttpResponseMessage(HttpStatusCode.ServiceUnavailable);
                loaded=false;
                return new HttpResponseMessage{Content=new StringContent(json.Serialize(new{ok=true,model=model}))};
            }
            if(path=="/v1/chat/completions"){
                loaded=true;
                return new HttpResponseMessage{Content=new StringContent("data: {\"choices\":[{\"delta\":{\"content\":\"Ответ готов.\"}}]}\n\ndata: [DONE]\n\n")};
            }
            throw new InvalidOperationException("Unexpected request "+path);
        }
    }

    static void Verify(bool valid,string message){if(!valid)throw new InvalidOperationException(message);}
    void CheckLayout(){
        foreach(Control child in Controls){
            if(!child.Visible)continue;
            Verify(ClientRectangle.Contains(child.Bounds),"Control outside window: "+child.Name);
            if(child==hint)continue;
            foreach(Control other in Controls)
                if(other.Visible&&other!=child&&other!=hint)
                    Verify(!child.Bounds.IntersectsWith(other.Bounds),"Overlap: "+child.Name+" / "+other.Name);
        }
        if(compact)return;
        foreach(var label in new[]{ramText,vramText,policyText,gpuText})
            Verify(TextRenderer.MeasureText(label.Text,label.Font).Width<=label.Width,"Clipped: "+label.Text);
        Verify(TextRenderer.MeasureText("Qwen 4 · Обычная",semibold).Width<=buttons["model"].Width-118,"Clipped model");
        Verify(TextRenderer.MeasureText("Выгрузить",semibold).Width<buttons["unload"].Width,"Clipped unload");
    }
    static void PumpUntil(Func<bool> ready){
        DateTime deadline=DateTime.UtcNow.AddSeconds(10);
        while(!ready()){Application.DoEvents();if(DateTime.UtcNow>deadline)throw new TimeoutException();}
    }
    void Drain(){
        DateTime deadline=DateTime.UtcNow.AddSeconds(10);
        do{Application.DoEvents();if(DateTime.UtcNow>deadline)throw new TimeoutException();}while(check||busy||switching);
    }
    [System.Runtime.InteropServices.DllImport("user32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
    static extern IntPtr SendMessage(IntPtr wnd,int message,IntPtr wParam,IntPtr lParam);
    void TypeChar(char ch){SendMessage(input.Handle,0x102,(IntPtr)ch,IntPtr.Zero);}
    void RunChecks(FakeBackend backend){
        Button button=buttons["unload"];
        Verify(!button.Enabled,"Unavailable before first health");
        Health();Drain();CheckLayout();
        Verify(ramText.Text.StartsWith("ОЗУ")&&ramFraction>0&&vramFraction==3392.0/4096,"Usage");
        Verify(policyText.Text.Contains("10 мин")&&button.Enabled,"Normal mode");
        ramFraction=Usage(ramText,"ОЗУ",22.5,31.8);
        Snap("normal");
        backend.loading=true;Health();Drain();Verify(!button.Enabled,"Do not unload during load");
        backend.loading=false;backend.vm=true;backend.active=true;backend.model="qwen4-heretic";
        Health();Drain();CheckLayout();
        Verify(!button.Enabled&&policyText.Text.Contains("VMware")&&policyText.Text.Contains("1 мин"),"Busy VM");
        button.PerformClick();Unload();Verify(backend.unloads==0,"Do not interrupt");
        backend.active=false;Health();Drain();
        busy=true;LayoutWindow();Verify(!button.Enabled,"Local streaming");busy=false;LayoutWindow();
        Verify(button.Enabled,"Ready after stream");
        ramFraction=Usage(ramText,"ОЗУ",30.2,31.8);
        Snap("vmware");
        ToggleCompact();CheckLayout();Verify(!button.Visible&&!ramText.Visible,"Compact");ToggleCompact();
        Prompt("Сохранить черновик");
        backend.reject=true;button.PerformClick();Drain();
        Verify(loaded&&button.Enabled&&notice.Contains("занята"),"Busy conflict: loaded="+loaded+", enabled="+button.Enabled+", requests="+backend.unloads+", notice="+notice);
        backend.reject=false;
        backend.hold=new TaskCompletionSource<HttpResponseMessage>();Health();
        button.PerformClick();Application.DoEvents();
        var pending=backend.hold;backend.hold=null;pending.SetResult(backend.stale);Drain();
        Verify(!loaded&&!button.Enabled&&input.Text=="Сохранить черновик","Stale health or lost draft");
        Verify(backend.unloads==2&&backend.lastPost=="{\"model\":\"qwen4-heretic\"}","Explicit profile");
        preview=false;
        TypeChar('!');
        Verify(backend.prepares==0,"Editing an explicitly unloaded draft must not reload");
        input.Clear();Prompt("Черновик");
        Verify(backend.prepares==0,"Restore must not preload");
        input.Clear();TypeChar(' ');
        Verify(backend.prepares==0,"Ignore whitespace");
        backend.preparing=new TaskCompletionSource<HttpResponseMessage>();
        TypeChar('А');TypeChar('Б');
        PumpUntil(()=>backend.prepareBody!=null);
        Verify(preparing&&backend.prepares==1&&backend.prepareBody=="{}"&&input.Text==" АБ","One empty intent per draft");
        preview=true;
        buttons["send"].PerformClick();Drain();
        Verify(preparing&&output.Text=="Ответ готов.","Send while prepare is pending");
        backend.preparing.SetResult(new HttpResponseMessage(HttpStatusCode.ServiceUnavailable));
        PumpUntil(()=>!preparing);
        Verify(backend.prepares==1,"Send must not request another preload");
        Verify(button.Enabled&&output.Text=="Ответ готов."&&history.Count==2,"Wake on chat");
        CheckLayout();ToggleAnswer();CheckLayout();ToggleAnswer();CheckLayout();
        button.PerformClick();Drain();
        Verify(!loaded&&output.Text=="Ответ готов."&&history.Count==2,"Retain answer and chat");
        preview=false;
        TypeChar('В');TypeChar('Г');
        PumpUntil(()=>!preparing);
        Verify(backend.prepares==2,"Next draft after send");
        preview=true;
        backend.missing=true;Health();Drain();CheckLayout();Verify(vramFraction==0&&policyText.Text=="","Missing telemetry");
        backend.offline=true;Health();Drain();CheckLayout();Verify(!button.Enabled&&!connected&&ramFraction>0,"Offline");

    }
    public static void Test(string folder){
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        var backend=new FakeBackend();
        Control.CheckForIllegalCrossThreadCalls=true;
        var window=new OrbWindow(null,folder,new HttpClient(backend));
        window.Shown-=window.StartWidget;window.TopMost=false;window.ShowInTaskbar=false;window.Opacity=0;
        Exception failure=null;
        window.Shown+=(s,e)=>{
            try{window.RunChecks(backend);}
            catch(Exception ex){failure=ex;}
            finally{window.exiting=true;window.Close();}
        };
        Application.Run(window);
        if(failure!=null)throw new Exception("Widget check failed",failure);
    }
}
class WidgetTests {
    [STAThread]static int Main(string[] args){
        try{OrbWindow.Test(args[0]);Console.WriteLine("PASS memory, VMware, busy, stale health, unload, chat reload, layouts, offline");return 0;}
        catch(Exception ex){Console.Error.WriteLine(ex);return 1;}
    }
}
