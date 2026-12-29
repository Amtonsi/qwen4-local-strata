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
   const old=location.search.includes("legacy");
   const url=location.search.includes("fallback")?"/missing.webp":old?"/old.png":"/orb.webp";
   const pkg={id:"orb",displayName:"codex",cellSize:{width:192,height:208},spritesheets:{"1x":url},sourceScale:1};
   const data={activePetId:pkg.id,manualState:"idle",width:125,height:135,x:0,y:0,autoWalk:false,animalForms:!location.search.includes("off"),animationSpeed:1,idleVariety:false,reducedMotion:location.search.includes("reduce"),clickThrough:false};
   localStorage.setItem("desktop-pet-settings", JSON.stringify(data));
   window.pt={x:900,y:900};
   window.__TAURI_EVENT_PLUGIN_INTERNALS__={unregisterListener:()=>{}};
   window.__TAURI_INTERNALS__={metadata:{currentWindow:{label:"pet"},currentWebview:{label:"pet"}},transformCallback:()=>0,unregisterCallback:()=>{},convertFileSrc:path=>path,invoke:async (cmd,args)=>{if(cmd==="send_llm_chat"){window.calls=(window.calls||0)+1;window.payload=args.request;await new Promise(r=>setTimeout(r,700)); if(window.failure)throw Error("offline");return {content:"План готов"}}
     if(cmd==="companion"){window.last=args;return args.action==="google"?JSON.stringify([{id:'g',title:"Встреча на неделе",at:1924153200000}]):"OK"}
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
const form=page.locator('.desk textarea');
const pause=async(ms=140)=>page.waitForTimeout(ms);
const shot=async n=>{await pause(300);await page.screenshot({path:path.join(out,n+'.png'),clip:{x:0,y:0,width:512,height:500},omitBackground:true})};
const send=async text=>{await form.fill(text);await form.press('Enter');await pause()};
const state=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('pet.desk.v1')));
await page.goto("http://pet.local/");
await stage.waitFor();await pause(380);
await click("Открыть чат"); await shot('desk');
await shot('sp-chat');
await click('Сервисы');
await shot('sp-tools');
await click("Калькулятор");assert.equal(await page.evaluate(()=>window.last.action),"calculator");
await page.locator('input[aria-label="Поиск"]').fill('Qwen');
await click("Искать в Google");assert.equal(await page.evaluate(()=>window.last.value),"Qwen");
async function imp(name,content){await page.locator('input[aria-label="Открыть файл"]').setInputFiles({name,mimeType:'text/plain',buffer:Buffer.from(content)});await pause(450)}
await imp('event.ics',"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nDTSTART:20301223T150000Z\r\nSUMMARY:Проверка календаря\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n");
await page.getByText("Проверка календаря",{exact:true}).waitFor();
await click('Напомнить');
assert.equal((await state()).entries[0].at,Date.parse("2030-12-23T15:00:00Z"));
await shot('sp-ics');
await imp('letter.eml','Subject: Test letter\r\nFrom: demo@example.org\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nСрок до пятницы.');
await page.getByText(/Срок до пятницы/).waitFor();
await click("В черновик");
assert.match(await form.inputValue(),/Срок до пятницы/);assert.equal(await page.evaluate(()=>window.calls||0),0);
await form.fill("");
await click("Сервисы");await click("Google");await shot('sp-google');
await click("Войти в Google");await page.getByText("Встреча на неделе",{exact:true}).waitFor();
await shot("sp-events");
await click("Чат");
await send("Напомни через десять минут позвонить");
assert.equal((await state()).entries[0].title,"позвонить");
await send("Открой блокнот");assert.equal(await page.evaluate(()=>window.last.action),"notepad");
assert.deepEqual(errs,[]);console.log("OK: mail preview, ICS date, Google fixture, Windows actions, dictation timer.");
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
