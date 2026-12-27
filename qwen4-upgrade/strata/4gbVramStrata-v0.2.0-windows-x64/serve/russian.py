"""Russian language and local QwenLocal skills for every Strata conversation."""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
SKILL_ROOT = ROOT / "qwen_skills"
sys.path.insert(0, str(SKILL_ROOT))
import skill_catalog
from serve import kimi_skills

RUSSIAN_BASE = (
    "Отвечай на русском, если не просят иначе. Приоритет у последних реплик этого чата. "
    "Не заменяй ответ цитатами других чатов. Не выдумывай факты, действия и результаты. Отмечай сомнения."
)
ARCHIVE_RECALL = re.compile(
    r"\b(?:найди|поищи|ищи|посмотри|проверь|вспомни|покажи|возьми|используй|прочитай|обратись|что|как|когда|где)"
    r"\b.{0,90}?\b(?:архив\w* (?:чат\w*|переписк\w*|диалог\w*)|истори\w* (?:чат\w*|переписк\w*|диалог\w*)|"
    r"(?:прошл\w*|предыдущ\w*|друг\w*|стар\w*|ранн\w*) (?:чат\w*|переписк\w*|диалог\w*)|баз\w* чат\w*)\b"
    r"|\b(?:search|look up|recall|check|use)\b.{0,60}\b(?:chat history|previous chats?|past conversations?)\b",
    re.I,
)
NO_RECALL = re.compile(r"\b(?:не|без|никогда|don't|do not|without)\s+(?:\w+\s+){0,2}(?:использ|обращ|ищ|поиск|смотр|загляд|подключ|провер|бери|вспомин|чита|архив|истори|use|search|look|recall|check)", re.I)
PROJECT_REQUEST = re.compile(r"проект|репозитор|рабоч(?:ей|ую|ая) папк|прочита\w* файл|созда\w* файл|исправ\w* файл|запуст\w* тест|память проекта", re.I)


def skill_entries():
    return skill_catalog.manifest(SKILL_ROOT) + kimi_skills.entries()


# A request to recall an identifier is not a request to develop software.
RECALL = re.compile(
    r"\b(како\w*|чей|котор\w*|напомни\w*|вспомни\w*|уточни\w*|назови\w*|верни|покажи)\b"
    r".{0,65}\b(код\w*|номер\w*|названи\w*|идентификатор\w*|имя|дат\w*|адрес\w*|срок\w*|id)\b", re.I)
TECHNICAL = re.compile(
    r"исходн|скрипт|функци|програм|алгоритм|класс\w*|метод\w*|команд\w*|написа|напиши|файл|"
    r"разработ|реализ|исправ|репозитор|тест|ошиб|баг|провер|отлад|сборк|запуст|логик|"
    r"пример|python|java|sql|html|css|кодиров|библиотек|сниппет|git\b|api\b|измен\w* код", re.I)

def recall_identifier(question):
    return bool(len(question)<300 and RECALL.search(question)
                and re.search(r"номер|идентификатор|цифр|числ|названи|срок|назвал|выбра|договорил|"
                              r"указал|в начале|в беседе|в чате|код (?:проекта|заказа|заявки|договора|товара|отдела|доступа)",question,re.I)
                and not TECHNICAL.search(question))


def question_text(messages):
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return " ".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return ""


def apply_russian(messages, library=None):
    messages = [dict(message) for message in messages]
    question = question_text(messages)
    kimi_selected = kimi_skills.select(question)
    if kimi_selected is not None:
        title = kimi_selected["title"]
        instructions = RUSSIAN_BASE + "\n\n" + kimi_skills.instructions(kimi_selected)
    else:
        selected = skill_catalog.select("auto", question, SKILL_ROOT)
        title = selected["title"]
        if recall_identifier(question) or (selected["default"] and not PROJECT_REQUEST.search(question)):
            title = ""
            instructions = (
                "Отвечай на русском, если не просят иначе. Не смешивай чаты. Новое важнее. "
                "Не выдумывай, отметь сомнения. Соблюдай формат, точный ответ без Markdown."
            )
        else:
            instructions = skill_catalog.instructions("auto", question, {"auto": RUSSIAN_BASE}, SKILL_ROOT)
    if title:
        instructions = f"Навык: {title}\n" + instructions
    if library is not None and ARCHIVE_RECALL.search(question) and not NO_RECALL.search(question):
        rows = library.search(question, 5)
        if rows:
            excerpts = "\n\n".join(
                f"[{row['source']} · {row['title']} · {row['updated']}]\n{row['text']}" for row in rows
            )
            instructions += ("\n\nАрхивные выдержки по явному запросу пользователя. Используй только те, которые "
                             "относятся к вопросу, и не смешивай их с текущим разговором:\n" + excerpts)
    if messages and messages[0].get("role") == "system":
        messages[0]["content"] = instructions + "\n\n" + str(messages[0].get("content") or "")
    else:
        messages.insert(0, {"role": "system", "content": instructions})
    return messages
