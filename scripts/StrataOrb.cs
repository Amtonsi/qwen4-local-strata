using System;
using System.IO;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Diagnostics;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Json = System.Collections.Generic.Dictionary<string,object>;

sealed partial class OrbWindow:Form {
 static readonly string assets=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"..\pets\orb-v1\"));
 const string api="http://127.0.0.1:18080";
 static Color ink=Color.White, bg=Color.FromArgb(24,24,24), surface=Color.FromArgb(31,31,31),
       edge=Color.FromArgb(49,49,49), hover=Color.FromArgb(39,39,39), muted=Color.FromArgb(155,155,155);
 [DllImport("gdi32.dll",CharSet=CharSet.Unicode)]static extern int AddFontResourceEx(string path,uint flags,IntPtr reserved);
 [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);
 readonly HttpClient http;
 readonly JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=64000000};
 readonly Bitmap sheet=new Bitmap(assets+"spritesheet.png");
 readonly NotifyIcon tray=new NotifyIcon();
 readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer{Interval=250};
 // WM_SETTEXT (templates, history and retries) is not an invitation to load weights.
 sealed class Composer : TextBox {
    public bool Insertion {get; private set;}
    protected override void WndProc(ref Message m){
        const int WM_CHAR=0x102, WM_PASTE=0x302, WM_IME_CHAR=0x286, WM_IME_COMPOSITION=0x10f;
        bool was=Insertion;
        if(m.Msg==WM_CHAR||m.Msg==WM_PASTE||m.Msg==WM_IME_CHAR||m.Msg==WM_IME_COMPOSITION)
            Insertion=m.Msg!=WM_CHAR||m.WParam.ToInt64()!=8;
        try{base.WndProc(ref m);}finally{Insertion=was;}
    }
 }
 readonly Composer input=new Composer();
 readonly RichTextBox output=new RichTextBox();
 readonly ToolTip tips=new ToolTip{ShowAlways=true};
 readonly Dictionary<string,Button> buttons=new Dictionary<string,Button>();
 Font small,body,semibold,title,headline;
 bool busy,check,compact,exiting,connected,loaded,hasReply,failed,switching,drag,preview;
 int frame; string profile="",status="Подключаюсь…",question="",error="",notice="";
 DateTime until=DateTime.MinValue;
 Point grab;
 CancellationTokenSource cancel;
 EventWaitHandle restore;
 readonly Stopwatch elapsed=new Stopwatch();
 readonly Label hint=new Label();
 string folder;
 static Font Face(float size,bool bold=false) {
    return new Font(bold?"Manrope SemiBold":"Manrope",size,FontStyle.Regular,GraphicsUnit.Pixel);
 }
 static GraphicsPath Round(Rectangle r,int radius) {
    int n=2*radius;var p=new GraphicsPath();p.AddArc(r.Left,r.Top,n,n,180,90);p.AddArc(r.Right-n,r.Top,n,n,270,90);
    p.AddArc(r.Right-n,r.Bottom-n,n,n,0,90);p.AddArc(r.Left,r.Bottom-n,n,n,90,90);p.CloseFigure();return p;
 }
 static void Box(Graphics g,Rectangle r,Color fill,Color border,int radius) {
    using(var path=Round(r,radius))using(var br=new SolidBrush(fill))using(var pen=new Pen(border)){g.FillPath(br,path);g.DrawPath(pen,path);}
 }
 static void LabelAt(Graphics g,string s,Font f,Color c,Rectangle r,bool center=false) {
    var flags=TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding|TextFormatFlags.SingleLine|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix;
    TextRenderer.DrawText(g,s,f,r,c,flags|(center?TextFormatFlags.HorizontalCenter:TextFormatFlags.Left));
 }
 Button Add(string id,string text,string hint,int x,int y,int w,int h,Action action){
    var b=new Button{Name=id,Text=text,AccessibleName=hint,BackColor=bg,TabStop=true,FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand};
    b.SetBounds(x,y,w,h); b.FlatAppearance.BorderSize=0;b.FlatAppearance.MouseOverBackColor=bg;b.FlatAppearance.MouseDownBackColor=bg;
    b.Paint+=(s,e)=>DrawButton(b,e.Graphics);
    b.Click+=(s,e)=>action();b.MouseEnter+=(s,e)=>b.Invalidate();b.MouseLeave+=(s,e)=>b.Invalidate();
    b.GotFocus+=(s,e)=>b.Invalidate();b.LostFocus+=(s,e)=>b.Invalidate();
    tips.SetToolTip(b,hint);buttons.Add(id,b);Controls.Add(b);return b;
 }
 void DrawButton(Button b,Graphics g) {
    string n=b.Name;bool hot=b.ClientRectangle.Contains(b.PointToClient(MousePosition));
    g.SmoothingMode=SmoothingMode.AntiAlias;g.Clear(b.BackColor);
    int w=b.Width,h=b.Height,x=w/2,y=h/2;
    var normal=n=="send" ? ink : n=="model" ? surface : n=="short"||n=="code"||n=="unload" ? surface : b.BackColor;
    var fill=hot&&b.Enabled?(n=="send"?muted:hover):normal;
    var fg=n=="send"?bg:!b.Enabled?muted:hot||n=="model"||n=="short"||n=="code"||n=="unload"?ink:muted;
    if(n=="send"&&!b.Enabled){fill=edge;fg=muted;}
    Box(g,new Rectangle(1,1,w-3,h-3),fill,b.Focused?muted:normal==surface?edge:fill,n=="model"?12:n=="send"?16:8);
    using(var pen=new Pen(fg,1.7f)){
      pen.StartCap=pen.EndCap=LineCap.Round;pen.LineJoin=LineJoin.Round;
      switch(n){
      case "close":g.DrawLine(pen,x-5,y-5,x+5,y+5);g.DrawLine(pen,x-5,y+5,x+5,y-5);break;
      case "mini":g.DrawLine(pen,x-6,y,x+6,y);if(compact)g.DrawLine(pen,x,y-6,x,y+6);break;
      case "send":
        if(busy){using(var br=new SolidBrush(bg))g.FillRectangle(br,x-5,y-5,10,10);}
        else {g.DrawLine(pen,x,y-8,x,y+8);g.DrawLines(pen,new[]{new Point(x-7,y-1),new Point(x,y-8),new Point(x+7,y-1)});}break;
      case "model":
        for(int i=-1;i<=1;i++)g.DrawLines(pen,new[]{new Point(16,y+i*4-2),new Point(23,y+i*4+1),new Point(30,y+i*4-2)});
        LabelAt(g,!connected?"Запустить Strata":profile=="qwen4-standard"?"Qwen 4 · Обычная":profile=="qwen4-heretic"?"Qwen 4 · Heretic":"Qwen 4",semibold,fg,new Rectangle(38,0,w-118,h));
        LabelAt(g,!connected?"":profile=="qwen4-standard"?"Зрение":profile==""?"":"Текст",small,muted,new Rectangle(w-83,0,50,h),true);
        g.DrawLines(pen,new[]{new Point(w-29,y-2),new Point(w-24,y+3),new Point(w-19,y-2)});break;
      case "expand":
        int k=extra>0?-1:1;
        for(int i=-1;i<=1;i+=2){
            int a=x+i*(4+3*k),d=y-i*(4+3*k);
            g.DrawLines(pen,new[]{new Point(a-i*k*6,d),new Point(a,d),new Point(a,d+i*k*6)});
        } break;
      case "copy":
        g.DrawRectangle(pen,x-4,y-4,11,12);g.DrawLines(pen,new[]{new Point(x-8,y+3),new Point(x-8,y-8),new Point(x+2,y-8)});break;
      case "clear":
        g.DrawLine(pen,x-6,y,x+6,y);g.DrawLine(pen,x,y-6,x,y+6);break;
      case "open":
        LabelAt(g,"Все чаты",semibold,fg,new Rectangle(8,0,72,h));
        g.DrawLine(pen,83,y+4,92,y-5);g.DrawLines(pen,new[]{new Point(84,y-5),new Point(92,y-5),new Point(92,y+3)});break;
      default:LabelAt(g,b.Text,semibold,fg,b.ClientRectangle,true);break;
      }
    }
 }
 void DisplayWindow(){Show();WindowState=FormWindowState.Normal;Activate();if(!compact)input.Focus();Health();}
 void HideWindow(){Hide();tray.Visible=true;}
 void OpenChats(){
    try{var file=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Qwen 4 Strata.lnk");
        Process.Start(File.Exists(file)?file:api);}
    catch{Flash("Не удалось открыть Strata");}
 }
 void Flash(string s){notice=s;until=DateTime.Now.AddSeconds(3);Invalidate();}
 int extra;
 void ResizeAnswer(int height){
    int bottom=Bottom;
    extra=height;LayoutWindow();Top=bottom-Height;Fit();
 }
 void ToggleAnswer(){ResizeAnswer(extra==0?Math.Max(0,Math.Min(208,Screen.FromControl(this).WorkingArea.Height-514)):0);}
 void LayoutWindow(){
    var old=Region;ClientSize=compact?new Size(280,80):new Size(416,490+extra);output.Height=92+extra;input.Top=hint.Top=362+extra;buttons["send"].Top=366+extra;buttons["open"].Top=438+extra;
    using(var path=Round(ClientRectangle,24))Region=new Region(path);if(old!=null)old.Dispose();
    buttons["close"].Left=Width-52;buttons["mini"].Left=Width-92;
    foreach(string n in new[]{"model","unload","send","open"})buttons[n].Visible=!compact;
    foreach(string n in new[]{"short","code"})buttons[n].Visible=!compact&&!hasReply;
    buttons["expand"].Visible=!compact&&hasReply;tips.SetToolTip(buttons["expand"],extra==0?"Расширить ответ":"Уменьшить ответ");
    buttons["clear"].Visible=!compact&&hasReply&&!busy;
    buttons["copy"].Visible=!compact&&hasReply&&output.TextLength>0;
    input.Visible=!compact;hint.Visible=!compact&&input.TextLength==0;output.Visible=!compact&&hasReply&&output.TextLength>0;
    buttons["mini"].AccessibleName=compact?"Развернуть":"Компактный режим";tips.SetToolTip(buttons["mini"],compact?"Развернуть":"Компактный режим");
    buttons["send"].Enabled=busy||(!switching&&input.Text.Trim().Length>0);
    buttons["send"].AccessibleName=busy?"Остановить":"Отправить";
    tips.SetToolTip(buttons["send"],buttons["send"].AccessibleName);
    buttons["model"].Enabled=!(busy||switching);
    ramText.Visible=vramText.Visible=policyText.Visible=gpuText.Visible=!compact;
    UpdateUnload();
    Invalidate(true);
 }
 void ToggleCompact(){
    var point=new Point(Right,Bottom);compact=!compact;LayoutWindow();Left=point.X-Width;Top=point.Y-Height;
    Fit();if(!compact){input.Focus();Later();}else ActiveControl=null;
 }
 void Fit(){
    Rectangle a=Screen.FromControl(this).WorkingArea;
    Left=Math.Max(a.Left,Math.Min(Left,a.Right-Width));Top=Math.Max(a.Top,Math.Min(Top,a.Bottom-Height));
 }
 void Prompt(string str){input.Text=str;input.SelectionStart=str.Length;input.Focus();}
 void ClearText(){if(busy||restoring)return;
    try{if(!preview)File.WriteAllText(savedChat,"");}catch{Flash("Не удалось сменить диалог");return;}
    history.Clear();summarized=false;elapsed.Reset();chatId="";chatTitle="";restored=true;input.Clear();meter="0 / 8192 · 0%";Later();hasReply=false;failed=false;question="";output.Clear();ResizeAnswer(0);input.Focus();}
 sealed class MenuPaint:ToolStripProfessionalRenderer{
    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e){
        using(var br=new SolidBrush(e.Item.Selected?edge:surface))e.Graphics.FillRectangle(br,new Rectangle(Point.Empty,e.Item.Size));
    }
    protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e){e.TextColor=ink;base.OnRenderItemText(e);}
    protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e){using(var p=new Pen(edge))e.Graphics.DrawRectangle(p,0,0,e.ToolStrip.Width-1,e.ToolStrip.Height-1);}
 }
 void SelectModel(){
    if(!connected){Recover(true);Health();return;}
    var m=new ContextMenuStrip{ShowImageMargin=false,Font=semibold,BackColor=surface,ForeColor=ink,Renderer=new MenuPaint()};
    m.Items.Add("Обычная   ·   Текст и изображения",null,(s,e)=>Switch("qwen4-standard"));
    m.Items.Add("Heretic   ·   Только текст",null,(s,e)=>Switch("qwen4-heretic"));
    m.Closed+=(s,e)=>BeginInvoke(new Action(m.Dispose));
    m.Show(buttons["model"],new Point(0,44));
 }
 async void Switch(string id){
    if(busy||switching)return;switching=true;healthVersion++;status="Загрузка…";LayoutWindow();
    try{using(var r=await http.PostAsync(api+"/api/models/load",Payload(new{model=id})))r.EnsureSuccessStatusCode();profile=id;}
    catch{Flash("Не удалось сменить модель");}
    finally{switching=false;LayoutWindow();Health();}
 }
 StringContent Payload(object value){return new StringContent(json.Serialize(value),System.Text.Encoding.UTF8,"application/json");}
 [StructLayout(LayoutKind.Sequential)]
 struct MemoryInfo {
    public uint size,load;
    public ulong total,available,totalPage,availablePage,totalVirtual,availableVirtual,extended;
 }
 [DllImport("kernel32.dll")]
 static extern bool GlobalMemoryStatusEx(ref MemoryInfo memory);
 readonly Label ramText=new Label(),vramText=new Label(),policyText=new Label(),gpuText=new Label();
 double ramFraction,vramFraction;
 bool serverBusy;
 int healthVersion;
 void Readout(Label label,int x,int y,int w,bool right=false){
    label.SetBounds(x,y,w,21);label.BackColor=bg;label.ForeColor=muted;label.Font=small;
    label.TextAlign=right?ContentAlignment.MiddleRight:ContentAlignment.MiddleLeft;
    label.UseMnemonic=false;label.AutoEllipsis=true;Controls.Add(label);
 }
 static double Usage(Label label,string name,double used,double total){
    if(total<=0||used<0||used>total){label.Text=name+"   ·   нет данных";label.ForeColor=muted;return 0;}
    label.Text=String.Format("{0}   {1:0.0} / {2:0.#} ГиБ",name,used,total);
    label.ForeColor=ink;
    return used/total;
 }
 static void Gauge(Graphics g,int x,double fraction){
    const int width=174;
    using(var track=new SolidBrush(edge))g.FillRectangle(track,x,151,width,3);
    Color c=fraction>=.95?Color.Salmon:fraction>=.85?Color.Wheat:Color.FromArgb(107,216,170);
    using(var bar=new SolidBrush(c))g.FillRectangle(bar,x,151,(int)Math.Round(width*fraction),3);
 }
 void ReadMemory(Json js){
    var mem=new MemoryInfo{size=(uint)Marshal.SizeOf(typeof(MemoryInfo))};
    const double gib=1073741824.0;
    bool ok=GlobalMemoryStatusEx(ref mem);
    ramFraction=Usage(ramText,"ОЗУ",ok?(mem.total-mem.available)/gib:0,ok?mem.total/gib:0);
    object data;
    var gpu=js.TryGetValue("gpu",out data)?data as Json:null;
    vramFraction=Usage(vramText,"VRAM",
        gpu!=null&&gpu.ContainsKey("used_mib")?Convert.ToDouble(gpu["used_mib"])/1024:-1,
        gpu!=null&&gpu.ContainsKey("total_mib")?Convert.ToDouble(gpu["total_mib"])/1024:0);
    string mode=gpu!=null&&gpu.ContainsKey("mode")?(string)gpu["mode"]:"";
    gpuText.ForeColor=mode=="cooling"?Color.Salmon:mode=="light"?Color.Wheat:muted;
    string temp=gpu!=null&&gpu.ContainsKey("celsius")?gpu["celsius"]+" °C":"";
    gpuText.Text=mode=="cooling"?temp+" · Пауза фона":mode=="light"?temp+" · Лёгкий режим":temp==""?"":"GPU "+temp;
    var policy=js.TryGetValue("memory_policy",out data)?data as Json:null;
    bool vm=policy!=null&&policy.TryGetValue("vmware",out data)&&true.Equals(data);
    int timeout=policy!=null&&policy.TryGetValue("timeout_seconds",out data)?Convert.ToInt32(data):0;
    string delay=timeout%60==0?(timeout/60)+" мин":timeout+" с";
    policyText.ForeColor=vm?Color.Wheat:muted;
    policyText.Text=!connected?"Нет связи с сервером":timeout<=0?"":vm?"VMware · экономия · "+delay:"Автовыгрузка · "+delay;
    serverBusy=js.TryGetValue("busy",out data)&&true.Equals(data);
 }
 bool draftStarted,preparing,canPrepare;
 async void PrepareOnInput(){
    if(input.Text.Trim().Length==0){draftStarted=false;return;}
    if(!input.Insertion||draftStarted)return;
    draftStarted=true;
    if(!canPrepare||preparing||busy||switching||serverBusy||!connected||loaded||preview)return;
    preparing=true;
    try{
        // Never send draft text or wait for warmup in Send().
        using(var content=Payload(new{}))
        using(var reply=await http.PostAsync(api+"/api/models/prepare",content)){}
    }catch(HttpRequestException){}catch(OperationCanceledException){}catch(ObjectDisposedException){}
    finally{preparing=false;}
 }
 bool CanUnload(){
    return connected&&loaded&&profile.Length>0&&!serverBusy&&!busy&&!switching;
 }
 void UpdateUnload(){
    buttons["unload"].Enabled=CanUnload();
    buttons["unload"].AccessibleDescription=serverBusy||busy?"Завершите запрос перед выгрузкой":!loaded?"Модель не загружена":"Освободить память до следующего запроса";
 }
 async void Unload(){
    if(!CanUnload())return;
    draftStarted=input.Text.Trim().Length>0;
    switching=true;healthVersion++;status="Выгрузка…";meterTimer.Stop();revision++;LayoutWindow();
    try{
        using(var timeout=new CancellationTokenSource(15000))
        using(var content=Payload(new{model=profile}))
        using(var r=await http.PostAsync(api+"/api/models/unload",content,timeout.Token)){
            if(r.StatusCode==HttpStatusCode.ServiceUnavailable){Flash("Модель занята или уже сменилась");return;}
            r.EnsureSuccessStatusCode();
            var result=json.Deserialize<Json>(await r.Content.ReadAsStringAsync());
            if(!true.Equals(result["ok"])||profile!=(string)result["model"])throw new InvalidDataException();
            loaded=false;status="По запросу";Flash("Модель выгружена");
        }
    }catch{Flash("Не удалось выгрузить модель");}
    finally{switching=false;if(!IsDisposed){LayoutWindow();Health();}}
 }
 DateTime nextRestart=DateTime.MinValue;
 void Recover(bool manual){
    if(preview||connected||(!manual&&DateTime.UtcNow<nextRestart))return;
    nextRestart=DateTime.UtcNow.AddSeconds(45);
    try{
        string file=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"start_strata.vbs");
        if(!File.Exists(file))throw new FileNotFoundException();
        var start=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"wscript.exe"),"//B \""+file+"\"");
        start.CreateNoWindow=true;start.UseShellExecute=false;
        using(Process.Start(start)){}
        status="Запуск…";Flash("Ожидаю службу Strata");
    }catch{status="Нет связи";Flash("Проверьте start_strata.vbs");}
 }
 async void Health(){
    if(check||switching)return;
    check=true;int version=healthVersion;
    try{
      using(var c=new CancellationTokenSource(3000))
      using(var r=await http.GetAsync(api+"/health",c.Token)){
        var js=json.Deserialize<Json>(await r.Content.ReadAsStringAsync());
        if(version!=healthVersion||IsDisposed)return;
        if(!js.ContainsKey("service")||(string)js["service"]!="llama.cpp CUDA"){
            connected=false;loaded=false;status="Порт занят";ReadMemory(new Json());policyText.Text="Проверьте порт 18080";return;
        }
        bool refresh=!loaded||profile!=(string)js["model_id"];
        profile=(string)js["model_id"];loaded=(bool)js["loaded"]&&(string)js["status"]!="loading";
        canPrepare=(string)js["status"]=="unloaded";
        connected=true;ReadMemory(js);if(refresh&&loaded)Later();
        status=loaded?(serverBusy?"Занята":"Готова"):(string)js["status"]=="loading"?"Загрузка…":(string)js["status"]=="failed"?"Сбой модели":"По запросу";
      }
    }catch{
        if(version!=healthVersion||IsDisposed)return;
        connected=false;loaded=false;status="Нет связи";ReadMemory(new Json());Recover(false);
    }finally{
        check=false;
        if(!IsDisposed){
            if(version!=healthVersion)Health();
            else{
                if(connected&&!restored&&!preview)RestoreChat();
                if(loaded&&meter=="—")Later();
                UpdateUnload();buttons["model"].Invalidate();Invalidate();
            }
        }
    }
 }
 int completionTokens;
 double generationRate;
 void UpdateStats(Json ev){
    object item;
    if(ev.TryGetValue("timings",out item)&&item is Json){
      var times=(Json)item;
      if(times.TryGetValue("predicted_per_second",out item)&&item!=null)generationRate=Convert.ToDouble(item);
      if(times.TryGetValue("predicted_n",out item)&&item!=null)completionTokens=Convert.ToInt32(item);
    }
    if(ev.TryGetValue("usage",out item)&&item is Json){
      var usage=(Json)item;
      if(usage.TryGetValue("completion_tokens",out item)&&item!=null)completionTokens=Convert.ToInt32(item);
    }
 }
 string Stats(){
    var seconds=elapsed.Elapsed.TotalSeconds.ToString("0.0")+" с";
    if(completionTokens<1)return "Ответ за "+seconds;
    var speed=generationRate>0&&completionTokens>1?"  ·  "+generationRate.ToString("0.0")+" ток/с":"";
    return completionTokens+" ток."+speed+"  ·  "+seconds;
 }
 static readonly string savedChat=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"..\config\orb-current.txt"));
 string chatId="",chatTitle="",meter="0 / 8192 · 0%";
 bool summarized;
 List<Json> history=new List<Json>();
 bool restoring,restored;
 int revision;
 readonly System.Windows.Forms.Timer meterTimer=new System.Windows.Forms.Timer{Interval=540};
 void Later(){
    revision++;meterTimer.Stop();
    if(!busy&&!preview&&!compact&&loaded)meterTimer.Start();
 }
 async Task<Json> PostData(string path,object data,string id){
    using(var req=new HttpRequestMessage(HttpMethod.Post,api+path){Content=Payload(data)}){
        if(id.Length>0)req.Headers.Add("X-Session-Id",id);
        using(var r=await http.SendAsync(req)){
            r.EnsureSuccessStatusCode();
            return json.Deserialize<Json>(await r.Content.ReadAsStringAsync());
        }
    }
 }
 async void Meter(){
    meterTimer.Stop();
    if(busy||preview||!loaded||compact)return;
    int stamp=revision;
    try{
      var list=new List<Json>(history);
      if(input.Text.Trim().Length>0)list.Add(new Json{{"role","user"},{"content",input.Text.Trim()}});
      if(list.Count==0){summarized=false;meter="0 / 8192 · 0%";}
      else{
        var m=await PostData("/api/context",new{model="local",messages=list},chatId);
        if(revision!=stamp||busy||IsDisposed)return;
        int n=Convert.ToInt32(m["used"]),total=Convert.ToInt32(m["total"]);
        summarized=Convert.ToInt32(m["covered"])>0;meter=n+" / "+total+" · "+(n*100/total)+"%";
      }
    }catch{if(revision==stamp)meter="—";}
    if(!IsDisposed)Invalidate();
 }
 async Task ReadHistory(bool display){
    if(preview)return;
    if(!restored&&File.Exists(savedChat))chatId=File.ReadAllText(savedChat).Trim();
    if(chatId.StartsWith("orb-")){
        var data=await PostData("/api/library/read",new{id=chatId},"");
        var chat=data["chat"] as Json;
        if(chat==null){history.Clear();chatId="";chatTitle="";}
        else {
            var fresh=new List<Json>();
            foreach(Json m in (System.Collections.IEnumerable)chat["messages"])fresh.Add(m);
            chatTitle=(string)chat["title"];
            history=fresh;
            if(display&&history.Count>0&&input.TextLength==0){
                var last=history[history.Count-1];
                if((string)last["role"]=="assistant"&&history.Count>1){
                    question=(string)history[history.Count-2]["content"];
                    hasReply=true;output.Text=(string)last["content"];
                    LayoutWindow();
                }else if((string)last["role"]=="user")Prompt((string)last["content"]);
            }
        }
    }
    restored=true;Later();
 }
 async void RestoreChat(){
    if(busy||restored||restoring||preview)return;
    restoring=true;
    try{await ReadHistory(true);}catch{Flash("Повтор подключения к чату");}
    finally{restoring=false;}
 }
 async Task SaveHistory(){
    if(preview)return;
    if(chatId.Length==0)chatId="orb-"+Guid.NewGuid().ToString("N");
    if(chatTitle.Length==0)chatTitle="Виджет · "+question.Substring(0,Math.Min(45,question.Length)).Replace("\n"," ").Replace("\r"," ");
    await PostData("/api/library/chat",new{id=chatId,title=chatTitle,source="widget",messages=history},chatId);
    File.WriteAllText(savedChat,chatId);
 }
 async void Send(){
    if(busy){if(cancel!=null)cancel.Cancel();return;}
    if(restoring){Flash("Загрузка переписки…");return;}
    string q=input.Text.Trim();if(q.Length==0||switching)return;
    if(!connected&&!preview){Recover(true);Health();return;}
    busy=true;hasReply=true;failed=false;error="";question=q;generationRate=0;completionTokens=0;input.Clear();output.Clear();elapsed.Restart();
    cancel=new CancellationTokenSource();var token=cancel.Token;LayoutWindow();
    try{
      await ReadHistory(false);
      if(history.Count==0||(string)history[history.Count-1]["role"]!="user"||(string)history[history.Count-1]["content"]!=q)
        history.Add(new Json{{"role","user"},{"content",q}});
      await SaveHistory();
      var payload=Payload(new{model="local",messages=history,max_tokens=512,stream=true,stream_options=new{include_usage=true}});
      using(var req=new HttpRequestMessage(HttpMethod.Post,api+"/v1/chat/completions"){Content=payload})
      {
      if(!preview)req.Headers.Add("X-Session-Id",chatId);
      using(var r=await http.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,token)){
        if(!r.IsSuccessStatusCode){string problem="Ошибка сервера "+(int)r.StatusCode+". Проверьте модель.";try{var fault=json.Deserialize<Json>(await r.Content.ReadAsStringAsync());problem=(string)((Json)fault["error"])["message"];}catch{}throw new Exception(problem);}
        using(var stream=await r.Content.ReadAsStreamAsync())
        using(token.Register(()=>stream.Dispose()))
        using(var reader=new StreamReader(stream,System.Text.Encoding.UTF8)){
          while(true){
            string line=await reader.ReadLineAsync();token.ThrowIfCancellationRequested();
            if(line==null)throw new Exception("Соединение прервано");if(line=="data: [DONE]")break;
            if(!line.StartsWith("data:"))continue;
            Json ev=json.Deserialize<Json>(line.Substring(5));UpdateStats(ev);if(!ev.ContainsKey("choices")||ev["choices"]==null)continue;
            var choices=(System.Collections.IList)ev["choices"];if(choices.Count==0)continue;
            Json delta=(Json)((Json)choices[0])["delta"];
            if(delta.ContainsKey("content")&&delta["content"]!=null){
               output.AppendText((string)delta["content"]);buttons["copy"].Visible=!compact&&output.TextLength>0;
            }
          }
        }
      }
      }
      if(output.TextLength==0)throw new Exception("Нет текста ответа. Попробуйте ещё раз.");
      history.Add(new Json{{"role","assistant"},{"content",output.Text}});
      try{await SaveHistory();}catch{Flash("Ответ не сохранён на диск");}
    }catch(Exception ex){
      failed=!token.IsCancellationRequested;
      error=!failed?"Остановлено":ex is HttpRequestException?"Strata недоступна. Откройте «Все чаты» и повторите запрос.":ex.Message;
      if(output.TextLength==0){output.Text=error;if(input.TextLength==0)input.Text=q;}
      else Flash(error);
    }finally{
      elapsed.Stop();busy=false;cancel.Dispose();cancel=null;LayoutWindow();Health();Later();
      if(output.TextLength>0){if(!compact&&extra==0&&output.GetLineFromCharIndex(output.TextLength-1)>3)ToggleAnswer();output.SelectionStart=0;output.ScrollToCaret();}
      if(Visible&&!compact)input.Focus();
    }
 }
 void DrawSphere(Graphics g,Rectangle dst){
    int row=failed?5:busy||switching?7:0;
    int col=frame%(row==5?8:6);
    g.InterpolationMode=InterpolationMode.HighQualityBicubic;
    g.DrawImage(sheet,dst,new Rectangle(col*192+16,row*208+40,160,160),GraphicsUnit.Pixel);
 }
 readonly Stopwatch clock=Stopwatch.StartNew();
 readonly System.Windows.Forms.Timer motion=new System.Windows.Forms.Timer{Interval=40};
 float gazeX,gazeY,lift;
 bool over,pressed,moved;
 long jump=-1000;
 Point? demo;
 bool OnOrb(Point p){return (p.X-46)*(p.X-46)+(p.Y-40)*(p.Y-40)<=32*32;}
 void Follow(){
    if(!Visible||WindowState==FormWindowState.Minimized){motion.Interval=300;return;}
    Point mouse=demo??PointToClient(MousePosition);
    float dx=mouse.X-46,dy=mouse.Y-40;
    double d=Math.Sqrt(dx*dx+dy*dy), scale=Math.Max(46,d);
    over=OnOrb(mouse);
    float tx=(float)(dx/scale),ty=(float)(dy/scale),h=over?1:0;
    float delta=Math.Abs(tx-gazeX)+Math.Abs(ty-gazeY)+Math.Abs(h-lift);
    gazeX+=(tx-gazeX)*.26f;gazeY+=(ty-gazeY)*.26f;lift+=(h-lift)*.25f;
    long ms=clock.ElapsedMilliseconds;
    motion.Interval=(delta>.018||ms-jump<560||ms%4400<240||busy||switching)?24:82;
    Invalidate(new Rectangle(8,2,76,76));
 }
 void Pet(Graphics g){
    double ms=clock.Elapsed.TotalMilliseconds;
    float t=(float)Math.Min(1,Math.Max(0,(ms-jump)/520));
    float hop=(float)(Math.Sin(t*Math.PI)*7),breath=(float)Math.Sin(ms*.0023);
    float cx=46+gazeX*1.7f,cy=39+breath-3*lift-hop+(pressed?2:0);
    float rad=25.4f+1.3f*lift-(pressed?1.6f:0);
    var bounds=new RectangleF(cx-rad,cy-rad,rad*2,rad*2);
    using(var brush=new SolidBrush(Color.FromArgb(116,0,0,0)))g.FillEllipse(brush,cx-17+hop,65,34-2*hop,4);
    using(var path=new GraphicsPath()){
      path.AddEllipse(bounds);
      using(var gradient=new PathGradientBrush(path)){
        gradient.CenterPoint=new PointF(cx-10+4*gazeX,cy-16+3*gazeY);
        gradient.CenterColor=Color.FromArgb(57,60,70);gradient.SurroundColors=new[]{Color.FromArgb(6,7,10)};
        g.FillPath(gradient,path);
      }
    }
    using(var pen=new Pen(Color.FromArgb(78+(int)(lift*48),84+(int)(lift*60),96+(int)(lift*66)),1.2f))g.DrawEllipse(pen,bounds);
    using(var pen=new Pen(Color.FromArgb(120,203,215,245),1.6f)){pen.StartCap=pen.EndCap=LineCap.Round;g.DrawArc(pen,cx-rad+3,cy-rad+3,rad*2-6,rad*2-6,213+gazeX*16,39);}
    if(busy||switching||lift>.06){
      using(var pen=new Pen(Color.FromArgb(busy||switching?240:(int)(lift*208),119,227,191),2)){
        pen.StartCap=pen.EndCap=LineCap.Round;
        g.DrawArc(pen,cx-rad-3,cy-rad-3,rad*2+6,rad*2+6,busy||switching?(float)(ms*.24%360):135+gazeX*30,90);
      }
    }
    float blink=folder=="."?1:(float)Math.Min(1,Math.Abs(ms%4400-120)/88);
    float ex=cx+gazeX*10,ey=cy-1+gazeY*9;
    foreach(int sign in new[]{-1,1}){
      float x=ex+sign*(7.2f-1.3f*Math.Abs(gazeX));
      if(t<.95f||pressed){
        using(var pen=new Pen(ink,2.9f)){pen.StartCap=pen.EndCap=LineCap.Round;g.DrawArc(pen,x-3.4f,ey-2,6.8f,7,190,160);}
      }else{
        float r=2.9f+lift*.8f,half=(3+lift)*blink;
        using(var pen=new Pen(ink,2*r)){pen.StartCap=pen.EndCap=LineCap.Round;g.DrawLine(pen,x,ey-half,x,ey+half+.05f);}
      }
    }
 }
 protected override void OnPaint(PaintEventArgs e){
    var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;
    Box(g,new Rectangle(0,0,Width-1,Height-1),bg,Color.FromArgb(66,66,66),24);
    Pet(g);
    LabelAt(g,"Strata",title,ink,new Rectangle(88,14,128,28));
    Color dot=busy||switching?Color.FromArgb(180,174,255):!connected?Color.Salmon:loaded?Color.FromArgb(107,216,170):muted;
    using(var brush=new SolidBrush(dot))g.FillEllipse(brush,89,52,7,7);
    LabelAt(g,busy?"Отвечаю…":status,small,muted,new Rectangle(102,42,86,26));
    if(compact)return;
    Gauge(g,24,ramFraction);Gauge(g,218,vramFraction);
    LabelAt(g,summarized?"Со сводкой":"Контекст",small,muted,new Rectangle(189,14,132,28),true);
    LabelAt(g,meter,small,ink,new Rectangle(183,42,144,26),true);
    if(!hasReply){
      LabelAt(g,"Чем помочь?",headline,ink,new Rectangle(24,212,368,40));
    }else{
      LabelAt(g,question.Replace("\r"," ").Replace("\n"," "),semibold,muted,new Rectangle(24,198,244,32));
      if(output.TextLength==0&&busy)LabelAt(g,"Готовлю ответ…",body,muted,new Rectangle(24,242,344,32));
    }
    Box(g,new Rectangle(24,346+extra,367,80),surface,input.Focused?Color.FromArgb(89,89,89):edge,16);
    string tip=DateTime.Now<until?notice:busy?"Остановить  ·  "+(int)elapsed.Elapsed.TotalSeconds+" с":hasReply&&failed?"Ошибка запроса":hasReply&&error=="Остановлено"?error:hasReply?(elapsed.ElapsedMilliseconds==0?"Из истории":Stats()):"Enter  ·  Отправить";
    TextRenderer.DrawText(g,tip,small,new Rectangle(128,438+extra,260,32),muted,TextFormatFlags.Right|TextFormatFlags.NoPadding|TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine|TextFormatFlags.EndEllipsis);
 }
 OrbWindow(EventWaitHandle wake,string destination,HttpClient transport=null){
    http=transport??new HttpClient(new HttpClientHandler{UseProxy=false}){Timeout=TimeSpan.FromMinutes(5)};
    restore=wake;folder=destination;preview=folder!=null;
    foreach(string file in Directory.GetFiles(assets+"fonts","*.ttf"))AddFontResourceEx(file,16,IntPtr.Zero);
    small=Face(13);body=Face(16);semibold=Face(14,true);title=Face(20,true);headline=Face(24,true);
    Text="Виджет Strata";DoubleBuffered=true;AutoScaleMode=AutoScaleMode.None;FormBorderStyle=FormBorderStyle.None;
    StartPosition=FormStartPosition.Manual;ShowInTaskbar=true;KeyPreview=true;TopMost=true;BackColor=bg;ForeColor=ink;
    Add("mini","","Компактный режим",324,24,32,32,ToggleCompact);
    Add("close","","Скрыть в трей",364,24,32,32,HideWindow);
    Add("model","","Выбрать модель",24,76,256,44,SelectModel);
    Add("unload","Выгрузить","Выгрузить модель",288,76,104,44,Unload);
    tips.SetToolTip(buttons["unload"],"Освободить память. Следующий вопрос снова загрузит модель.");
    Readout(ramText,22,126,178);Readout(vramText,216,126,178);
    Readout(policyText,22,160,207);Readout(gpuText,230,160,164,true);
    tips.SetToolTip(ramText,"Занято ОЗУ / всего на ноутбуке");
    tips.SetToolTip(vramText,"Занято видеопамяти / всего на GPU");
    tips.SetToolTip(policyText,"Выгрузка после простоя. Работающая модель завершит ответ.");
    Add("short","Сократить текст","Вставить шаблон",24,264,152,38,()=>Prompt("Сократи текст, сохранив главное.\r\n"));
    Add("code","Объяснить код","Вставить шаблон",184,264,144,38,()=>Prompt("Объясни, как работает этот код.\r\n"));
    Add("expand","","Размер ответа",276,198,32,32,ToggleAnswer);
    Add("copy","","Скопировать ответ",316,198,32,32,()=>{try{Clipboard.SetText(output.Text);Flash("Ответ скопирован");}catch{Flash("Буфер обмена занят");}});
    Add("clear","","Новый диалог · предыдущий останется в чатах",356,198,32,32,ClearText);
    Add("send","","Отправить",336,366,40,40,Send).BackColor=surface;
    Add("open","","Открыть Strata",16,438,104,32,OpenChats);
    output.ReadOnly=true;output.BorderStyle=BorderStyle.None;output.BackColor=bg;output.ForeColor=ink;output.Font=body;
    output.ScrollBars=RichTextBoxScrollBars.Vertical;output.DetectUrls=false;output.AccessibleName="Ответ";output.SetBounds(24,238,368,92);Controls.Add(output);
    output.TextChanged+=(s,e)=>output.Visible=!compact&&hasReply&&output.TextLength>0;
    input.Multiline=true;input.BorderStyle=BorderStyle.None;input.BackColor=surface;input.ForeColor=ink;input.Font=body;
    input.AccessibleName="Ваш вопрос";input.SetBounds(40,362,282,48);input.TabIndex=0;Controls.Add(input);
    hint.BackColor=surface;hint.ForeColor=muted;hint.Font=body;hint.Text="Напишите вопрос…";hint.Cursor=Cursors.IBeam;
    hint.SetBounds(43,362,260,26);hint.Click+=(s,e)=>input.Focus();Controls.Add(hint);hint.BringToFront();
    meterTimer.Tick+=(s,e)=>Meter();input.TextChanged+=(s,e)=>{PrepareOnInput();Later();buttons["send"].Enabled=busy||(!switching&&input.Text.Trim().Length>0);hint.Visible=!compact&&input.TextLength==0;};
    input.GotFocus+=(s,e)=>Invalidate();input.LostFocus+=(s,e)=>Invalidate();
    input.KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Enter&&!e.Shift){e.SuppressKeyPress=true;if(!busy)Send();}};
    KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Escape){e.SuppressKeyPress=true;HideWindow();}};
    MouseDown+=(s,e)=>{if(e.Button!=MouseButtons.Left)return;if(!compact&&e.Y>=346+extra&&e.Y<426+extra){input.Focus();return;}pressed=OnOrb(e.Location);moved=false;drag=true;grab=e.Location;Capture=true;};
    MouseMove+=(s,e)=>{Cursor=OnOrb(e.Location)?Cursors.Hand:Cursors.Default;if(drag&&(moved||Math.Abs(e.X-grab.X)+Math.Abs(e.Y-grab.Y)>4)){moved=true;pressed=false;Left+=e.X-grab.X;Top+=e.Y-grab.Y;}};
    MouseUp+=(s,e)=>{if(pressed&&!moved&&OnOrb(e.Location)){jump=clock.ElapsedMilliseconds;if(!compact)input.Focus();}pressed=false;drag=false;Capture=false;Fit();};MouseDoubleClick+=(s,e)=>{if(e.Y<80)ToggleCompact();};
    LayoutWindow();var area=Screen.PrimaryScreen.WorkingArea;Location=new Point(area.Right-Width-24,area.Bottom-Height-24);
    using(var bmp=new Bitmap(32,32)){
      using(var g=Graphics.FromImage(bmp))DrawSphere(g,new Rectangle(0,0,32,32));
      IntPtr h=bmp.GetHicon();tray.Icon=(Icon)Icon.FromHandle(h).Clone();DestroyIcon(h);Icon=tray.Icon;if(File.Exists(assets+"Strata.ico")){try{Icon=new Icon(assets+"Strata.ico");tray.Icon=Icon;}catch(ArgumentException){}}
    }
    tray.Text="Виджет Strata";tray.ContextMenuStrip=new ContextMenuStrip{ShowImageMargin=false,Font=semibold,BackColor=surface,ForeColor=ink,Renderer=new MenuPaint()};
    tray.ContextMenuStrip.Items.Add("Показать виджет",null,(s,e)=>DisplayWindow());
    tray.ContextMenuStrip.Items.Add("Новый диалог",null,(s,e)=>{DisplayWindow();ClearText();});
    tray.ContextMenuStrip.Items.Add("Все чаты",null,(s,e)=>OpenChats());
    tray.ContextMenuStrip.Items.Add("Обновить статус",null,(s,e)=>{DisplayWindow();Health();});tray.ContextMenuStrip.Items.Add("Выход",null,(s,e)=>{exiting=true;Close();});
    tray.MouseClick+=(s,e)=>{if(e.Button==MouseButtons.Left)DisplayWindow();};tray.Visible=!preview;
    motion.Tick+=(s,e)=>Follow();timer.Tick+=(s,e)=>{
      if(restore!=null&&restore.WaitOne(0))DisplayWindow();
      if(!Visible||WindowState==FormWindowState.Minimized)return;
      frame++;if(frame%4==0&&!compact)Invalidate(new Rectangle(128,438+extra,264,32));
      if(frame%(connected?12:6)==0)Health();
    };
    Shown+=StartWidget;
    FormClosing+=(s,e)=>{if(!exiting&&e.CloseReason==CloseReason.UserClosing){e.Cancel=true;HideWindow();}};
    FormClosed+=(s,e)=>{motion.Stop();timer.Stop();meterTimer.Stop();tray.Visible=false;tray.Dispose();http.Dispose();sheet.Dispose();};
 }
 void StartWidget(object sender,EventArgs e){motion.Start();timer.Start();Health();input.Focus();if(preview)Preview();}
 void Snap(string name){
    using(var image=new Bitmap(Width,Height)){DrawToBitmap(image,ClientRectangle);if(hint.Visible)hint.DrawToBitmap(image,hint.Bounds);image.Save(Path.Combine(folder,name+".png"),System.Drawing.Imaging.ImageFormat.Png);}
 }
 async void Preview(){
    try{
      demo=new Point(332,238);await Task.Delay(800);Snap("widget");demo=new Point(-120,42);await Task.Delay(660);Snap("left");demo=new Point(46,40);await Task.Delay(720);Snap("hover");jump=clock.ElapsedMilliseconds;await Task.Delay(220);Snap("jump");demo=null;ToggleCompact();await Task.Delay(200);Snap("compact");ToggleCompact();
      if(!loaded)return;Prompt("Предложи два коротких названия для лунной станции.");await Task.Delay(100);buttons["send"].PerformClick();
      for(int i=0;busy&&i<360;i++)await Task.Delay(250);
      await Task.Delay(1000);int before=Height;ToggleAnswer();ToggleAnswer();if(Height!=before)throw new InvalidOperationException("Answer size mismatch");File.WriteAllText(Path.Combine(folder,"answer.txt"),output.Text);File.WriteAllText(Path.Combine(folder,"stats.txt"),Stats());
    }catch(Exception ex){File.WriteAllText(Path.Combine(folder,"preview-error.txt"),ex.ToString());}
    finally{exiting=true;Close();}
 }
 void ExportIcon(string path){
    using(var bmp=new Bitmap(64,64))
    using(var g=Graphics.FromImage(bmp))
    using(var ms=new MemoryStream()){
      g.SmoothingMode=SmoothingMode.AntiAlias;g.TranslateTransform(-14,-8);gazeX=.34f;gazeY=-.1f;lift=.9f;Pet(g);
      bmp.Save(ms,System.Drawing.Imaging.ImageFormat.Png);
      using(var writer=new BinaryWriter(File.Create(path))){
        writer.Write((short)0);writer.Write((short)1);writer.Write((short)1);
        writer.Write((byte)64);writer.Write((byte)64);writer.Write((short)0);writer.Write((short)1);writer.Write((short)32);
        writer.Write((int)ms.Length);writer.Write(22);writer.Write(ms.ToArray());
      }
    }
 }
 [STAThread]static void Main(string[] args){
    Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
    if(args.Length==2&&args[0]=="--icon"){using(var w=new OrbWindow(null,"."))w.ExportIcon(args[1]);return;}if(args.Length==2&&args[0]=="--preview"){Application.Run(new OrbWindow(null,args[1]));return;}
    bool created;
    using(var single=new Mutex(true,@"Local\StrataOrbWindow",out created))
    using(var signal=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\StrataOrbRestore")){
      if(!created){signal.Set();return;}Application.Run(new OrbWindow(signal,null));
    }
 }
}
