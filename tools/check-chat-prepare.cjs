// Run with Node and Playwright. A private, intercepted origin serves all requests.
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const { chromium } = require("playwright");
const chat = fs.readFileSync(path.join(__dirname, "../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/web/chat.js"), "utf8");
(async () => {
  const browser = await chromium.launch({channel:"msedge", headless:true});
  try {
    const page = await browser.newPage({serviceWorkers:"block"});
    page.setDefaultTimeout(4000);
    let status = "unloaded", pending, questions = 0;
    const attempts = [], errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/*", async route => {
      const request = route.request(), url = new URL(request.url());
      if (url.origin !== "http://strata.test") return route.abort();
      switch (url.pathname) {
        case "/": return route.fulfill({contentType:"text/html", body:'<main id="p-chat"></main><script>window.strataTab=()=>"chat"</script><script src="chat.js"></script>'});
        case "/chat.js": return route.fulfill({contentType:"text/javascript",body:chat});
        case "/health": return route.fulfill({json:{model:"local",service:"llama.cpp CUDA",status,loaded:status==="ok",busy:false}});
        case "/api/library": return route.fulfill({json:{chats:[{id:"test",title:"Test",messages:[{role:"user",content:"restored"}]}]}});
        case "/api/models/prepare":
          attempts.push([request.method(),request.postData()]);
          if (attempts.length === 1) { pending=route; return; }
          return route.fulfill({status:503,json:{ok:false}});
        case "/v1/chat/completions":
          questions++;
          return route.fulfill({contentType:"text/event-stream",body:'data: {"choices":[{"delta":{"content":"sample reply"}}]}\n\ndata: [DONE]\n\n'});
        default: return route.fulfill({json:{}});
      }
    });
    await page.goto("http://strata.test/");
    const input = page.locator(".chat-compose textarea");
    await page.getByText("restored",{exact:true}).first().waitFor();
    await input.dispatchEvent("input",{inputType:"insertText"});
    await input.press("Space");
    assert.deepEqual(attempts,[]);
    const start = page.waitForRequest("**/api/models/prepare");
    await input.pressSequentially("abc"); await start;
    const sent = page.waitForRequest("**/v1/chat/completions");
    await input.press("Enter"); await sent;
    await page.getByText("sample reply",{exact:true}).first().waitFor();
    assert.equal(questions,1);
    assert.deepEqual(attempts,[["POST","{}"]]);
    await pending.fulfill({json:{ok:true}});
    const again = page.waitForResponse("**/api/models/prepare");
    await input.pressSequentially("def"); await again;
    await input.pressSequentially("ghi");
    assert.deepEqual(attempts,[["POST","{}"],["POST","{}"]]);
    status = "ok";
    await page.reload();
    await page.getByText("restored",{exact:true}).first().waitFor();
    await input.pressSequentially("active");
    assert.equal(attempts.length,2);
    assert.deepEqual(errors,[]);
    console.log("PASS history, input, empty POST, no duplicates, send while pending, failure, loaded");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
