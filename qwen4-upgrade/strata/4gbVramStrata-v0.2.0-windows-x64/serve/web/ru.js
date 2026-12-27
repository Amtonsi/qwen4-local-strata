/* Russian UI for Qwen 4 — Strata. Applied to static and dynamically rendered text. */
(() => {
  "use strict";
  const T = {
    "Chat": "Чат", "Monitor": "Монитор", "Settings": "Настройки", "Connecting": "Подключение",
    "Unload": "Выгрузить", "Sleep": "Сон", "Wake": "Разбудить", "Classic UI": "Классический интерфейс",
    "API key": "Ключ API", "Connect": "Подключить", "Required by this server": "Требуется ключ сервера",
    "New chat": "Новый чат", "New": "Создать", "Rename": "Переименовать", "Delete": "Удалить",
    "Rename conversation": "Переименовать разговор", "Name": "Название", "Conversation name": "Название разговора",
    "Cancel": "Отмена", "Save": "Сохранить", "Close": "Закрыть", "Conversation": "Разговор",
    "Temperature": "Температура", "Top p": "Top p", "Top k": "Top k", "Min p": "Min p",
    "Max tokens (0: context)": "Максимум токенов (0: контекст)", "Thinking budget": "Бюджет рассуждений",
    "Repeat penalty": "Штраф повторов", "Seed": "Зерно", "JSON schema": "JSON-схема",
    "System prompt": "Системная инструкция", "Optional instructions sent first in every request": "Дополнительная инструкция в начале каждого запроса",
    "Ask anything. Enter sends, Shift+Enter adds a line.": "Напишите вопрос. Enter — отправить, Shift+Enter — новая строка.",
    "model default": "по умолчанию", "default": "по умолчанию", "random": "случайно", "0: context": "0: контекст",
    "Send": "Отправить", "Stop": "Остановить", "Regenerate": "Повторить", "Edit": "Изменить", "Copy": "Копировать",
    "Clear": "Очистить", "Attach": "Прикрепить", "Tools": "Инструменты", "Web search": "Поиск в интернете",
    "Decode": "Генерация", "Prefill": "Чтение", "Experts": "Эксперты", "Details": "Подробности",
    "All": "Все", "Warnings": "Предупреждения", "Jump to latest": "К последним", "Requests": "Запросы",
    "Pricing and totals": "Стоимость и итоги", "Workspace": "Рабочая область", "Log level": "Уровень журнала",
    "server health unavailable": "состояние сервера недоступно", "MCP unavailable": "MCP недоступен",
    "no model": "модель не выбрана", "not loaded": "не загружена", "vision": "зрение", "no vision": "без зрения",
    "This run config exposes no editable keys.": "В этой конфигурации нет изменяемых параметров.",
    "This conversation is too large for local storage; it is kept for this tab only.": "Разговор слишком велик для локального хранилища; он сохранён только в этой вкладке.",
    "Copy failed: the browser blocked clipboard access on this page.": "Не удалось скопировать: браузер запретил доступ к буферу обмена.",
    "GPU sleep requested; runtime status refreshed.": "Переход GPU в сон запрошен; состояние обновлено.",
    "GPU wake requested; runtime status refreshed.": "Пробуждение GPU запрошено; состояние обновлено.",
    "No GPU readings.": "Нет показаний GPU.", "None yet": "Пока нет данных", "Recent": "Недавние",
    "Read time": "Время чтения", "Drafting": "Черновики", "accepted": "принято", "Avg window": "Среднее окно",
    "Drafts": "Черновики", "Tokens / step": "Токенов / шаг", "Rejected": "Отклонено", "Lookups": "Обращения",
    "From RAM": "Из ОЗУ", "Over PCIe": "Через PCIe", "Peer card": "Другая GPU", "Output tok": "Токенов",
    "Context": "Контекст", "Accept": "Принятие", "Last 60 s": "Последние 60 с", "Slot": "Слот",
    "Uptime": "Время работы", "RAM bandwidth": "Пропускная способность ОЗУ", "Experts in VRAM": "Экспертов в VRAM",
    "Best since the server started": "Лучший результат с запуска сервера", "Prefix cache hit": "Попадание в кэш префикса",
    "No model": "Нет модели", "Load failed": "Ошибка загрузки", "Loading": "Загрузка", "Waking up": "Пробуждение",
    "offline": "нет соединения", "idle": "готово", "error": "ошибка", "generating": "генерация",
    "reading": "чтение", "queued": "в очереди", "asleep": "сон", "online": "онлайн",
    "Reasoning effort": "Глубина рассуждения", "Sampling & system": "Параметры и инструкции",
    "Overrides active": "Переопределено", "Structured output": "Структурированный ответ",
    "Off": "Выключено", "JSON object": "Объект JSON", "Auto-collapse thinking": "Сворачивать рассуждения",
    "Reset defaults": "Сбросить настройки", "Defaults restored": "Настройки сброшены",
    "Thinking: On (auto)": "Рассуждения: авто", "Thinking: Off": "Рассуждения: выключено",
    "Web Search": "Поиск в интернете", "MCP Tools (0)": "MCP-инструменты (0)",
    "Answer now": "Ответить сейчас", "Wait for the answer or press Stop.": "Дождитесь ответа или нажмите «Остановить».",
    "Message": "Сообщение", "Chat controls": "Управление чатом", "Full access": "Полный доступ",
    "PC access": "Доступ к ПК", "Allow": "Разрешить", "Deny": "Отклонить", "Approve": "Подтвердить"
  };
  function translated(value) {
    const trimmed = value.trim();
    if (!trimmed) return value;
    const direct = T[trimmed];
    const result = direct || trimmed
      .replace(/^New chat$/i, "Новый чат")
      .replace(/^Show all$/i, "Показать все")
      .replace(/^Hide all$/i, "Скрыть все")
      .replace(/^Apply$/i, "Применить")
      .replace(/^Reset$/i, "Сбросить")
      .replace(/^Download$/i, "Скачать")
      .replace(/^Upload$/i, "Загрузить")
      .replace(/^Remove$/i, "Убрать")
      .replace(/^Yes$/i, "Да")
      .replace(/^No$/i, "Нет")
      .replace(/^Enabled$/i, "Включено")
      .replace(/^Disabled$/i, "Выключено");
    const start = value.indexOf(trimmed);
    return value.slice(0, start) + result + value.slice(start + trimmed.length);
  }
  function translate(root) {
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      const value = translated(node.nodeValue);
      if (node.nodeValue !== value) node.nodeValue = value;
    }
    const elements = root.nodeType === 1 ? [root, ...root.querySelectorAll("*")] : [];
    for (const el of elements) {
      for (const name of ["title", "placeholder", "aria-label", "alt"]) {
        const value = el.getAttribute && el.getAttribute(name);
        if (value) {
          const next = translated(value);
          if (next !== value) el.setAttribute(name, next);
        }
      }
    }
  }
  document.documentElement.lang = "ru";
  document.title = "Qwen 4 — Strata";
  translate(document.body);
  let scheduled = false;
  new MutationObserver(() => {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => { scheduled = false; translate(document.body); });
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
})();
