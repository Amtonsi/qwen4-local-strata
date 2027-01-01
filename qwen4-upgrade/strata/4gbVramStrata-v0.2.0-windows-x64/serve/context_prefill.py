"""Idle prefill for text history on the existing single llama.cpp slot."""
import logging
import subprocess
import threading
import time

from serve.context_window import Window, fingerprint

LOG = logging.getLogger(__name__)
MARK = 'STRATA_NEXT_MESSAGE_74bf83c1'


def history_only(messages):
    if not messages or any(m.get('role') not in ('system','developer','user','assistant')
                           or not isinstance(m.get('content'),str) or m.get('tool_calls')
                           for m in messages):
        return []
    history = messages[:-1] if messages[-1]['role']=='user' else messages
    return history if history and history[-1]['role']=='assistant' else []


def gpu_temperature():
    try:
        output = subprocess.check_output(
            [r'C:\Windows\System32\nvidia-smi.exe','--id=0','--query-gpu=temperature.gpu',
             '--format=csv,noheader,nounits'], timeout=2, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        return int(output.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class Prefill:
    """One pending history. A foreground request cancels all remaining batches."""
    def __init__(self, db, request, complete, available, capacity, batch=512, temperature=None, telemetry=None):
        self.telemetry=telemetry
        self.temperature = temperature
        self.db, self.request, self.complete = db, request, complete
        self.available, self.capacity, self.batch = available, capacity, batch
        self.guard = threading.Condition()
        self.pending = self.target = self.recent = None
        self.epoch = 0
        self.stage = 'idle'
        self.done = self.total = 0
        self.closed = False
        self.running = False
        self.thread = threading.Thread(target=self.run, daemon=True, name='strata-prefill')
        self.thread.start()

    def is_busy(self):
        # Cancellation invalidates a ticket immediately, but an HTTP batch can
        # still be in flight until build() returns.
        with self.guard:
            return self.running or self.pending is not None

    def cancel(self, sid=None):
        if sid and getattr(self,'search',None):
            self.search.forget(sid)
        with self.guard:
            if sid is not None and not any(k and k[0]==sid for k in (self.target,self.recent)):
                return
            self.epoch += 1
            self.pending = self.target = self.recent = None
            self.stage = 'idle'
            self.done = self.total = 0
            self.guard.notify_all()

    def remember(self, sid, model, messages):
        # A normal follow-up already has its prompt in the generation slot.
        if sid:
            with self.guard:
                self.recent = (sid, model, fingerprint(messages))

    def schedule(self, sid, model, messages):
        history = history_only(messages)
        if not history or not sid or len(sid)>256:
            return 'idle'
        key = sid, model, fingerprint(history)
        with self.guard:
            if self.closed:
                return 'idle'
            if key != self.target:
                self.epoch += 1
                self.target = key
                self.pending = (self.epoch, key, history)
                self.stage = 'queued'
                self.done = self.total = 0
                self.guard.notify_all()
            return self.stage

    def valid(self, epoch):
        with self.guard:
            return not self.closed and self.epoch == epoch

    def run(self):
        while True:
            with self.guard:
                self.guard.wait_for(lambda: self.closed or self.pending)
                if self.closed:
                    return
                job, self.pending = self.pending, None
                self.running = True
            epoch, key, history = job
            try:
                stage = self.build(epoch, key, history)
            except Exception as exc:
                LOG.warning('History prefill skipped (%s)',type(exc).__name__)
                stage = 'idle'
            with self.guard:
                self.running = False
                if self.epoch == epoch:
                    self.stage = stage
                    if stage == 'idle':
                        self.target = None
                self.guard.notify_all()
            del job, history

    def cool(self, epoch):
        if self.telemetry:
            for _ in range(16):
                metrics=self.telemetry()
                if not metrics:
                    return False
                with self.guard:
                    if not self.valid(epoch):
                        return False
                    if metrics['mode']!='cooling':
                        self.stage='reading'
                        return True
                    self.stage='cooling'
                    self.guard.wait_for(lambda: not self.valid(epoch),timeout=1)
            return False
        if self.temperature is None:
            return True
        temp = self.temperature()
        if temp is None:
            return False
        if temp < 82:
            return True
        with self.guard:
            if not self.valid(epoch):
                return False
            self.stage = 'cooling'
        for _ in range(15):
            with self.guard:
                if self.guard.wait_for(lambda: not self.valid(epoch),timeout=1):
                    return False
            temp = self.temperature()
            if temp is not None and temp<=76:
                with self.guard:
                    if self.valid(epoch):
                        self.stage = 'reading'
                        return True
                return False
        return False

    def build(self, epoch, key, history):
        sid, model, _ = key
        # Leave time for the CPU excerpt worker and the preview HTTP request.
        time.sleep(.18)
        if not self.valid(epoch) or not self.available(model):
            return 'idle'
        body = dict(model=model, messages=history+[dict(role='user',content=MARK)])
        window = Window(self.db, self.request, self.capacity)
        info = window.prepare(body, sid, dry_run=True)
        if info['changed'] and info['origin'] != 'background':
            return 'idle'
        messages = body['messages']
        previous = sid, model, fingerprint(messages[:-2])
        with self.guard:
            if not self.valid(epoch):
                return 'idle'
            if self.recent == previous:
                return 'reused'
        prompt = self.request('/apply-template', {'messages':messages})['prompt']
        prefix, found, _ = prompt.rpartition(MARK)
        if not found or not prefix or not self.valid(epoch):
            return 'idle'
        ids = self.request('/tokenize',dict(content=prefix,parse_special=True,add_special=False))['tokens']
        if not 128 <= len(ids) < self.capacity-48:
            return 'idle'
        # No draft text in the token stream. llama.cpp checks equality again
        # before reusing any tokens for the real question.
        with self.guard:
            if not self.valid(epoch):
                return 'idle'
            self.total = len(ids)
            self.stage = 'reading'
            self.recent = None
        start=0
        while start<len(ids):
            if not self.valid(epoch) or not self.available(model):
                return 'idle'
            if not self.cool(epoch) or not self.valid(epoch) or not self.available(model):
                return 'idle'
            metrics=self.telemetry() if self.telemetry else None
            if self.telemetry and (not metrics or metrics['mode']=='cooling'):
                return 'idle'
            light=metrics and metrics['mode']=='light'
            end = min(len(ids), start+(min(self.batch,128) if light else self.batch))
            self.complete(ids[:end])
            with self.guard:
                if not self.valid(epoch):
                    return 'idle'
                self.done = end
            start=end
            time.sleep(.15 if light else .025)
        return 'ready'

    def status(self):
        with self.guard:
            return dict(id=self.epoch,stage=self.stage, tokens=self.done, total=self.total)

    def close(self):
        with self.guard:
            self.closed = True
            self.cancel()
        self.thread.join(2)
