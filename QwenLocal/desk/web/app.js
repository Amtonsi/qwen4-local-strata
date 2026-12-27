'use strict';

const $ = id => document.getElementById(id);
const icons = {
  plus: 'M12 5v14M5 12h14', search: 'M21 21l-4.5-4.5M18.3 10.5a7.8 7.8 0 1 1-15.6 0 7.8 7.8 0 0 1 15.6 0Z',
  chat: 'M20 15a3 3 0 0 1-3 3H9l-5 3v-5a3 3 0 0 1-1-2V7a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3Z',
  x: 'm6 6 12 12M18 6 6 18', panel: 'M3 5h18v14H3zM9 5v14', chevronRight: 'm9 6 6 6-6 6',
  chevronDown: 'm6 9 6 6 6-6', database: 'M20 5c0 2-3.6 3.5-8 3.5S4 7 4 5s3.6-3.5 8-3.5 8 1.5 8 3.5ZM4 5v13c0 2 3.6 3.5 8 3.5s8-1.5 8-3.5V5M4 11.5c0 2 3.6 3.5 8 3.5s8-1.5 8-3.5',
  shield: 'm12 2 8 3v6c0 5.5-4.5 9.2-8 11-3.5-1.8-8-5.5-8-11V5zM8.5 11.5l2.5 2.5 4.5-5',
  code: 'm7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16', pen: 'm4 20 5-1 11-11a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15zM14 6l4 4',
  chart: 'M4 3v17h17M8 16v-4m5 4V7m5 9v-6', arrowUpRight: 'M6 18 18 6M7 6h11v11',
  archive: 'M3 4h18v5H3zM5 9v11h14V9M10 13h4', arrowRight: 'M4 12h15m-6-6 6 6-6 6',
  paperclip: 'M16 6 8 14a3 3 0 0 0 4.3 4.3l7.4-7.4a5.3 5.3 0 0 0-7.5-7.5l-8.3 8.3a7 7 0 0 0 9.9 9.9l6.6-6.6',
  layers: 'm12 3 9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5', arrowUp: 'M12 19V5m-6 6 6-6 6 6',
  stop: 'M6 6h12v12H6z', copy: 'M8 8h12v13H8zM16 8V3H3v13h5', save: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  file: 'M5 2h10l4 5v15H5zM14 2v6h5', power: 'M12 2v9m-5-6a8.5 8.5 0 1 0 10 0',
  globe: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3a14 14 0 0 1 0 18m0-18a14 14 0 0 0 0 18',
};
function icon(name) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns,'svg');
  svg.setAttribute('class','ico'); svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('aria-hidden','true');
  const p = document.createElementNS(ns,'path'); p.setAttribute('d',icons[name]); svg.append(p);
  return svg;
}
for (const item of document.querySelectorAll('[data-icon]')) item.append(icon(item.dataset.icon));
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
const sourceNames = {qwen:'Qwen',codex:'Codex',chatgpt:'ChatGPT'};
const modelLabels = {loaded:'В памяти',sleeping:'Спит',unloaded:'Выгружена',loading:'Загружается',failed:'Ошибка загрузки'};
const modeHints = {chat:'Сообщение для Qwen…',edit:'Прикрепите медиа и опишите правки — обрезка, размер, цвет, текст…',image:'Опишите изображение…',video:'Опишите сцену и движение…',diagram:'Опишите элементы схемы и связи…'};
const state = {chats:[], source:'qwen', chat:{id:null,source:'qwen',title:'Новый чат'}, messages:[], drafts:new Map(),
  stream:null, creating:false, loading:false, openVersion:0, status:null};
function draft() {
  const key = state.chat.id || '';
  if (!state.drafts.has(key)) state.drafts.set(key,{text:'', role:'auto', mode:'chat', files:[], agent:false, workspace:null, workspacePath:''});
  return state.drafts.get(key);
}
let noticeTimer;
function toast(message) {
  const host=document.querySelector('dialog[open]') || document.body;
  if ($('notice').parentNode!==host) host.append($('notice'));
  $('notice').textContent = message; $('notice').hidden = false;
  clearTimeout(noticeTimer); noticeTimer = setTimeout(() => $('notice').hidden = true, 4200);
}
async function checked(url, options) {
  const res = await fetch(url,options);
  if (res.ok) return res;
  let info = ''; try { const data = await res.json(); info = data.error || data.message || ''; } catch {}
  throw new Error(typeof info === 'string' && info ? info : 'Ошибка запроса (HTTP ' + res.status + ')');
}
const json = async url => (await checked(url)).json();
const mutation = (payload,signal) => ({method:'POST',headers:{'Content-Type':'application/json','X-Qwen-Local':'1'},body:JSON.stringify(payload),signal});
const post = async (url,payload) => (await checked(url,mutation(payload))).json();
const report = error => toast(error?.message || String(error));
const plainTitle = c => c?.title || 'Новый чат';
function countLabel(number, forms) {
  const ending = number % 10, teen = number % 100;
  return new Intl.NumberFormat('ru').format(number) + ' ' + forms[teen >= 11 && teen <= 14 ? 2 : ending===1 ? 0 : ending>=2 && ending<=4 ? 1 : 2];
}
function nav(open) {
  $('sidebar').classList.toggle('open',open); $('scrim').hidden = !open;
  $('openNav').setAttribute('aria-expanded',String(open));
}
function showList() {
  document.querySelectorAll('[data-source]').forEach(b => b.setAttribute('aria-pressed',String(state.source === b.dataset.source)));
  $('importChatGPT').hidden=state.source!=='chatgpt';
  const selected = state.chats.filter(c => c.source === state.source);
  const list = document.createDocumentFragment();
  for (const c of selected) {
    const b = el('button','chat-row' + (c.id===state.chat.id ? ' active' : ''));
    b.title = plainTitle(c); b.dataset.chatId = c.id; b.append(icon(c.source==='qwen' ? 'chat':'archive'),el('span','chat-name',plainTitle(c)));
    if (c.pending) {
      b.append(el('small','catalog-tag','Карточка'));
      b.title+=' · Текст ожидает синхронизации';
    }
    if (state.chat.id===c.id) b.setAttribute('aria-current','page');
    b.onclick = () => openChat(c.id).catch(report); list.append(b);
  }
  if (!selected.length) list.append(el('p','sidebar-empty',state.source==='qwen' ? 'Пока нет чатов' : 'Архив пока пуст'));
  $('chatList').replaceChildren(list);
}
let listVersion=0, statusVersion=0;
async function refreshList() {
  const version=++listVersion, chats=await json('/api/chats');
  if (version!==listVersion) return;
  state.chats = chats; showList();
  const current = chats.find(c => c.id === state.chat.id);
  if (current) {
    state.chat.title=plainTitle(current); $('viewTitle').textContent=plainTitle(current);
    if (state.chat.pending && !current.pending && !state.loading && !state.creating) await openChat(current.id);
  }
}
function renderStatus() {
  const s=state.status;
  $('memoryStats').replaceChildren();
  if (!s) { $('memorySummary').textContent='Нет связи'; $('memoryStats').append(el('p','muted','Не удалось загрузить состояние памяти.')); $('unload').disabled=true; return; }
  const total = (s.qwen_chats||0)+(s.codex_chats||0)+(s.chatgpt_chats||0);
  $('memorySummary').textContent = s.indexing ? 'Идёт индексация…' : countLabel(total,['чат','чата','чатов'])+' · '+countLabel(s.messages||0,['сообщение','сообщения','сообщений']);
  const status = modelLabels[s.model_state] || 'Нет данных';
  $('modelButton').title='Модель — '+status+'. Состояние памяти'; $('modelButton').dataset.state=s.model_state || '';
  const cloudCount=Number.isInteger(s.cloud_available) && s.cloud_available >= s.chatgpt_chats ? s.chatgpt_chats+' из '+s.cloud_available : s.chatgpt_chats;
  const rows=[['Чаты Qwen',s.qwen_chats],['Архив Codex',s.codex_chats],['Архив ChatGPT',cloudCount],['Сообщения',s.messages],['Индекс',s.indexing ? 'Обновляется…':'Готов'],['Модель',status]];
  if (s.semantic_memory) {
    const search=s.semantic_memory;
    const labels={stopped:'Остановлен',unavailable:'Недоступен',paused:'На паузе',retry:'Повторная попытка',indexing:'Идёт индексация',ready:'Готов'};
    let detail=labels[search.state] || 'Нет данных';
    if (Number.isInteger(search.indexed) && Number.isInteger(search.total)) {
      detail+=' · '+search.indexed.toLocaleString('ru')+' из '+countLabel(search.total,['фрагмента','фрагментов','фрагментов']);
    }
    rows.push(['Смысловой поиск',detail]);
    if (search.error) rows.push(['Причина',search.error]);
  }
  if(s.cloud_limited && s.chatgpt_chats < s.cloud_available) rows.push(['Обновление ChatGPT','Ожидает снятия ограничения облака']);
  const profile=(s.models||[]).find(m=>m.id===s.model_profile)?.display_name;
  const choices=$('modelChoices');
  choices.replaceChildren();
  for(const model of s.models||[]){
    const b=el('button','secondary',(model.current?'✓ ':'')+model.display_name);
    b.type='button';
    b.disabled=!!(model.current||s.busy||state.stream||s.model_state==='loading'||choices.dataset.pending);
    b.onclick=async()=>{
      choices.dataset.pending='1';
      for (const btn of choices.children) btn.disabled=true;
      toast('Загружается общая модель Strata…');
      try {await post('/api/model',{model:model.id}); toast('Загружена '+model.display_name);}
      catch(e){report(e);}
      finally{delete choices.dataset.pending; await refreshStatus();}
    };
    choices.append(b);
  }
  const next=s.model_state==='unloaded';
  if (profile) rows.push([next ? 'Следующий профиль' : 'Профиль',profile]);
  if (Number.isInteger(s.context_size) && s.context_size>0) {
    rows.push([next ? 'Контекст при запуске' : 'Лимит контекста',countLabel(s.context_size,['токен','токена','токенов'])]);
  }
  if (Number.isFinite(s.available_ram_gb)) rows.push(['Свободная оперативная память',s.available_ram_gb.toLocaleString('ru',{maximumFractionDigits:1})+' ГБ']);
  if(s.quantization){
    const q=s.quantization, phases={preparing_toolkit:'Подготовка MACaQ',waiting_for_download:'Загрузка исходной модели',waiting_for_network:'Ожидание сети · повторная попытка автоматически',conversion:'Конвертация исходных весов',quantization:'Калибровка и квантование',validation:'Проверка новой модели',cleanup:'Очистка временных файлов',completed:'Готово',failed:'Остановлено из-за ошибки',paused_by_user:'Остановлено по вашему распоряжению'};
    let progress=phases[q.phase]||q.phase;
    if(q.phase==='waiting_for_download' && q.total_bytes>0) progress+=' · '+(100*q.downloaded_bytes/q.total_bytes).toLocaleString('ru',{maximumFractionDigits:1})+'%';
    if(q.phase!=='completed' && q.phase!=='failed' && q.phase!=='paused_by_user' && q.updated && Date.now()/1000-q.updated>300) progress='Ожидает продолжения';
    rows.push(['Обновление MACaQ',progress]);
  }
  for (const [label,value] of rows) { const r=el('div','stat'); r.append(el('span','',label),el('strong','',value ?? '—')); $('memoryStats').append(r); }
  $('unload').disabled=Boolean(state.stream || s.busy || s.model_state==='unloaded' || s.model_state==='loading');
}
async function refreshStatus() {
  const version = ++statusVersion;
  try {
    const data=await json('/api/status');
    if (version===statusVersion) {
      const prior=state.status; state.status=data;
      if (prior && (prior.chatgpt_chats!==data.chatgpt_chats || prior.cloud_available!==data.cloud_available)) void refreshList().catch(report);
    }
  }
  catch { if (version===statusVersion) state.status=null; }
  if (version===statusVersion) {
    updateControls();
    renderStatus();
  }
}
function setId(id) { try { history.replaceState(null,'',id ? '#chat='+encodeURIComponent(id) : location.pathname); } catch {} }
function sizePrompt() { const t=$('prompt'); t.style.height='auto'; t.style.height=t.scrollHeight+'px'; }
function updateControls() {
  const d=draft(), archived=state.chat.source!=='qwen', stream=state.stream;
  const own=stream && stream.chatId===state.chat.id, locked=state.loading || state.creating;
  $('composer').hidden=archived; $('composerHint').hidden=archived; $('archiveBar').hidden=!archived;
  $('archiveTitle').textContent=state.chat.pending
    ? 'Для Qwen доступно только '+(state.catalog?.summary?.trim() ? 'описание' : 'название')
    : 'Архив '+(sourceNames[state.chat.source]||'');
  $('prompt').readOnly=locked;
  const waiting=d.files.some(f=>f.loading);
  const agentReady=!d.agent || (state.status?.agent && d.mode==='chat' && d.workspace?.id && d.workspacePath.trim()===d.workspace.path && !d.connecting);
  $('send').disabled=own ? Boolean(stream.stopping) : Boolean(stream || locked || waiting || !agentReady || (!d.text.trim()&&!d.files.length));
  const label=own ? (stream.agent ? 'Остановить задачу' : 'Остановить ответ') : (d.agent ? 'Запустить задачу' : 'Отправить сообщение');
  $('send').title=stream && !own ? 'Qwen отвечает в другом чате' : label;
  $('send').setAttribute('aria-label',label); $('send').replaceChildren(icon(own ? 'stop' : 'arrowUp'));
  $('newChat').disabled=state.creating; $('forkChat').disabled=locked;
  $('projectButton').hidden=Boolean(state.chat.pending);
  $('projectButton').disabled=locked;
  $('projectButton').textContent=state.chat.project || 'Проект';
  $('projectButton').title=state.chat.project ? 'Проект чата · '+state.chat.project : 'Выбрать проект этого чата';
  $('attach').disabled=locked; $('skill').disabled=locked; $('mode').disabled=locked || Boolean(stream?.agent);
  $('readLink').disabled=locked || d.files.length>=8 || !state.status?.web_reader;
  $('readLink').title=state.status && !state.status.web_reader ? 'Доступно после перезапуска QwenLocal' : 'Прочитать ссылку';
  updateAgentControls(d,locked);
  if ($('memoryDialog').open) renderStatus();
}

function updateAgentControls(d,locked) {
  const active=Boolean(state.stream), available=Boolean(state.status?.agent);
  $('agentToggle').hidden=!available && !d.agent;
  $('agentToggle').disabled=locked || active || d.mode!=='chat' || (!available && !d.agent);
  $('agentToggle').setAttribute('aria-pressed',String(Boolean(d.agent)));
  $('agentToggle').title=d.mode!=='chat' ? 'Режим агента доступен в формате «Чат»' : 'Выполнение задачи в выбранной папке с подтверждением действий';
  $('agentConfig').hidden=!d.agent;
  if ($('agentWorkspace').value!==(d.workspacePath || '')) $('agentWorkspace').value=d.workspacePath || '';
  $('agentWorkspace').disabled=locked || active || Boolean(d.connecting);
  const connected=Boolean(d.workspace?.id && (d.workspacePath || '').trim()===d.workspace.path);
  $('agentConnect').disabled=locked || active || Boolean(d.connecting) || !available || !(d.workspacePath || '').trim() || connected;
  $('agentConnect').textContent=d.connecting ? 'Подключение…' : connected ? 'Подключена' : 'Подключить';
  $('agentWorkspaceStatus').textContent=!available ? 'Режим агента сейчас недоступен.' : d.connecting ? 'Проверяю рабочую папку…' : connected ? 'Подключена: '+d.workspace.path : 'Укажите полный путь к существующей папке и нажмите «Подключить».';
}
async function connectAgentWorkspace() {
  const owner=draft(), path=(owner.workspacePath || '').trim();
  if ($('agentConnect').disabled || !path) return;
  if (!/^(?:[a-z]:[\\/]|\\\\|\/)/i.test(path)) { toast('Укажите полный путь к папке, например C:\\Проекты\\Пример.'); return; }
  owner.connecting=true; updateControls();
  try {
    const result=await post('/api/agent/workspace',{path});
    if (!result.workspace?.id || typeof result.workspace.path!=='string') throw new Error('Сервер не подтвердил рабочую папку.');
    owner.workspace={id:result.workspace.id,path:result.workspace.path}; owner.workspacePath=result.workspace.path;
  } catch(error) { report(error); }
  finally { owner.connecting=false; updateControls(); }
}
function repaintAgent(agent) {
  const stream=state.stream;
  if (stream?.agent===agent) { stream.repaint?.(); updateControls(); }
}
async function decideAgent(agent, approval, decision) {
  const stream=state.stream;
  if (stream?.agent!==agent || !agent.active || stream.stopping || approval!==agent.approval || approval.requesting || approval.decision) return;
  approval.requesting=true; repaintAgent(agent);
  try {
    await post('/api/agent/decision',{run_id:agent.runId,action_id:approval.actionId,decision});
    if (!approval.decision) approval.decision=decision;
  } catch(error) { if (agent.active && !stream.stopping) report(error); }
  finally { approval.requesting=false; repaintAgent(agent); }
}
async function stopCurrentStream() {
  const stream=state.stream;
  if (!stream || stream.stopping) return;
  if (!stream.agent) { stream.controller.abort(); return; }
  stream.stopping=true; stream.agent.phase='Останавливаю задачу…'; repaintAgent(stream.agent);
  const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),2500);
  try {
    if (stream.agent.runId) await checked('/api/agent/cancel',mutation({run_id:stream.agent.runId},controller.signal));
  } catch { /* Closing the stream also stops the server run. */ }
  finally { clearTimeout(timeout); stream.controller.abort(); }
}
function agentProposalText(proposal) {
  if (!proposal || typeof proposal!=='object' || Array.isArray(proposal)) return String(proposal || '');
  const labels={kind:'Действие',path:'Путь',command:'Команда',diff:'Изменения',preview:'Сведения',cwd:'Рабочая папка',timeout_seconds:'Лимит времени в секундах',previous_text:'Исходный текст',text:'Новый текст',bytes:'Байт',profile:'Профиль тестов',expected_sha256:'SHA-256 исходного файла',new_sha256:'SHA-256 результата',encoding:'Кодировка'};
  return Object.entries(proposal).map(([key,value])=>(labels[key] || key)+':\n'+(typeof value==='string' ? value : JSON.stringify(value,null,2))).join('\n\n');
}
function agentView(agent) {
  const panel=el('section','agent-progress'); panel.setAttribute('aria-label','Ход задачи агента');
  const phase=agent.active ? (agent.phase || 'Подготавливаю задачу…') : agent.outcome || 'Задача завершена';
  const head=el('div','agent-progress-head'), title=el('strong','','Агент');
  const phaseLabel=el('span','agent-phase',phase); phaseLabel.setAttribute('role','status');
  head.append(title,phaseLabel); panel.append(head);
  if (agent.workspace?.path) { const folder=el('p','agent-folder',agent.workspace.path); folder.title=agent.workspace.path; panel.append(folder); }
  if (agent.steps.length) {
    const details=el('details','agent-steps'); details.open=Boolean(agent.expanded);
    details.append(el('summary','','Ход выполнения · '+agent.stepCount));
    const list=el('ol');
    for (const step of agent.steps) { const row=el('li','',step.text); if (Number.isInteger(step.number) && step.number>0) row.value=step.number; list.append(row); }
    details.append(list); details.ontoggle=()=>{agent.expanded=details.open;}; panel.append(details);
  }
  const approval=agent.approval;
  if (approval) {
    const card=el('div','agent-approval');
    card.append(el('strong','',approval.text || 'Требуется ваше разрешение'));
    const preview=el('details','agent-preview'); preview.open=approval.previewOpen!==false;
    preview.append(el('summary','','Посмотреть действие'),el('pre','',agentProposalText(approval.proposal)));
    preview.ontoggle=()=>{approval.previewOpen=preview.open;}; card.append(preview);
    const running=agent.active && state.stream?.agent===agent && !state.stream.stopping;
    if (running && !approval.decision) {
      card.append(el('p','agent-approval-note','Разрешение действует только для этого действия.'));
      const actions=el('div','agent-approval-actions'), accept=el('button','primary small',approval.requesting ? 'Отправляю решение…' : 'Разрешить один раз'), reject=el('button','secondary small','Отказать');
      accept.type=reject.type='button'; accept.disabled=reject.disabled=Boolean(approval.requesting);
      accept.onclick=()=>void decideAgent(agent,approval,'approve'); reject.onclick=()=>void decideAgent(agent,approval,'reject');
      actions.append(accept,reject); card.append(actions);
    } else {
      const text=approval.decision==='approve' ? 'Действие разрешено.' : approval.decision==='reject' ? 'Действие отклонено.' : 'Действие не было разрешено.';
      card.append(el('p','agent-approval-note',text));
    }
    panel.append(card);
  }
  return panel;
}
function handleAgentEvent(agent,event) {
  if (event.type==='agent_run') {
    if (typeof event.run_id!=='string' || !event.run_id || (agent.runId && agent.runId!==event.run_id)) throw new Error('Не удалось проверить идентификатор задачи.');
    agent.runId=event.run_id; if (event.workspace) agent.workspace=event.workspace;
  }
  if (event.type==='agent_step') {
    const step={number:event.number,text:String(event.text || 'Выполняю шаг…')};
    agent.steps.push(step); agent.stepCount++; if (agent.steps.length>100) agent.steps.shift();
    agent.phase=step.text;
  }
  if (event.type==='agent_approval') {
    if (!agent.runId || event.run_id!==agent.runId || typeof event.action_id!=='string' || !event.action_id) throw new Error('Не удалось проверить запрос разрешения.');
    agent.approval={actionId:event.action_id,text:String(event.text || ''),proposal:event.proposal || {},previewOpen:true};
    agent.phase='Ожидаю вашего решения';
  }
  if (event.type==='agent_settled' && agent.approval?.actionId===event.action_id) {
    agent.approval.decision=event.decision; agent.phase=event.decision==='reject' ? 'Действие отклонено, продолжаю…' : 'Разрешение принято, продолжаю…';
  }
  if (event.type==='status') agent.phase=String(event.text || 'Выполняю задачу…');
}

const videoName=name=>/\.(mp4|mov|mkv|avi|webm)$/i.test(name);
function timecode(seconds) {
  const hours=Math.floor(seconds/3600), minutes=Math.floor(seconds/60)%60, tail=String(seconds%60).padStart(2,'0');
  return hours ? hours+':'+String(minutes).padStart(2,'0')+':'+tail : minutes+':'+tail;
}
function selectVideoTime(f, owner, trigger) {
  const dialog=el('dialog'), form=el('form','video-time-form'), head=el('div','dialog-head');
  const heading=el('h2','','Фрагмент видео'); heading.id='videoTimeTitle'; dialog.setAttribute('aria-labelledby',heading.id);
  const close=el('button','icon-button'); close.type='button'; close.setAttribute('aria-label','Закрыть'); close.append(icon('x')); close.onclick=()=>dialog.close();
  head.append(heading,close);
  const label=el('label','','Начало фрагмента'), input=el('input'); input.type='text'; input.id='videoTimeInput'; label.htmlFor=input.id;
  input.placeholder='ММ:СС или ЧЧ:ММ:СС'; input.required=true; input.autocomplete='off'; input.spellcheck=false;
  input.value=f.rangeStart!==undefined ? timecode(f.rangeStart) : '';
  input.oninput=()=>input.setCustomValidity('');
  const hint=el('p','muted','До трёх минут видео с выбранного момента.'); hint.id='videoTimeHint'; input.setAttribute('aria-describedby',hint.id);
  const submit=el('button','primary','Выбрать фрагмент'); submit.type='submit';
  form.append(head,label,input,hint,submit); dialog.append(form); document.body.append(dialog);
  dialog.addEventListener('close',()=>{ dialog.remove(); if(trigger.isConnected) trigger.focus(); },{once:true});
  form.onsubmit=e=>{
    e.preventDefault(); const value=input.value.trim();
    if (!/^(?:\d{1,5}:[0-5]\d|\d{1,3}:[0-5]\d:[0-5]\d)$/.test(value)) {
      input.setCustomValidity('Введите минуты и секунды, например 12:30, или часы, минуты и секунды, например 1:02:30.');
      input.reportValidity(); return;
    }
    const start=value.split(':').reduce((sum,part)=>sum*60+Number(part),0);
    dialog.close(); void changeVideoRange(f,owner,start);
  };
  dialog.showModal(); input.focus();
}
async function changeVideoRange(f, owner, start) {
  f.loading=true; f.controller=new AbortController();
  renderFiles(); updateControls();
  try {
    const response=await checked('/api/video-range',mutation({id:f.overview.id,start},f.controller.signal));
    const data=await response.json();
    Object.assign(f,{id:data.id,name:data.name||f.name,info:data.info,sections:data.sections||[],section:null,rangeStart:start});
  } catch(e) {
    if (e.name!=='AbortError') report(new Error(f.name+' — '+e.message));
  } finally {
    f.loading=false; if(owner===draft()) {renderFiles();updateControls();}
  }
}
function renderFiles() {
  const d=draft(), box=$('attachments'); box.hidden=!d.files.length; box.replaceChildren();
  for (const f of d.files) {
    const chip=el('div','file-chip'); chip.append(icon(f.web ? 'globe' : 'file'),el('strong','',f.name)); chip.title=[f.web_url,f.name,f.info].filter(x=>typeof x==='string' && x).join('\n');
    if (f.loading) {
      const status=el('span','',f.web ? 'Чтение страницы…' : f.overview || videoName(f.name) ? 'Подготовка кадров и разбор речи…' : 'Загрузка…');
      status.setAttribute('role','status'); chip.append(status);
    } else if (f.sections?.length || f.overview) {
      const sel=el('select'); sel.setAttribute('aria-label','Раздел файла '+f.name);
      const whole=f.rangeStart!==undefined ? 'Фрагмент с '+timecode(f.rangeStart) : f.overview ? 'Обзор видео' : f.web ? 'Весь текст' : 'Весь файл';
      sel.add(new Option(whole,''));
      if (f.overview) sel.add(new Option('Указать время…','time'));
      if (f.rangeStart!==undefined) sel.add(new Option('Вернуться к обзору','overview'));
      for (const section of f.sections || []) sel.add(new Option(section.label,String(section.index)));
      sel.value=f.section===null ? '' : String(f.section);
      sel.onchange=()=>{
        if (sel.value==='time') { sel.value=f.section===null ? '' : String(f.section); selectVideoTime(f,d,sel); }
        else if (sel.value==='overview') { Object.assign(f,f.overview,{section:null}); delete f.rangeStart; renderFiles(); }
        else f.section=sel.value==='' ? null : Number(sel.value);
      }; chip.append(sel);
    }
    const remove=el('button','icon-button'); remove.type='button'; remove.title='Убрать '+f.name; remove.setAttribute('aria-label',remove.title); remove.append(icon('x'));
    remove.onclick=()=>{ d.files=d.files.filter(x=>x!==f); f.controller?.abort(); renderFiles(); updateControls(); }; chip.append(remove); box.append(chip);
  }
}
function restoreComposer() {
  const d=draft(); $('prompt').value=d.text; $('skill').value=d.role; $('mode').value=d.mode; $('prompt').placeholder=modeHints[d.mode];
  renderFiles(); sizePrompt(); updateControls();
}
function findSourceMessage(messages,source) {
  if (source.origin && messages.some(m=>m.origin)) return messages.find(m=>m.origin===source.origin);
  const normalize=text=>String(text||'').toLocaleLowerCase('ru').replace(/\s+/g,' ').trim();
  const excerpt=normalize(source.text).replace(/^[.… ]+|[.… ]+$/g,'');
  if (source.message_id!=null) {
    const match=messages.find(m=>String(m.id)===String(source.message_id));
    if (match && (!source.created || match.created===source.created)
        && (source.fact_id || !excerpt || normalize(match.content).includes(excerpt))) return match;
  }
  if (!source.origin && excerpt) {
    const matches=messages.filter(m=>normalize(m.content).includes(excerpt));
    if (matches.length===1) return matches[0];
  }
}
function highlightMessage(source) {
  const message=findSourceMessage(state.messages,source);
  const node=message && $('messages').children[state.messages.indexOf(message)];
  if (!node) { toast('Исходное сообщение не найдено в этой версии чата.'); return; }
  node.classList.add('msg-highlight'); node.tabIndex=-1; node.focus({preventScroll:true});
  node.scrollIntoView({block:'center'}); setTimeout(()=>node.classList.remove('msg-highlight'),2500);
}
async function openChat(id, source) {
  if (!id || state.creating) return;
  const seq=++state.openVersion; state.loading=true; updateControls(); nav(false);
  try {
    const data=state.stream?.chatId===id ? {chat:state.stream.chat,messages:state.stream.messages} : await json('/api/chat?id='+encodeURIComponent(id));
    if (seq!==state.openVersion) return;
    state.chat=data.chat; state.chat.project=data.project ?? data.chat.project ?? '';
    state.catalog=data.catalog || null; state.messages=data.messages||[]; state.source=data.chat.source; setId(id);
    showList(); renderConversation(); restoreComposer();
    if (data.chat.pending) $('scrollArea').scrollTop=0;
    else { scrollBottom(); if (source) highlightMessage(source); }
  } finally { if (seq===state.openVersion) {state.loading=false; updateControls();} }
}
async function createChat(payload={}, carry=false) {
  if (state.creating || state.loading) return false;
  state.creating=true; updateControls(); const previousDraft=draft(); ++state.openVersion;
  try {
    if (!state.chat.id && state.chat.project && !payload.from_chat) payload={...payload,project:state.chat.project};
    const {id}=await post('/api/new',payload), data=await json('/api/chat?id='+encodeURIComponent(id));
    if (carry) state.drafts.set(id,previousDraft);
    state.drafts.delete(''); state.chat=data.chat; state.chat.project=data.project ?? data.chat.project ?? '';
    state.catalog=null; state.messages=data.messages||[]; state.source='qwen'; setId(id);
    if (!state.chats.some(c=>c.id===id)) state.chats.unshift(data.chat);
    showList(); renderConversation(); restoreComposer(); scrollBottom(); nav(false);
    void refreshList().catch(report); return true;
  } finally { state.creating=false; updateControls(); $('prompt').focus(); }
}
function scrollBottom() { $('scrollArea').scrollTop=$('scrollArea').scrollHeight; }
function nearBottom() { const area=$('scrollArea'); return area.scrollHeight-area.scrollTop-area.clientHeight<110; }
function updateHeading() {
  const empty=!state.messages.length && state.chat.source==='qwen';
  $('welcome').hidden=!empty; $('scrollArea').classList.toggle('is-empty',empty); $('viewTitle').textContent=plainTitle(state.chat);
}
function renderConversation() {
  updateHeading(); const batch=document.createDocumentFragment();
  if (state.chat.pending) {
    const card=el('article','catalog-card');
    card.append(el('h2','','Карточка ChatGPT'),el('p','muted','Текст переписки появится здесь после синхронизации с ChatGPT.'));
    if (state.catalog?.summary?.trim()) card.append(el('p','catalog-summary',state.catalog.summary));
    const url=state.catalog?.url || '', original=url.match(/^https:\/\/chatgpt\.com\/c\/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\/?$/i);
    if (original && state.chat.id.toLowerCase()==='chatgpt:'+original[1].toLowerCase()) {
      const link=el('a','catalog-link','Открыть оригинал в ChatGPT'); link.href=url; link.target='_blank'; link.rel='noopener noreferrer'; link.append(icon('arrowUpRight')); card.append(link);
    }
    batch.append(card);
  } else {
    for (const message of state.messages) batch.append(messageView(message));
    if (!state.messages.length && state.chat.source!=='qwen') batch.append(el('p','muted','В этом чате пока нет сообщений.'));
  }
  $('messages').replaceChildren(batch);
}
function inline(node, text) {
  const tokens=/(\x60[^\x60\n]+\x60|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\))/gi;
  let offset=0;
  for (const match of text.matchAll(tokens)) {
    node.append(text.slice(offset,match.index)); const token=match[0];
    if (token.startsWith(String.fromCharCode(96))) node.append(el('code','',token.slice(1,-1)));
    else if (token.startsWith('**')||token.startsWith('__')) node.append(el('strong','',token.slice(2,-2)));
    else if (token[0]==='*') node.append(el('em','',token.slice(1,-1)));
    else {
      const split=token.indexOf(']('), a=el('a','',token.slice(1,split));
      a.href=token.slice(split+2,-1); a.target='_blank'; a.rel='noopener noreferrer'; node.append(a);
    }
    offset=match.index+token.length;
  }
  node.append(text.slice(offset));
  return node;
}
function markdown(input) {
  const out=document.createDocumentFragment(), lines=String(input||'').replace(/\r\n?/g,'\n').split('\n');
  const fence=/^ {0,3}(\x60{3,}|~{3,})([^\s]*)?.*$/, heading=/^ {0,3}(#{1,6})\s+(.+)$/, item=/^\s*(?:(\d+)[.)]|([-*+]))\s+(.+)$/;
  const rule=/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/, tableRule=/^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/;
  const cells=line=>line.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());
  const tableAt=i=>lines[i]?.includes('|') && tableRule.test(lines[i+1]||'');
  const boundary=i=>!lines[i]?.trim()||fence.test(lines[i])||heading.test(lines[i])||item.test(lines[i])||rule.test(lines[i])||/^\s*>/.test(lines[i])||tableAt(i);
  let i=0;
  while(i<lines.length) {
    const line=lines[i]; if (!line.trim()) { i++; continue; }
    const fenced=line.match(fence);
    if (fenced) {
      const data=[]; i++;
      while(i<lines.length && !lines[i].trim().startsWith(fenced[1])) data.push(lines[i++]);
      if (i<lines.length) i++;
      const pre=el('pre'), code=el('code','',data.join('\n')); if(fenced[2]) code.dataset.language=fenced[2]; pre.append(code); out.append(pre); continue;
    }
    const h=line.match(heading); if(h) {out.append(inline(el('h'+Math.min(h[1].length+1,4)),h[2])); i++; continue;}
    if(rule.test(line)) {out.append(el('hr')); i++; continue;}
    if(tableAt(i)) {
      const wrap=el('div','table-scroll'), table=el('table'), top=el('thead'), header=el('tr'), body=el('tbody');
      cells(line).forEach(c=>header.append(inline(el('th'),c))); top.append(header); i+=2;
      while (i<lines.length && lines[i].trim() && lines[i].includes('|')) {
        const row=el('tr'); cells(lines[i++]).forEach(c=>row.append(inline(el('td'),c))); body.append(row);
      }
      table.append(top,body); wrap.append(table); out.append(wrap); continue;
    }
    const entry=line.match(item);
    if (entry) {
      const ordered=Boolean(entry[1]), list=el(ordered?'ol':'ul');
      if (ordered && entry[1]!=='1') list.start=Number(entry[1]);
      let m; while(i<lines.length && (m=lines[i].match(item)) && Boolean(m[1])===ordered) { list.append(inline(el('li'),m[3])); i++; }
      out.append(list); continue;
    }
    if (/^\s*>/.test(line)) {
      const chunk=[]; while(i<lines.length && /^\s*>/.test(lines[i])) chunk.push(lines[i++].replace(/^\s*>\s?/,''));
      out.append(inline(el('blockquote'),chunk.join('\n'))); continue;
    }
    const para=[line]; i++; while(i<lines.length && !boundary(i)) para.push(lines[i++]); out.append(inline(el('p'),para.join('\n')));
  }
  return out;
}
function mediaView(media) {
  if (!media || !['image','video','diagram'].includes(media.kind)) return null;
  let url; try { url=new URL(media.url,location.origin); } catch { return null; }
  if (url.origin!==location.origin || !url.pathname.startsWith('/media/')) return null;
  const fig=el('figure','generated'), element=el(media.kind==='video'?'video':'img');
  if (media.kind==='video') { element.controls=true; element.preload='metadata'; } else { element.alt=media.name || 'Результат генерации'; }
  element.src=url.href; const link=el('a','media-link','Сохранить '+({image:'изображение',video:'видео',diagram:'схему'})[media.kind]);
  link.href=url.href; link.download=media.name||''; fig.append(element,link);
  if (media.kind!=='diagram' && state.chat.source==='qwen') {
    const edit=el('button','text-button','Редактировать'); edit.type='button'; edit.prepend(icon('pen'));
    edit.onclick=async()=>{
      if(state.stream || state.loading || state.creating) return;
      edit.disabled=true;
      try {
        const blob=await (await checked(url.href)).blob();
        await addFiles([new File([blob],media.name,{type:blob.type})]);
        draft().mode='edit'; restoreComposer(); $('prompt').focus();
      } catch(error){report(error);} finally {edit.disabled=false;}
    };
    fig.append(edit);
  }
  return fig;
}
async function downloadAnswer(format,text) {
  const res=await checked('/api/export',mutation({format,text})), blob=await res.blob(), url=URL.createObjectURL(blob);
  const link=el('a'); link.href=url; link.download='Ответ Qwen.'+format; document.body.append(link); link.click(); link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
}
function answerActions(message) {
  const row=el('div','tools-row'), copy=el('button','text-button','Копировать'); copy.prepend(icon('copy'));
  copy.onclick=async()=>{try { await navigator.clipboard.writeText(message.content); toast('Ответ скопирован'); } catch (e) {report(e);} };
  const label=el('label','export-select'), select=el('select'); select.setAttribute('aria-label','Сохранить ответ в файл');
  select.add(new Option('Сохранить…','')); for(const f of ['pdf','doc','docx','xlsx']) select.add(new Option(f.toUpperCase(),f));
  select.onchange=async()=>{ const f=select.value; if (!f) return; select.disabled=true; try { await downloadAnswer(f,message.content); } catch(e) {report(e);} finally { select.value=''; select.disabled=false; } };
  label.append(icon('save'),select); row.append(copy,label); return row;
}
async function prepareMemoryCommand(item,edit) {
  const chat=state.chat;
  let target;
  if (item.fact_id) target='#'+item.fact_id;
  else {
    const data=await json('/api/chat?id='+encodeURIComponent(item.chat_id));
    if (chat!==state.chat) return;
    const message=findSourceMessage(data.messages || [],item);
    if (!message) { toast('Исходное сообщение больше не найдено.'); return; }
    target='сообщение:'+message.id;
  }
  const command=edit ? 'исправь '+target+' на ' : 'забудь '+target;
  const d=draft();
  if (state.stream || state.loading || state.creating) { toast('Дождитесь завершения ответа.'); return; }
  if (d.text.trim() || d.files.length) { toast('Сначала отправьте или очистите текущий черновик.'); return; }
  d.mode='chat'; d.text=command; restoreComposer();
  $('prompt').focus(); $('prompt').setSelectionRange(command.length,command.length);
}
function sourceList(items) {
  const details=el('details','sources'); details.append(el('summary','','Источники из памяти · '+items.length));
  for (const item of items) {
    const row=el('div','memory-source'), meta=[sourceNames[item.source]||'Чат',plainTitle(item)];
    const created=new Date(item.created || NaN);
    if (Number.isFinite(created.getTime())) meta.push(created.toLocaleString('ru',{dateStyle:'medium',timeStyle:'short'}));
    const button=el('button','source-link',meta.join(' · '));
    if (item.text) button.append(el('small','source-excerpt',item.text));
    button.title=item.pending ? 'Открыть карточку чата' : 'Открыть исходное сообщение';
    button.onclick=()=>openChat(item.chat_id,item.pending ? null : item).catch(report); row.append(button);
    if ((item.fact_id>0 || item.message_id>0) && state.chat.source==='qwen') {
      const edit=el('button','text-button','Исправить'), forget=el('button','text-button','Забыть');
      edit.title='Подготовить исправление в чате'; forget.title='Подготовить команду исключения из памяти';
      edit.onclick=()=>prepareMemoryCommand(item,true).catch(report);
      forget.onclick=()=>prepareMemoryCommand(item,false).catch(report);
      row.append(edit,forget);
    }
    details.append(row);
  }
  return details;
}
function webSourceList(items) {
  const section=el('div','web-sources');
  section.setAttribute('aria-label','Веб-источники');
  for (const item of items) {
    let url;
    try { url=new URL(item.url); } catch { continue; }
    if (url.protocol!=='https:' || url.username || url.password) continue;
    const link=el('a','web-source-link',item.title || url.hostname);
    link.prepend(icon('globe'));
    link.href=url.href; link.target='_blank'; link.rel='noopener noreferrer'; link.title=url.href;
    section.append(link);
  }
  return section;
}
function messageView(m) {
  const mine=m.role==='user', node=el('article','message '+(mine?'user':'assistant'));
  if (mine) {
    node.append(el('div','bubble',m.content || ''));
    const links=(m.attachments || []).filter(f=>f.web_url).map(f=>({url:f.web_url,title:f.name}));
    if (links.length) node.append(webSourceList(links));
    return node;
  }
  const label=sourceNames[state.chat.source]||'Qwen', author=el('div','author');
  if (state.chat.source==='qwen') author.append(el('span','logo'));
  author.append(document.createTextNode(m.role==='system' ? 'Система' : label));
  node.append(author);
  if (m.agent) node.append(agentView(m.agent));
  if (m.sources?.length) node.append(sourceList(m.sources));
  if (m.web_sources?.length) node.append(webSourceList(m.web_sources));
  if (m.content) { const body=el('div','body'); body.append(markdown(m.content)); node.append(body); }
  if (m.media) { const media=mediaView(m.media); if(media) node.append(media); }
  if (m.pending && !m.content && !m.media && !m.agent) { const status=el('p','pending',m.pending); status.setAttribute('role','status'); node.append(status); }
  if (m.error) node.append(el('p','stream-error',m.error));
  if (!m.pending && m.content) node.append(answerActions(m));
  return node;
}
async function readStream(res, handleEvent) {
  const reader=res.body.getReader(), decoder=new TextDecoder();
  let buffer='',complete=false;
  function deliver(line) {
    if (!line.trim()) return;
    const event=JSON.parse(line);
    if (event.type==='error') throw new Error(event.message || 'Не удалось получить ответ.');
    if (event.type==='done') complete=true;
    handleEvent(event);
  }
  try {
    while (true) {
      const {value,done}=await reader.read(); if (done) break;
      buffer+=decoder.decode(value,{stream:true});
      let split; while((split=buffer.indexOf('\n'))>=0) {deliver(buffer.slice(0,split)); buffer=buffer.slice(split+1);}
    }
    deliver(buffer+decoder.decode());
    if (!complete) throw new Error('Соединение прервано до завершения ответа.');
  } finally { reader.releaseLock(); }
}
async function sendMessage() {
  if (state.stream?.chatId===state.chat.id && state.stream) { await stopCurrentStream(); return; }
  if ($('send').disabled || state.loading || state.creating || state.chat.source!=='qwen') return;
  if (!state.chat.id && !(await createChat({},true))) return;
  const d=draft(), attached=d.files.filter(f=>f.id);
  const text=d.text.trim() || (attached.some(f=>f.web_url) ? 'Кратко перескажи приложенные веб-источники и укажи ключевые сведения.' : 'Проанализируй приложенные файлы.');
  const agent=d.agent ? {runId:null,workspace:d.workspace,steps:[],stepCount:0,approval:null,active:true,phase:'Подготавливаю задачу…'} : null;
  const payload={chat_id:state.chat.id, role:d.role, mode:agent ? 'chat' : d.mode, text, attachments:attached.map(f=>({id:f.id,name:f.name,section:f.section}))};
  if (agent) payload.workspace_id=d.workspace.id;
  const localFiles=attached.filter(f=>!f.web_url);
  const note=localFiles.length ? '\n📎 '+localFiles.map(f=>f.name).join(', ') : '';
  const assistant={role:'assistant',content:'',pending:d.mode==='chat'?'Qwen обрабатывает запрос…':'Подготовка результата…'};
  if (agent) assistant.agent=agent;
  const stream={chatId:state.chat.id,chat:state.chat,messages:state.messages,controller:new AbortController(),agent}; state.stream=stream;
  const oldText=d.text; d.text=''; d.files=[]; state.messages.push({role:'user',content:text+note,attachments:attached},assistant);
  updateHeading(); $('messages').append(messageView(state.messages.at(-2)),messageView(assistant)); restoreComposer(); scrollBottom();
  let repaintTimer=0, accepted=false;
  function paint() {
    repaintTimer=0;
    if (state.chat.id!==stream.chatId) return;
    const pinned=nearBottom(), last=$('messages').lastElementChild;
    if (last) last.replaceWith(messageView(assistant));
    if (pinned) scrollBottom();
  }
  stream.repaint=paint;
  try {
    const res=await checked(agent ? '/api/agent/run' : '/api/send',mutation(payload,stream.controller.signal)); accepted=true;
    await readStream(res,e=>{
      if (agent) handleAgentEvent(agent,e);
      if (e.type==='token') assistant.content+=e.text || '';
      if (e.type==='sources') assistant.sources=e.items || [];
      if (e.type==='web_sources') assistant.web_sources=e.items || [];
      if (e.type==='project') { stream.chat.project=e.project || ''; if (state.chat.id===stream.chatId) updateControls(); }
      if (e.type==='media') assistant.media={kind:e.kind,url:e.url,name:e.name};
      if (e.type==='status') assistant.pending=e.text;
      if (!repaintTimer) repaintTimer=setTimeout(paint,70);
    });
  } catch(e) {
    if (e.name==='AbortError') assistant.error=agent ? 'Задача остановлена.' : 'Ответ остановлен.';
    else {
      assistant.error=e.message || 'Не удалось получить ответ.';
      if (agent && !accepted && e.message==='Подключите рабочую папку заново.') d.workspace=null;
      if (!accepted && !d.text && !d.files.length) { d.text=oldText; d.files=attached; }
    }
  } finally {
    clearTimeout(repaintTimer); delete assistant.pending;
    if (agent) { agent.active=false; agent.outcome=stream.stopping ? 'Задача остановлена' : assistant.error ? 'Задача прервана' : 'Задача завершена'; }
    paint(); state.stream=null;
    if (state.chat.id===stream.chatId) restoreComposer(); else updateControls();
    void refreshList().catch(report); void refreshStatus();
  }
}
async function addFiles(files) {
  const d=draft(), entries=files.map(file=>({file, record:{name:file.name,section:null,loading:true,controller:new AbortController()}}));
  for(const {record} of entries) d.files.push(record);
  renderFiles(); updateControls();
  for(const {file,record} of entries) {
    if (!record.controller.signal.aborted) {
      try {
        const res=await checked('/api/attachment?name='+encodeURIComponent(file.name),{method:'POST',headers:{'X-Qwen-Local':'1','Content-Type':'application/octet-stream'},signal:record.controller.signal,body:file});
        const data=await res.json(), attachment={id:data.id,name:data.name||file.name,sections:data.sections||[],info:data.info};
        Object.assign(record,attachment,{loading:false});
        if (videoName(file.name)) record.overview=attachment;
      } catch(e) {
        d.files=d.files.filter(f=>f!==record);
        if(e.name!=='AbortError') report(new Error(file.name+' — '+e.message));
      }
    }
    if (d===draft()) { renderFiles(); updateControls(); }
  }
}
async function addWebSource(url) {
  const owner=draft();
  const record={name:'Веб-источник',web:true,section:null,loading:true,controller:new AbortController()};
  owner.files.push(record);
  renderFiles(); updateControls();
  try {
    const response=await checked('/api/web-source',mutation({url},record.controller.signal));
    const data=await response.json();
    Object.assign(record,data,{loading:false});
  } catch(error) {
    owner.files=owner.files.filter(f=>f!==record);
    if (error.name!=='AbortError') report(error);
  } finally {
    if (owner===draft()) { renderFiles(); updateControls(); }
  }
}
let searchVersion=0, searchTimer=0;
function searchMessage(text) { $('searchResults').replaceChildren(el('p','muted',text)); }
async function doSearch() {
  const q=$('searchInput').value.trim(), seq=++searchVersion;
  clearTimeout(searchTimer);
  if (!q) {searchMessage('Поиск по перепискам Qwen, Codex и ChatGPT.');return;}
  searchMessage('Идёт поиск…');
  searchTimer=setTimeout(async()=>{
    try {
      const rows=await json('/api/search?q='+encodeURIComponent(q)); if (seq!==searchVersion) return;
      if (!rows.length) {searchMessage('Ничего не найдено. Попробуйте другую фразу.');return;}
      const frag=document.createDocumentFragment();
      for (const item of rows) {
        const btn=el('button','result'), head=el('span','result-title');
        head.append(el('span','source-tag',(sourceNames[item.source]||'Чат')+(item.pending ? ' · карточка' : '')),el('strong','',plainTitle(item)));
        btn.append(head,el('small','',item.text||'')); btn.onclick=()=>{ $('searchDialog').close(); openChat(item.chat_id,item.pending ? null : item).catch(report); }; frag.append(btn);
      }
      $('searchResults').replaceChildren(frag);
    } catch(e) { if(seq===searchVersion) searchMessage(e.message); }
  },180);
}
function openSearch() {
  if ($('memoryDialog').open) $('memoryDialog').close(); nav(false);
  if (!$('searchDialog').open) $('searchDialog').showModal(); $('searchInput').focus(); $('searchInput').select(); void doSearch();
}
function openMemory() {
  nav(false); if (!$('memoryDialog').open) $('memoryDialog').showModal(); renderStatus(); void refreshStatus();
  $('projectForm').hidden=Boolean(state.chat.pending);
  $('projectInput').value=state.chat.project || '';
  $('projectSave').disabled=Boolean(state.stream || state.loading || state.creating);
  json('/api/projects').then(data=>{
    $('projectNames').replaceChildren(...data.projects.map(name=>new Option(name,name)));
  }).catch(report);
}
$('projectButton').onclick=()=>{openMemory(); $('projectInput').focus();};
$('projectForm').onsubmit=async e=>{
  e.preventDefault();
  const chat=state.chat, project=$('projectInput').value.trim();
  if ($('projectSave').disabled || chat.pending || state.stream) return;
  $('projectSave').disabled=true;
  try {
    const saved=chat.id ? await post('/api/project',{chat_id:chat.id,project}) : {project};
    chat.project=saved.project || '';
    if (state.chat===chat) { $('projectInput').value=chat.project; updateControls(); $('memoryDialog').close(); }
  } catch(error) { report(error); }
  finally { $('projectSave').disabled=false; }
};
$('openNav').onclick=()=>nav(true); $('closeNav').onclick=$('scrim').onclick=()=>nav(false);
$('newChat').onclick=()=>createChat().catch(report);
$('forkChat').onclick=()=>createChat({title:plainTitle(state.chat),from_chat:state.chat.id}).catch(report);
for (const b of document.querySelectorAll('[data-source]')) b.onclick=()=>{state.source=b.dataset.source; showList();};
$('openSearch').onclick=$('memorySearch').onclick=openSearch; $('searchInput').oninput=doSearch;
$('modelButton').onclick=$('memoryButton').onclick=openMemory;
$('unload').onclick=async()=>{
  $('unload').disabled=true;
  try { await post('/api/unload',{}); await refreshStatus(); toast('Память модели освобождена'); }
  catch(e) {report(e); await refreshStatus();}
};
for(const b of document.querySelectorAll('[data-close]')) b.onclick=()=>$(b.dataset.close).close();
for(const dialog of document.querySelectorAll('dialog')) dialog.onclick=e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) dialog.close();}};
for(const b of document.querySelectorAll('[data-skill]')) b.onclick=()=>{ draft().role=b.dataset.skill; $('skill').value=draft().role; $('prompt').focus(); };
$('prompt').oninput=()=>{draft().text=$('prompt').value; sizePrompt(); updateControls();};
$('skill').onchange=()=>draft().role=$('skill').value;
$('mode').onchange=()=>{ const d=draft(); d.mode=$('mode').value; if(d.mode!=='chat') d.agent=false; $('prompt').placeholder=modeHints[d.mode]; updateControls(); };
$('agentToggle').onclick=()=>{ if($('agentToggle').disabled) return; draft().agent=!draft().agent; updateControls(); if(draft().agent && !draft().workspace) $('agentWorkspace').focus(); };
$('agentWorkspace').oninput=()=>{ draft().workspacePath=$('agentWorkspace').value; updateControls(); };
$('agentWorkspace').onkeydown=e=>{ if(e.key==='Enter'){e.preventDefault();void connectAgentWorkspace();} };
$('agentConnect').onclick=()=>void connectAgentWorkspace();
$('prompt').onkeydown=e=>{
  if (e.key==='Enter' && !e.shiftKey && !e.isComposing) {e.preventDefault(); if(!state.stream && !$('send').disabled) $('composer').requestSubmit();}
};
$('composer').onsubmit=e=>{e.preventDefault(); sendMessage().catch(report);};
$('attach').onclick=()=>$('filePicker').click();
$('readLink').onclick=()=>{
  $('webForm').reset();
  $('webDialog').showModal();
  $('webUrl').focus();
};
$('webForm').onsubmit=event=>{
  event.preventDefault();
  if ($('readLink').disabled || state.chat.source!=='qwen') return;
  const url=$('webUrl').value.trim();
  $('webDialog').close();
  $('prompt').focus();
  void addWebSource(url);
};
$('filePicker').onchange=()=>{const files=Array.from($('filePicker').files); $('filePicker').value=''; void addFiles(files);};
$('importChatGPT').onclick=()=>$('archivePicker').click();
$('archivePicker').onchange=async()=>{
  const files=Array.from($('archivePicker').files), button=$('importChatGPT'), caption=button.lastElementChild;
  $('archivePicker').value=''; if (!files.length) return;
  button.disabled=true; caption.textContent='Импорт истории…'; let chats=0,messages=0;
  try {
    for (const file of files) {
      const r=await checked('/api/import-chatgpt?name='+encodeURIComponent(file.name),{method:'POST',headers:{'X-Qwen-Local':'1','Content-Type':'application/octet-stream'},body:file});
      const result=await r.json(); chats+=Number(result.chats)||0; messages+=Number(result.messages)||0;
    }
    toast('Импорт завершён. '+countLabel(chats,['чат','чата','чатов'])+', '+countLabel(messages,['сообщение','сообщения','сообщений']));
  } catch(e){report(e);} finally {button.disabled=false; caption.textContent='Импорт экспорта ChatGPT'; void refreshList().catch(report); void refreshStatus();}
};
document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.code==='KeyK'){e.preventDefault();openSearch();}
  if(e.key==='Escape' && $('sidebar').classList.contains('open')) nav(false);
});
async function init() {
  renderConversation(); restoreComposer(); void refreshStatus();
  try {
    await refreshList(); const match=location.hash.match(/^#chat=(.+)$/);
    if (match) {const id=decodeURIComponent(match[1]); if(state.chats.some(c=>c.id===id)) await openChat(id); else setId(null);}
  } catch(e){report(e);}
  if (document.documentElement.clientWidth>760) $('prompt').focus();
  setInterval(()=>{ if(!document.hidden) void refreshStatus(); },15000);
  importNative().catch(error=>report(new Error('Импорт истории llama.cpp — '+error.message)));
}
function idbResult(request) {
  return new Promise((resolve,reject)=>{request.onsuccess=()=>resolve(request.result); request.onerror=()=>reject(request.error);});
}
function nativeBranch(chat,all) {
  const lookup=new Map(all.map(m=>[String(m.id),m])), seen=new Set(), branch=[];
  let current=lookup.get(String(chat.currNode));
  if (!current) current=all.toSorted((a,b)=>(b.timestamp||0)-(a.timestamp||0))[0];
  while(current && !seen.has(current.id)) {
    seen.add(current.id);
    if (['user','assistant'].includes(current.role) && !current.isSynthetic && typeof current.content==='string' && current.content.trim()) branch.push({role:current.role,content:current.content});
    current=lookup.get(String(current.parent));
  }
  return branch.reverse();
}
async function importNative() {
  if (!globalThis.indexedDB?.databases) return;
  const names=new Set((await indexedDB.databases()).map(x=>x.name)), seen=new Set();
  for (const name of ['LlamaUi','LlamacppWebui']) {
    if (!names.has(name)) continue;
    const req=indexedDB.open(name); req.onupgradeneeded=()=>req.transaction.abort();
    const db=await idbResult(req);
    try {
      if (!['conversations','messages'].every(s=>db.objectStoreNames.contains(s))) continue;
      const getStore=s=>db.transaction(s,'readonly').objectStore(s);
      const chats=await idbResult(getStore('conversations').getAll());
      for (const c of chats) {
        if (!c.id || seen.has(c.id)) continue;
        const messagesStore=getStore('messages');
        const rows=messagesStore.indexNames.contains('convId') ? await idbResult(messagesStore.index('convId').getAll(c.id)) : (await idbResult(messagesStore.getAll())).filter(m=>m.convId===c.id);
        const messages=nativeBranch(c,rows); if (!messages.length) continue;
        seen.add(c.id);
        const payload={id:String(c.id),title:c.name||'Чат llama.cpp',messages};
        const bytes=new TextEncoder().encode(JSON.stringify(payload));
        const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
        const key='QwenDesk.import.'+c.id; let prior;
        try {prior=localStorage.getItem(key);} catch {}
        if (prior!==hash) { await post('/api/native-import',payload); try { localStorage.setItem(key,hash); } catch {} }
      }
    } finally { db.close(); }
  }
  if (seen.size) { await refreshList(); await refreshStatus(); }
}
void init();
