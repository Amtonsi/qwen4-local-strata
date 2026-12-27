"""Проверки диапазонов, очереди, паузы и восстановления соединения."""
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
import tempfile
import threading
import time
import unittest

from transfer import Transfer, atomic_json, exclusive, TransferError

REV = "a" * 40
BLOCK = 32768
FIXTURES = {
    "one.gguf": b"abc" * 8700,
    "two.gguf": b"def" * 71000,
    "three.gguf": b"ghijkl" * 12100,
}


@contextmanager
def server(fault=None, unavailable=None, wrong_range=False, slow=False):
    traces = []
    trace_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = self.path.rsplit("/", 1)[-1]
            key = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
            if name not in FIXTURES or not key:
                self.send_error(404)
                return
            start, end = map(int, key.groups())
            payload = FIXTURES[name]
            with trace_lock:
                traces.append((name, start, end))
            if unavailable and unavailable(name, start):
                self.send_error(503)
                return
            self.send_response(206)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Content-Range", f"bytes {start + int(wrong_range)}-{end}/{len(payload)}")
            self.end_headers()
            try:
                if fault and fault(name, start):
                    self.wfile.write(payload[start:start + 7013])
                    self.wfile.flush()
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                for offset in range(start, end + 1, 1024):
                    self.wfile.write(payload[offset:min(offset + 1024, end + 1)])
                    if slow:
                        time.sleep(0.013)
            except OSError:
                pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/{REV}", traces
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(3)


def config(path, host, names=FIXTURES):
    return {"destination": str(path / "out"), "revision": REV, "files": [
        {"name": name, "size": len(FIXTURES[name]), "sha256": hashlib.sha256(FIXTURES[name]).hexdigest(),
         "sources": [f"{host}/{name}"]} for name in names]}


class QueueTest(unittest.TestCase):
    def existing(self, loader):
        return [json.loads(x) for x in (loader.root / "transfer.jsonl").read_text(encoding="utf-8").splitlines()]

    def check_files(self, path, names=FIXTURES):
        for name in names:
            self.assertEqual(hashlib.sha256((path / "out" / name).read_bytes()).hexdigest(),
                             hashlib.sha256(FIXTURES[name]).hexdigest())

    def recover(self, before_second):
        faulted = threading.Event()

        def fail_once(name, start):
            if name == "two.gguf" and start == 0 and not faulted.is_set():
                faulted.set()
                return True
            return False

        with tempfile.TemporaryDirectory() as scratch, server(
                unavailable=fail_once if before_second else None,
                fault=None if before_second else fail_once) as (host, trace):
            path = Path(scratch)
            loader = Transfer(config(path, host), path / "state", BLOCK, 2)
            loader.run()
            self.assertEqual(loader.snapshot()["status"], "Готов")
            self.assertEqual(sum(name == "one.gguf" for name, _, _ in trace), 1)
            required = 0 if before_second else 7013
            self.assertIn(("two.gguf", required, BLOCK - 1), trace)
            self.check_files(path)
            self.assertEqual([x["file"] for x in self.existing(loader) if x["event"] == "verified"], list(FIXTURES))
            self.assertIn("retry", [x["event"] for x in self.existing(loader)])
            print(f"  до повтора: {len(FIXTURES['one.gguf']) + required} байт; второй с {required}; повторов первого: 0")
            for name in FIXTURES:
                print(f"  {name} SHA-256 {hashlib.sha256(FIXTURES[name]).hexdigest()}")

    def test_break_between_files(self):
        self.recover(before_second=True)

    def test_break_inside_second(self):
        self.recover(before_second=False)

    def test_restart_while_paused_and_restore_ready(self):
        for transport in ("python", "curl.exe"):
            with self.subTest(transport=transport):
                self.pause_and_restore(transport)

    def pause_and_restore(self, transport):
        with tempfile.TemporaryDirectory() as scratch, server(slow=True) as (host, trace):
            path = Path(scratch)
            queue = config(path, host, ["two.gguf"])
            queue["transport"] = transport
            loader = Transfer(queue, path / "state", BLOCK, 2)
            work = threading.Thread(target=loader.run)
            work.start()
            deadline = time.monotonic() + 5
            while not trace and time.monotonic() < deadline:
                time.sleep(0.01)
            time.sleep(0.13)
            loader.pause()
            work.join(5)
            self.assertFalse(work.is_alive())
            restarted = Transfer(queue, loader.root, BLOCK, 2)
            self.assertTrue(restarted.state["paused"])
            offset = restarted.state["received"]
            self.assertGreater(offset, 0)
            self.assertLess(offset, BLOCK)
            restarted.run()
            self.assertIn(("two.gguf", offset, BLOCK - 1), trace)
            self.check_files(path, ["two.gguf"])
            before = trace.copy()
            (loader.root / "state.json").write_bytes(b"{!!!")
            Transfer(queue, loader.root, BLOCK, 2).run()
            self.assertEqual(before, trace)
            print(f"  пауза и перезапуск: {offset} байт, продолжено c того же смещения")

    def test_mismatched_range_keeps_partial(self):
        for transport in ("python", "curl.exe"):
            with self.subTest(transport=transport):
                self.mismatched_range_keeps_partial(transport)

    def mismatched_range_keeps_partial(self, transport):
        with tempfile.TemporaryDirectory() as scratch, server(wrong_range=True) as (host, _):
            path = Path(scratch)
            queue = config(path, host, ["one.gguf"])
            queue["transport"] = transport
            loader = Transfer(queue, path / "state", BLOCK, 2)
            loader.run()
            self.assertEqual(loader.state["status"], "Ошибка")
            self.assertTrue((path / "out" / "one.gguf.part").exists())
            self.assertFalse((path / "out" / "one.gguf").exists())

    def test_checksum_error_keeps_full_partial(self):
        with tempfile.TemporaryDirectory() as scratch, server() as (host, _):
            path = Path(scratch)
            queue = config(path, host, ["one.gguf"])
            queue["files"][0]["sha256"] = "0" * 64
            loader = Transfer(queue, path / "state", BLOCK, 2)
            loader.run()
            self.assertEqual(loader.state["status"], "Ошибка")
            self.assertEqual((path / "out" / "one.gguf.part").stat().st_size, len(FIXTURES["one.gguf"]))

    def test_eight_streams_restore_a_failed_worker(self):
        broken = threading.Event()

        def fail(name, start):
            if name == "two.gguf" and start == 0 and not broken.is_set():
                broken.set()
                return True
            return False

        with tempfile.TemporaryDirectory() as scratch, server(fault=fail) as (host, trace):
            path = Path(scratch)
            queue = config(path, host)
            queue["fixed_workers"] = 8
            loader = Transfer(queue, path / "state", BLOCK // 2, 2)
            loader.run()
            self.assertEqual(loader.state["status"], "Готов")
            self.assertIn(("two.gguf", 7013, BLOCK // 2 - 1), trace)
            self.assertEqual(loader.state["selected"]["workers"], 8)
            self.check_files(path)

    def test_parallel_sources_keep_one_file_and_resume_a_broken_range(self):
        broken = threading.Event()

        def fail(name, offset):
            if name == "two.gguf" and offset == 0 and not broken.is_set():
                broken.set()
                return True
            return False

        with tempfile.TemporaryDirectory() as scratch, server(fault=fail) as (primary, first), server() as (mirror, second):
            path = Path(scratch)
            queue = config(path, primary, ["two.gguf"])
            queue["files"][0]["sources"].append(f"{mirror}/two.gguf")
            queue["fixed_workers"] = 8
            queue["parallel_hosts"] = ["127.0.0.1"]
            loader = Transfer(queue, path / "state", BLOCK // 2, 2)
            loader.run()
            self.assertEqual(loader.state["status"], "Готов")
            self.assertTrue(first)
            self.assertTrue(second)
            self.assertEqual(sum(start == 0 for _, start, _ in first + second), 1)
            self.assertIn(("two.gguf", 7013, BLOCK // 2 - 1), first + second)
            self.check_files(path, ["two.gguf"])


    def test_curl_round_switch_resumes_the_same_partial_block(self):
        class TwoRounds(Transfer):
            def transfer_file(self, item, partial, receipts, calibration, selected):
                complete = self.transfer_parallel_sources(
                    item, partial, receipts, (0,), workers=1, duration=0.15)
                self.first_progress = sum(self.progress.values())
                if complete or self.phase_stop.is_set():
                    raise AssertionError("Окно замера не вернуло управление корректно")
                return self.transfer_parallel_sources(item, partial, receipts, (0,), workers=1)

        with tempfile.TemporaryDirectory() as scratch, server(slow=True) as (host, trace):
            path = Path(scratch)
            queue = config(path, host, ["two.gguf"])
            queue["transport"] = "curl.exe"
            loader = TwoRounds(queue, path / "state", BLOCK, 2)
            loader.run()
            self.assertGreater(loader.first_progress, 0)
            self.assertLess(loader.first_progress, BLOCK)
            self.assertIn(("two.gguf", loader.first_progress, BLOCK - 1), trace)
            self.check_files(path, ["two.gguf"])

    def test_auto_selects_faster_source_from_bytes_written(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch)
            root = path / "state"
            queue = config(path, "https://slow.example/" + REV, ["two.gguf"])
            queue["files"][0]["sources"].append(
                "https://fast.example/" + REV + "/two.gguf")
            queue["automatic"] = True
            loader = Transfer(queue, root)
            loader.before = 0
            item = loader.items[0]
            chosen = []

            def measure(item, partial, receipts, indices, workers, duration, reference=0):
                if reference:
                    chosen.append((indices, workers))
                    return True
                amount = {8: 2_000_000, 12: 4_000_000}.get(workers, 1_000_000) if indices == (1,) else 1_000_000
                loader.progress[0] = loader.progress.get(0, 0) + amount
                return False

            with patch("transfer.time.monotonic", side_effect=range(100)), patch.object(
                loader, "transfer_parallel_sources", side_effect=measure
            ):
                self.assertTrue(loader.transfer_auto(item, path / "a.part", root))
            self.assertEqual(chosen, [((1,), 12)])
            self.assertEqual(loader.state["auto_selected"]["source"], "fast.example")


    def test_one_writer(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "instance.lock"
            with exclusive(path):
                with self.assertRaises(TransferError):
                    with exclusive(path):
                        self.fail("second writer")
            with exclusive(path):
                pass

    def test_revision_immutable(self):
        with tempfile.TemporaryDirectory() as scratch, server() as (host, _):
            path = Path(scratch)
            queue = config(path, host, ["one.gguf"])
            marker = path / "state/one.gguf.blocks"
            marker.mkdir(parents=True)
            atomic_json(marker / "identity", {"revision": "b" * 40})
            loader = Transfer(queue, path / "state", BLOCK, 2)
            loader.run()
            self.assertEqual(loader.state["status"], "Ошибка")
            self.assertIn("Ревизия", loader.state["detail"])


if __name__ == "__main__":
    unittest.main()
