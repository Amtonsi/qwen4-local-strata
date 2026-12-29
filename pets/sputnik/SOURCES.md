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
