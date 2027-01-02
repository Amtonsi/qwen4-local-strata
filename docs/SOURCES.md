# Откуда взяты компоненты и идеи

[Обзор проекта](../README.md) · [Авторство и лицензии](../NOTICE.md) · [Файлы моделей и SHA-256](MODELS.md) · [Мои результаты](PERFORMANCE.md)

[Источники «Спутника»](../pets/sputnik/SOURCES.md) охватывают лаунчер, голос, управление окнами, [автопилот, исследование сайтов и Office](../pets/sputnik/SOURCES.md#автопилот), почту, календарь, лицензии и проверки.

## Что вошло в дерево исходников

| Компонент в проекте | Первоисточник и способ использования |
| --- | --- |
| [Сервер и веб-клиент](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve) | [RandoTeam/4gbVramStrata v0.2.0](https://github.com/RandoTeam/4gbVramStrata/releases/tag/v0.2.0), [архив Windows x64](https://github.com/RandoTeam/4gbVramStrata/releases/download/v0.2.0/4gbVramStrata-v0.2.0-windows-x64.zip). Взята часть дистрибутива, изменены сервер и интерфейс. Предыдущие проекты по [лицензии](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/../LICENSE) — [Strata](https://github.com/Niko1221/Strata) и [PolyStrata](https://github.com/VecSzn/PolyStrata). |
| [Виджет](../scripts/StrataOrb.cs) | Локальная реализация на Windows Forms. [Изображение и pet.json](../pets/orb-v1) побайтово совпали с [Orb из Sidekick](https://github.com/vgnshiyer/sidekick/tree/main/Sources/Sidekick/Resources/Pets/orb). [Условия MIT](https://github.com/vgnshiyer/sidekick/blob/main/LICENSE). |
| [Шрифт виджета](../pets/orb-v1/fonts) | [Manrope в Google Fonts](https://github.com/google/fonts/tree/main/ofl/manrope), [OFL](../pets/orb-v1/fonts/OFL.txt) |
| [Шрифты страницы](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/web/fonts) | Из архива Strata, авторские проекты [Outfit](https://github.com/Outfitio/Outfit-Fonts) и [Geist](https://github.com/vercel/geist-font), [OFL](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/web/fonts/OFL.txt) |

Контрольная сумма исходного архива Strata по [загрузчику](../lab/fetch_strata.py) — `b6d1ecb1efe8ca3681ee8d2225dd5468ff863539fb461a1021614e40d7a294cc`.

[QwenLocal](../QwenLocal), [QwenHarness](../QwenHarness), [загрузчик с виджетом](../Qwen4DownloadWidget), [связка клиентов](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/shared_runtime.py), [эксперименты](../lab) и [протоколы](../measurements) взяты из локального проекта Amtonsi. В работе участвовали [Kimi](https://www.kimi.com/) и [Codex](https://openai.com/codex/). Личные записи сессий, импортированные каталоги и рабочие данные остаются на компьютере.

## Что скачивается отдельно

| Назначение | Точные источники |
| --- | --- |
| Базовая модель | [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) |
| Два выбранных профиля | [ISTA-DASLab GSQ-RCO](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/tree/5ad37d0645bfce69cab202c1077fad1243e25bed), [yanauto Heretic](https://huggingface.co/yanauto/Qwen4-35B-A3B-Heretic/tree/dbf507377795c4c67242b4b1b5aa64e34f2c9688). [Прямые ссылки на каждую часть и проектор](MODELS.md). |
| Описание методов квантования | [GSQ](https://github.com/IST-DASLab/GSQ), [RCO](https://github.com/IST-DASLab/RCO), [оценка GSQ-RCO](https://github.com/IST-DASLab/GSQ-RCO-eval) |
| Запуск на NVIDIA | [llama.cpp b13468](https://github.com/ggml-org/llama.cpp/releases/tag/b13468), [сервер CUDA 12.4](https://github.com/ggml-org/llama.cpp/releases/download/b13468/llama-b13468-bin-win-cuda-12.4-x64.zip), [библиотеки CUDA](https://github.com/ggml-org/llama.cpp/releases/download/b13468/cudart-llama-bin-win-cuda-12.4-x64.zip). Размеры и SHA-256 хранятся в [fetch_cuda.py](../qwen4-upgrade/fetch_cuda.py). |
| Среда Windows | [Python x64](https://www.python.org/downloads/windows/), [.NET Framework](https://dotnet.microsoft.com/en-us/download/dotnet-framework), [Windows Forms](https://learn.microsoft.com/dotnet/desktop/winforms/) |

### Варианты из истории экспериментов

- GSQ-RCO Q2_K_XL и Heretic IQ2_XS из тех же двух репозиториев, [OpenUncensored Q4_K_M](https://huggingface.co/OpenUncensored/Qwen4-35B-A3B-Uncensored-GGUF/tree/81a0b3d826fcfb27cdc3a04ee91df94218a451d7). [Результаты сравнения](PERFORMANCE.md).
- [Отдельный MTP](https://huggingface.co/OpenUncensored/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf) и [DFlash2](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/dflash2/Qwen4-35B-A3B-Dflash2-Q8_0.gguf) фигурируют в загрузчиках. Текущий профиль использует встроенный MTP.
- Другие ветви [лабораторных скриптов](../lab) ссылаются на [Vulkan b13468](https://github.com/ggml-org/llama.cpp/releases/download/b13468/llama-b13468-bin-win-vulkan-x64.zip), [CUDA Toolkit 12.9.1](https://developer.nvidia.com/cuda-12-9-1-download-archive) и [Visual C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/). Для запуска готовой CUDA-сборки они не нужны.

## Что читал при настройке

Эти материалы объясняют подходы. Параметры подбирались на стенде, цифры получены локально. Ссылки на main и master указывают на развивающиеся версии проектов.

| Задача | Материалы | Где смотреть реализацию |
| --- | --- | --- |
| Размещение экспертов MoE | [Документация](https://github.com/ggml-org/llama.cpp/blob/master/docs/moe-cache.md), [реализация](https://github.com/ggml-org/llama.cpp/blob/master/src/llama-moe-cache.cpp), [настройка](https://github.com/ggml-org/llama.cpp/blob/master/scripts/moe-cache-tune.py), [пакет Qwen4](https://github.com/ggml-org/llama.cpp/discussions/33910) | [Профиль запуска](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/shared_runtime.py) |
| Генерация и MTP | [Режимы запуска](https://github.com/ggml-org/llama.cpp/blob/master/tools/completion/README.md), [обсуждение](https://github.com/ggml-org/llama.cpp/discussions/35294), [ngram-mod](https://github.com/ggml-org/llama.cpp/issues/33299), [изменения в llama.cpp](https://github.com/ggml-org/llama.cpp/pull/33626) | [Тесты генерации](../lab/verification-1227/freefall-tuning/tokens) |
| Префиксы и контрольные точки | [API llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [server-context.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/server-context.cpp), [повторное использование префиксов в vLLM](https://github.com/vllm-project/vllm/blob/main/docs/features/automatic_prefix_caching.md) | [Предварительная обработка](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_prefill.py) |
| Фоновое сжатие | [Cercano](https://github.com/cercano-ai/Cercano/blob/main/docs/agent/features/context-management.md), [фоновые задачи Open WebUI](https://github.com/open-webui/docs/blob/d373cb0111024f7e232dbd8f9ec48781c58a8c64/docs/features/administration/task-models.mdx) | [Фоновая обработка](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_background.py) |
| Выбор фрагментов из истории | [BM25](https://github.com/dorianbrown/rank_bm25), [обработка соседних фрагментов в LlamaIndex](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/postprocessor/node.py) | [Локальный индекс](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_search.py) |

## Необязательные программы и сервисы

- Управление средой разработки через [протокол MCP](https://modelcontextprotocol.io/) и [MCP-сервер PyCharm](https://www.jetbrains.com/help/pycharm/mcp-server.html). Работа с браузером через [Chrome](https://www.google.com/chrome/) и [DevTools Protocol](https://chromedevtools.github.io/devtools-protocol/).
- Адаптеры [Freefall](../scripts/freefall_service.py) и [Magnitude](../scripts/magnitude_service.py) работают с отдельными приложениями [Freefall](https://github.com/walidboulanouar/freefall/releases) и [Magnitude](https://magnitude.dev/).
- Для импорта используются локальные данные [ChatGPT](https://chatgpt.com/) или [Kimi](https://www.kimi.com/). Импорт выполняется отдельно.
- Поиск и новости — [Brave Search API](https://brave.com/search/api/), [Tavily](https://docs.tavily.com/), [DuckDuckGo HTML](https://html.duckduckgo.com/html/), [Lite](https://lite.duckduckgo.com/lite/), [Bing](https://www.bing.com/) и [Google Новости](https://news.google.com/).
- Погода и геокодирование — [Open-Meteo](https://open-meteo.com/en/docs) и [Geocoding API](https://open-meteo.com/en/docs/geocoding-api). Обработка медиа — [FFmpeg](https://ffmpeg.org/).

## Зависимости Python

Имена соответствуют [requirements.txt](../requirements.txt). Ссылки ведут на карточки пакетов PyPI с указанием авторов, лицензий и исходников.

- Сервер и рабочий стол — [pywin32](https://pypi.org/project/pywin32/), [Pillow](https://pypi.org/project/Pillow/), [jinja2](https://pypi.org/project/jinja2/), [jsonschema](https://pypi.org/project/jsonschema/), [referencing](https://pypi.org/project/referencing/), [psutil](https://pypi.org/project/psutil/), [defusedxml](https://pypi.org/project/defusedxml/), [lxml](https://pypi.org/project/lxml/).
- Документы и медиа — [python-docx](https://pypi.org/project/python-docx/), [openpyxl](https://pypi.org/project/openpyxl/), [xlrd](https://pypi.org/project/xlrd/), [pypdf](https://pypi.org/project/pypdf/), [PyMuPDF](https://pypi.org/project/PyMuPDF/), [reportlab](https://pypi.org/project/reportlab/), [matplotlib](https://pypi.org/project/matplotlib/), [imageio-ffmpeg](https://pypi.org/project/imageio-ffmpeg/).

## Версия 1.0 — монитор, восстановление, установка и проверки

[Изменения и результаты](RELEASE-1.0.md) основаны на испытаниях Amtonsi. Таблица разделяет материалы авторов инструментов и код, написанный в этом проекте. Пороговые значения GPU и правила поиска выбраны по локальным экспериментам.

| Компонент | Документация и внешние средства | Реализация или журнал |
| --- | --- | --- |
| Сбор показаний GPU | [NVIDIA System Management Interface](https://docs.nvidia.com/deploy/nvidia-smi/index.html), [Python subprocess](https://docs.python.org/3/library/subprocess.html) | [gpu_monitor.py](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/gpu_monitor.py), [фоновые пакеты](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_prefill.py) |
| Восстановление и один экземпляр | [Блокировка файла через msvcrt](https://docs.python.org/3/library/msvcrt.html), [потоки Python](https://docs.python.org/3/library/threading.html), [Mutex в .NET](https://learn.microsoft.com/en-us/dotnet/api/system.threading.mutex) | [Служба](../scripts/supervise.py), [виджет](../scripts/StrataOrb.cs), [снимок окна на стенде](widget.png) |
| Работа с историей | [Индекс BM25](https://github.com/dorianbrown/rank_bm25), [шаблоны Python re](https://docs.python.org/3/library/re.html). Правила исправлений написаны для этого проекта | [Поиск](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_search.py), [подготовка QwenLocal](../QwenLocal/desk/context_builder.py), [передача сеанса](../QwenLocal/desk/inference.py), [тесты](../qwen4-upgrade/test_context_search.py) |
| Измерение времени | [Статистика Python](https://docs.python.org/3/library/statistics.html), [perf_counter](https://docs.python.org/3/library/time.html#time.perf_counter), [llama-server](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md) | [Сценарий](../tools/bench.ps1), [расчёт медианы и P95](../lab/verification-1227/freefall-tuning/context/cold/compute/actual.py), [15 ответов](../measurements/heretic-15.json), [сравнение индекса](../measurements/index.txt) |
| Автоматические тесты | [Руководство GitHub Actions для Python](https://docs.github.com/en/actions/tutorials/build-and-test-code/python), [облачные среды GitHub](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), [checkout](https://github.com/actions/checkout/tree/d23441a48e516b6c34aea4fa41551a30e30af803) и [setup-python](https://github.com/actions/setup-python/tree/ece7cb06caefa5fff74198d8649806c4678c61a1) закреплены на конкретных коммитах | [Windows workflow](../.github/workflows/windows.yml), [проверка API](../tools/smoke.py), [журнал запусков](https://github.com/Amtonsi/qwen4-local-strata/actions/workflows/windows.yml) |
| Сборка для Windows | [git archive](https://git-scm.com/docs/git-archive), [добавление файлов в ZIP через .NET](https://learn.microsoft.com/en-us/dotnet/api/system.io.compression.zipfileextensions.createentryfromfile), [контрольная сумма Get-FileHash](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/get-filehash) | [Сборка ZIP](../tools/package.ps1), [компиляция C#](../tools/build-widget.ps1) |
| Установка и обновления | [GitHub Releases API](https://docs.github.com/en/rest/releases/releases), [файлы выпуска](https://docs.github.com/en/rest/releases/assets), [Expand-Archive](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.archive/expand-archive), [venv](https://docs.python.org/3/library/venv.html), [pip install](https://pip.pypa.io/en/stable/cli/pip_install/) | [Установщик](../tools/install.ps1), [выпуски проекта](https://github.com/Amtonsi/qwen4-local-strata/releases) |

## Версия 1.1 — первый текст в длинном чате

Все изменения и результаты на 4 ГБ получены в этом проекте. Указанные ниже обсуждения послужили исходными гипотезами. Замеры других авторов к этому ноутбуку не относятся.

| Что проверял | Материал | Что применил |
| --- | --- | --- |
| Размещение экспертов и обмен по PCIe | [Опыт запуска Qwen4 на 8 ГБ, #35718](https://github.com/ggml-org/llama.cpp/discussions/35718), [обсуждение пропускной способности PCIe, #34502](https://github.com/ggml-org/llama.cpp/discussions/34502), [схема MoE Cache](https://github.com/ggml-org/llama.cpp/blob/b13468/docs/moe-cache.md) | [Сравнение профилей](../tools/bench-engine.py), [показания](../measurements/engine-profiles.json). Значение 39 выбрано для конкретного файла весов |
| Настройки сервера и CUDA | [Сборка b13468](https://github.com/ggml-org/llama.cpp/releases/tag/b13468), [llama-server, параметры и API](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [порог GGML_OP_OFFLOAD_MIN_BATCH](https://github.com/ggml-org/llama.cpp/blob/b13468/ggml/src/ggml-cuda/ggml-cuda.cu#L215-L218) | [Запуск процесса, проверка памяти, возврат к прежнему профилю](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/shared_runtime.py). Изменение порога CUDA осталось в тестах |
| Число активных экспертов | [Обсуждение override-kv, #19528](https://github.com/ggml-org/llama.cpp/issues/19528) | [Проверка качества](../tools/check_quality.py) на [заданиях проекта](../lab/verification-1227/bench.py). Снижение числа экспертов исключено из рабочего сервера |
| Размер входа | [Microsoft LLMLingua](https://github.com/microsoft/LLMLingua) как пример сжатия промпта, [BM25](https://github.com/dorianbrown/rank_bm25) | Свои [правила выбора цитат](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_search.py) и [пропуск лишней сводки](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_window.py). Дополнительной модели и зависимости LLMLingua нет |
| Воспроизводимость | [Qwen4 llama bench](https://github.com/ibockowsky/qwen4-llama-bench), [потоковые события сервера](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [метод измерения времени в Python](https://docs.python.org/3/library/time.html#time.perf_counter) | [Сценарий на длинных историях](../tools/bench-long.py), [методика, данные и ограничения](TTFT.md) |
| Состояние между запросами | [Кэш в ОЗУ, PR #16391](https://github.com/ggml-org/llama.cpp/pull/16391), [планировщик](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-slot-sched.cpp#L1025-L1064), [копирование состояния](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L2088-L2118), [типы задач](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-task.h#L355-L357) | [Измерения по этапам](TTFT.md), [контроль активного слота](../tools/bench-long.py) |

## Версия 1.2 — длительность каждого из 15 ответов

Проверял холодный кэш запроса на загруженной Heretic. [Методика, результаты и ограничения](COLD-15.md) и [строгий сценарий](../tools/bench-long.py) опубликованы вместе с исходными значениями. Изученные обсуждения и реализации перечислены ниже. Веса и исполняемые файлы llama.cpp остались прежними.

| Вопрос | Источники на GitHub | Как использовал |
| --- | --- | --- |
| Сколько времени занимает передача экспертов на видеокарту | [Ожидание копирования из ОЗУ, #25859](https://github.com/ggml-org/llama.cpp/issues/25859), [параллельное копирование, #33408](https://github.com/ggml-org/llama.cpp/discussions/33408), [вариант с предвыборкой](https://github.com/pin24/llama.cpp_MoE_cache), [реализация b13468](https://github.com/ggml-org/llama.cpp/blob/b13468/src/llama-moe-cache.cpp#L2284-L2300) | Сравнил размещение 38 и 39 блоков с экспертами в ОЗУ. Сторонние исполняемые файлы не устанавливал |
| Уменьшение входа без второй модели | [LLMLingua](https://github.com/microsoft/LLMLingua), [ContextPress](https://github.com/Arkay92/ContextPress), [fast-pruner](https://github.com/saurabhdorle/fast-pruner) | Общий принцип отбора фактов по запросу. [Свой разбор русских записей](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_search.py) оставляет старые значения и правки в порядке появления |
| Точный размер промпта | [Описание input_tokens](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [маршруты](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server.cpp#L235-L239), [обработчик](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L7554-L7593) | [Один локальный вызов](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_window.py) для простого текста. Сохранён прежний способ подсчёта для несовместимых версий |
| Формат вывода | [GBNF](https://github.com/ggml-org/llama.cpp/blob/b13468/grammars/README.md), [параметры генерации](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [версия движка](https://github.com/ggml-org/llama.cpp/releases/tag/b13468) | Для явного требования вывести числовой идентификатор разрешил произвольную последовательность цифр. [Проверки](../qwen4-upgrade/test_cold_latency.py) охватывают пользовательскую схему, конфликтующие значения и неподходящий формат |
| Служебный заголовок | [Модель и ревизия файла GGUF](MODELS.md), [структура метаданных](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md), [шаблоны и параметры llama-server](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md) | [Временный шаблон](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/lookup_template.py) строится из локальной копии с проверкой SHA-256 только при запуске. В репозиторий не включены веса или текст шаблона модели |
| Первый запрос CUDA | [Наблюдения на Windows в Ollama #17380](https://github.com/ollama/ollama/issues/17380), [llama.cpp #29513](https://github.com/ggml-org/llama.cpp/issues/29513), [NVIDIA CUDA Module Loading](https://docs.nvidia.com/cuda/cuda-programming-guide/05-appendices/environment-variables.html) | Проверил CUDA_MODULE_LOADING=EAGER в дочернем процессе. Первый ответ замедлился до 2,7895 с, настройку убрал |
| Подготовка движка при явной загрузке | [Обсуждение Qwen4 на малых GPU, #35718](https://github.com/ggml-org/llama.cpp/discussions/35718), [параметры запуска и очистка слота](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [реализация очистки](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L3602-L3627) | [Инициализация и проверка числа удалённых токенов](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/shared_runtime.py). Текст пробы не связан с тестовыми запросами, ответ отбрасывается |

## Версия 1.3 — время полного ответа

[Протокол, результаты и ограничения](COMPLETE.md) · [Строгий тест](../tools/bench-long.py) · [Дополнительные вопросы](../tools/check-fields.py)

| Задача | Источники | Применение |
| --- | --- | --- |
| Генерация черновика по текущему входу | [Prompt Lookup Decoding](https://github.com/apoorvumang/prompt-lookup-decoding), [виды speculative decoding в llama.cpp](https://github.com/ggml-org/llama.cpp/blob/b13468/docs/speculative.md), [реализация ngram-simple](https://github.com/ggml-org/llama.cpp/blob/b13468/common/ngram-map.cpp#L49-L112) | Сравнил поиск по трём и шести токенам. Включил проверку фрагментов длиной до шести токенов. Qwen проверяет предложения в текущем запросе |
| Сочетание с MTP | [Порядок проверок](https://github.com/ggml-org/llama.cpp/blob/b13468/common/speculative.cpp#L3401-L3416), [список режимов](https://github.com/ggml-org/llama.cpp/blob/b13468/common/arg.cpp#L4439-L4447), [обработка параметров](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-task.cpp) | [Запуск сервера](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/shared_runtime.py) с ngram-simple и штатным draft-mtp. Бинарные файлы b13468 и веса оставил прежними |
| Проверка по исходной записи | [LangExtract](https://github.com/google/langextract), [Guidance](https://github.com/guidance-ai/guidance), [Outlines](https://github.com/dottxt-ai/outlines) | Изучил привязку к источнику и ограничения формата. Написал [собственный локальный обработчик](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/field_completion.py). Новых зависимостей и облачных запросов нет |
| Формат и завершение ответа | [GBNF](https://github.com/ggml-org/llama.cpp/blob/b13468/grammars/README.md), [совместимые маршруты и метрики llama-server](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md) | Нативный запрос к /v1/completions, проверка остановки и полного текста, преобразование в ответ чата. [Тесты потока и защиты от усечения](../qwen4-upgrade/test_complete.py) |
| Потоки при обработке коротких входов | [Настройка потоков](https://github.com/ggml-org/llama.cpp/blob/master/tools/completion/README.md), [советы разработчиков](https://github.com/ggml-org/llama.cpp/blob/master/docs/development/token_generation_performance_tips.md), [обсуждение #6322](https://github.com/ggml-org/llama.cpp/discussions/6322), [разбор #11247](https://github.com/ggml-org/llama.cpp/issues/11247) | На шестиядерном процессоре сравнил 10 и 6 потоков для пакетной обработки. Число потоков генерации оставил равным 6 |
| Сжатие во время одного ответа | [Алгоритм сжатия контекста в pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/compaction.md), [обсуждение в pi](https://github.com/earendil-works/pi/issues/92), [параметры prefill-assistant и reasoning-format](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [обработка чата llama-server](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-common.cpp) | Сохранение недавнего текста и краткого состояния. [Собственная реализация](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/rolling.py) использует локальный отбор цитат и продолжает незавершённое сообщение ассистента. [Как проверить](ROLLING.md) |

## Версия 1.4 — заполнение окна во время рассуждения

[Проверка на реальной Qwen](WINDOW-8192.md) · [Сценарий](../tools/check-window8192.py) · [Результаты](../measurements/window8192.json)

| Что проверил | Ссылки на исходный код и документацию | Что применил |
| --- | --- | --- |
| Остановка при отключённом сдвиге контекста | [Проверка границы окна](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L2419-L2435), [ограничение черновика](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L635-L646), [принятие токенов](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L5296-L5326) | Считаю фактический вход и выход первой части по usage. Фиксирую отдельно остановки на 8191 и 8192 |
| Поток и продолжение сообщения | [API llama-server b13468](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [обработка шаблона](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-common.cpp), [формирование ответа](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-task.cpp) | Передаю обе части сообщения ассистента, сверяю размер слота, шаблон, счётчики и завершение потока |
| Сохранение истории | [Подход pi к сжатию](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/compaction.md), [поиск цитат в Strata](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_search.py), [отбор фрагментов](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/context_background.py) | Собственный [алгоритм](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/turn_window.py) сверяет обратную развёртку числовых рядов, сохраняет роли и повторно обращается к исходным сообщениям. Сторонних сервисов и новых зависимостей нет |

## Версия 1.5 — сокращение повторного чтения

[Как повторить замеры](RESUME.md) · [Тест Qwen](../tools/check-window8192.py) · [Счётчики Qwen](../measurements/resume.json)

| Источник | Что применил |
| --- | --- |
| [API llama.cpp b13468](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [поиск общего префикса](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4374-L4386), [восстановление состояния](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4464-L4557) | Разрешаю нативное повторное использование префикса при включённом кэше, записываю фактические попадания и паузы |
| [Обсуждение гибридных моделей llama.cpp](https://github.com/ggml-org/llama.cpp/issues/24055), [автоматическое кэширование префиксов vLLM](https://github.com/vllm-project/vllm/blob/main/docs/features/automatic_prefix_caching.md) | Сравнил требования к совпадению префикса и состоянию модели. Сохраняю параметры начала шаблона, проверяю холодный и повторный проходы. Движок остался прежним |
| [Drain3](https://github.com/logpai/Drain3) | Идея отделить стабильный шаблон записи от меняющихся полей. Написал свой [алгоритм упаковки](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/turn_window.py) с проверкой полного восстановления, без установки Drain3 |
| Андрей Карпаты, [статья microgpt](https://karpathy.github.io/2026/02/12/microgpt/), [оригинальный код](https://gist.github.com/karpathy/8627fe009c40f57531cb18360106ce95/14fb038816c7aae0bb9342c2dbf1a51dd134a5ff) | [Отдельная проверка на Python](../tools/check-microgpt.py) использует оригинальную функцию gpt и её кэш. Сверяю оценки всех следующих символов при полном и частичном вычислении. [Результаты](../measurements/microgpt.json) |

## Версия 1.6 — продолжение после заполнения 8192 токенов

[Описание и проверка](STAGED-RESUME.md) · [Протокол Qwen](../measurements/staged-resume.json) · [Сценарий](../tools/check-window8192.py)

| Исходник | Как использовал |
| --- | --- |
| [llama.cpp b13468, API сервера](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md), [запуск кэша в RAM](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L1756-L1776) | Оставил один слот с исходным окном. Включил ограниченный кэш в оперативной памяти, без сохранения пользовательских состояний на диск средствами llama-server |
| [Сохранение состояний основной модели и MTP](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L367-L405), [смена запроса в слоте](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L2090-L2116) | Сначала рассчитываю префикс продолжения, затем запускаю основной запрос целиком. Выбор и восстановление подходящего состояния выполняет сам движок |
| [Ограничение объёма и вытеснение](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-slot-sched.cpp#L664-L741), [сравнение префиксов](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-slot-sched.cpp#L760-L812), [выбор слота](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-slot-sched.cpp#L1017-L1065) | На проверенном Heretic полный снимок занимает 272,804 МиБ. Предел 160 МиБ в профиле resident позволяет пропустить его запись, сохранив в памяти короткую подготовленную версию |
| [Восстановление состояния](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-slot-sched.cpp#L813-L882), [проверка совпадения токенов](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4374-L4386), [граница окна](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L2419-L2435) | Сверяю фактическое число токенов из кэша, вход, выход и паузу между фрагментами. Счётчик заполнения окна учитывает только основной проход |
| [Повторное использование префикса в vLLM](https://github.com/vllm-project/vllm/blob/main/docs/features/automatic_prefix_caching.md) | Сравнил подходы к сокращению повторного чтения. Используется штатный llama.cpp. Реализация предварительной подготовки и измерений написана в проекте |

## Версия 1.7 — подготовка продолжения за один проход

[Метод и ограничения](CHECKPOINTS.md) · [Протокол замеров](../measurements/checkpoints.json) · [Проверка на реальном окне](../tools/check-window8192.py)

| Источник | Что использовал |
| --- | --- |
| [llama.cpp b13468, параметры сервера](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md) · [реализация аргументов](https://github.com/ggml-org/llama.cpp/blob/b13468/common/arg.cpp) | Выбрал параметры количества контрольных точек и минимального шага для одного слота с 8192 токенами |
| [История добавления контрольных точек, PR 15293](https://github.com/ggml-org/llama.cpp/pull/15293) · [условия для гибридных моделей](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4647-L4663) | Проверил применимость механизма к моделям с рекуррентным состоянием |
| [PR 20288 о двух точках у конца запроса](https://github.com/ggml-org/llama.cpp/pull/20288) · [границы сообщений и разделение пакетов](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4762-L4790) · [проверки перед сохранением](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4823-L4853) | Сохранил неизменное начало диалога до одного из запросов пользователя. Учёл, что сервер может дробить и короткие запросы |
| [Создание снимка](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L2956-L3025) · [откат и восстановление](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp#L4464-L4559) · [обсуждение повторного восстановления, PR 24110](https://github.com/ggml-org/llama.cpp/pull/24110) | Отделил план подготовки от фактического числа восстановленных токенов. Использую установленную сборку b13468 без сторонних патчей |
| [Сравнение с текущей веткой сервера](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/server-context.cpp) · [исходный вариант 1.6](https://github.com/Amtonsi/qwen4-local-strata/tree/v1.6.0) | Сравнил способы подготовки и оставил возможность вернуться к отдельному расчёту компактного префикса |

Выбор участка истории, проверка обратимости и тест с двумя независимыми порогами написаны в этом проекте. Для воспроизводимости ссылки на строки ведут на конкретный тег движка.

## Контроль памяти

- [Политика выгрузки](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/memory_policy.py) использует [монотонные часы](https://docs.python.org/3/library/time.html#time.monotonic) и [поток с Event](https://docs.python.org/3/library/threading.html). Процессами модели управляет [общая служба Strata](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/shared_runtime.py), которая запускает [сервер llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md). Пороги в десять минут и одну минуту выбраны для этого проекта.
- Для определения активной ВМ читаются имена системных процессов через [CreateToolhelp32Snapshot](https://learn.microsoft.com/en-us/windows/win32/api/tlhelp32/nf-tlhelp32-createtoolhelp32snapshot), [PROCESSENTRY32W](https://learn.microsoft.com/en-us/windows/win32/api/tlhelp32/ns-tlhelp32-processentry32w), [Process32FirstW](https://learn.microsoft.com/en-us/windows/win32/api/tlhelp32/nf-tlhelp32-process32firstw) и [Process32NextW](https://learn.microsoft.com/en-us/windows/win32/api/tlhelp32/nf-tlhelp32-process32nextw). Проверяем имена vmware-vmx.exe, vmware-vmx-debug.exe и vmware-vmx-stats.exe. Окно VMware Workstation само по себе режим не включает.
- [Виджет Strata](../scripts/StrataOrb.cs) получает общую и доступную физическую память через [GlobalMemoryStatusEx](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-globalmemorystatusex) и [MEMORYSTATUSEX](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex). [Монитор GPU](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/gpu_monitor.py) запрашивает [NVIDIA System Management Interface](https://docs.nvidia.com/deploy/nvidia-smi/index.html). Подписи и тестовые изображения используют [AccessibleName](https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.control.accessiblename) и [DrawToBitmap](https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.control.drawtobitmap).
- Для проверки локальной сборки и очистки её временных файлов использованы [cargo clean](https://doc.rust-lang.org/cargo/commands/cargo-clean.html), [архив NVIDIA CUDA Toolkit 12.9.1](https://developer.nvidia.com/cuda-12-9-1-download-archive), [бинарные файлы llama.cpp b13468](https://github.com/ggml-org/llama.cpp/releases/tag/b13468) и [4gbVramStrata 0.2.0](https://github.com/RandoTeam/4gbVramStrata/releases/tag/v0.2.0). Эта очистка выполнена на тестовом ноутбуке отдельно от кода обновления. Установщик не удаляет чужие файлы и архивы.

## Повторный запуск после выгрузки

В [отчёте о повторной загрузке](RELOAD.md) собраны ссылки на исходники llama.cpp версии b13468, измерения и способ повторить их. [Источники русского интерфейса](../pets/sputnik/SOURCES.md#русский-интерфейс-и-подключение) включают каталог питомцев и справку Tauri.


### Повторная загрузка с сохранённой системной инструкцией

- В [llama.cpp b13468](https://github.com/ggml-org/llama.cpp/tree/b13468) использовал [интерфейс сохранения и восстановления слотов](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md#L1205-L1241), [код контрольных точек и MTP](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/server-context.cpp) и [настройки потоков и ожидания](https://github.com/ggml-org/llama.cpp/blob/b13468/tools/server/README.md#L30-L44).
- Сравнение режимов загрузки и экспертов опирается на [описание MoE cache](https://github.com/ggml-org/llama.cpp/blob/b13468/docs/moe-cache.md), [реализацию чтения с диска](https://github.com/ggml-org/llama.cpp/blob/b13468/src/llama-moe-cache.cpp), [CUDA](https://github.com/ggml-org/llama.cpp/blob/b13468/ggml/src/ggml-cuda/ggml-cuda.cu) и [модель Qwen4](https://github.com/ggml-org/llama.cpp/blob/b13468/src/models/qwen4exp.cpp).
- Измерение загрузки процессора использует [GetSystemTimes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes). Для локального снимка применены [временный каталог](https://docs.python.org/3/library/tempfile.html#tempfile.TemporaryDirectory), [жёсткая ссылка](https://docs.python.org/3/library/os.html#os.link), [замена файла](https://docs.python.org/3/library/os.html#os.replace) и [проверка SHA-256](https://docs.python.org/3/library/hashlib.html#hashlib.file_digest).
- [Код снимка](../qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64/serve/public_prefix.py), [сценарий замера](../tools/check-reload.py), [результаты](RELOAD.md).
