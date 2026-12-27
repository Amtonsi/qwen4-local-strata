// Call runQwenCloudSync(tools) inside the signed-in Codex desktop tools runtime.
// Conversation content is passed only as JSON data to the local archive writer.
async function runQwenCloudSync(tools, limit = 12, options = {}) {
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  function unpack(result) {
    const value = result.content?.[0]?.text;
    if (result.isError || !value) throw new Error(value || "Empty response");
    return JSON.parse(value);
  }
  async function local(code) {
    return unpack(await tools.mcp__node_repl__js({code, title:"Синхронизация локального архива Qwen", timeout_ms:60000}));
  }
  async function saveData(record) {
    const target = await local("nodeRepl.write(JSON.stringify(await qwenCloudNewInput()))");
    // The patch contains plain JSON. Conversation text never becomes executable JavaScript.
    await tools.apply_patch("*** Begin Patch\n*** Add File: "+target.path+"\n+"+JSON.stringify(record)+"\n*** End Patch");
    return local("nodeRepl.write(JSON.stringify(await qwenCloudReadInput("+JSON.stringify(target.id)+")))");
  }
  const initLocal = async function() {
    const fs = await import("node:fs/promises");
    const path = await import("node:path");
    const os = await import("node:os");
    const dir = path.join(os.homedir(), "AppData", "Local", "Programs", "QwenLocal", "data", "imports", "chatgpt");
    await fs.access(dir);
    globalThis.qwenCloudReport = async function(available, limited) {
      const name = path.join(dir,".cloud-status");
      const temp = name+"."+(await import("node:crypto")).randomUUID()+".tmp";
      await fs.writeFile(temp,JSON.stringify({available,limited,checked:new Date().toISOString()}),"utf8");
      try { await fs.rename(temp,name); } finally { await fs.rm(temp,{force:true}); }
      return true;
    };
    globalThis.qwenCloudSaveCatalog = async function(cards) {
      const file = path.join(dir,".catalog");
      const temp = file+"."+(await import("node:crypto")).randomUUID()+".tmp";
      await fs.writeFile(temp,JSON.stringify(cards),"utf8");
      try { await fs.rename(temp,file); } finally { await fs.rm(temp,{force:true}); }
      return cards.length;
    };
    function partialPath(id) {
      if (!/^[a-zA-Z0-9-]+$/.test(id)) throw new Error("Invalid chat ID");
      return path.join(dir,id+".partial");
    }
    async function checkpoint(id,updated) {
      try {
        const previous = JSON.parse(await fs.readFile(partialPath(id),"utf8"));
        if (previous.updated === updated) return previous;
      } catch (error) { if (error.code !== "ENOENT") throw error; }
      return {updated, nextCursor:null, turns:[]};
    }
    globalThis.qwenCloudCursor = async (id,updated) => (await checkpoint(id,updated)).nextCursor;
    globalThis.qwenSaveCloudSnapshot = async function(doc) {
      if (!/^[a-zA-Z0-9-]+$/.test(doc.id)) throw new Error("Invalid chat ID");
      const target = path.join(dir, doc.id + ".json");
      let prior;
      try { prior = JSON.parse(await fs.readFile(target, "utf8")); }
      catch (error) { if (error.code !== "ENOENT") throw error; }
      if (prior && Date.parse(prior.updated) >= Date.parse(doc.updated)) return 0;
      // Retain full text from a previous official export if a desktop preview is clipped.
      if (prior) for (let i = 0; i < doc.messages.length; i++) {
        const m = doc.messages[i], old = prior.messages?.[i];
        if (old?.role === m.role && m.content.length >= 19985 &&
            old.content.length > m.content.length && old.content.startsWith(m.content.slice(0,19900))) {
          m.content = old.content;
        }
      }
      const temp = target + "." + (await import("node:crypto")).randomUUID() + ".tmp";
      await fs.writeFile(temp, JSON.stringify(doc), "utf8");
      try { await fs.rename(temp, target); } finally { await fs.rm(temp, {force:true}); }
      return 1;
    };
    globalThis.qwenCloudWritePage = async function(meta,turns,nextCursor) {
      const current = await checkpoint(meta.id,meta.updated);
      const all = new Map(current.turns.map(t=>[t.id,t]));
      for (const t of turns) all.set(t.id,t);
      const partial = partialPath(meta.id);
      if (nextCursor) {
        const temp = partial+"."+(await import("node:crypto")).randomUUID()+".tmp";
        await fs.writeFile(temp,JSON.stringify({updated:meta.updated,nextCursor,turns:[...all.values()]}),"utf8");
        try { await fs.rename(temp,partial); } finally { await fs.rm(temp,{force:true}); }
        return 0;
      }
      const messages = [...all.values()].sort((a,b)=>a.startedAt-b.startedAt).flatMap(t=>t.messages);
      const saved = await qwenSaveCloudSnapshot({...meta,messages});
      await fs.rm(partial,{force:true});
      return saved;
    };
    globalThis.qwenCloudNewInput = async function() {
      const id=(await import("node:crypto")).randomUUID();
      return {id,path:path.join(dir,"qwen-transfer-"+id+".input").split(path.sep).join("/")};
    };
    globalThis.qwenCloudReadInput = async function(id) {
      if (!/^[a-f0-9-]{36}$/.test(id)) throw new Error("Invalid input file ID");
      const input=path.join(dir,"qwen-transfer-"+id+".input");
      const record=JSON.parse(await fs.readFile(input,"utf8"));
      let saved;
      if (record.kind==="catalog" && Array.isArray(record.cards)) saved=await qwenCloudSaveCatalog(record.cards);
      else if (record.kind==="page" && record.meta?.source==="chatgpt" && Array.isArray(record.turns)) {
        saved=await qwenCloudWritePage(record.meta,record.turns,record.nextCursor);
      } else throw new Error("Unrecognized archive data");
      await fs.rm(input,{force:true});
      return saved;
    };
    for (const filename of await fs.readdir(dir)) {
      const m=/^qwen-transfer-([a-f0-9-]{36})\.input$/.exec(filename);
      if (m) {
        const stat=await fs.stat(path.join(dir,filename)).catch(()=>null);
        if (stat && Date.now()-stat.mtimeMs>15*60_000) await qwenCloudReadInput(m[1]);
      }
    }
    const known = {};
    for (const name of await fs.readdir(dir)) {
      if (!/^[a-zA-Z0-9-]+\.json$/.test(name)) continue;
      const d = JSON.parse(await fs.readFile(path.join(dir,name), "utf8"));
      known[d.id] = d.updated;
    }
    return known;
  };
  const known = await local("nodeRepl.write(JSON.stringify(await ("+initLocal.toString()+")()))");
  const manifest = new Map();
  for (const t of options.manifest || []) manifest.set(t.id,t);
  for (const archived of (options.manifest ? [] : [false, true])) {
    let cursor;
    do {
      const page = unpack(await tools.mcp__codex_app__list_threads({source:"chatgpt",mode:"history",archived,limit:50,...(cursor?{cursor}:{})}));
      for (const t of page.threads) manifest.set(t.id,t);
      cursor = page.nextCursor;
    } while (cursor);
  }
  const iso = x => new Date(typeof x === "number" && x < 1e11 ? x * 1000 : x || 0).toISOString();
  const redact = s => s.replace(/-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----/g,"[закрытый ключ скрыт]")
    .replace(/\b(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{28,}|github_pat_[A-Za-z0-9_]{25,})\b/g,"[ключ скрыт]");
  const cards = [...manifest.values()].map(t=>({id:t.id,updated:iso(t.updatedAt),title:redact(t.title||"ChatGPT"),
    summary:typeof t.summary==="string"?redact(t.summary).slice(0,2000):""}));
  if (!options.manifest) await saveData({kind:"catalog",cards});
  const deadline=Date.now()+(options.maxRunMs || 12*60_000);
  const pending = [...manifest.values()].filter(t => !known[t.id] || Date.parse(known[t.id]) < Date.parse(iso(t.updatedAt)));
  let saved = 0, errors = 0, limited = false, reason = "";
  const result = () => ({available:manifest.size,pending:pending.length-saved,saved,errors,limited,reason});
  for (const t of pending.slice(0,limit)) {
    if (Date.now() >= deadline) break;
    const cursors = new Set();
    const meta = {id:t.id,title:t.title || "ChatGPT",updated:iso(t.updatedAt),source:"chatgpt"};
    try {
      let cursor = await local("nodeRepl.write(JSON.stringify(await qwenCloudCursor("+JSON.stringify(t.id)+","+JSON.stringify(meta.updated)+")))");
      do {
        if (Date.now() >= deadline) return result();
        await pause(5000);
        const page = unpack(await tools.mcp__codex_app__read_thread({threadId:t.id,turnLimit:10,maxOutputCharsPerItem:20000,includeOutputs:false,...(cursor?{cursor}:{})}));
        const turns = page.turns.map(turn => {
          const messages = [];
          for (const item of turn.items) {
            const text = item.type === "agentMessage" ? item.text : item.type === "userMessage" ?
              (item.content || []).filter(c=>c.type==="text").map(c=>c.text).join("\n") : "";
            if (text?.trim()) messages.push({role:item.type==="userMessage"?"user":"assistant",created:iso(turn.startedAt),content:redact(text)});
          }
          return {id:turn.id,startedAt:turn.startedAt,messages};
        });
        cursor = page.page?.nextCursor;
        if (cursor && cursors.has(cursor)) throw new Error("Repeated page cursor");
        cursors.add(cursor);
        const added=await saveData({kind:"page",meta,turns,nextCursor:cursor||null});
        saved += added;
        if (added && options.onProgress) options.onProgress(result());
      } while (cursor);
    } catch (error) {
      errors++;
      limited = /rate limited|too many requests|429/i.test(String(error));
      reason=limited?"rate_limit":/timed? ?out|timeout/i.test(String(error))?"timeout":
        /review|rejected/i.test(String(error))?"review":"transfer_error";
      if (limited || errors >= 2) break;
    }
  }
  await local("nodeRepl.write(JSON.stringify(await qwenCloudReport("+manifest.size+","+limited+")))");
  return result();
}
