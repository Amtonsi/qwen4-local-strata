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
   const data={activePetId:pkg.id,manualState:"idle",width:125,height:135,x:0,y:0,autoWalk:false,animalForms:!location.search.includes("off"),animationSpeed:1,idleVariety:false,reducedMotion:location.search.includes("reduce"),clickThrough:false};
   localStorage.setItem("desktop-pet-settings", JSON.stringify(data));
   window.pt={x:900,y:900};
   window.__TAURI_EVENT_PLUGIN_INTERNALS__={unregisterListener:()=>{}};
   window.__TAURI_INTERNALS__={metadata:{currentWindow:{label:"pet"},currentWebview:{label:"pet"}},transformCallback:()=>0,unregisterCallback:()=>{},convertFileSrc:path=>path,invoke:async cmd=>{
     if(cmd==="list_pet_packages")return [pkg];
     if(cmd==="get_cursor_position")return window.pt;
     if(cmd==="get_pet_window_frame")return {x:0,y:0,width:125,height:135};
     if(cmd==="plugin:store|load")throw new Error("isolated");
     if(cmd.includes("listen"))return 0;
     return null;
   }};
 });
 await page.clock.install({time:new Date("2026-01-01T10:00:00Z")});
 await page.clock.pauseAt(new Date("2026-01-01T10:00:03Z"));
 await page.mouse.move(550,350);
 await page.goto("http://pet.local/");
 const stage=page.locator(".pet-stage"), animal=()=>stage.getAttribute("data-animal");
 await stage.waitFor();
 await page.waitForTimeout(260);
 assert.equal(await animal(),null);
 await page.clock.runFor(10500);
 await page.waitForTimeout(140);
 const order=[];
 for(let i=0;i<6;i++){
   if(i){
     await page.mouse.click(60,65,{button:"right"});
     await page.mouse.move(450,310);
     await page.clock.runFor(1900);
   }
   await page.waitForTimeout(670);
   const name=await animal();
   console.log(name,await stage.locator(".pet-sprite").getAttribute("aria-label"));
   assert.ok(name);
   if(i===5){assert.notEqual(name,order[4]);break}
   order.push(name);
   assert.deepEqual(await stage.boundingBox(),{x:0,y:0,width:125,height:135});
   await page.screenshot({path:path.join(out,name+".png"),clip:{x:0,y:0,width:125,height:135},omitBackground:true});
 }
 assert.equal(new Set(order).size,5);
 await page.mouse.click(55,73);
 await page.waitForTimeout(120);
 console.log("react",await stage.getAttribute("data-reaction"));
 assert.ok(await stage.getAttribute("data-reaction"));
 await page.clock.runFor(26600);
 await page.waitForTimeout(200);
 assert.equal(await animal(),null);
 console.log("round-trip OK");
 for(const mode of ["reduce","off"]){
   await page.goto("http://pet.local/?"+mode);
   await stage.waitFor();
   await page.waitForTimeout(220);
   await page.clock.runFor(11000);
   await page.mouse.click(60,65,{button:"right"});
   await page.waitForTimeout(100);
   assert.equal(await animal(),null);
   console.log(mode,"OK");
 }
 assert.deepEqual(errs,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
