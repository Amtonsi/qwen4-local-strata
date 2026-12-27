"""Import visible messages from the active branch of an official ChatGPT export."""

import io
import json
import os
import re
import stat
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory


_JSON_NAME = re.compile(r"conversations(?:-\d+)?\.json", re.IGNORECASE)
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
_WINDOWS_DEVICES = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.IGNORECASE)
_UTC = timezone.utc
_EPOCH = "1970-01-01T00:00:00.000Z"
_CHUNK = 64 * 1024
_MAX_CHAT = 64 * 1024 * 1024
_MAX_EXPANDED = 2 * 1024**3
_write_lock = threading.Lock()


def _date(value, default=_EPOCH):
    try:
        if isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif isinstance(value, (float, int)) and not isinstance(value, bool):
            dt = datetime.fromtimestamp(value / 1000 if abs(value) >= 10**11 else value, _UTC)
        else:
            return default
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_UTC)
        return dt.astimezone(_UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError, OSError):
        return default


def _chat_id(value):
    if not isinstance(value, str):
        raise ValueError("В экспорте отсутствует идентификатор чата.")
    ident = re.sub(r"^(?:chatgpt[:-])+", "", value.strip(), flags=re.IGNORECASE)
    if not _ID.fullmatch(ident) or _WINDOWS_DEVICES.fullmatch(ident):
        raise ValueError("Недопустимый идентификатор чата в экспорте.")
    if re.fullmatch(r"[a-fA-F0-9-]{36}", ident):
        ident = ident.lower()
    return ident


def _branch(conversation):
    """Follow parent pointers. Without a selection use the most recent leaf's path."""
    mapping = conversation.get("mapping")
    if not isinstance(mapping, dict):
        raise ValueError("В чате отсутствует дерево сообщений ChatGPT.")
    current = conversation.get("current_node")
    if current is None and mapping:
        parents = {node["parent"] for node in mapping.values() if isinstance(node, dict) and isinstance(node.get("parent"), str)}
        leaves = [(key, node) for key, node in mapping.items() if key not in parents and isinstance(node, dict)]
        if not leaves:
            raise ValueError("В экспорте повреждено дерево сообщений.")
        def leaf_date(pair):
            message = pair[1].get("message")
            return _date(message.get("create_time")) if isinstance(message, dict) else _EPOCH
        current = max(reversed(leaves), key=leaf_date)[0]
    chain, seen = [], set()
    while current is not None:
        if not isinstance(current, str) or current in seen or not isinstance(mapping.get(current), dict):
            raise ValueError("В экспорте разорвана или зациклена ветвь сообщений.")
        seen.add(current)
        node = mapping[current]
        if isinstance(node.get("message"), dict):
            chain.append(node["message"])
        current = node.get("parent")
    return reversed(chain)


def _visible(message):
    author = message.get("author") or {}
    metadata = message.get("metadata") or {}
    if not isinstance(author, dict) or not isinstance(metadata, dict):
        raise ValueError("В экспорте повреждены сведения об отправителе сообщения.")
    role = author.get("role")
    if role not in ("user", "assistant") or metadata.get("is_visually_hidden_from_conversation") or metadata.get("is_user_system_message"):
        return None
    if message.get("recipient") not in (None, "", "all") or message.get("channel") not in (None, "", "final"):
        return None
    content = message.get("content")
    if not isinstance(content, dict) or content.get("content_type") not in ("text", "multimodal_text"):
        return None
    parts = []
    for part in content.get("parts") or []:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("content_type", part.get("type")) in ("text", "input_text", "output_text"):
            if isinstance(part.get("text"), str):
                parts.append(part["text"])
    text = "\n".join(parts).strip()
    return (role, text) if text else None


def _snapshot(conversation):
    if not isinstance(conversation, dict):
        raise ValueError("Неверный формат записи чата ChatGPT.")
    ident = _chat_id(conversation.get("conversation_id") or conversation.get("id"))
    created = _date(conversation.get("create_time"))
    messages = []
    for message in _branch(conversation):
        row = _visible(message)
        if row:
            messages.append({"role": row[0], "content": row[1], "created": _date(message.get("create_time"), created)})
    updated = _date(conversation.get("update_time"), max((m["created"] for m in messages), default=created))
    return {"id": ident, "title": str(conversation.get("title") or "Чат ChatGPT"),
            "source": "chatgpt", "updated": updated, "messages": messages}


def _array(stream):
    """Decode one conversation at a time without expanding an entire ZIP member into RAM."""
    decoder = json.JSONDecoder()
    text = io.TextIOWrapper(stream, encoding="utf-8-sig")
    buf = ""

    def consume_space():
        nonlocal buf
        while not (buf := buf.lstrip(" \t\r\n")):
            buf = text.read(_CHUNK)
            if not buf:
                return

    consume_space()
    if not buf.startswith("["):
        raise ValueError("Ожидается JSON-массив из официального экспорта ChatGPT.")
    buf = buf[1:]
    consume_space()
    if not buf.startswith("]"):
        while True:
            if not buf.startswith("{"):
                raise ValueError("Повреждена запись чата в JSON.")
            while True:
                try:
                    record, end = decoder.raw_decode(buf)
                    break
                except json.JSONDecodeError as exc:
                    if len(buf) >= _MAX_CHAT:
                        raise ValueError("Запись одного чата превышает предел чтения 64 млн символов.") from exc
                    chunk = text.read(min(_MAX_CHAT - len(buf), max(_CHUNK, len(buf))))
                    if not chunk:
                        raise ValueError("Повреждён или обрезан JSON экспорта ChatGPT.") from exc
                    buf += chunk
            yield record
            buf = buf[end:]
            consume_space()
            if buf.startswith("]"):
                break
            if not buf.startswith(","):
                raise ValueError("Неверный разделитель чатов в JSON.")
            buf = buf[1:]
            consume_space()
    buf = buf[1:]
    consume_space()
    if buf:
        raise ValueError("После конца массива данных есть постороннее содержимое.")


def _conversations(name, data):
    if _JSON_NAME.fullmatch(name):
        yield from _array(io.BytesIO(data))
        return
    if not name.lower().endswith(".zip") or Path(name).name != name:
        raise ValueError("Выберите ZIP экспорта, conversations.json или conversations-NNN.json.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = []
            for info in archive.infolist():
                path = PurePosixPath(info.filename)
                if not _JSON_NAME.fullmatch(path.name):
                    continue
                if (path.is_absolute() or ".." in path.parts or "__MACOSX" in path.parts or
                        ":" in info.filename or "\\" in info.filename or info.is_dir() or
                        stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)):
                    continue
                members.append(info)
            if not members:
                raise ValueError("В ZIP не найден файл conversations.json или conversations-NNN.json.")
            if sum(info.file_size for info in members) > _MAX_EXPANDED:
                raise ValueError("Объём JSON в архиве превышает 2 ГиБ. Импортируйте части JSON отдельно.")
            for info in members:
                with archive.open(info, "r") as file:
                    yield from _array(file)
    except (zipfile.BadZipFile, EOFError, RuntimeError, NotImplementedError) as exc:
        raise ValueError("Не удалось прочитать ZIP. Проверьте целостность архива и отсутствие пароля.") from exc


def import_export(name: str, data: bytes, import_dir: Path) -> dict:
    """Stage the whole upload, then publish each complete snapshot using an atomic replace."""
    dest = Path(import_dir)
    dest.mkdir(parents=True, exist_ok=True)
    staged = {}
    with TemporaryDirectory(prefix=".chatgpt-import-", dir=dest) as tmp:
        for conversation in _conversations(name, data):
            snapshot = _snapshot(conversation)
            ident = snapshot["id"]
            if not snapshot["messages"]:
                continue
            rank = (snapshot["updated"], len(snapshot["messages"]))
            if ident in staged and staged[ident] >= rank:
                continue
            staged[ident] = rank
            with (Path(tmp) / (ident + ".json")).open("w", encoding="utf-8", newline="\n") as f:
                json.dump(snapshot, f, ensure_ascii=False, separators=(",", ":"))

        counts = {"chats": 0, "messages": 0}
        with _write_lock:
            for ident, (updated, size) in staged.items():
                target = dest / (ident + ".json")
                legacy = dest / ("chatgpt-" + ident + ".json")
                if not target.exists() and legacy.is_file():
                    target = legacy
                pending = Path(tmp) / (ident + ".json")
                if target.exists():
                    old = target.read_bytes()
                    if old == pending.read_bytes():
                        continue
                    try:
                        prior = json.loads(old)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        prior = None
                    if isinstance(prior, dict) and _date(prior.get("updated")) > updated:
                        continue
                os.replace(pending, target)
                counts["chats"] += 1
                counts["messages"] += size
        return counts
