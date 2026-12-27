"""Local PC, programming, document and video tools with access-mode enforcement."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import csv
import io
import shutil
import subprocess
import time
import types
import uuid


from serve import access as access_module
from serve.documents import parse_uploaded_document
from serve import subagents

ROOT = Path(__file__).resolve().parents[2]
MANAGED_PYTHON = (Path.home() / "AppData/Roaming/kimi-desktop/daimon-share/daimon/runtime/python/.venv/Scripts/python.exe")
FFMPEG = Path(r"F:\LocalAI\QwenLocal\media-tools\bin\ffmpeg.exe")
FFPROBE = Path(r"F:\LocalAI\QwenLocal\media-tools\bin\ffprobe.exe")
WORKER = ROOT.parent / "document_worker.py"
OUT = ROOT.parent / "strata-data"
MAX_OUTPUT = 16000


def schema(name, description, properties=None, required=()):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties or {}, "required": list(required),
                           "additionalProperties": False}}


PATH = {"type": "string", "description": "Абсолютный путь на этом ПК"}
COMMAND = {"type": "string", "description": "Команда, выполняемая локально"}
TIMEOUT = {"type": "integer", "minimum": 1, "maximum": 300, "default": 120}

SCHEMAS = [
    schema("system_info", "Показать сведения о Windows, CPU, ОЗУ и дисках"),
    schema("process_list", "Показать процессы с PID, именем и использованием памяти", {
        "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 30}}),
    schema("process_stop", "Завершить процесс по PID", {"pid": {"type": "integer"}}, ["pid"]),
    schema("list_directory", "Показать содержимое каталога", {"path": PATH, "limit": {"type": "integer", "maximum": 500, "default": 200}}),
    schema("read_file", "Прочитать текстовый файл", {"path": PATH, "max_chars": {"type": "integer", "maximum": 200000, "default": 20000}}, ["path"]),
    schema("write_file", "Создать или перезаписать текстовый файл", {"path": PATH, "text": {"type": "string"}}, ["path", "text"]),
    schema("copy_path", "Копировать файл или каталог", {"source": PATH, "destination": PATH}, ["source", "destination"]),
    schema("move_path", "Переместить файл или каталог", {"source": PATH, "destination": PATH}, ["source", "destination"]),
    schema("delete_path", "Удалить файл или каталог", {"path": PATH}, ["path"]),
    schema("make_directory", "Создать каталог с родителями", {"path": PATH}, ["path"]),
    schema("search_files", "Найти файлы по маске и тексту", {"root": PATH, "pattern": {"type": "string", "default": "*"},
           "query": {"type": "string"}, "limit": {"type": "integer", "maximum": 200, "default": 50}}, ["root"]),
    schema("run_command", "Выполнить команду Windows с ограничением времени", {
        "command": COMMAND, "cwd": PATH, "timeout": TIMEOUT}, ["command"]),
    schema("run_python", "Выполнить код Python с ограничением времени", {
        "code": {"type": "string"}, "cwd": PATH, "timeout": TIMEOUT}, ["code"]),
    schema("run_tests", "Запустить pytest или unittest в каталоге проекта", {
        "path": PATH, "runner": {"type": "string", "enum": ["pytest", "unittest"]}, "timeout": TIMEOUT}, ["path"]),
    schema("git", "Выполнить Git-команду в проекте, например status, diff или log", {
        "path": PATH, "arguments": {"type": "array", "items": {"type": "string"}}, "timeout": TIMEOUT}, ["path", "arguments"]),
    schema("document_read", "Извлечь текст и структуру PDF, DOCX, PPTX, XLSX, TXT и других документов", {"path": PATH}, ["path"]),
    schema("document_create", "Создать DOCX, XLSX, PDF или TXT из текста или табличных строк", {
        "path": PATH, "title": {"type": "string"}, "text": {"type": "string"},
        "rows": {"type": "array", "items": {"type": "array", "items": {}}}}, ["path"]),
    schema("video_info", "Получить метаданные видео или аудио через ffprobe", {"path": PATH}, ["path"]),
    schema("video_convert", "Преобразовать видео или аудио; необязательно обрезать по времени", {
        "input": PATH, "output": PATH, "start": {"type": "number"}, "duration": {"type": "number"}}, ["input", "output"]),
    schema("video_frame", "Извлечь кадр из видео в PNG", {
        "input": PATH, "output": PATH, "seconds": {"type": "number", "default": 0}}, ["input", "output"]),
    schema("rattle_check", "Проверить исходник Rattle (.rt); формальные доказательства требуют Linux toolchain", {
        "path": PATH}, ["path"]),
    schema("rattle_build", "Собрать Rattle-проект через Bazel на x86-64 Linux", {
        "path": PATH, "target": {"type": "string", "default": "//..."}, "timeout": TIMEOUT}, ["path"]),
    schema("rattle_test", "Запустить тесты Rattle через Bazel на x86-64 Linux", {
        "path": PATH, "target": {"type": "string", "default": "//..."}, "timeout": TIMEOUT}, ["path"]),
    schema("rattle_format", "Форматировать Rattle через официальный //tools/format/cli:rattle_format", {
        "path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("rust_check", "Проверить Rust-проект через cargo check", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("rust_test", "Запустить тесты Rust через cargo test", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("rustfmt", "Форматировать исходники Rust через cargo fmt", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("clippy", "Запустить Clippy для Rust", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("dotnet_build", "Собрать проект C#/.NET", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("dotnet_test", "Запустить тесты C#/.NET", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("csharp_format", "Форматировать проект C# через dotnet format", {"path": PATH, "timeout": TIMEOUT}, ["path"]),
    schema("code_check", "Проверить код Python, JS/TS, CSS, C/C++, Go, Java, PowerShell, JSON, YAML или HTML", {
        "path": PATH, "language": {"type": "string"}, "timeout": TIMEOUT}, ["path"]),
    schema("format_code", "Форматировать код Rust, C#, Go, Python, JavaScript или CSS", {
        "path": PATH, "language": {"type": "string"}, "timeout": TIMEOUT}, ["path"]),
    schema("ide_detect", "Найти PyCharm и проверить его локальный MCP"),
    schema("ide_open_project", "Открыть проект в PyCharm по требованию", {"path": PATH}, ["path"]),
    schema("ide_open_file", "Открыть файл в редакторе PyCharm через MCP", {
        "path": PATH, "project_path": PATH}, ["path"]),
    schema("ide_tools", "Показать инструменты встроенного MCP PyCharm"),
    schema("ide_call", "Вызвать инструмент MCP PyCharm по требованию", {
        "tool": {"type": "string"}, "arguments": {"type": "object", "default": {}}}, ["tool"]),
    schema("screenshot", "Сделать снимок экрана и сохранить PNG", {"output": PATH}),
] + subagents.SCHEMAS


class LocalToolHub:
    def __init__(self, manager=None):
        self.access = manager or access_module.AccessManager()
        self.settings = {"max_rounds": 6, "max_result_chars": MAX_OUTPUT}

    def wait(self, timeout=None):
        return None

    def close(self):
        return None

    def routes(self):
        server = types.SimpleNamespace(name="pc")
        return {tool["name"]: (server, tool["name"]) for tool in SCHEMAS}

    def template_tools(self, exclude=()):
        if self.access.mode == "none":
            return []
        excluded = set(exclude)
        return [tool for tool in SCHEMAS if tool["name"] not in excluded]

    def call(self, name, arguments, cancel=None):
        return self.access.call(name, arguments, self._execute)

    def _execute(self, name, arguments):
        started = time.monotonic()
        ok = True
        try:
            if not isinstance(arguments, dict):
                raise ValueError("Аргументы должны быть объектом")
            value = getattr(self, name)(**arguments)
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2, default=str)
        except Exception as error:
            ok, text = False, f"Ошибка: {error}"
        full = len(text)
        truncated = full > MAX_OUTPUT
        if truncated:
            text = text[:MAX_OUTPUT] + f"\n\n[… сокращено, всего {full} знаков]"
        return {"server": "pc", "tool": name, "ok": ok, "text": text, "chars": full,
                "truncated": truncated, "ms": int((time.monotonic() - started) * 1000)}

    @staticmethod
    def _path(value, must_exist=True):
        path = Path(os.path.expandvars(os.path.expanduser(str(value)))).resolve()
        if must_exist and not path.exists():
            raise FileNotFoundError(path)
        return path

    @staticmethod
    def _run(argv, cwd=None, timeout=120):
        result = subprocess.run([str(arg) for arg in argv], cwd=str(cwd or OUT), capture_output=True,
                                timeout=max(1, min(int(timeout), 300)), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {"exit_code": result.returncode,
                "stdout": result.stdout.decode("utf-8", "replace")[-120000:],
                "stderr": result.stderr.decode("utf-8", "replace")[-40000:]}

    def system_info(self):
        import ctypes
        class Memory(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                        ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                        ("page", ctypes.c_uint64), ("freepage", ctypes.c_uint64),
                        ("virtual", ctypes.c_uint64), ("freevirtual", ctypes.c_uint64),
                        ("extended", ctypes.c_uint64)]
        memory = Memory()
        memory.length = ctypes.sizeof(memory)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
        disks = []
        for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            root = drive + ":\\"
            if not os.path.exists(root):
                continue
            try:
                usage = shutil.disk_usage(root)
                disks.append({"mount": root, "total_gb": round(usage.total / 1e9, 1),
                              "free_gb": round(usage.free / 1e9, 1)})
            except OSError:
                pass
        return {"system": platform.platform(), "cpu": platform.processor(), "logical_cpus": os.cpu_count(),
                "ram_total_gb": round(memory.total / 1e9, 1), "ram_available_gb": round(memory.available / 1e9, 1),
                "disks": disks}

    def process_list(self, limit=30):
        result = self._run(["tasklist.exe", "/FO", "CSV", "/NH"], timeout=30)
        if result["exit_code"]:
            raise RuntimeError(result["stderr"])
        rows = list(csv.DictReader(io.StringIO(result["stdout"])))
        rows.sort(key=lambda row: int("".join(ch for ch in row.get("Mem Usage", "0") if ch.isdigit())), reverse=True)
        return [{"pid": row["PID"], "name": row["Image Name"], "memory": row["Mem Usage"]}
                for row in rows[:max(1, min(int(limit), 100))]]

    def process_stop(self, pid):
        pid = int(pid)
        result = self._run(["taskkill.exe", "/PID", pid], timeout=30)
        if result["exit_code"]:
            raise RuntimeError(result["stderr"] or result["stdout"])
        return {"stopped": pid}

    def list_directory(self, path="F:\\LocalAI", limit=200):
        root = self._path(path)
        if not root.is_dir():
            raise NotADirectoryError(root)
        rows = [{"name": item.name, "directory": item.is_dir(), "bytes": item.stat().st_size if item.is_file() else None}
                for item in sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold()))[:max(1, min(int(limit), 500))]]
        return {"path": str(root), "entries": rows}

    def read_file(self, path, max_chars=20000):
        path = self._path(path)
        data = path.read_bytes()
        if len(data) > 20 * 1024**2:
            raise ValueError("Текстовый файл ограничен 20 МиБ")
        text = data.decode("utf-8-sig", "replace")
        limit = max(1, min(int(max_chars), 200000))
        return {"path": str(path), "text": text[:limit], "truncated": len(text) > limit, "total_chars": len(text)}

    def write_file(self, path, text):
        path = self._path(path, must_exist=False)
        if not isinstance(text, str):
            raise TypeError("text должен быть строкой")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return {"path": str(path), "bytes": path.stat().st_size}

    def copy_path(self, source, destination):
        source = self._path(source)
        destination = self._path(destination, must_exist=False)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, destination, dirs_exist_ok=True)
        else:
            shutil.copy2(source, destination)
        return {"copied": str(source), "destination": str(destination)}

    def move_path(self, source, destination):
        source = self._path(source)
        destination = self._path(destination, must_exist=False)
        destination.parent.mkdir(parents=True, exist_ok=True)
        return {"moved": str(source), "destination": str(shutil.move(str(source), str(destination)))}

    def delete_path(self, path):
        path = self._path(path)
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        return {"deleted": str(path)}

    def make_directory(self, path):
        path = self._path(path, must_exist=False)
        path.mkdir(parents=True, exist_ok=True)
        return {"created": str(path)}

    def search_files(self, root, pattern="*", query="", limit=50):
        root = self._path(root)
        if not root.is_dir():
            raise NotADirectoryError(root)
        rows = []
        needle = str(query).casefold()
        for path in root.rglob(pattern):
            if any(part in {".git", "node_modules", "__pycache__", ".venv"} for part in path.parts):
                continue
            if path.is_file() and (not needle or needle in path.name.casefold()):
                rows.append({"path": str(path), "bytes": path.stat().st_size})
                if len(rows) >= min(int(limit), 200):
                    break
        return rows

    def run_command(self, command, cwd="F:\\LocalAI", timeout=120):
        return self._run(["cmd.exe", "/d", "/c", command], cwd=self._path(cwd), timeout=timeout)

    def run_python(self, code, cwd="F:\\LocalAI", timeout=120):
        return self._run([MANAGED_PYTHON, "-c", code], cwd=self._path(cwd), timeout=timeout)

    def run_tests(self, path, runner="pytest", timeout=120):
        path = self._path(path)
        if runner == "pytest":
            args = [MANAGED_PYTHON, "-m", "pytest", "-q"]
        elif runner == "unittest":
            args = [MANAGED_PYTHON, "-m", "unittest", "discover", "-p", "test*.py"]
        else:
            raise ValueError("runner должен быть pytest или unittest")
        return self._run(args, cwd=path, timeout=timeout)

    def git(self, path, arguments, timeout=120):
        if not isinstance(arguments, list) or not arguments or not all(isinstance(arg, str) for arg in arguments):
            raise ValueError("arguments должен быть непустым списком строк")
        git = shutil.which("git") or shutil.which("git.exe")
        if not git:
            raise FileNotFoundError("git.exe")
        return self._run([git, "-C", self._path(path), *arguments], timeout=timeout)

    def document_read(self, path):
        path = self._path(path)
        return parse_uploaded_document(path.name, "", path.read_bytes(), pages="")

    def document_create(self, path, title="", text="", rows=None):
        path = self._path(path, must_exist=False)
        payload = {"path": str(path), "title": title, "text": text, "rows": rows or []}
        result = self._run([MANAGED_PYTHON, WORKER, json.dumps(payload, ensure_ascii=False)], cwd=OUT, timeout=180)
        if result["exit_code"]:
            raise RuntimeError(result["stderr"] or result["stdout"])
        return {"created": str(path), "result": result["stdout"]}

    def video_info(self, path):
        path = self._path(path)
        result = self._run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", path], timeout=60)
        if result["exit_code"]:
            raise RuntimeError(result["stderr"])
        return json.loads(result["stdout"])

    def video_convert(self, input, output, start=None, duration=None):
        source = self._path(input)
        output = self._path(output, must_exist=False)
        output.parent.mkdir(parents=True, exist_ok=True)
        args = [FFMPEG, "-y"]
        if start is not None:
            args += ["-ss", str(start)]
        args += ["-i", source]
        if duration is not None:
            args += ["-t", str(duration)]
        args += ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-c:a", "aac", output]
        result = self._run(args, timeout=300)
        if result["exit_code"]:
            raise RuntimeError(result["stderr"][-4000:])
        return {"created": str(output)}

    def video_frame(self, input, output, seconds=0):
        source = self._path(input)
        output = self._path(output, must_exist=False)
        output.parent.mkdir(parents=True, exist_ok=True)
        result = self._run([FFMPEG, "-y", "-ss", str(seconds), "-i", source, "-frames:v", "1", output], timeout=120)
        if result["exit_code"]:
            raise RuntimeError(result["stderr"][-4000:])
        return {"created": str(output)}

    def rattle_check(self, path):
        path = self._path(path)
        text = path.read_text(encoding="utf-8-sig")
        depth, quote, comment = 0, None, False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//"):
                continue
            for char in stripped:
                if char in "\"'":
                    if quote == char:
                        quote = None
                    elif quote is None:
                        quote = char
                elif quote is None:
                    if char in "{[(":
                        depth += 1
                    elif char in "}])":
                        depth -= 1
                        if depth < 0:
                            raise ValueError("Лишняя закрывающая скобка в Rattle-исходнике")
        if depth or quote:
            raise ValueError("Незакрытая скобка или строка в Rattle-исходнике")
        return {"language": "Rattle", "path": str(path), "lexical_ok": True, "proof_checked": False,
                "note": "Лексическая проверка выполнена. Формальное доказательство требует x86-64 Linux и Rattle/Bazel."}

    def rattle_build(self, path, target="//...", timeout=300):
        if os.name == "nt":
            raise ValueError("Сборка Rattle поддерживается только на x86-64 Linux; на Windows используйте отдельный Linux-хост с Bazel.")
        return self._run([self._compiler("bazel"), "build", target], cwd=self._path(path), timeout=timeout)

    def rattle_test(self, path, target="//...", timeout=300):
        if os.name == "nt":
            raise ValueError("Тесты Rattle поддерживаются только на x86-64 Linux; на Windows используйте отдельный Linux-хост с Bazel.")
        return self._run([self._compiler("bazel"), "test", target], cwd=self._path(path), timeout=timeout)

    def rattle_format(self, path, timeout=120):
        if os.name == "nt":
            raise ValueError("Форматирование Rattle поддерживается только на x86-64 Linux с официальным toolchain.")
        return self._run([self._compiler("bazel"), "run", "//tools/format/cli:rattle_format", "--", self._path(path)], timeout=timeout)

    def rust_check(self, path):
        return self._run([self._compiler("cargo"), "check"], cwd=self._path(path), timeout=300)

    def rust_test(self, path):
        return self._run([self._compiler("cargo"), "test"], cwd=self._path(path), timeout=300)

    def rustfmt(self, path):
        return self._run([self._compiler("cargo"), "fmt"], cwd=self._path(path), timeout=120)

    def clippy(self, path):
        return self._run([self._compiler("cargo"), "clippy", "--", "-D", "warnings"], cwd=self._path(path), timeout=300)

    def dotnet_build(self, path):
        return self._run([self._compiler("dotnet"), "build"], cwd=self._path(path), timeout=300)

    def dotnet_test(self, path):
        return self._run([self._compiler("dotnet"), "test"], cwd=self._path(path), timeout=300)

    def csharp_format(self, path):
        return self._run([self._compiler("dotnet"), "format"], cwd=self._path(path), timeout=300)

    @staticmethod
    def _compiler(name):
        path = shutil.which(name) or shutil.which(name + ".exe")
        if not path:
            raise FileNotFoundError(f"Не найден компилятор или инструмент {name}. Установите его и добавьте в PATH.")
        return path

    def code_check(self, path, language="", timeout=120):
        path = self._path(path)
        language = (language or path.suffix.lstrip(".")).casefold()
        aliases = {"py": "python", "js": "javascript", "ts": "typescript", "cs": "csharp", "c++": "cpp",
                   "cxx": "cpp", "cc": "cpp", "h": "cpp", "hpp": "cpp", "ps1": "powershell", "yml": "yaml", "rt": "rattle"}
        language = aliases.get(language, language)
        if language == "rattle":
            return self.rattle_check(path)
        if language == "python":
            return self._run([MANAGED_PYTHON, "-m", "py_compile", path], timeout=timeout)
        if language == "javascript":
            return self._run([self._compiler("node"), "--check", path], timeout=timeout)
        if language == "typescript":
            return self._run([self._compiler("tsc"), "--noEmit", path], timeout=timeout)
        if language == "css":
            text = path.read_text(encoding="utf-8-sig")
            depth, quote, comment = 0, None, False
            for index, char in enumerate(text):
                pair = text[index:index + 2]
                if pair == "/*":
                    comment = True
                elif pair == "*/":
                    comment = False
                if comment:
                    continue
                if char in "\"'":
                    if quote == char:
                        quote = None
                    elif quote is None:
                        quote = char
                elif quote is None:
                    if char == "{":
                        depth += 1
                    elif char == "}":
                        depth -= 1
                        if depth < 0:
                            raise ValueError("Лишняя закрывающая скобка в CSS")
            if depth or quote or comment:
                raise ValueError("Незакрытый блок, строка или комментарий в CSS")
            return {"ok": True, "language": "css", "path": str(path)}
        if language in ("c", "cpp"):
            try:
                compiler = self._compiler("clang++" if language == "cpp" else "clang")
                return self._run([compiler, "-fsyntax-only", path], timeout=timeout)
            except FileNotFoundError:
                return self._run([self._compiler("cl"), "/Zs", path], timeout=timeout)
        if language == "go":
            return self._run([self._compiler("go"), "test", "./..."], cwd=path if path.is_dir() else path.parent, timeout=timeout)
        if language == "java":
            return self._run([self._compiler("javac"), path], timeout=timeout)
        if language == "powershell":
            command = f"[void][scriptblock]::Create((Get-Content -Raw -LiteralPath '{str(path).replace(chr(39), chr(39) * 2)}'))"
            return self._run(["powershell.exe", "-NoProfile", "-Command", command], timeout=timeout)
        if language == "json":
            return self._run([MANAGED_PYTHON, "-m", "json.tool", path], timeout=timeout)
        if language == "yaml":
            code = "import yaml,sys; yaml.safe_load(open(sys.argv[1],encoding='utf-8'))"
            return self._run([MANAGED_PYTHON, "-c", code, path], timeout=timeout)
        if language in ("html", "htm"):
            from html.parser import HTMLParser
            parser = HTMLParser()
            parser.feed(path.read_text(encoding="utf-8-sig"))
            return {"ok": True, "language": "html", "path": str(path)}
        raise ValueError(f"Неподдерживаемый язык: {language}")

    def format_code(self, path, language="", timeout=120):
        path = self._path(path)
        language = (language or path.suffix.lstrip(".")).casefold()
        if language in ("rust", "rs", "rattle", "rt"):
            return self.rustfmt(path if path.is_dir() else path.parent) if language in ("rust", "rs") else self.rattle_format(path)
        if language in ("csharp", "cs"):
            return self.csharp_format(path if path.is_dir() else path.parent)
        if language == "go":
            return self._run([self._compiler("gofmt"), "-w", path], timeout=timeout)
        if language in ("python", "py"):
            return self._run([self._compiler("black"), path], timeout=timeout)
        if language in ("javascript", "js", "typescript", "ts", "css", "json", "html"):
            return self._run([self._compiler("prettier"), "--write", path], timeout=timeout)
        raise ValueError(f"Форматирование не поддерживается для {language}")

    def ide_detect(self):
        from serve import ide_tools
        return ide_tools.detect()

    def ide_open_project(self, path):
        from serve import ide_tools
        return ide_tools.open_project(self._path(path))

    def ide_open_file(self, path, project_path=""):
        from serve import ide_tools
        return ide_tools.open_file(self._path(path), self._path(project_path) if project_path else None)

    def ide_tools(self):
        from serve import ide_tools
        return {"tools": ide_tools.list_tools()}

    def ide_call(self, tool, arguments=None):
        from serve import ide_tools
        return ide_tools.call_tool(tool, arguments or {})

    def subagent_start(self, prompt, role="coder", workspace="F:\\LocalAI"):
        return subagents.shared().start(prompt, role, workspace)

    def subagent_list(self):
        return subagents.shared().list()

    def subagent_status(self, id):
        return subagents.shared().status(id)

    def subagent_cancel(self, id):
        return subagents.shared().cancel(id)

    def screenshot(self, output=""):
        from PIL import ImageGrab
        output = Path(output) if output else OUT / "screenshots" / f"screen-{uuid.uuid4().hex}.png"
        output = self._path(output, must_exist=False)
        output.parent.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab().save(output)
        return {"created": str(output)}
