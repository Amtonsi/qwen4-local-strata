# Установка на Windows x64

Проект проверялся на Windows с NVIDIA, 4 ГБ VRAM, 32 ГБ оперативной памяти и Python 3.14 x64. Размер видеопамяти сам по себе не гарантирует запуск. Эксперты модели занимают оперативную память. Подготовьте свободное место для модели, двух архивов и распакованного движка.

## Установщик из GitHub Releases

1. Откройте [последний выпуск](https://github.com/Amtonsi/qwen4-local-strata/releases/latest). Скачайте install.ps1, qwen4-local-strata-win-x64.zip и SHA256SUMS.txt в одну папку. Используйте Windows x64 и [Python 3.14 x64](https://www.python.org/downloads/windows/). Перед запуском сверьте хеш скрипта с суммой из выпуска.
2. В этой папке запустите PowerShell. В примере установка выполняется в профиль текущего пользователя без прав администратора.

```powershell
Get-FileHash .\install.ps1 -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
.\install.ps1 -FetchRuntime -StartAtLogin
Set-Location "$env:LOCALAPPDATA\Qwen4LocalStrata"
```

3. [Установщик](../tools/install.ps1) проверит SHA-256 архива и подготовит отдельное окружение Python. Флаг -FetchRuntime загружает проверенные архивы llama.cpp, -StartAtLogin добавляет сервер и виджет в автозагрузку. Оба флага необязательны. Без ZIP рядом со скриптом установщик запросит последнюю версию через GitHub API. Если Windows ограничивает исполнение скриптов, используйте разрешённый администратором способ запуска.
4. Скачайте [нужные веса](MODELS.md) и проверьте их из каталога установки. Для обычного запуска откройте scripts/start_strata.vbs и scripts/StrataOrb.exe. При первом старте модели потребуется время для загрузки. Если на компьютере уже есть сервер на порту 18080, сначала завершите работу с ним.

### Обновление установленной копии

Из каталога установки закройте виджет через меню трея, завершите активные запросы и остановите службу через файл-флаг. Дождитесь освобождения порта 18080. Если сервер запущен вручную через start-server.ps1, остановите его в том же окне клавишами Ctrl+C.

```powershell
New-Item -ItemType File -Path .\config\stop-service.local.flag -Force
```

После остановки выполните следующие команды. При нестандартной установке оставайтесь в её корневом каталоге.

```powershell
.\tools\install.ps1 -Update -InstallDir $PWD.Path
Remove-Item -LiteralPath .\config\stop-service.local.flag
.\scripts\start_strata.vbs
.\scripts\StrataOrb.exe
```

Обновление проверяет контрольную сумму ZIP и список установленных файлов. Изменённые локально файлы программы требуют ручного согласования. Пользовательские конфигурации сохраняются. Модели, переписки и журналы в пакет не входят. При замене файлов установщик выводит путь к предыдущим версиям. Установка зависимостей и загрузка движка выполняются отдельно от отката файлов приложения. Для Git-копии используйте git pull и пересборку виджета. Для ручного переноса исходного проекта используйте отдельную папку, не смешивайте её с управляемой установкой.

### Настройки и диагностика

- Служба пишет журнал в config/supervisor.log, вывод моста в config/bridge.log. Если запуск временно не нужен, оставьте config/stop-service.local.flag. Файл config/no-preload.local.flag отключает автозагрузку весов при старте, сохраняя возможность загрузить их по запросу.
- При запуске через VBS по умолчанию используется .venv/Scripts/pythonw.exe, затем pythonw.exe из PATH. Для готовой установки можно указать абсолютный путь к pythonw.exe одной строкой в config/python.local.txt.
- В [настройках путей](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/paths.py) поддержан файл config/paths.local.json. Ключи workspace, python, freefall_python, magnitude, pycharm, ffmpeg и ffprobe принимают абсолютные пути или пути относительно каталога установки. Ключ python задаёт интерпретатор локальных инструментов. Файл не публикуется.
- Обычная загрузка использует только один профиль. [Режимы нагрузки и особенности восстановления](RELEASE-1.0.md) описаны отдельно.

## Минимальная установка из исходников

1. Установите [Python](https://www.python.org/downloads/windows/), [Git](https://git-scm.com/downloads/win) и [драйвер видеокарты](https://www.nvidia.com/en-us/drivers/). Откройте PowerShell в каталоге для проектов.

```powershell
git clone https://github.com/Amtonsi/qwen4-local-strata.git
Set-Location qwen4-local-strata
python -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r requirements.txt
& $py qwen4-upgrade/fetch_cuda.py
```

2. [Загрузчик](../qwen4-upgrade/fetch_cuda.py) проверяет длину, SHA-256 и целостность архивов [b13468](https://github.com/ggml-org/llama.cpp/releases/tag/b13468). Проверьте наличие `qwen4-upgrade/staging/cuda-runtime/llama-server.exe`. Собственная сборка не требуется.
3. Скачайте [файлы профиля](MODELS.md), создайте указанные каталоги и соблюдайте имена из [конфигурации](../config/strata-models.json). Ниже показан запуск для Heretic. Для варианта с изображениями укажите `qwen4-standard`.

```powershell
& $py tools/verify-models.py qwen4-heretic
if ($LASTEXITCODE -ne 0) { throw 'Check GGUF files' }
.\tools\start-server.ps1 -Python $py
```

4. Откройте [чат](http://127.0.0.1:18080/), выберите установленную модель и загрузите её. Индикатор доступен по адресу [health](http://127.0.0.1:18080/health). Порт 18080 принадлежит общему серверу, 18082 — движку. Если сервер уже работает, используйте его. Для остановки собственного экземпляра нажмите Ctrl+C в его окне.

## Виджет и интеграции

Второе окно PowerShell откройте в корне проекта. Сборка [StrataOrb](../scripts/StrataOrb.cs) использует компилятор [.NET Framework](https://dotnet.microsoft.com/en-us/download/dotnet-framework) и ресурсы из [pets](../pets). Оставьте исполняемый файл в каталоге scripts.

```powershell
.\tools\build-widget.ps1
.\scripts\StrataOrb.exe
```

- Для инструментов IDE включите [MCP Server в PyCharm](https://www.jetbrains.com/help/pycharm/mcp-server.html). На стенде PyCharm 2025.3.1 использовал `http://127.0.0.1:64342/sse`. Сверьте порт и разрешения своей установки.
- Для [Freefall](https://github.com/walidboulanouar/freefall/releases) нужен обычный профиль с проектором. В [примере](../config/freefall.toml) используется относительная папка FreefallData. При необходимости установите свой путь. Включены пробный режим и подтверждения действий. Захват экрана возможен и в пробном режиме.
- Старые клиенты, службы и сценарии из [lab](../lab) местами привязаны к путям исходной установки, включая `F:\LocalAI`. Перед запуском проверьте пути. Некоторые скрипты скачивают файлы, переключают модель или останавливают процессы. Они не входят в минимальную установку.
- [Импорт навыков](../qwen4-upgrade/import_kimi_skills.py) и [импорт истории](../qwen4-upgrade/import_kimi_chats.py) необязательны. Без внешнего каталога Kimi сервер использует встроенные навыки. Личный список диалогов `kimi-titles.local.json` и каталог импорта исключены из Git. Держите рабочие данные в отдельной копии.
- Модель работает на локальной машине. Веб-поиск и сетевые интеграции могут передавать запросы внешним поставщикам. Проверяйте разрешения инструментов. Сервер рассчитан на доступ с этого компьютера.

## Проверки

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -B -X utf8 -m unittest discover -s qwen4-upgrade -p "test_*.py"
& $py -B -X utf8 -m unittest discover -s Qwen4DownloadWidget
```

В рабочей установке прошли 100 тестов. В репозитории дополнительно есть четыре проверки новой версии. На этом же ноутбуке в копии из 104 прошла 101, три пропущены из-за отсутствия весов и каталога Kimi. На облачной машине также пропускаются проверки отсутствующих приложений. У загрузчика прошли 11 проверок. Тесты дополняет проверка сборки виджета и открытия пяти маршрутов сервера. Проверены установка в отдельную папку на этом ноутбуке, повторная установка и запуск сервера в новом окружении Python. Облачный тест не загружает веса.

## Замер первого фрагмента

В отдельном окне при свободном сервере и выбранном Heretic выполните из корня проекта следующую команду.

```powershell
.\tools\bench.ps1 -Python (Resolve-Path .\.venv\Scripts\python.exe).Path -Model qwen4-heretic -Repeat 3 -OutputFile benchmark.local.json
```

[Сценарий](../lab/verification-1227/freefall-tuning/context/cold/compute/actual.py) проверяет выбранный профиль, при необходимости загружает его, ждёт охлаждения и делает пять запросов с отключённым кэшем. Он остановится при занятом сервере, неверном профиле, несоответствии контрольного ответа или превышении времени охлаждения. В JSON записываются длительность загрузки, задержка до первого текста, ожидание блокировки моста и время подготовки. Для уже загруженной модели load_s равен null. Для единичного запуска укажите -Repeat 1. Сравнивайте столбцы TTFT, prefill, cached и total с [протоколом](../measurements/compute.txt).

## Окно чата и управление виджетом

Команда `& $py qwen4-upgrade/strata_ui.py` открывает [приложение](../qwen4-upgrade/strata_ui.py) в [Chrome](https://www.google.com/chrome/) или [Edge](https://www.microsoft.com/edge). Оно подключается к запущенной службе либо запускает собственный сервер в том же окружении Python. Закрытие окна не останавливает общий сервер.

[Виджет на C#](../scripts/StrataOrb.cs) следит за курсором. Щелчок по сфере вызывает прыжок, двойной щелчок по заголовку переключает компактный режим. Окно можно перетаскивать. Enter отправляет сообщение, Shift+Enter вставляет перенос, Esc скрывает окно. Для отдельного значка запустите собранный StrataOrb.exe и закрепите его через контекстное меню панели задач. Ярлык с путями исходного компьютера в репозиторий не входит.

## Что проверено через MCP

На стенде [каталог инструментов](http://127.0.0.1:18080/mcp) показал 43 локальных инструмента, 21 инструмент PyCharm и 9 инструментов Freefall. Для другой версии набор может отличаться.

| Интеграция | Выполненная проверка |
| --- | --- |
| [PyCharm MCP](https://www.jetbrains.com/help/pycharm/mcp-server.html) | Через [адаптер](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/ide_tools.py) прочитаны модули проекта и текст strata_ui.py. Проверка get_file_problems вернула пустой список ошибок этого файла. [Сценарий проверки](../lab/verification-1227/freefall-tuning/verify_ide.py) требует настройки пути проекта. |
| [Freefall](https://github.com/walidboulanouar/freefall/releases) | Через stdio проверены tools/list и вызов freefall_tasks. [Проверка](../lab/verification-1227/freefall-tuning/check_freefall_stdio.py) и [пример настроек](../config/freefall.toml). При обработке снимка экрана сервер переключается на обычную Qwen с проектором и оставляет этот профиль активным. |

См. [обзор источников](SOURCES.md) и [время выполнения](PERFORMANCE.md).
