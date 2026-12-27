"""Project-scoped Windows agent tools. The host alone approves staged mutations."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
import uuid


MAX_FILE_BYTES = 2 * 1024**2
MAX_TEXT_OUTPUT = 24000
MAX_SCAN_FILES = 2000
SKIP_DIRECTORIES = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__"}
REPARSE = 0x400
OPEN_REPARSE = 0x00200000


class ToolError(ValueError):
    pass


def _cancelled(value):
    return bool(value and (value.is_set() if hasattr(value, "is_set") else value()))


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(path):
    return os.path.normcase(os.path.abspath(str(path).removeprefix("\\\\?\\")))


def _relative(value, allow_empty=False):
    if not isinstance(value, str) or len(value) > 600 or any(ord(ch) < 32 for ch in value):
        raise ToolError("Invalid project-relative path.")
    path = Path(value)
    if (not value and not allow_empty) or path.is_absolute() or path.drive or ":" in value or ".." in path.parts:
        raise ToolError("Use a relative path inside the selected project.")
    if any(part.rstrip(". ") != part or part.casefold() in SKIP_DIRECTORIES
           or re.match(r"(?i)^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)", part) for part in path.parts):
        raise ToolError("Repository metadata, dependencies and ambiguous paths are excluded.")
    return path


def _plain_text(data):
    encoding = "utf-8"
    if data.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    elif data.startswith(b"\xff\xfe"):
        encoding, data = "utf-16-le", data[2:]
    elif data.startswith(b"\xfe\xff"):
        encoding, data = "utf-16-be", data[2:]
    try:
        text = data.decode(encoding)
    except UnicodeError as exc:
        raise ToolError("The file must be UTF-8 text or UTF-16 text with a BOM.") from exc
    if "\0" in text:
        raise ToolError("Binary files are unsupported.")
    return text, encoding


@contextmanager
def _pin(path, directory=True, mode="read"):
    import win32file
    import win32con
    # FILE_READ_ATTRIBUTES alone does not participate in Windows rename sharing checks.
    access = win32con.GENERIC_READ
    if mode in ("write", "create"):
        access |= win32con.GENERIC_WRITE
    if mode == "create":
        access |= win32con.DELETE
    share = win32con.FILE_SHARE_READ if directory or mode == "read" else 0
    disposition = win32con.CREATE_NEW if mode == "create" else win32con.OPEN_EXISTING
    flags = OPEN_REPARSE | (win32con.FILE_FLAG_BACKUP_SEMANTICS if directory else 0)
    try:
        handle = win32file.CreateFile(str(path), access, share, None, disposition, flags, None)
    except Exception as exc:
        raise ToolError("The path is unavailable, changed or in use.") from exc
    try:
        info = win32file.GetFileInformationByHandle(handle)
        final = win32file.GetFinalPathNameByHandle(handle, 0)
        if (info[0] & REPARSE or bool(info[0] & win32con.FILE_ATTRIBUTE_DIRECTORY) != directory
                or not directory and info[7] != 1 or _canonical(final) != _canonical(path)):
            raise ToolError("Links, hard links and redirected paths are excluded.")
        yield handle
    finally:
        handle.Close()


def _handle_bytes(handle):
    import win32file
    size = win32file.GetFileSize(handle)
    if size > MAX_FILE_BYTES:
        raise ToolError("Text files are limited to 2 MiB.")
    win32file.SetFilePointer(handle, 0, 0)
    return win32file.ReadFile(handle, size)[1] if size else b""


def _replace_bytes(handle, data):
    import win32file
    win32file.SetFilePointer(handle, 0, 0)
    if data:
        _, written = win32file.WriteFile(handle, data)
        if written != len(data):
            raise OSError("Incomplete write.")
    win32file.SetEndOfFile(handle)
    win32file.FlushFileBuffers(handle)


def _discard_created_file(handle):
    import ctypes
    call = ctypes.WinDLL("kernel32", use_last_error=True).SetFileInformationByHandle
    call.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
    flag = ctypes.c_ubyte(1)
    if not call(int(handle), 4, ctypes.byref(flag), 1):
        raise ctypes.WinError(ctypes.get_last_error())


@dataclass(frozen=True)
class TestProfile:
    runner: str
    targets: tuple[str, ...] = ("tests",)
    timeout_seconds: int = 120


def discover_test_profiles(root, python_executable=sys.executable, node_executable=None):
    """Inspect conventional test paths without importing or executing project code."""
    root = Path(root).absolute()
    result = {}
    for ancestor in [*reversed(root.parents), root]:
        if ancestor.lstat().st_file_attributes & REPARSE:
            raise ToolError("The selected project has a reparse-point ancestor.")
    with _pin(root):
        tests = root / "tests"
        test_target = "tests" if tests.is_dir() and not tests.lstat().st_file_attributes & REPARSE else None
        if test_target is None:
            with os.scandir(root) as entries:
                for index, entry in enumerate(entries):
                    if index >= MAX_SCAN_FILES:
                        break
                    if (entry.name.startswith("test") and entry.name.endswith(".py") and entry.is_file(follow_symlinks=False)
                            and not entry.stat(follow_symlinks=False).st_file_attributes & REPARSE):
                        test_target = "."
                        break
        if test_target:
            with _pin(root / test_target):
                result["unittest"] = TestProfile("unittest", (test_target,))
                same_runtime = (_canonical(Path(python_executable).resolve(strict=True).parent)
                                == _canonical(Path(sys.executable).resolve(strict=True).parent))
                if same_runtime and importlib.util.find_spec("pytest"):
                    result["pytest"] = TestProfile("pytest", (test_target,))
        if node_executable:
            targets = []
            for directory in (root / "test", tests):
                if directory.is_dir() and not directory.lstat().st_file_attributes & REPARSE:
                    with _pin(directory), os.scandir(directory) as entries:
                        for index, entry in enumerate(entries):
                            if len(targets) == 30 or index >= MAX_SCAN_FILES:
                                break
                            if (not entry.stat(follow_symlinks=False).st_file_attributes & REPARSE
                                    and entry.is_file(follow_symlinks=False)
                                    and re.search(r"\.(?:test|spec)\.(?:js|mjs|cjs)$", entry.name)):
                                targets.append(str(Path(entry.path).relative_to(root)))
            if targets:
                result["node-test"] = TestProfile("node", tuple(targets))
    return result


def _schema(name, description, properties, required=()):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(required),
                           "additionalProperties": False}}}


class ProjectTools:
    """Keep one instance per selected project. Never expose approve/reject as model tools."""

    def __init__(self, root, test_profiles=None, python_executable=sys.executable, node_executable=None):
        if os.name != "nt":
            raise ToolError("This module requires Windows and the installed pywin32 package.")
        self.root = Path(os.path.abspath(root))
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(self.root.anchor)) == 4:
            raise ToolError("Select a local project directory.")
        self.python = str(Path(python_executable).resolve(strict=True))
        self.node = str(Path(node_executable).resolve(strict=True)) if node_executable else None
        if Path(self.python).suffix.lower() != ".exe" or self.node and Path(self.node).suffix.lower() != ".exe":
            raise ToolError("Test runtimes must be host-selected executable files.")
        self._profiles = dict(test_profiles) if test_profiles is not None else None
        self._pending = {}
        self._guard = threading.RLock()
        self._test_lock = threading.Lock()
        self._root_id = None
        with self._scope():
            pass

    @contextmanager
    def _scope(self, relative="", directory=True, mode="read"):
        target = self.root / _relative(relative, allow_empty=directory)
        # Pin the root before using path strings. The final-handle check catches any ancestor redirection.
        for ancestor in [*reversed(self.root.parents), self.root]:
            if ancestor.lstat().st_file_attributes & REPARSE:
                raise ToolError("The selected project has a reparse-point ancestor.")
        with ExitStack() as stack:
            root_handle = stack.enter_context(_pin(self.root))
            import win32file
            info = win32file.GetFileInformationByHandle(root_handle)
            identity = (info[4], info[8], info[9])
            with self._guard:
                if self._root_id is None:
                    self._root_id = identity
                elif self._root_id != identity:
                    raise ToolError("The selected project directory was replaced. Select the project again.")
            parent = self.root
            components = target.relative_to(self.root).parts
            for component in components[:-1] if not directory else components:
                parent /= component
                root_handle = stack.enter_context(_pin(parent))
            handle = root_handle if directory else stack.enter_context(_pin(target, directory=False, mode=mode))
            yield target, handle

    def _profiles_now(self):
        with self._scope():
            return self._profiles if self._profiles is not None else discover_test_profiles(self.root, self.python, self.node)

    def tools(self):
        path = {"type": "string", "description": "Relative path inside the selected project."}
        checksum = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
        profiles = list(self._profiles_now())
        return [
            _schema("list_files", "List project files, skipping repository metadata, dependencies and links.",
                    {"path": path, "depth": {"type": "integer", "minimum": 0, "maximum": 5},
                     "limit": {"type": "integer", "minimum": 1, "maximum": 500}}),
            _schema("search_text", "Find literal text in UTF-8/UTF-16 project files; returns bounded matching lines.",
                    {"query": {"type": "string", "minLength": 1, "maxLength": 256}, "path": path,
                     "case_sensitive": {"type": "boolean"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, ["query"]),
            _schema("read_file", "Read bounded text with the complete file SHA-256 for a subsequent change.",
                    {"path": path, "start_char": {"type": "integer", "minimum": 0},
                     "max_chars": {"type": "integer", "minimum": 1, "maximum": MAX_TEXT_OUTPUT}}, ["path"]),
            _schema("write_file", "Prepare a complete text-file change for user approval. Supply the current SHA-256, "
                    "or null when creating a new file. Parent directories must exist.",
                    {"path": path, "text": {"type": "string"},
                     "expected_sha256": {"type": ["string", "null"]}}, ["path", "text", "expected_sha256"]),
            _schema("patch_file", "Prepare exact replacements for user approval. Each old string must match once.",
                    {"path": path, "expected_sha256": checksum, "edits": {"type": "array", "minItems": 1, "maxItems": 16,
                     "items": {"type": "object", "properties": {"old": {"type": "string"}, "new": {"type": "string"}},
                               "required": ["old", "new"], "additionalProperties": False}}}, ["path", "expected_sha256", "edits"]),
            _schema("run_tests", "Prepare a registered test profile for explicit user approval. "
                    "Tests execute project code as the current Windows user.",
                    {"profile": {"type": "string", **({"enum": profiles} if profiles else
                     {"description": "No registered test profiles are currently available."})}}, ["profile"]),
        ]

    def call(self, name, arguments):
        methods = {"list_files": self.list_files, "search_text": self.search_text, "read_file": self.read_file,
                   "write_file": self.write_file, "patch_file": self.patch_file, "run_tests": self.run_tests}
        if name not in methods or not isinstance(arguments, dict):
            raise ToolError("Unknown project tool or invalid arguments.")
        import inspect
        try:
            inspect.signature(methods[name]).bind(**arguments)
        except TypeError as exc:
            raise ToolError("Invalid tool arguments.") from exc
        return methods[name](**arguments)

    @staticmethod
    def _integer(value, minimum, maximum):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ToolError("Integer argument is outside its supported range.")
        return value

    def _walk(self, path, depth=5, maximum=MAX_SCAN_FILES, state=None):
        state = {} if state is None else state
        state["truncated"] = False
        start = _relative(path, allow_empty=True)
        queue = [(start, 0)]
        seen, deadline = 0, time.monotonic() + 10
        while queue and seen < maximum and time.monotonic() < deadline:
            relative, level = queue.pop(0)
            with self._scope(str(relative) if str(relative) != "." else "") as (directory, _):
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if seen >= maximum or time.monotonic() >= deadline:
                            state["truncated"] = True
                            return
                        if entry.name.casefold() in SKIP_DIRECTORIES:
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if info.st_file_attributes & REPARSE:
                            continue
                        item = relative / entry.name
                        is_directory = stat.S_ISDIR(info.st_mode)
                        seen += 1
                        yield {"path": str(item), "kind": "directory" if is_directory else "file", "bytes": info.st_size}
                        if is_directory and level < depth:
                            queue.append((item, level + 1))
        if queue:
            state["truncated"] = True

    def list_files(self, path="", depth=2, limit=200):
        depth = self._integer(depth, 0, 5)
        limit = self._integer(limit, 1, 500)
        items, size, state = [], 0, {}
        for item in self._walk(path, depth, limit + 1, state):
            size += len(json.dumps(item, ensure_ascii=False))
            if len(items) >= limit or size > MAX_TEXT_OUTPUT:
                state["truncated"] = True
                break
            items.append(item)
        return {"entries": items, "truncated": state["truncated"],
                "note": "Links, dependency directories and repository metadata are excluded. Scan time is limited to ten seconds."}

    def _read(self, path):
        with self._scope(path, directory=False) as (_, handle):
            data = _handle_bytes(handle)
        text, encoding = _plain_text(data)
        return data, text, encoding

    def read_file(self, path, start_char=0, max_chars=12000):
        start = self._integer(start_char, 0, MAX_FILE_BYTES)
        length = self._integer(max_chars, 1, MAX_TEXT_OUTPUT)
        data, text, encoding = self._read(path)
        if start > len(text):
            raise ToolError("The requested text offset is past the end of the file.")
        end = min(len(text), start + length)
        return {"path": path, "sha256": _digest(data), "encoding": encoding, "bytes": len(data),
                "text": text[start:end], "total_chars": len(text), "next_start_char": end if end < len(text) else None}

    def search_text(self, query, path="", case_sensitive=False, limit=50):
        if not isinstance(query, str) or not 1 <= len(query) <= 256 or type(case_sensitive) is not bool:
            raise ToolError("Supply a literal query of 1–256 characters.")
        limit = self._integer(limit, 1, 100)
        needle = query if case_sensitive else query.casefold()
        matches, skipped, scanned, size, state = [], 0, 0, 0, {}
        for item in self._walk(path, state=state):
            if item["kind"] != "file":
                continue
            scanned += 1
            try:
                _, text, _ = self._read(item["path"])
            except (ToolError, OSError):
                skipped += 1
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if needle in (line if case_sensitive else line.casefold()):
                    match = {"path": item["path"], "line": number, "text": line[:240]}
                    size += len(json.dumps(match, ensure_ascii=False))
                    if size > MAX_TEXT_OUTPUT:
                        return {"matches": matches, "truncated": True, "files_scanned": scanned, "files_skipped": skipped}
                    matches.append(match)
                    if len(matches) >= limit:
                        return {"matches": matches, "truncated": True, "files_scanned": scanned, "files_skipped": skipped}
        return {"matches": matches, "truncated": state["truncated"], "files_scanned": scanned, "files_skipped": skipped,
                "note": "Scan limited to 2,000 entries, depth five and ten seconds."}

    def _stage(self, action):
        with self._guard:
            now = time.time()
            self._pending = {key: row for key, row in self._pending.items() if row["expires_at"] > now}
            if len(self._pending) >= 16:
                raise ToolError("Review or reject existing proposals before preparing more.")
            action_id = uuid.uuid4().hex
            action.update(action_id=action_id, status="needs_approval", expires_at=now + 600)
            action["review_sha256"] = _digest(json.dumps({k: v for k, v in action.items() if not k.startswith("_")},
                                                        ensure_ascii=False, sort_keys=True).encode("utf-8"))
            self._pending[action_id] = action
            return {k: v for k, v in action.items() if not k.startswith("_")}

    def write_file(self, path, text, expected_sha256):
        relative = _relative(path)
        if not isinstance(text, str) or "\0" in text or len(text) > MAX_FILE_BYTES:
            raise ToolError("Supply text of at most 2 MiB without null characters.")
        original, previous, encoding = b"", "", "utf-8"
        if expected_sha256 is None:
            with self._scope(str(relative.parent) if relative.parent != Path(".") else "") as (parent, _):
                if os.path.lexists(parent / relative.name):
                    raise ToolError("The file exists. Read it and supply its current SHA-256.")
        else:
            if not isinstance(expected_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_sha256):
                raise ToolError("Provide the complete current SHA-256.")
            original, previous, encoding = self._read(path)
            if _digest(original) != expected_sha256:
                raise ToolError("The file changed. Read it again before preparing a replacement.")
        prefix = {"utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(encoding, b"")
        content = prefix + text.encode(encoding)
        if len(content) > MAX_FILE_BYTES:
            raise ToolError("The encoded file exceeds 2 MiB.")
        full_diff = len(previous) + len(text) <= 65536 and previous.count("\n") + text.count("\n") <= 2000
        if full_diff:
            diff = "".join(difflib.unified_diff(previous.splitlines(keepends=True), text.splitlines(keepends=True),
                                              fromfile=path, tofile=path))
        else:
            diff = f"Full-file replacement: {len(original)} -> {len(content)} bytes. Review both complete texts in approval details."
        return self._stage({"kind": "write", "path": str(relative), "expected_sha256": expected_sha256,
                           "new_sha256": _digest(content), "bytes": len(content), "preview": diff[:20000],
                           "preview_truncated": not full_diff or len(diff) > 20000, "_content": content,
                           "_previous_text": previous, "_text": text, "_diff": diff, "encoding": encoding})

    def patch_file(self, path, expected_sha256, edits):
        if not isinstance(edits, list) or not 1 <= len(edits) <= 16:
            raise ToolError("Supply 1–16 exact replacements.")
        data, text, _ = self._read(path)
        if _digest(data) != expected_sha256:
            raise ToolError("The file changed. Read it again before preparing a patch.")
        for edit in edits:
            if not isinstance(edit, dict) or set(edit) != {"old", "new"}:
                raise ToolError("Each replacement must contain only old and new.")
            old, new = edit["old"], edit["new"]
            if not isinstance(old, str) or not old or not isinstance(new, str):
                raise ToolError("Replacement values must be text and old must be nonempty.")
            if len(old) > MAX_FILE_BYTES or len(new) > MAX_FILE_BYTES or text.count(old) != 1:
                raise ToolError("Each old string must match exactly once within the bounded file.")
            text = text.replace(old, new, 1)
        return self.write_file(path, text, expected_sha256)

    def _test_command(self, profile):
        if not isinstance(profile, TestProfile) or profile.runner not in ("pytest", "unittest", "node"):
            raise ToolError("The host must register a supported TestProfile.")
        timeout = self._integer(profile.timeout_seconds, 1, 120)
        if not profile.targets or len(profile.targets) > 30:
            raise ToolError("A test profile needs 1–30 fixed project targets.")
        targets = []
        for name in profile.targets:
            relative = _relative(name)
            path = self.root / relative
            with self._scope(name, directory=path.is_dir()):
                pass
            targets.append(str(path))
        if profile.runner == "pytest":
            argv = [self.python, "-m", "pytest", "-q", "--", *targets]
        elif profile.runner == "unittest":
            if len(targets) != 1 or not Path(targets[0]).is_dir():
                raise ToolError("unittest requires one test directory.")
            argv = [self.python, "-m", "unittest", "discover", "-s", targets[0], "-p", "test*.py"]
            package = Path(targets[0]) / "__init__.py"
            if package.is_file():
                with self._scope(str(package.relative_to(self.root)), directory=False):
                    pass
                argv += ["-t", str(self.root)]
        else:
            if self.node is None or any(not Path(target).is_file() for target in targets):
                raise ToolError("Node tests require a host-selected Node executable and fixed test files.")
            argv = [self.node, "--test", *targets]
        return argv, timeout

    def run_tests(self, profile):
        profiles = self._profiles_now()
        if not isinstance(profile, str) or profile not in profiles:
            raise ToolError("Choose a test profile registered by the host.")
        argv, timeout = self._test_command(profiles[profile])
        return self._stage({"kind": "test", "profile": profile, "command": argv, "cwd": str(self.root),
                           "timeout_seconds": timeout, "preview": "Runs project test code as the current Windows user. "
                           "Project tests can access files and network resources available to that account.",
                           "_profile": profiles[profile]})

    def approval_details(self, action_id):
        with self._guard:
            action = self._pending.get(action_id)
            if action is None or action["expires_at"] <= time.time():
                raise ToolError("The approval is unknown or expired.")
            return {**{k: v for k, v in action.items() if not k.startswith("_")},
                    **({"text": action["_text"], "previous_text": action["_previous_text"], "diff": action["_diff"]}
                       if action["kind"] == "write" else {})}

    def reject(self, action_id):
        with self._guard:
            return {"status": "rejected" if self._pending.pop(action_id, None) else "unknown", "action_id": action_id}

    def approve(self, action_id, cancelled=None):
        """Host/UI only: execute the exact one-use proposal after the user's approval."""
        with self._guard:
            action = self._pending.pop(action_id, None)
        if action is None or action["expires_at"] <= time.time():
            raise ToolError("The approval is unknown, already used or expired.")
        if _cancelled(cancelled):
            return {"status": "cancelled", "action_id": action_id}
        if action["kind"] == "test":
            if not self._test_lock.acquire(blocking=False):
                raise ToolError("A project test is already running.")
            try:
                argv, timeout = self._test_command(action["_profile"])
                if argv != action["command"]:
                    raise ToolError("The approved test command changed.")
                with ExitStack() as stack:
                    stack.enter_context(self._scope())
                    for target in action["_profile"].targets:
                        stack.enter_context(self._scope(target, directory=(self.root / target).is_dir()))
                    result = _run_test(argv, self.root, timeout, cancelled)
                return {**result, "action_id": action_id, "profile": action["profile"]}
            finally:
                self._test_lock.release()
        mode = "create" if action["expected_sha256"] is None else "write"
        with self._scope(action["path"], directory=False, mode=mode) as (path, handle):
            original = _handle_bytes(handle)
            if mode == "write" and _digest(original) != action["expected_sha256"]:
                raise ToolError("The file changed after preparation. A new approval is required.")
            try:
                _replace_bytes(handle, action["_content"])
                if _handle_bytes(handle) != action["_content"]:
                    raise OSError("Written bytes failed verification.")
            except Exception as exc:
                try:
                    if mode == "create":
                        _discard_created_file(handle)
                    else:
                        _replace_bytes(handle, original)
                except Exception as recovery:
                    raise ToolError("The write and rollback failed. The file needs recovery.") from recovery
                raise ToolError("The write failed; the original bytes were restored.") from exc
        return {"status": "completed", "kind": "write", "path": action["path"], "sha256": action["new_sha256"],
                "bytes": len(action["_content"]), "action_id": action_id}


def _run_test(argv, root, timeout, cancelled):
    """Attach a suspended child to a kill-on-close Job before any project code executes."""
    import _winapi
    import msvcrt
    import subprocess
    import win32job
    import win32process
    read_fd, write_fd = os.pipe()
    job = win32job.CreateJobObject(None, "QwenProjectTest-" + uuid.uuid4().hex)
    limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
    output = bytearray()
    count = [0]
    process = thread = reader = None
    deadline = time.monotonic() + timeout

    def drain():
        try:
            while data := os.read(read_fd, 4096):
                count[0] += len(data)
                output.extend(data)
                if len(output) > 32768:
                    del output[:-32768]
        finally:
            os.close(read_fd)

    try:
        with open(os.devnull, "rb") as null:
            out_handle, in_handle = msvcrt.get_osfhandle(write_fd), msvcrt.get_osfhandle(null.fileno())
            os.set_handle_inheritable(out_handle, True)
            os.set_handle_inheritable(in_handle, True)
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESTDHANDLES
            startup.hStdInput, startup.hStdOutput, startup.hStdError = in_handle, out_handle, out_handle
            startup.lpAttributeList = {"handle_list": [in_handle, out_handle]}
            environment = os.environ.copy()
            environment.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
            try:
                process, thread, _, _ = _winapi.CreateProcess(
                    argv[0], subprocess.list2cmdline(argv), None, None, True,
                    win32process.CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
                    environment, str(root), startup)
            finally:
                os.set_handle_inheritable(out_handle, False)
                os.set_handle_inheritable(in_handle, False)
        win32job.AssignProcessToJobObject(job, process)
        os.close(write_fd)
        write_fd = None
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        win32process.ResumeThread(thread)
        status = "completed"
        while _winapi.WaitForSingleObject(process, 100) == 258:
            if _cancelled(cancelled):
                status = "cancelled"
                break
            if time.monotonic() >= deadline:
                status = "timed_out"
                break
        if status != "completed":
            win32job.TerminateJobObject(job, 1)
        _winapi.WaitForSingleObject(process, 5000)
        code = _winapi.GetExitCodeProcess(process)
    finally:
        if process is not None and _winapi.GetExitCodeProcess(process) == 259:
            _winapi.TerminateProcess(process, 1)
        job.Close()
        if write_fd is not None:
            os.close(write_fd)
        if reader:
            reader.join(5)
        else:
            os.close(read_fd)
        if thread is not None:
            _winapi.CloseHandle(thread)
        if process is not None:
            _winapi.CloseHandle(process)
    return {"status": status, "kind": "test", "passed": status == "completed" and code == 0,
            "exit_code": code, "output": output.decode("utf-8", "replace"),
            "output_truncated": count[0] > len(output), "elapsed_seconds": round(timeout - max(0, deadline - time.monotonic()), 2)}
