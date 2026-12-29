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
   window.__TAURI_INTERNALS__={metadata:{currentWindow:{label:"pet"},currentWebview:{label:"pet"}},transformCallback:()=>0,unregisterCallback:()=>{},convertFileSrc:path=>path,invoke:async (cmd,args)=>{if(cmd==="send_llm_chat"){window.calls=(window.calls||0)+1;window.payload=args.request;await new Promise(r=>setTimeout(r,700)); if(window.failure)throw Error("offline");return {content:"Посчитай 127 × 34 и сохрани в Excel\nПодготовь в Word план встречи"}}
     if(cmd==="companion"){window.last=args;
       if(args.action==="windows")return JSON.stringify([{pid:12,hwnd:32,mini:false,name:"План проекта"}]);
       if(args.action==="workspace"){
         const data=JSON.parse(args.value);
         if(data.action==="ocr")return "Проект готов";
         if(data.action==="controls")return JSON.stringify([{kind:"Button",name:"Обновить",runtime:[1,2],id:"update"}]);
         if(data.action==="activate"){window.clicked=true;return "Нажатие передано"}
         if(data.action==="site")return "Войдите на сайте";
         return JSON.stringify({count:1,samples:[["Абзац 1","План на май"]],file:data.action==="replace"?"Sputnik-demo.docx":undefined});
       }
       if(args.action==="research" && window.delayPublic)await new Promise(resolve=>{window.resumePublic=resolve});
       if(args.action==="research")return JSON.stringify([{title:"Документация Python",url:"https://docs.python.org/3/library/asyncio.html",text:"asyncio поддерживает конкурентное выполнение корутин."}]);
       if(args.action==="desktop")return "Sputnik-example.docx";
       return args.action==="google"?JSON.stringify([{id:'g',title:"Встреча на неделе",at:1924153200000}]):"OK"}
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
await click("Открыть чат");
await click("Сервисы");await click("Работа");
await click("Выбрать окно");
await page.getByLabel("Окно Windows").selectOption("32");
await click("Распознать");await page.getByLabel("Распознанный текст").waitFor();
assert.equal(await page.getByLabel("Распознанный текст").inputValue(),"Проект готов");
await shot("sp-screen");
await click("Элементы");await page.getByText("Обновить",{exact:true}).click();
assert.ok(!await page.evaluate(()=>window.clicked));
await click("Подтвердить нажатие");await page.getByText("Нажатие передано").waitFor();
assert.equal(await page.evaluate(()=>window.clicked),true);
await click("Office");
await page.getByLabel("Документ Office").setInputFiles({name:"План.docx",mimeType:"application/octet-stream",buffer:Buffer.from("test")});
await page.getByLabel("Найти текст").fill("май");await page.getByLabel("Новый текст").fill("июнь");
await click("Проверить замены");await page.getByText("Совпадений · 1").waitFor();
await shot("sp-office");await click("Сохранить копию");await page.getByText("Открыть копию").waitFor();
await click("Сайты");await page.getByLabel("Адрес сайта").fill("https://example.org/");
await click("Открыть в отдельном Edge");await page.getByText("Войдите на сайте",{exact:true}).waitFor();
await click("Автопилот");
await page.getByLabel("Поручение").fill("Посчитай произведение и подготовь отчёт");
await click("План Qwen");await page.getByText("Вернуть цель").waitFor();
assert.equal((await state()).entries.length,0);
await shot("sp-plan");
await click("Запустить в фоне");
await page.getByText("Выполнено · 2 из 2").waitFor();
assert.equal((await state()).entries[0].completed.length,2);
await click("Сервисы");await click("Автопилот");await click("Исследование");
await page.evaluate(()=>{window.delayPublic=true});
await click("Запустить в фоне");
await page.getByText("Читаю страницы и связанные материалы").waitFor();
await click("Сервисы");await click("Автопилот");
await page.getByLabel("Поручение").fill("Посчитай 12 × 4");
await click("Запустить в фоне");
await page.waitForFunction(()=>JSON.parse(localStorage.getItem('pet.desk.v1')).entries.some(e=>e.mission.mode==="calculate" && !!e.result));
const jobs=(await state()).entries;
assert.ok(jobs.find(j=>j.mission.mode==="research" && j.running));
assert.ok(jobs.find(j=>j.mission.mode==="calculate" && j.result));
await click("Остановить");
await page.evaluate(()=>window.resumePublic());
await page.getByText(/Остановлено. Завершённые/).waitFor();
assert.deepEqual(errs,[]);
console.log("PASS screen, controls, confirmation, Office, site, plan review, sequence");
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
