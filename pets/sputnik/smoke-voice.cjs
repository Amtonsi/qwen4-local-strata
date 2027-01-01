const {chromium}=require("playwright"), fs=require("fs"),path=require("path"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"msedge",headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1100,height:800}});
 page.setDefaultTimeout(4800);
 const errs=[];
 page.on("pageerror",e=>{console.log(e.message);errs.push(e.message)});
 const out=path.resolve("output/playwright");
 fs.mkdirSync(out,{recursive:true});
 const dist=path.resolve("dist");
 await page.route("**/*",async r=>{
   const p=new URL(r.request().url());
   if(p.host!=="pet.local")return r.abort();
   if(p.pathname==="/orb.webp")return r.fulfill({path:path.resolve("public/orb.png"),contentType:"image/png"});
   const name=path.resolve(dist,p.pathname==="/"? "index.html":p.pathname.substring(1));
   if(name.startsWith(dist+path.sep)&&fs.existsSync(name))return r.fulfill({path:name});
   return r.abort();
 });
 await page.addInitScript(()=>{
Object.defineProperty(navigator,"mediaDevices",{value:{getUserMedia:async()=>{window.opens=(window.opens||0)+1;return {getTracks:()=>[{stop(){window.stops=(window.stops||0)+1}}]}}}});
window.AudioContext=class{
 createMediaStreamSource(){return {connect(){}}}
 createScriptProcessor(){return {connect(){for(let j=0;j<10;j++)setTimeout(()=>this.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(4096).fill(j<4?.1:0)}}),j*18+20)}}}
 async resume(){} async close(){}
};
   const old=location.search.includes("legacy");
   const url=location.search.includes("fallback")?"/missing.webp":old?"/old.png":"/orb.webp";
   const pkg={id:"orb",displayName:"codex",cellSize:{width:192,height:208},spritesheets:{"1x":url},sourceScale:1};
   const data={activePetId:pkg.id,manualState:"idle",width:125,height:135,x:0,y:0,autoWalk:false,animalForms:!location.search.includes("off"),animationSpeed:1,idleVariety:false,reducedMotion:location.search.includes("reduce"),clickThrough:false};
   localStorage.setItem("desktop-pet-settings", JSON.stringify(data));
   window.pt={x:900,y:900};
   window.__TAURI_EVENT_PLUGIN_INTERNALS__={unregisterListener:()=>{}};
   window.__TAURI_INTERNALS__={metadata:{currentWindow:{label:"pet"},currentWebview:{label:"pet"}},transformCallback:()=>0,unregisterCallback:()=>{},convertFileSrc:path=>path,invoke:async (cmd,args)=>{if(cmd==="send_llm_chat"){window.calls=(window.calls||0)+1;window.payload=args.request;await new Promise(r=>setTimeout(r,700)); if(window.failure)throw Error("offline");return {content:"План готов"}}
     if(cmd==="companion"){window.last=args;
       if(args.action==="prepare"){(window.hints??=[]).push(args.value);return ""}
       if(args.action==="dictate")return window.opens>=3?"Стоп.":"привет";
       if(args.action==="pick-file")return window.cancel?"":JSON.stringify({name:"голос.ogg",token:"selected"});
       if(args.action==="audio")return args.value==="selected"?window.audio:"";
       if(args.action==="read")window.spoken=args.value;return args.action==="google"?JSON.stringify([{id:'g',title:"Встреча на неделе",at:1924153200000}]):"OK"}
     if(cmd==="list_pet_packages")return [pkg];
     if(cmd==="get_cursor_position")return window.pt;
     if(cmd==="get_pet_window_frame")return {x:0,y:0,width:125,height:135};
     if(cmd==="plugin:store|load")throw new Error("isolated");
     if(cmd.includes("listen"))return 0;
     return null;
   }};
 });
const stage=page.locator(".pet-stage");
const click=async name=>page.getByRole('button',{name,exact:true}).click();
const form=page.locator('.desk form textarea');
const pause=async(ms=140)=>page.waitForTimeout(ms);
const shot=async n=>{await pause(300);await page.screenshot({path:path.join(out,n+'.png'),clip:{x:0,y:0,width:512,height:500},omitBackground:true})};
const send=async text=>{await form.fill(text);await form.press('Enter');await pause()};
const state=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('pet.desk.v1')));
await page.goto("http://pet.local/");
await stage.waitFor();await pause(380);
await click("Открыть чат"); await shot('desk');
assert.deepEqual(await page.evaluate(()=>window.hints||[]),[]);
await form.pressSequentially("abc");
assert.deepEqual(await page.evaluate(()=>window.hints),[""]);
await form.fill("");
await click("Диктовать");await pause(380);
await click("Остановить запись");await pause(240);
assert.equal(await form.inputValue(),"привет");
assert.equal(await page.evaluate(()=>window.calls||0),0);
await page.evaluate(()=>{window.cancel=true});
await click("Расшифровать аудио");await pause();
assert.equal(await form.inputValue(),"привет");
await page.evaluate(()=>{window.cancel=false;window.audio="Напомни через десять минут сделать перерыв."});
await click("Расшифровать аудио");
const preview=page.getByLabel("Расшифровка",{exact:true});
await preview.waitFor();
assert.equal(await preview.inputValue(),"Напомни через десять минут сделать перерыв.");
assert.equal(await form.inputValue(),"привет");
await shot('audio');
await click("В черновик");
assert.equal(await form.inputValue(),"привет Напомни через десять минут сделать перерыв.");
await page.evaluate(()=>{window.audio="я".repeat(6500)});
await click("Расшифровать аудио");await click("В черновик");
assert.equal((await preview.inputValue()).length,6500);
assert.equal(await form.inputValue(),"привет Напомни через десять минут сделать перерыв.");
await click("Закрыть");
assert.deepEqual(await page.evaluate(()=>[window.opens,window.calls||0]),[1,0]);
await form.fill("");await click("Разговор");
await page.waitForFunction(()=>window.spoken==="План готов");
await page.waitForFunction(()=>window.opens>=3);
await page.getByRole("button",{name:"Разговор",exact:true}).waitFor();
await pause(400);
const res=await page.evaluate(()=>[window.opens,window.stops,window.calls]);
console.log("mic starts, stops, calls",res);
assert.deepEqual(await page.evaluate(()=>window.hints),[""]);
assert.equal(res[0],res[1]);assert.equal(res[2],1);
assert.deepEqual(errs,[]);
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
