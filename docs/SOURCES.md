# Откуда взяты компоненты и идеи

[Обзор проекта](../README.md) · [Авторство и лицензии](../NOTICE.md) · [Файлы моделей и SHA-256](MODELS.md) · [Мои результаты](PERFORMANCE.md)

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
