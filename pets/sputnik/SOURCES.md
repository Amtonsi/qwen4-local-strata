# Источники «Спутника»

## Исходный код и оформление

- Основа — [Desktop Pet Launcher 0.2.15](https://github.com/wangling-miao/Desktop-Pet-Launcher/tree/41cb252107bf76d810f460ea5284c984af53e309) автора wangling-miao. Сохранена [Apache License 2.0](LICENSE). В [патче](sputnik.patch) изменены [окно питомца](https://github.com/wangling-miao/Desktop-Pet-Launcher/blob/41cb252107bf76d810f460ea5284c984af53e309/src/components/PetWindow.tsx), [код Windows](https://github.com/wangling-miao/Desktop-Pet-Launcher/blob/41cb252107bf76d810f460ea5284c984af53e309/src-tauri/src/lib.rs), команды, хранение параметров и интерфейс. Собственные дополнения к лаунчеру в патче распространяются на условиях Apache-2.0.
- Открытый спрайт — [Orb, Sidekick](https://github.com/vgnshiyer/sidekick/tree/main/Sources/Sidekick/Resources/Pets/orb), Vignesh Iyer, [MIT](../orb-v1/LICENSE.txt). Для всех трёх снимков в этом каталоге использован именно он и вымышленные данные. В личной установке используется также [спрайт legeling](https://github.com/legeling) по мотивам [AI Orb Mascot](https://rive.app/marketplace/28088-53050-ai-orb-mascot/). Этот WebP и собранный с ним исполняемый файл не публикуются. Пять зверят нарисованы в SVG в исходном коде.
- Ориентир по поведению — [ChatGPT Dot](https://learn.chatgpt.com/docs/dots/getting-started) и [подключение компьютеров и приложений](https://learn.chatgpt.com/docs/dots/computers-and-apps). Сервисы OpenAI не входят в реализацию. Работа при выключенном компьютере, звонки по телефону, совместная работа в мессенджерах и автономный браузер сюда не входят.

## Использованные библиотеки

| Задача | Проект или документация |
|---|---|
| Окно, команды и каналы ответов | [Tauri](https://github.com/tauri-apps/tauri), [плагины](https://github.com/tauri-apps/plugins-workspace), [reqwest](https://github.com/seanmonstar/reqwest), [Rust](https://www.rust-lang.org/tools/install) |
| Панель и тестовая сборка | [React](https://github.com/facebook/react), [Lucide](https://github.com/lucide-icons/lucide), [Vite](https://github.com/vitejs/vite), [TypeScript](https://github.com/microsoft/TypeScript), [Node.js](https://nodejs.org/) |
| Чтение EML и ICS | [PostalMime 4.3.1](https://github.com/postalsys/postal-mime), [ICAL.js 2.2.1](https://github.com/kewisch/ical.js) |
| Аудио и русский язык | [Web Audio samples](https://github.com/GoogleChromeLabs/web-audio-samples), [Vosk API](https://github.com/alphacep/vosk-api), [дистрибутив Windows 0.3.45](https://pypi.org/project/vosk/0.3.45/#files), [каталог моделей](https://alphacephei.com/vosk/models), [small-ru-0.22](https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip) |
| Windows SAPI, окна и DPAPI | [pywin32](https://github.com/mhammond/pywin32), [автоматизация COM](https://github.com/mhammond/pywin32/blob/main/com/win32com/readme.html), [Python](https://www.python.org/downloads/windows/) |
| Авторизация Google | [google-auth-oauthlib](https://github.com/googleapis/google-auth-library-python-oauthlib), [Google Auth](https://github.com/googleapis/google-auth-library-python), [Requests](https://github.com/psf/requests), [OAuth Desktop](https://developers.google.com/identity/protocols/oauth2/native-app) |
| Доступ к данным | [Gmail API](https://developers.google.com/workspace/gmail/api/quickstart/python), [метаданные писем](https://developers.google.com/workspace/gmail/api/auth/scopes), [Calendar API](https://developers.google.com/workspace/calendar/api/quickstart/python), [чтение событий](https://developers.google.com/workspace/calendar/api/auth) |
| Подключение локальной модели | [Мост Magnitude в этом проекте](../../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/magnitude_bridge.py), [веса и контрольные суммы](../../docs/MODELS.md), [реестр Strata](../../docs/SOURCES.md) |
| Проверки | [Playwright](https://github.com/microsoft/playwright), [pywinauto](https://github.com/pywinauto/pywinauto) |

## Что проверял при выборе подхода

Для распознавания сравнил доступные варианты [whisper.cpp](https://github.com/ggml-org/whisper.cpp) и [Vosk](https://github.com/alphacep/vosk-api). Выбрал Vosk с маленькой русской моделью для работы на CPU без второй нагрузки на видеопамять Qwen. Сравнительные замеры качества двух движков не проводил.

Изучил [PowerToys](https://github.com/microsoft/PowerToys) и [Windows App SDK Samples](https://github.com/microsoft/WindowsAppSDK-Samples) как примеры интеграции с рабочим столом. Для почты рассматривал [node-imap](https://github.com/mscdex/node-imap), [Microsoft Graph](https://github.com/microsoftgraph/msgraph-sdk-python) и [примеры Graph](https://github.com/microsoftgraph/msgraph-training-python). Для фоновых задач рассматривал [RQ](https://github.com/rq/rq) и [GitHub Actions Runner](https://github.com/actions/runner). В этой версии используется очередь внутри приложения, без отдельного сервера, Redis и выполнения личных заданий в GitHub Actions.

## Автопилот

### Реализация и проверка

- [pywinauto 0.6.9](https://pypi.org/project/pywinauto/0.6.9/) и [исходный код](https://github.com/pywinauto/pywinauto) используются для управления через UI Automation. [Windows Calculator](https://github.com/microsoft/calculator) служит целью проверки кнопок и доступного текста результата.
- [pywin32](https://github.com/mhammond/pywin32) используется для проверки окон и доступа к COM. См. методы [Word Documents.Add](https://learn.microsoft.com/en-us/office/vba/api/word.documents.add), [Document.SaveAs2](https://learn.microsoft.com/en-us/office/vba/api/word.saveas2), [Excel Workbooks.Add](https://learn.microsoft.com/en-us/office/vba/api/excel.workbooks.add), [Workbook.SaveAs](https://learn.microsoft.com/en-us/office/vba/api/excel.workbook.saveas) и [Range.HasFormula](https://learn.microsoft.com/en-us/office/vba/api/excel.range.hasformula).
- Сетевой модуль написан на стандартной библиотеке Python. [http.client](https://docs.python.org/3/library/http.client.html), [ssl](https://docs.python.org/3/library/ssl.html), [ipaddress](https://docs.python.org/3/library/ipaddress.html) и [urllib.parse](https://docs.python.org/3/library/urllib.parse.html) используются для проверки адресов и получения страниц, [HTMLParser](https://docs.python.org/3/library/html.parser.html) и [ElementTree](https://docs.python.org/3/library/xml.etree.elementtree.html) для чтения текста и RSS.
- Поиск по теме использует [формат RSS Bing](https://www.bing.com/search?format=rss&q=Python), [MediaWiki Search](https://www.mediawiki.org/wiki/API:Search) и [GitHub Search repositories](https://docs.github.com/en/rest/search/search#search-repositories). Пример работы с RSS есть в [web_tools.py проекта Strata](../../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/web_tools.py). Ранжирование фрагментов и ограничение обхода реализованы в research.py внутри патча.
- Для локальной проверки использованы [документация asyncio](https://docs.python.org/3/library/asyncio.html), [Python.org](https://www.python.org/) и [статья о Байкале](https://ru.wikipedia.org/wiki/Байкал). В каждом новом отчёте приводятся именно адреса его источников.
- Тесты используют [Node test runner](https://nodejs.org/api/test.html), [Playwright](https://github.com/microsoft/playwright) и [Edge](https://playwright.dev/docs/browsers#google-chrome--microsoft-edge). Для [проверки на Windows](../../.github/workflows/windows.yml) применяются [checkout](https://github.com/actions/checkout), [setup-python](https://github.com/actions/setup-python) и [setup-node](https://github.com/actions/setup-node).

### Изученные подходы

Рассматривал [Microsoft UFO](https://github.com/microsoft/UFO), [Python UIAutomation for Windows](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows) и [PowerToys](https://github.com/microsoft/PowerToys) для управления рабочим столом. Выбрал небольшой набор проверяемых действий с идентификацией окна. Он не требует второй визуальной модели.

Для исследования смотрел [GPT Researcher](https://github.com/assafelovic/gpt-researcher), [browser-use](https://github.com/browser-use/browser-use), [Playwright Python](https://github.com/microsoft/playwright-python), [Trafilatura](https://github.com/adbar/trafilatura), [lxml](https://github.com/lxml/lxml), [Requests](https://github.com/psf/requests), [DDGS](https://github.com/deedy5/ddgs), [SearXNG](https://github.com/searxng/searxng) и [Sentence Transformers](https://github.com/huggingface/sentence-transformers). Для этой версии достаточно ограниченного обхода ссылок, отбора абзацев по словам запроса и сводки в существующей Qwen. Дополнительный поисковый сервер, отдельные модели эмбеддингов и профиль браузера пользователя не требуются. Код перечисленных здесь альтернатив в патч не копировался.
