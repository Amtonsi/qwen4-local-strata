const {chromium}=require("playwright"), fs=require("fs"),path=require("path"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"msedge",headless:true});
 try{
 const page=await browser.newPage({viewport:{width:640,height:420}});
 page.setDefaultTimeout(4800);
 const errs=[];
 page.on("pageerror",e=>errs.push(e.message));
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
   const data={activePetId:pkg.id,manualState:"idle",width:192,height:208,x:980,y:510,locked:location.search.includes("lock"),autoWalk:!location.search.includes("off"),animationSpeed:1,idleVariety:false,reducedMotion:location.search.includes("reduce"),clickThrough:false};
   localStorage.setItem("desktop-pet-settings", JSON.stringify(data));
   window.pt={x:350,y:360};window.moves=[];window.frameNow={x:980,y:510,width:192,height:208};Math.random=()=>0.31;
   window.__TAURI_EVENT_PLUGIN_INTERNALS__={unregisterListener:()=>{}};
   window.__TAURI_INTERNALS__={metadata:{currentWindow:{label:"pet"},currentWebview:{label:"pet"}},transformCallback:()=>0,unregisterCallback:()=>{},convertFileSrc:path=>path,invoke:async (cmd,args)=>{
     if(cmd==="plugin:window|is_visible")return true;
     if(cmd==="plugin:window|scale_factor")return 1.5;
     if(cmd==="plugin:window|current_monitor")return {name:"Sim",scaleFactor:1.5,position:{x:0,y:0},size:{width:1920,height:1200},workArea:{position:{x:0,y:0},size:{width:1920,height:1140}}};
     if(cmd==="move_pet_window"){
       Object.assign(window.frameNow,args);window.moves.push({...args,cursor:{...window.pt},phase:document.querySelector(".pet-stage")?.dataset.trip});
       return;
     }
     if(cmd==="list_pet_packages")return [pkg];
     if(cmd==="get_cursor_position")return window.pt;
     if(cmd==="get_pet_window_frame")return {...window.frameNow};
     if(cmd==="plugin:store|load")throw new Error("isolated");
     if(cmd.includes("listen"))return 0;
     return null;
   }};
 });
 await page.clock.install({time:new Date("2026-01-01T10:00:00Z")});
 await page.clock.pauseAt(new Date("2026-01-01T10:00:03Z"));
 await page.mouse.move(615,400);
 const visit=async suffix=>{
   await page.goto("http://pet.local/?"+suffix);
   await page.locator(".pet-stage").waitFor();await page.waitForTimeout(180);
 };
 const read=()=>page.evaluate(()=>window.moves);
 await visit("walk");
 console.log(await page.locator("body").ariaSnapshot());
 await page.clock.runFor(8500);
 let moves=await read();
 assert.ok(moves.length>18,"no walk: "+JSON.stringify(moves.slice(-1)));
 console.log("First walk",moves.length,"frames");
 await page.clock.runFor(13500);
 await page.evaluate(()=>{window.pt.y+=23;});
 await page.clock.runFor(6000);
 moves=await read();
 const phases=[...new Set(moves.map(m=>m.phase).filter(Boolean))];console.log(phases, moves.length);
 for(const phase of ["walk","visit","play","return"])assert.ok(phases.includes(phase),phase);
 for (const m of moves) {
  assert.ok(m.x>=10 && m.x<=1078 && m.y>=10 && m.y<=542,"outside");
  assert.ok(Math.abs(m.cursor.x-m.x-96)>=120 ||Math.abs(m.cursor.y-m.y-104)>=128,"cursor");
 }
 const near=Math.min(...moves.map(m=>Math.hypot(m.x+96-m.cursor.x,m.y+104-m.cursor.y)));
 assert.ok(near<215);
 const end=moves.at(-1);
 assert.ok(Math.hypot(end.x+96-end.cursor.x,end.y+104-end.cursor.y)>near+60);
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem("desktop-pet-settings")).x),980);
 console.log("DPI, cursor buffer, approach, retreat and saved anchor OK");
 await visit("pause"); await page.clock.runFor(5150);await page.mouse.move(86,80);
 const before=(await read()).length;assert.ok(before>0);
 await page.clock.runFor(10500);assert.equal((await read()).length,before);
 console.log("Hover cancellation OK");
 await page.mouse.move(615,400);
 for(const key of ["off","lock","reduce"]){
   await visit(key);await page.clock.runFor(12300); assert.equal((await read()).length,0,key);
 }
 console.log("Settings, lock and reduced motion OK");
 assert.deepEqual(errs,[]);
 } finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1;});
