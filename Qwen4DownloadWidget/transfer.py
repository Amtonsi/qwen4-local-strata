"""Загрузка зафиксированных ревизий с устойчивыми контрольными точками."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import hashlib
from http.client import HTTPException, parse_headers
import json
import math
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

MIB = 1024 ** 2
CHUNK = 16 * MIB
CHECKPOINT = MIB // 2
SAMPLE = MIB // 2


class TransferError(Exception):
    pass


class TemporaryError(TransferError):
    def __init__(self, message, delay=0):
        super().__init__(message)
        self.delay = delay


def atomic_json(path, value):
    temp = path.with_name(path.name + ".new")
    with temp.open("w", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.flush()
        os.fsync(out.fileno())
    # Антивирус и читающий журнал процесс могут кратковременно занять файл.
    for retry in range(8):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if retry == 7:
                raise
            time.sleep(0.025 * (retry + 1))


def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, UnicodeError):
        return fallback


@contextmanager
def exclusive(path):
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise TransferError("Задание уже открыто в другом окне.") from None
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def retry_after(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        if value:
            try:
                return max(0, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                pass
    return 0


@dataclass(frozen=True)
class Item:
    name: str
    size: int
    sha256: str
    sources: tuple

    @classmethod
    def from_json(cls, data, revision):
        item = cls(data["name"], data["size"], data["sha256"].lower(), tuple(data["sources"]))
        if (
            not re.fullmatch(r"[a-zA-Z0-9._-]+", item.name)
            or item.name.startswith(".")
            or item.size <= 0
            or not re.fullmatch(r"[a-f0-9]{64}", item.sha256)
            or not item.sources
        ):
            raise TransferError("Некорректный элемент очереди.")
        for url in item.sources:
            parts = urlsplit(url)
            local = parts.scheme == "http" and parts.hostname == "127.0.0.1"
            if (
                (parts.scheme != "https" and not local)
                or parts.username or parts.password or parts.query or parts.fragment
                or revision not in parts.path.split("/")
            ):
                raise TransferError("Источнику нужна постоянная ссылка на выбранную ревизию.")
        return item


class Transfer:
    def __init__(self, config, root, block_size=CHUNK, timeout=20):
        self.root = root
        self.dest = Path(os.path.expandvars(config["destination"]))
        self.dest.mkdir(parents=True, exist_ok=True)
        self.root.mkdir(parents=True, exist_ok=True)
        self.revision = config["revision"]
        if not re.fullmatch(r"[a-f0-9]{40}", self.revision):
            raise TransferError("Очереди нужен полный идентификатор ревизии.")
        self.items = [Item.from_json(item, self.revision) for item in config["files"]]
        if not self.items or len({item.name.lower() for item in self.items}) != len(self.items):
            raise TransferError("Очередь пуста или содержит дубликаты.")
        self.total = sum(item.size for item in self.items)
        self.block_size = block_size
        self.timeout = timeout
        self.transport = config.get("transport", "python")
        if self.transport not in ("python", "curl.exe"):
            raise TransferError("Неизвестный способ загрузки.")
        self.curl = Path(os.environ["SystemRoot"]) / "System32" / "curl.exe"
        if self.transport == "curl.exe" and not self.curl.is_file():
            raise TransferError("Системный curl.exe не найден.")
        self.curl_processes = set()
        self.preferred_host = config.get("preferred_host")
        self.parallel_hosts = config.get("parallel_hosts", [])
        self.source_test = False
        self.fixed_workers = config.get("fixed_workers")
        if self.fixed_workers is not None and self.fixed_workers not in (1, 2, 4, 8, 12, 16):
            raise TransferError("Допустимое число потоков: 1, 2, 4, 8, 12 или 16.")
        self.stop = threading.Event()
        self.phase_stop = threading.Event()
        self.automatic = config.get("automatic", False)
        self.lock = threading.RLock()
        self.state_path = root / "state.json"
        self.state = read_json(self.state_path, {})
        self.pause_path = root / "pause.json"
        pause = read_json(self.pause_path, {})
        if pause.get("paused"):
            self.state.update(paused=True, pause_origin=pause.get("origin"), status="На паузе")
        self.diagnostic_pause = 0
        self.diagnostic_drop = False
        self.progress = {}
        self.progress_save = 0
        self.state.update({"total": self.total, "revision": self.revision,
                           "count": len(self.items), "speed": 0, "eta": None, "transport": self.transport})

    def log(self, event, **fields):
        with self.lock, (self.root / "transfer.jsonl").open("a", encoding="utf-8") as log:
            row = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event, **fields}
            log.write(json.dumps(row, ensure_ascii=False) + "\n")

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)
            atomic_json(self.state_path, self.state)

    def snapshot(self):
        with self.lock:
            return self.state.copy()

    def publish_progress(self, offset, length):
        with self.lock:
            self.progress[offset] = length
            received = self.before + sum(self.progress.values())
            if self.diagnostic_pause and received >= self.diagnostic_pause and not self.stop.is_set():
                self.diagnostic_pause = 0
                self.pause(origin="diagnostic")
                return
            if self.stop.is_set():
                return
            now = time.monotonic()
            if now - self.progress_save < 0.35:
                return
            self.progress_save = now
            elapsed = now - self.speed_at
            if elapsed >= 8:
                self.speed = (received - self.speed_bytes) / elapsed
                self.speed_bytes, self.speed_at = received, now
            self.update(received=received, speed=round(self.speed), last_data_at=time.time(),
                        eta=round((self.total - received) / self.speed) if self.speed > 0 else None)

    def pause(self, origin="user"):
        with self.lock:
            if self.stop.is_set():
                return
            self.stop.set()
            atomic_json(self.pause_path, {"paused": True, "origin": origin})
            self.update(paused=True, pause_origin=origin, status="На паузе", speed=0, eta=None)
            self.log("pause_requested", origin=origin)
            self.stop_curl()

    def stop_curl(self):
        with self.lock:
            for process in self.curl_processes:
                if process.poll() is None:
                    process.terminate()

    def stopping_transfer(self):
        return self.stop.is_set() or self.phase_stop.is_set()

    @staticmethod
    def hash_region(stream, length, digest):
        while length:
            data = stream.read(min(MIB, length))
            if not data:
                raise TransferError("Участок файла короче контрольной точки.")
            digest.update(data)
            length -= len(data)

    def check_full(self, path, item):
        if path.stat().st_size != item.size:
            return False
        self.update(status="Проверяется", speed=0, eta=None, checksum=0)
        digest = hashlib.sha256()
        checked = 0
        last = 0
        with path.open("rb") as stream:
            while data := stream.read(4 * MIB):
                if self.stop.is_set():
                    return None
                digest.update(data)
                checked += len(data)
                now = time.monotonic()
                if now - last > 0.3:
                    self.update(checksum=checked * 100 / item.size)
                    last = now
        return digest.hexdigest() == item.sha256

    @contextmanager
    def curl_range(self, url, item, start, end):
        protocol = "=https" if urlsplit(url).scheme == "https" else "=http"
        command = [
            str(self.curl), "--disable", "--silent", "--no-buffer", "--include",
            "--location", "--max-redirs", "5", "--suppress-connect-headers",
            "--proto", protocol, "--proto-redir", protocol,
            "--connect-timeout", str(self.timeout), "--speed-time", str(self.timeout),
            "--speed-limit", "1", "--header", "Accept-Encoding: identity",
            "--user-agent", "Qwen4-Download-Widget/1.0",
            "--range", f"{start}-{end}", "--output", "-", url,
        ]
        with self.lock:
            if self.stopping_transfer():
                raise TemporaryError("Загрузка приостановлена")
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            self.curl_processes.add(process)
        try:
            stream = process.stdout
            for _ in range(8):
                line = stream.readline(160)
                if not line.startswith(b"HTTP/"):
                    code = process.poll()
                    if code is None:
                        try:
                            code = process.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
                    raise TemporaryError(f"curl.exe не получил HTTP-ответ (код {code})")
                fields = line.split()
                if len(fields) < 2 or not fields[1].isdigit():
                    raise TransferError("curl.exe вернул некорректный HTTP-ответ")
                status = int(fields[1])
                try:
                    headers = parse_headers(stream)
                except HTTPException as error:
                    raise TemporaryError("Не удалось прочитать HTTP-заголовки curl.exe") from error
                if status not in (100, 102, 103, 301, 302, 303, 307, 308):
                    break
            else:
                raise TemporaryError("curl.exe: слишком много перенаправлений")
            if status in (403, 408, 425, 429, 500, 502, 503, 504):
                raise TemporaryError(f"curl.exe: HTTP {status}", retry_after(headers.get("Retry-After")))
            if not self.valid_range(status, headers, item, start, end):
                raise TransferError(f"Источник вернул несовместимый диапазон (HTTP {status}).")
            yield stream
        finally:
            with self.lock:
                self.curl_processes.discard(process)
                if process.poll() is None:
                    process.terminate()
            process.stdout.close()
            process.wait()

    @staticmethod
    def valid_range(status, headers, item, start, end):
        return (status == 206 and headers.get("Content-Range") == f"bytes {start}-{end}/{item.size}"
                and headers.get("Content-Encoding", "identity") == "identity"
                and headers.get("Content-Length", str(end - start + 1)) == str(end - start + 1))


    def range_response(self, url, item, start, end):
        if self.transport == "curl.exe":
            return self.curl_range(url, item, start, end)
        request = Request(url, headers={"Range": f"bytes={start}-{end}",
                                        "Accept-Encoding": "identity",
                                        "User-Agent": "Qwen4-Download-Widget/1.0"})
        try:
            resp = urlopen(request, timeout=self.timeout)
        except HTTPError as error:
            try:
                if error.code in (403, 408, 425, 429, 500, 502, 503, 504):
                    raise TemporaryError(f"HTTP {error.code}", retry_after(error.headers.get("Retry-After"))) from None
                raise TransferError(f"HTTP {error.code}") from None
            finally:
                error.close()
        except (OSError, HTTPException) as error:
            reason = getattr(error, "reason", error)
            detail = type(reason).__name__
            if (getattr(reason, "winerror", None) or getattr(reason, "errno", None)) is not None:
                detail += f" Windows {getattr(reason, 'winerror', None) or reason.errno}"
            raise TemporaryError(detail) from None
        if not self.valid_range(resp.status, resp.headers, item, start, end):
            code = resp.status
            resp.close()
            raise TransferError(f"Источник вернул несовместимый диапазон (HTTP {code}).")
        return resp

    def load_progress(self, partial, receipts, item):
        if not partial.exists():
            if next(receipts.glob("*.json"), None):
                raise TransferError("Файл .part отсутствует при наличии контрольных точек.")
            with partial.open("xb"):
                pass
        progress = {}
        with partial.open("rb") as stream:
            for marker in sorted(receipts.glob("*.json"), key=lambda p: int(p.stem)):
                offset = int(marker.stem)
                record = read_json(marker, {})
                length = record.get("bytes", 0)
                if not isinstance(length, int) or not 0 < length <= min(self.block_size, item.size - offset):
                    self.log("damaged_receipt", file=item.name, offset=offset)
                    continue
                digest = hashlib.sha256()
                stream.seek(offset)
                try:
                    self.hash_region(stream, length, digest)
                except TransferError:
                    self.log("damaged_block", file=item.name, offset=offset)
                    continue
                if digest.hexdigest() == record.get("sha256"):
                    progress[offset] = length
                else:
                    self.log("damaged_block", file=item.name, offset=offset)
        return progress

    def block(self, partial, receipts, item, offset, length, url, sample_size):
        if self.stopping_transfer():
            return 0
        previous = self.progress.get(offset, 0)
        count = previous
        if sample_size:
            length = min(length, previous + sample_size)
        start, end = offset + previous, offset + length - 1
        marker = receipts / f"{offset}.json"
        if start > end:
            return 0
        with partial.open("r+b", buffering=0) as stream:
            digest = hashlib.sha256()
            stream.seek(offset)
            self.hash_region(stream, previous, digest)
            self.log("range", file=item.name, start=start, end=end, source=urlsplit(url).hostname,
                     transport=self.transport)
            saved = previous

            def checkpoint():
                nonlocal saved
                if count == saved:
                    return
                os.fsync(stream.fileno())
                atomic_json(marker, {"bytes": count, "sha256": digest.hexdigest()})
                saved = count
                self.publish_progress(offset, count)

            try:
                with self.range_response(url, item, start, end) as response:
                    while count < length and not self.stopping_transfer():
                        try:
                            data = response.read1(min(256 * 1024, length - count))
                        except (OSError, HTTPException) as error:
                            raise TemporaryError(type(error).__name__) from None
                        if not data:
                            if self.stopping_transfer():
                                break
                            raise TemporaryError("Преждевременный конец диапазона")
                        wrote = stream.write(data)
                        if wrote:
                            digest.update(data[:wrote])
                            count += wrote
                        if count - saved >= CHECKPOINT:
                            checkpoint()
                        if count < length and count - previous >= CHECKPOINT and self.diagnostic_drop and not self.stop.is_set():
                            with self.lock:
                                if self.diagnostic_drop:
                                    self.diagnostic_drop = False
                                    self.log("diagnostic_disconnect", file=item.name, next_byte=offset + count)
                                    response.close()
                                    raise TemporaryError("Диагностический разрыв соединения")
                        if wrote != len(data):
                            raise TransferError("На диск записана только часть блока.")
            except TemporaryError:
                if not self.stopping_transfer():
                    raise
            finally:
                checkpoint()
        return count - previous

    def pending(self, item, limit, sample=False, active=()):
        blocks = []
        offsets = range(0, item.size, self.block_size)
        if sample:
            # Для разных режимов используем свободные диапазоны, сведения о них остаются в .part.
            offsets = sorted(offsets, key=lambda offset: (offset in self.progress, offset))
        for offset in offsets:
            length = min(self.block_size, item.size - offset)
            if offset not in active and self.progress.get(offset, 0) < length:
                blocks.append((offset, length))
                if len(blocks) == limit:
                    break
        return blocks

    def transfer_fixed(self, item, partial, receipts, source):
        """Пополняет очередь сразу после завершения любого диапазона."""
        workers = self.fixed_workers
        active = {}
        failures = 0
        cooldown = 0.0
        rejected = set()
        detail = ""
        displayed = None
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while not self.stop.is_set():
                now = time.monotonic()
                host = urlsplit(item.sources[source]).hostname
                if now >= cooldown and len(active) < workers:
                    offsets = {offset for offset, _ in active.values()}
                    for offset, length in self.pending(item, workers - len(active), active=offsets):
                        task = pool.submit(self.block, partial, receipts, item, offset, length,
                                           item.sources[source], 0)
                        active[task] = (offset, source)
                    if not active:
                        return True

                if not active:
                    status = ("Ожидание сети", workers, host, detail)
                    if status != displayed:
                        self.update(status=status[0], workers=workers, source=host, detail=detail,
                                    speed=0, eta=None)
                        displayed = status
                    self.stop.wait(max(0, min(1, cooldown - now)))
                    continue

                status = ("Загружается", workers, host, "")
                if status != displayed:
                    self.update(status=status[0], workers=workers, source=host, detail="",
                                phase="Максимальная скорость")
                    displayed = status
                done, _ = wait(active, timeout=0.35, return_when=FIRST_COMPLETED)
                for task in done:
                    offset, served_by = active.pop(task)
                    try:
                        sent = task.result()
                        if sent and now >= cooldown:
                            failures = 0
                    except TemporaryError as error:
                        failed_at = time.monotonic()
                        new_attempt = failed_at >= cooldown
                        if new_attempt:
                            failures += 1
                        delay = max(error.delay, min(90, 2 ** min(failures, 7)) if new_attempt else 0)
                        detail = str(error)
                        cooldown = max(cooldown, failed_at + delay)
                        self.log("retry", file=item.name, offset=offset,
                                 source=urlsplit(item.sources[served_by]).hostname,
                                 reason=detail, seconds=delay, workers=workers)
                        if (new_attempt and failures >= 2 and served_by == source
                                and len(item.sources) > 1 and not self.source_test):
                            source = next((idx for idx in range(len(item.sources))
                                           if idx != source and idx not in rejected), source)
                    except TransferError as error:
                        rejected.add(served_by)
                        if self.source_test or len(rejected) == len(item.sources):
                            raise
                        if served_by == source:
                            source = next(idx for idx in range(len(item.sources)) if idx not in rejected)
                        self.log("source_incompatible", file=item.name, offset=offset, reason=str(error),
                                 host=urlsplit(item.sources[served_by]).hostname)
        return False

    def transfer_parallel_sources(self, item, partial, receipts, indices, *, workers=None, duration=None, reference=0):
        """Скачивает разные диапазоны с проверенных зеркал в один .part."""
        workers = workers or self.fixed_workers
        started = time.monotonic()
        checkpoint_time, checkpoint_bytes = started, sum(self.progress.values())
        slow_windows = 0
        last_data_time, last_amount = started, checkpoint_bytes
        active = {}
        blocked = set()
        delay_until = dict.fromkeys(indices, 0.0)
        failures = dict.fromkeys(indices, 0)
        hosts = {i: urlsplit(item.sources[i]).hostname for i in indices}
        last_status = None
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while not self.stop.is_set():
                now = time.monotonic()
                if reference:
                    with self.lock:
                        amount = sum(self.progress.values())
                    if amount != last_amount:
                        last_data_time, last_amount = now, amount
                    if now - checkpoint_time >= 120:
                        rate = (amount - checkpoint_bytes) / (now - checkpoint_time) / 1e6
                        slow_windows = slow_windows + 1 if rate < reference * 0.65 else 0
                        checkpoint_time, checkpoint_bytes = now, amount
                stale = reference > 0 and now - last_data_time >= 45
                if duration is not None and (now - started >= duration or slow_windows >= 2 or stale):
                    self.phase_stop.set()
                    self.stop_curl()
                    break
                available = [index for index in indices if index not in blocked and now >= delay_until[index]]
                while available and len(active) < workers:
                    offsets = {position for position, _ in active.values()}
                    pending = self.pending(item, 1, active=offsets)
                    if not pending:
                        if not active:
                            return True
                        break
                    load = {i: sum(origin == i for _, origin in active.values()) for i in available}
                    source = min(available, key=load.get)
                    position, length = pending[0]
                    future = pool.submit(self.block, partial, receipts, item, position, length,
                                         item.sources[source], 0)
                    active[future] = (position, source)
                remaining = [index for index in indices if index not in blocked]
                status = "Загружается" if active else "Ожидание сети"
                if status != last_status:
                    self.update(status=status, workers=workers, source=" + ".join(hosts[i] for i in remaining),
                                detail="", **({"speed": 0, "eta": None} if not active else {}))
                    last_status = status
                if not active:
                    self.stop.wait(0.5)
                    continue
                done, _ = wait(active, timeout=0.35, return_when=FIRST_COMPLETED)
                for future in done:
                    position, source = active.pop(future)
                    try:
                        if future.result():
                            failures[source] = 0
                    except TemporaryError as error:
                        failed_at = time.monotonic()
                        new_attempt = failed_at >= delay_until[source]
                        if new_attempt:
                            failures[source] += 1
                        cooldown = max(error.delay, min(60, 2 ** min(failures[source], 6)) if new_attempt else 0)
                        delay_until[source] = max(delay_until[source], failed_at + cooldown)
                        self.log("retry", file=item.name, offset=position, source=hosts[source],
                                 reason=str(error), seconds=cooldown, workers=workers)
                    except TransferError as error:
                        blocked.add(source)
                        self.log("source_incompatible", file=item.name, offset=position,
                                 host=hosts[source], reason=str(error))
                        if len(blocked) == len(indices):
                            raise
        self.phase_stop.clear()
        return False

    def transfer_auto(self, item, partial, receipts):
        """Сравнивает полезные байты, записанные на диск, в одинаковых окнах."""
        hosts = tuple(urlsplit(url).hostname for url in item.sources)
        while not self.stop.is_set():
            measured = []
            disqualified = set()
            self.log("auto_scan", file=item.name, transport=self.transport)

            def probe(indices, workers, seconds=20):
                description = " + ".join(hosts[i] for i in indices)
                self.update(auto_phase="Подбор", source=description, workers=workers,
                            speed=0, eta=None)
                self.speed_bytes = self.before + sum(self.progress.values())
                self.speed_at, self.speed = time.monotonic(), 0
                before, began = self.speed_bytes, self.speed_at
                incompatible = False
                try:
                    complete = self.transfer_parallel_sources(
                        item, partial, receipts, indices, workers=workers, duration=seconds)
                except TransferError as error:
                    complete, incompatible = False, True
                    self.log("auto_incompatible", file=item.name, source=description,
                             workers=workers, reason=str(error))
                    if len(indices) == 1:
                        disqualified.add(indices[0])
                elapsed = time.monotonic() - began
                amount = self.before + sum(self.progress.values()) - before
                if not self.stop.is_set():
                    row = {"indices": indices, "source": description, "workers": workers,
                           "bytes": amount, "seconds": round(elapsed, 2),
                           "MBps": round(amount / max(elapsed, 0.001) / 1e6, 4),
                           "incompatible": incompatible}
                    measured.append(row)
                    self.log("auto_sample", file=item.name, **row)
                    self.update(auto_samples=measured.copy())
                return complete

            for index in range(len(hosts)):
                if self.stop.is_set():
                    return False
                if probe((index,), 8):
                    return True
            eligible = [row for row in measured if not row["incompatible"]]
            if not eligible:
                raise TransferError("Ни один источник не вернул диапазон заявленного файла.")
            best = max(eligible, key=lambda row: row["MBps"])
            if best["bytes"]:
                candidates = [(row["indices"], count) for row in eligible
                              for count in (2, 4, 12, 16)]
                independent = tuple(i for i, host in enumerate(hosts)
                                    if host != "hf-mirror.com" and i not in disqualified)
                if len(independent) > 1:
                    candidates.extend((independent, count) for count in (2, 4, 8, 12, 16))
                for indices, workers in candidates:
                    if self.stop.is_set():
                        return False
                    if probe(indices, workers, seconds=12):
                        return True
                finalists = sorted((row for row in measured if not row["incompatible"]),
                                   key=lambda row: (-row["MBps"], row["workers"]))[:2]
                first_repeat = len(measured)
                for row in finalists:
                    if self.stop.is_set():
                        return False
                    if probe(row["indices"], row["workers"], seconds=40):
                        return True
                repeats = [row for row in measured[first_repeat:] if not row["incompatible"]]
                if repeats:
                    best = max(repeats, key=lambda row: (row["MBps"], -row["workers"]))
            if self.stop.is_set():
                return False
            self.update(auto_phase="Лучший режим", auto_selected=best,
                        source=best["source"], workers=best["workers"])
            self.log("auto_selected", file=item.name, **best)
            try:
                if self.transfer_parallel_sources(item, partial, receipts, best["indices"],
                                                  workers=best["workers"],
                                                  duration=1800 if best["bytes"] else 30,
                                                  reference=best["MBps"]):
                    return True
            except TransferError as error:
                self.log("auto_recheck", file=item.name, source=best["source"], reason=str(error))
        return False


    def transfer_file(self, item, partial, receipts, calibration, selected):
        if self.automatic and not self.fixed_workers and not self.source_test:
            return self.transfer_auto(item, partial, receipts)
        source = int(selected.get("source", 0))
        workers = int(selected.get("workers", 1))
        if self.fixed_workers:
            workers = self.fixed_workers
            matches = [row for row in calibration if row.get("workers") == workers
                       and row.get("source") in item.sources]
            if matches:
                source = item.sources.index(max(matches, key=lambda row: row["MBps"])["source"])
            if self.preferred_host:
                source = next((idx for idx, url in enumerate(item.sources)
                               if urlsplit(url).hostname == self.preferred_host), source)
            selected = {"source": source, "workers": workers, "manual": True}
            self.update(selected=selected)
            self.log("fixed_workers", file=item.name, workers=workers, host=urlsplit(item.sources[source]).hostname)
            mixed = [i for i, url in enumerate(item.sources)
                     if urlsplit(url).hostname in self.parallel_hosts]
            if len(mixed) > 1 and not self.source_test:
                return self.transfer_parallel_sources(item, partial, receipts, mixed)
            return self.transfer_fixed(item, partial, receipts, source)
        retry = 0
        unavailable = set()
        while not self.stop.is_set():
            host = urlsplit(item.sources[source]).hostname
            tested = {(r["source"], r["workers"]) for r in calibration}
            plan = [(idx, n) for idx in range(len(item.sources)) for n in (1, 2, 4, 8)
                    if idx not in unavailable and (item.sources[idx], n) not in tested] if not selected else []
            requested = plan[0][1] if plan and retry < 2 else workers
            if plan:
                source = plan[0][0]
                host = urlsplit(item.sources[source]).hostname
            blocks = self.pending(item, requested, sample=bool(plan))
            if not blocks:
                return True
            parallel = min(requested, len(blocks))
            self.update(status="Загружается", workers=parallel, source=host,
                        phase="Замер скорости" if plan else "Максимальная скорость")
            tick = time.monotonic()
            try:
                with ThreadPoolExecutor(max_workers=parallel) as pool:
                    futures = [pool.submit(self.block, partial, receipts, item, off, size,
                                           item.sources[source], SAMPLE if plan else 0) for off, size in blocks]
                    transferred = sum(task.result() for task in futures)
            except TemporaryError as error:
                retry += 1
                workers = max(1, parallel // 2)
                delay = max(error.delay, min(90, 2 ** min(retry, 7)))
                self.update(status="Ожидание сети", detail=str(error), workers=workers, speed=0, eta=None)
                self.log("retry", file=item.name, source=host, reason=str(error), seconds=delay, workers=workers)
                if self.stop.wait(delay):
                    return False
                if len(item.sources) > 1 and retry % 2 == 0:
                    source = (source + 1) % len(item.sources)
                continue
            except TransferError as error:
                # Другой подтверждённый источник может корректно отдавать те же диапазоны.
                unavailable.add(source)
                if len(unavailable) == len(item.sources):
                    raise
                source = next(idx for idx in range(len(item.sources)) if idx not in unavailable)
                workers = 1
                selected = {"source": source, "workers": workers}
                self.update(selected=selected)
                self.log("source_incompatible", file=item.name, host=host, reason=str(error))
                continue
            elapsed = time.monotonic() - tick
            if self.stop.is_set():
                return False
            retry = 0
            if plan and transferred and parallel == requested:
                row = {"source": item.sources[source], "workers": requested, "bytes": transferred,
                       "seconds": round(elapsed, 4), "MBps": round(transferred / elapsed / 1e6, 3)}
                calibration.append(row)
                self.log("benchmark", file=item.name, host=host, **row)
                self.update(benchmarks=calibration)
                if len(calibration) == 4 * len(item.sources):
                    best = max(calibration, key=lambda sample: sample["MBps"])
                    source = item.sources.index(best["source"])
                    workers = best["workers"]
                    selected = {"source": source, "workers": workers}
                    self.update(selected=selected)
                    self.log("selected", file=item.name, workers=workers, MBps=best["MBps"],
                             host=urlsplit(item.sources[source]).hostname)
            elif transferred:
                best = max((x["MBps"] for x in calibration), default=0)
                slow = transferred >= self.block_size and elapsed >= 1 and transferred / elapsed / 1e6 < best * 0.45
                self.slow_windows = self.slow_windows + 1 if slow else 0
                if self.slow_windows >= 4:
                    self.slow_windows = 0
                    calibration.clear()
                    selected = {}
                    self.update(selected={}, benchmarks=[])
                    self.log("recalibration", file=item.name)
        return False

    def run(self):
        try:
            with self.lock:
                if self.stop.is_set():
                    return
                atomic_json(self.pause_path, {"paused": False})
                self.update(paused=False, pause_origin=None, detail="", status="В очереди")
            self.before = 0
            self.slow_windows = 0
            for index, item in enumerate(self.items, 1):
                if self.stop.is_set():
                    break
                self.update(file=item.name, index=index, ready=index - 1, received=self.before,
                            checksum=0, status="В очереди", speed=0, eta=None)
                partial = self.dest / (item.name + ".part")
                final = self.dest / item.name
                identity = {"name": item.name, "size": item.size, "sha256": item.sha256,
                            "revision": self.revision, "block_size": self.block_size}
                receipts = self.root / (item.name + ".blocks")
                receipts.mkdir(exist_ok=True)
                meta = receipts / "identity"
                verified = receipts / "verified"
                if meta.exists() and read_json(meta, None) != identity:
                    raise TransferError("Ревизия, размер или SHA-256 частичного файла изменились.")
                if not meta.exists():
                    if partial.exists():
                        raise TransferError("У .part отсутствует подтверждение его ревизии.")
                    atomic_json(meta, identity)
                if final.is_file():
                    st = final.stat()
                    stamp = {"identity": identity, "size": st.st_size, "mtime_ns": st.st_mtime_ns}
                    if read_json(verified, None) != stamp:
                        ok = self.check_full(final, item)
                        if ok is None:
                            break
                        if not ok:
                            raise TransferError("Готовый файл не прошёл проверку SHA-256.")
                        atomic_json(verified, stamp)
                    self.log("verified_reused", file=item.name, sha256=item.sha256)
                else:
                    self.update(status="Проверяется", phase="Проверка сохранённых блоков")
                    self.progress = self.load_progress(partial, receipts, item)
                    earlier = sum(self.progress.values())
                    self.update(received=self.before + earlier)
                    self.log("resume", file=item.name, bytes=earlier)
                    if shutil.disk_usage(self.dest).free < item.size - earlier + 64 * MIB:
                        need = item.size - earlier + 64 * MIB - shutil.disk_usage(self.dest).free
                        raise TransferError(f"Освободите ещё {math.ceil(need / MIB)} МиБ на диске.")
                    self.speed_bytes, self.speed_at = self.before + earlier, time.monotonic()
                    self.speed = 0
                    tracking = receipts / "speed"
                    cache = read_json(tracking, {})
                    if self.state.get("calibration_file") == item.name:
                        calibration = self.state.get("benchmarks", [])
                        selected = self.state.get("selected", {})
                    else:
                        calibration, selected = cache.get("benchmarks", []), cache.get("selected", {})
                    self.update(calibration_file=item.name, benchmarks=calibration, selected=selected)
                    finished = self.transfer_file(item, partial, receipts, calibration, selected)
                    atomic_json(tracking, {"benchmarks": self.state["benchmarks"], "selected": self.state["selected"]})
                    if not finished:
                        self.update(received=self.before + sum(self.progress.values()))
                        break
                    self.update(received=self.before + item.size)
                    ok = self.check_full(partial, item)
                    if ok is None:
                        break
                    if not ok:
                        raise TransferError("SHA-256 не совпал. Файл .part и журнал сохранены.")
                    os.replace(partial, final)
                    st = final.stat()
                    atomic_json(verified, {"identity": identity, "size": st.st_size, "mtime_ns": st.st_mtime_ns})
                    self.log("verified", file=item.name, bytes=item.size, sha256=item.sha256)
                self.before += item.size
                self.update(ready=index, received=self.before, checksum=100, status="Готов", speed=0, eta=None)
            if self.stop.is_set():
                self.update(status="На паузе", paused=True, speed=0, eta=None)
                self.log("paused", file=self.state.get("file"), bytes=self.state.get("received", 0))
        except (OSError, TransferError, ValueError) as error:
            message = str(error) if isinstance(error, TransferError) else f"{type(error).__name__} ({getattr(error, 'errno', '')})"
            self.update(status="Ошибка", detail=message, speed=0, eta=None)
            self.log("error", reason=message)
