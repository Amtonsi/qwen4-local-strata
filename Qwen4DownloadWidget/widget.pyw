"""Независимый интерфейс очереди Qwen4 для рабочего стола Windows."""
import argparse
import os
from pathlib import Path
import sys
import time
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from transfer import Transfer, TransferError, exclusive, read_json

HOME = Path(__file__).resolve().parent
BG, PANEL, TEXT, MUTED, ACCENT = "#15171c", "#22252d", "#f3f4f6", "#acb4c3", "#92c8ab"


def duration(seconds):
    if seconds is None:
        return "—"
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class Widget:
    def __init__(self, window, transfer, config):
        self.window = window
        self.transfer = transfer
        self.task = None
        window.title("Загрузка Qwen4")
        window.geometry("440x435")
        window.minsize(420, 415)
        window.configure(bg=BG)
        self.label("Загрузка Qwen4", 20, TEXT, "bold").pack(anchor="w", padx=20, pady=(16, 2))
        self.label(config["title"], 11, MUTED).pack(anchor="w", padx=20)
        self.status = self.label("", 13, ACCENT, "bold")
        self.status.pack(anchor="w", padx=20, pady=(14, 3))
        self.file = self.label("", 9, TEXT, wraplength=395, justify="left")
        self.file.pack(anchor="w", padx=20)
        style = ttk.Style(window)
        style.theme_use("clam")
        style.configure("Transfer.Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL,
                        bordercolor=PANEL, lightcolor=ACCENT, darkcolor=ACCENT)
        self.bar = ttk.Progressbar(window, style="Transfer.Horizontal.TProgressbar", maximum=100)
        self.bar.pack(fill="x", padx=20, pady=(12, 6))
        self.volume = self.label("", 10, TEXT)
        self.volume.pack(anchor="w", padx=20)
        self.info = self.label("", 10, MUTED, wraplength=395, justify="left")
        self.info.pack(anchor="w", padx=20, pady=(3, 4))
        self.detail = self.label("", 9, MUTED, wraplength=395, justify="left")
        self.detail.pack(anchor="w", padx=20)
        controls = tk.Frame(window, bg=BG)
        controls.pack(side="bottom", fill="x", padx=20, pady=(10, 16))
        self.main = self.button(controls, "Скачать", self.action, True)
        self.main.grid(row=0, column=0, sticky="ew", columnspan=3, pady=(0, 8), ipady=5)
        controls.columnconfigure(0, weight=1)
        controls.columnconfigure(1, weight=1)
        controls.columnconfigure(2, weight=2)
        self.button(controls, "Папка", lambda: os.startfile(transfer.dest)).grid(row=1, column=0, sticky="ew", padx=(0, 4))
        self.button(controls, "Журнал", self.open_log).grid(row=1, column=1, sticky="ew", padx=4)
        self.button(controls, "Сохранить и выйти", self.close).grid(row=1, column=2, sticky="ew", padx=(4, 0))
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def label(self, text, size, color, weight="normal", **kwargs):
        return tk.Label(self.window, text=text, font=("Segoe UI", size, weight), bg=BG, fg=color, **kwargs)

    def button(self, parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command, cursor="hand2", font=("Segoe UI", 10),
                         bg=ACCENT if primary else PANEL, fg=BG if primary else TEXT, relief="flat",
                         activebackground="#b6ddc8" if primary else "#373c48", activeforeground=BG if primary else TEXT,
                         highlightthickness=2, highlightbackground=BG, highlightcolor=ACCENT, takefocus=True, padx=6, pady=4)

    def open_log(self):
        self.transfer.log("log_opened")
        os.startfile("notepad.exe", arguments=f'"{self.transfer.root / "transfer.jsonl"}"')

    def running(self):
        return self.task is not None and self.task.is_alive()

    def action(self):
        if self.running():
            if not self.transfer.stop.is_set():
                self.transfer.pause()
        elif self.transfer.snapshot().get("ready") != len(self.transfer.items):
            self.transfer.stop.clear()
            self.task = threading.Thread(target=self.transfer.run, name="qwen4-transfer")
            self.task.start()
        self.render()

    def close(self):
        if self.running():
            if not self.transfer.stop.is_set():
                self.transfer.pause()
            self.main.configure(state="disabled")
            self.window.after(150, self.close)
        else:
            self.window.destroy()

    def render(self):
        state = self.transfer.snapshot()
        status = state.get("status", "В очереди")
        running = self.running()
        if not running and status in ("Загружается", "Ожидание сети", "Проверяется"):
            status = "На паузе"
        self.status.configure(text=status)
        name = state.get("file", self.transfer.items[0].name)
        self.file.configure(text=f'{state.get("index", 1)}/{state["count"]}  {name}')
        done, full = state.get("received", 0), state["total"]
        pct = min(100, 100 * done / full)
        self.bar["value"] = state.get("checksum", 0) if status == "Проверяется" else pct
        self.volume.configure(text=f'{pct:.1f}%   ·   {done/1e9:.3f} / {full/1e9:.3f} ГБ   ·   Файлы {state.get("ready", 0)}/{state["count"]}')
        fresh = time.time() - state.get("last_data_at", 0) < 14
        speed = state.get("speed", 0) if running and status == "Загружается" and fresh else 0
        eta = f'   ·   Осталось ≈ {duration(state["eta"])}' if speed and state.get("eta") is not None else ""
        phase = f'Потоки {state.get("workers", "—")}' if running else "Потоки —"
        self.info.configure(text=f'{"%.2f МБ/с" % (speed/1e6) if speed else "— МБ/с"}   ·   {phase}{eta}')
        detail = state.get("detail", "") if status in ("Ошибка", "Ожидание сети") else ("Загрузка через curl.exe" if state.get("transport") == "curl.exe" else "Максимальная скорость")
        if status == "Проверяется":
            detail = f'SHA-256   {state.get("checksum", 0):.1f}%'
        if status == "Загружается" and state.get("auto_phase"):
            detail = f'{state["auto_phase"]} · {state.get("source", "")}'
        self.detail.configure(text=detail)
        label = ("Сохранение…" if self.transfer.stop.is_set() else "Пауза") if running else {
            "На паузе": "Продолжить", "Ошибка": "Повторить", "Готов": "Готово"}.get(status, "Скачать")
        self.main.configure(text=label, state="disabled" if label in ("Готово", "Сохранение…") else "normal")

    def refresh(self):
        self.render()
        self.window.after(350, self.refresh)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", action="store_true")
    parser.add_argument('--checkpoint-mib', type=int, default=0)
    parser.add_argument('--resume-diagnostic', action='store_true')
    parser.add_argument('--resume-maintenance', action='store_true')
    parser.add_argument('--test-source')
    parser.add_argument('--test-workers', type=int, choices=(8, 12, 16))
    parser.add_argument('--test-parallel-sources', action='store_true')
    args = parser.parse_args()
    window = tk.Tk()
    window.withdraw()
    try:
        root = HOME / "state"
        root.mkdir(exist_ok=True)
        with exclusive(root / "instance.lock"):
            config = read_json(HOME / "queue.json", {})
            if args.test_workers is not None:
                config['fixed_workers'] = args.test_workers
            if args.test_parallel_sources:
                config['parallel_hosts'] = ['huggingface.co', 'huffingface.co']
            transfer = Transfer(config, root)
            if args.test_source:
                transfer.preferred_host = args.test_source
                transfer.source_test = True
            transfer.diagnostic_pause = args.checkpoint_mib * 1024 ** 2
            diagnostic_resume = args.resume_diagnostic and transfer.snapshot().get('pause_origin') == 'diagnostic'
            maintenance_resume = args.resume_maintenance and transfer.snapshot().get('pause_origin') == 'maintenance'
            transfer.diagnostic_drop = diagnostic_resume
            gui = Widget(window, transfer, config)
            window.deiconify()
            if (args.start and not transfer.snapshot().get("paused")) or diagnostic_resume or maintenance_resume:
                window.after(500, gui.action)
            window.mainloop()
    except (TransferError, OSError, ValueError, KeyError) as error:
        messagebox.showerror("Загрузка Qwen4", str(error), parent=window)
        sys.exit(1)


if __name__ == "__main__":
    main()
