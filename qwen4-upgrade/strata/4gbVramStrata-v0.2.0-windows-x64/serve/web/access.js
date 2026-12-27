/* Local PC access mode, approval queue and subagent status. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const post = async (path, body = {}) => {
    const response = await fetch(path, { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || `HTTP ${response.status}`);
    return data;
  };
  const get = async path => (await fetch(path)).json();
  const stateLabels = {queued:"В очереди",running:"Выполняется",done:"Готово",error:"Ошибка",cancelled:"Отменено"};
  let panel, modeSelect, pending, agents;
  function renderAccess(data) {
    modeSelect.value = data.mode;
    const rows = data.pending || [];
    pending.innerHTML = rows.length ? rows.map(action => `<div class="access-proposal">
      <b>${esc(action.tool)}</b><code>${esc(JSON.stringify(action.arguments))}</code>
      <button type="button" data-approve="${esc(action.id)}">Разрешить</button>
      <button type="button" data-deny="${esc(action.id)}">Отклонить</button></div>`).join("") : "<span>Нет действий, ожидающих подтверждения.</span>";
  }
  function renderAgents(data) {
    const rows = (data.subagents || []).slice(0, 5);
    agents.innerHTML = rows.length ? rows.map(task => `<div class="access-agent">
      <b>${esc(task.id)}</b> · ${esc(task.role)} · ${esc(stateLabels[task.status] || task.status)}
      ${task.result ? `<small>${esc(task.result)}</small>` : ""}</div>`).join("") : "<span>Субагентов пока нет.</span>";
  }
  async function refresh() {
    try {
      const [access, tools] = await Promise.all([get("/api/access"), get("/api/tools")]);
      renderAccess(access); renderAgents(tools);
    } catch (_) { /* server is restarting */ }
  }
  async function act(path, id) {
    await post(path, {id}); await refresh();
  }
  function mount() {
    const chat = $("#p-chat");
    if (!chat || $("#access-panel") || !chat.dataset.mounted) return;
    panel = document.createElement("section");
    panel.id = "access-panel";
    panel.className = "settings-list access-panel";
    panel.innerHTML = `<h4 class="settings-sub">Доступ к ПК и субагенты</h4>
      <div class="settings-field"><label for="access-mode">Режим доступа</label>
      <select id="access-mode"><option value="none">Без доступа</option><option value="ask">По запросу</option><option value="full">Полный доступ</option></select></div>
      <p><small>Работает только на этом ПК. «По запросу» требует подтверждения каждого действия. «Полный доступ» выполняет инструменты без подтверждения.</small></p>
      <div id="access-pending"></div><h4 class="settings-sub">Субагенты</h4><div id="access-agents"></div>`;
    chat.insertBefore(panel, chat.firstChild);
    modeSelect = $("#access-mode", panel); pending = $("#access-pending", panel); agents = $("#access-agents", panel);
    modeSelect.addEventListener("change", async () => { await post("/api/access/mode", {mode: modeSelect.value}); await refresh(); });
    pending.addEventListener("click", event => {
      const approve = event.target.closest("[data-approve]"), deny = event.target.closest("[data-deny]");
      if (approve) act("/api/access/approve", approve.dataset.approve).catch(error => alert(error.message));
      if (deny) act("/api/access/deny", deny.dataset.deny).catch(error => alert(error.message));
    });
    refresh();
  }
  mount();
  new MutationObserver(mount).observe(document.body, {childList:true, subtree:true});
  setInterval(refresh, 5000);
})();
