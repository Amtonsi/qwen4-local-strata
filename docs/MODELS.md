# Как собрать каталог весов

Базовая модель — [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B). Конкретные версии GGUF взяты из двух других репозиториев. Ссылки ведут на зафиксированные ревизии. Контрольные суммы из исходного стенда сверены с метаданными Hugging Face. Изменение регистра или суффикса в имени файла не определяет его содержимое.

## Обычный профиль с изображениями

[ISTA-DASLab, ревизия 5ad37d0](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/tree/5ad37d0645bfce69cab202c1077fad1243e25bed) · [Инструкция автора](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/blob/5ad37d0645bfce69cab202c1077fad1243e25bed/README.md)

Все три файла должны лежать рядом в `qwen4-upgrade/strata/4gbVramStrata-data/models/qwen4-gsq-rco-iq3_xxs/`.

| Скачать | Сохранить под именем | SHA-256 |
| --- | --- | --- |
| [Основная часть](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/5ad37d0645bfce69cab202c1077fad1243e25bed/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf) | `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf` | `6c9edd5ee7913f23bb57160408b0f9c7acf9d92354b84dcaba7bdbc0a0e5b033` |
| [Общая часть ngram Q8_0](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/5ad37d0645bfce69cab202c1077fad1243e25bed/ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf) | `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf` | `537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e` |
| [Проектор BF16](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/5ad37d0645bfce69cab202c1077fad1243e25bed/mmproj-Qwen4-35B-A3B-BF16.gguf) | `mmproj-Qwen4-35B-A3B-BF16.gguf` | `93d26db1c905ea7fe0635cd85ff7622c477b94dc5d6fbe3f9926a14ad123d69a` |

Для второй части **важно переименование**. На исходном стенде это второй путь к тому же файлу ngram. Для одной сборки достаточно одного файла с именем второй части. В профиле задаётся путь к первой.

## Heretic для текста

[yanAuto, ревизия dbf5073](https://huggingface.co/yanauto/Qwen4-35B-A3B-Heretic/tree/dbf507377795c4c67242b4b1b5aa64e34f2c9688) · [Скачать IQ3_XXS](https://huggingface.co/yanauto/Qwen4-35B-A3B-Heretic/resolve/dbf507377795c4c67242b4b1b5aa64e34f2c9688/Qwen4-35B-A3B-Heretic-IQ3_XXS.gguf)

Путь — `models/qwen4-heretic-iq3_xxs/Qwen4-35B-A3B-Heretic-IQ3_XXS.gguf`. SHA-256 — `4be680a43890d90b1be05f9e9a8e834955b2078ad2c95ffd2d9ec999f2a11a2f`.

## Проверка

Сверьте [профили](../config/strata-models.json). Из корня вызовите `python tools/verify-models.py qwen4-heretic` или `python tools/verify-models.py qwen4-standard`. Скрипт только читает локальные файлы. Проверка больших файлов занимает время.
