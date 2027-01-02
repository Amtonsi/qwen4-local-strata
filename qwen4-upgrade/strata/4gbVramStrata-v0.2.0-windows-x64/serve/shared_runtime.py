"""One local llama.cpp process shared by Strata, the tray and QwenLocal."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.request

import win32api
import win32job

from serve.memory_policy import MemoryPolicy

HOME = Path(__file__).resolve().parents[4]
ENGINE = HOME / 'qwen4-upgrade/staging/cuda-runtime/llama-server.exe'
RELOAD_ENGINE = ENGINE.parent.with_name('cuda-reload-b13909') / ENGINE.name
# Prefer normal sequential prefetch on the first load and after long absences.
RELOAD_SECONDS = 30 * 60
CONFIG = HOME / 'config/strata-models.json'
CHOICE = HOME / 'config/strata-active.txt'
LOG = HOME / 'qwen4-upgrade/strata-cuda.log'
PORT = 18082
BASE = f'http://127.0.0.1:{PORT}'
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CONTEXT = 8192


def expert_load_mode(fast, vision=False):
    # On Windows llama.cpp auto can pin a portion of the mapped host experts.
    # Leave room for other apps, the vision projector and the runtime.
    if fast:
        try:
            memory=win32api.GlobalMemoryStatusEx()
            mib=1024**2
            reserve=(19000 if vision else 18000)*mib
            if memory['AvailPhys']>=reserve and memory['AvailPageFile']>=21000*mib:
                return 'auto'
        except (OSError, KeyError, AttributeError, win32api.error):
            pass
    return 'mmap'


def compute_profile(key, profile, mode, recent=None):
    # Validated CUDA builds and this exact 41-block GGUF only.
    if (key != 'qwen4-heretic' or profile.get('vision') or mode not in ('auto','mmap') or
            Path(profile['weights']).name != 'Qwen4-35B-A3B-Heretic-IQ3_XXS.gguf'):
        return 'stock'
    if mode=='mmap':
        # Keep mapped host weights when commit space rules out auto. Only the
        # last MoE block and MTP experts move to VRAM, with the usual GPU guard.
        try:
            memory=win32api.GlobalMemoryStatusEx()
            if memory['AvailPhys']<18000*1024**2 or memory['AvailPageFile']<12000*1024**2:
                return 'stock'
        except (OSError,KeyError,AttributeError,win32api.error):
            return 'stock'
    flag = CONFIG.with_name('strata-compute.local.txt')
    try:
        choice = flag.read_text('utf-8-sig').strip().lower() if flag.exists() else 'resident'
    except (OSError, UnicodeError):
        return 'stock'
    if choice != 'resident':
        return 'stock'
    from serve.gpu_monitor import sample
    # A previous reading near the threshold could force the wrong placement.
    gpu = recent
    if not gpu or gpu['total_mib'] - gpu['used_mib'] < 3650 + 128:
        gpu = sample()
    if not gpu or gpu['total_mib'] - gpu['used_mib'] < 3650:
        return 'stock'
    return choice


def checkpoint_mode(key):
    # Choosing prefill also disables the server-wide checkpoint batch splits.
    if key!='qwen4-heretic':
        return False
    path=CONFIG.with_name('strata-resume.local.txt')
    try:
        return not path.exists() or path.read_text('utf-8-sig').strip().lower()=='checkpoint'
    except (OSError,UnicodeError):
        return False


def backend_post(path, data):
    req = urllib.request.Request(BASE+path, json.dumps(data).encode(),
                                 {'Content-Type':'application/json'})
    with HTTP.open(req, timeout=25) as response:
        return json.load(response)


def probe_backend(post):
    """Exercise a real batch once at explicit load. Discard both output and KV."""
    started = time.perf_counter()
    try:
        try:
            post('/completion', dict(prompt='Local engine startup diagnostics. Check execution of a batch '
                 'with a sequence of independent words: oak copper river garden amber forest stone cloud '
                 'lake glass silver pine clay paper sun water sand.', n_predict=1, cache_prompt=False,
                 temperature=0, stream=False, id_slot=0))
        finally:
            erased = post('/slots/0?action=erase', {}).get('n_erased')
        if type(erased) is not int or erased <= 0:
            raise RuntimeError('Empty startup slot could not be verified')
    except (OSError, ValueError, AttributeError) as exc:
        raise RuntimeError('Startup probe or slot reset failed') from exc
    return dict(erased=erased, ms=round((time.perf_counter()-started)*1000,2))


def prepare_prefix(post, slot=None, context=None, *, warm=True, waiting=None, stats=None):
    """Cache only the public default system message, never a draft or chat history."""
    from serve.russian import DEFAULT_CHAT
    mark = "__STRATA_FIRST_USER_MESSAGE__"
    template = post('/apply-template', {'messages': [
        {'role':'system', 'content':DEFAULT_CHAT},
        {'role':'user', 'content':mark},
    ]})['prompt']
    prefix, found, _ = template.partition(mark)
    if not prefix or not found or DEFAULT_CHAT not in prefix:
        return 0
    tokens = post('/tokenize', dict(content=prefix, parse_special=True, add_special=False))['tokens']
    if not isinstance(tokens, list) or not 0 < len(tokens) <= 256:
        return 0
    if slot is not None:
        from serve.public_prefix import identity
        key = identity(*context, tokens)
        then = time.perf_counter()
        if slot.restore(post, key, len(tokens)):
            stats['slot'] = 'restored'
            stats['restore_ms'] = round((time.perf_counter() - then)*1000, 2)
            if warm and (waiting is None or not waiting.is_set()):
                # b13468 reuses the saved checkpoint for this exact prefix.
                # Exercise the cold graph only during typing, never on a direct hit.
                result = post('/completion', dict(prompt=tokens, n_predict=1, id_slot=0,
                              cache_prompt=True, temperature=0, stream=False))
                stats['replayed'] = result.get('timings', {}).get('prompt_n')
            return len(tokens)
    if not warm or (waiting is not None and waiting.is_set()):
        return 0
    # Same protocol as background history prefill. Never expose the generated token.
    post('/completion', dict(prompt=tokens, n_predict=1, id_slot=0,
                             cache_prompt=True, temperature=0, stream=False))
    if slot is not None and (waiting is None or not waiting.is_set()):
        try:
            if slot.save(post, key, len(tokens)):
                stats['slot'] = 'saved'
        except (OSError, ValueError, AttributeError):
            pass
    return len(tokens)


def cpu_times():
    # GetSystemTimes includes idle ticks in kernel time.
    import ctypes
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    if ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return idle.value, kernel.value + user.value


def saturated(first, last):
    if not first or not last:
        return False
    idle, total = last[0]-first[0], last[1]-first[1]
    return total > 0 and 0 <= idle * 10 <= total


def reload_profile(key, profile):
    return (key == 'qwen4-heretic' and not profile.get('vision') and
            Path(profile['weights']).name == 'Qwen4-35B-A3B-Heretic-IQ3_XXS.gguf')


def default_prompt(body):
    from serve.russian import DEFAULT_CHAT
    msgs = body.get('messages', [])
    return (not body.get('tools') and not body.get('chat_template_kwargs')
            and body.get('cache_prompt') is not False and len(msgs) == 2
            and msgs[0].get('role') == 'system' and msgs[0].get('content') == DEFAULT_CHAT
            and msgs[1].get('role') == 'user')


class SharedEngine:
    def __init__(self):
        self.profiles = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
        self.selected = CHOICE.read_text(encoding='utf8').strip() if CHOICE.exists() else ''
        if self.selected not in self.profiles:
            self.selected = next(iter(self.profiles))
        self.lock = threading.RLock()
        self.process = None
        self.state = 'unloaded'
        self.error = ''
        self.busy = 0
        self.memory = MemoryPolicy()
        self.awaiting_chat = threading.Event()
        self.pending_lock = threading.Lock()
        self.pending_count = 0
        self.monitor = None
        self.gpu_since = 0.0
        self.last_release = None
        self.reload_failed = False
        self.startup = {}
        self.prefill = None
        self.mtp = False
        self.checkpoints = False
        self.compute = 'stock'
        self.lookup_template = False
        self.startup_probe = None
        self.job = win32job.CreateJobObject(None, f"StrataLocal-{os.getpid()}")
        cls = win32job.JobObjectExtendedLimitInformation
        info = win32job.QueryInformationJobObject(self.job, cls)
        info['BasicLimitInformation']['LimitFlags'] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.job, cls, info)

    @contextmanager
    def admit(self, chat):
        # Announce before waiting for the engine. A new prepare cannot erase
        # this signal, even with multiple chat requests waiting on the same load.
        if chat:
            with self.pending_lock:
                self.pending_count += 1
                self.awaiting_chat.set()
        try:
            with self.lock:
                yield
        finally:
            if chat:
                with self.pending_lock:
                    self.pending_count -= 1
                    if not self.pending_count:
                        self.awaiting_chat.clear()

    def status(self):
        process = self.process
        if self.state == 'loaded' and process is not None and process.poll() is not None:
            self.error = 'Процесс модели завершился. Нажмите «Загрузить» для повтора.'
            self.state = 'failed'
        return self.state

    def health(self):
        state = self.status()
        profile = self.profiles[self.selected]
        return dict(model=profile['label'], model_id=self.selected, compute=self.compute,
                    resume_strategy='checkpoint' if self.checkpoints else 'prefill', lookup_template=self.lookup_template,
                    startup_probe=self.startup_probe, startup=dict(self.startup), max_context=CONTEXT,
                    images=bool(profile.get('vision')), loaded=state == 'loaded', mtp=self.mtp and state=='loaded',
                    status='ok' if state == 'loaded' else state, error=self.error,
                    image_generation=False, api_monitor=False, api_key=False,
                    service='llama.cpp CUDA', busy=self.in_use(), memory_policy=self.memory.snapshot())

    def in_use(self):
        return bool(self.busy) or (self.prefill is not None and self.prefill.is_busy())

    def release(self, reason):
        # Caller holds self.lock, also used to admit requests and schedule prefill.
        if self.in_use():
            raise RuntimeError('Дождитесь завершения ответа и подготовки контекста.')
        if self.prefill is not None:
            self.prefill.cancel()
        # Repeated unload on an empty bridge must not renew this timestamp.
        loaded = self.status() == 'loaded'
        self.stop()
        if loaded:
            self.last_release = self.selected, time.monotonic()
        self.memory.released(reason)

    def can_reload(self, key):
        if self.reload_failed or self.last_release is None:
            return False
        previous, when = self.last_release
        return (previous == key and 0 <= time.monotonic() - when < RELOAD_SECONDS
                and RELOAD_ENGINE.is_file()
                and not CONFIG.with_name('no-reload-engine.local.flag').exists())

    def release_if_idle(self):
        if not self.lock.acquire(blocking=False):
            return False
        try:
            if self.status() != 'loaded' or self.in_use():
                return False
            policy = self.memory.snapshot()
            if policy['idle_seconds'] < policy['timeout_seconds']:
                return False
            self.release('vmware' if policy['vmware'] else 'idle')
            return True
        finally:
            self.lock.release()

    def models(self):
        state = self.status()
        items = []
        for key, profile in self.profiles.items():
            current = self.selected == key
            value = state if current else 'unloaded'
            items.append(dict(id=key, name=profile['label'], display_name=profile['label'],
                              status=value, state=value, context=CONTEXT, current=current and state=='loaded',
                              error=self.error if current else '', problem=self.error if current else ''))
        return {'models': items}

    def stop(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=20)
            self.gpu_since = time.monotonic()
        self.state = 'unloaded'
        self.mtp = False
        self.checkpoints = False
        self.compute = 'stock'
        self.lookup_template = False
        self.startup_probe = None
        self.startup = {}
        self.process = None
        self.error = ''

    def load(self, key, cpu_vision=False, fast=True, mtp=True, optimize=True, probe=False, prefix=None):
        if key not in self.profiles:
            raise ValueError('Модель отсутствует в списке Strata.')
        if self.selected == key and self.status() == 'loaded':
            return
        if self.busy:
            raise RuntimeError('Дождитесь окончания ответа перед переключением модели.')
        profile = self.profiles[key]
        weights = HOME / profile['weights']
        if not ENGINE.is_file() or not weights.is_file():
            raise FileNotFoundError(f'Отсутствует файл {ENGINE if not ENGINE.is_file() else weights}')
        self.stop()
        self.selected = key
        self.state = 'loading'
        plan = 'stock'
        started = time.perf_counter()
        quick = (fast and not probe and reload_profile(key, profile)
                 and not CONFIG.with_name('no-fast-reload.local.flag').exists())
        binary = ENGINE
        ticks = cpu_times() if quick else None
        slot = None
        template_dir = None
        try:
            with socket.socket() as guard:
                guard.bind(('127.0.0.1', PORT))
            # b13468: --cpu-moe and --n-cpu-moe override placement. The fit
            # estimator reads metadata and then rejects these overrides.
            args = [str(ENGINE), '-m', str(weights), '--alias', key, '--host', '127.0.0.1',
                    '--port', str(PORT), '--device', 'CUDA0', '--fit', 'off',
                    '-c', str(CONTEXT), '-t', '5', '-tb', '6', '--parallel', '1', '--batch-size', '256',
                    '--ubatch-size', '128', '--reasoning', 'off', '--cache-ram', '256', '--ctx-checkpoints', '0' if fast else '2',
                    '--load-mode', 'mmap' if quick else expert_load_mode(fast, bool(profile.get('vision'))), '--lazy-mode', 'on', '--cpu-moe', '--offline',
                    '--no-ui', '--no-warmup', '--cors-origins','http://127.0.0.1:18080']
            # RTX 3050 Ti 4 GB. Keep a small expert cache and use larger prompt batches.
            if fast:
                # Only run the synthetic warm-up off the request's critical path.
                if probe:
                    args.remove('--no-warmup')
                for option, value in [('-t','6'),('-tb','10'),('--batch-size','512'),('--ubatch-size','512')]:
                    args[args.index(option)+1] = value
                if optimize and mtp:
                    recent = self.monitor.recent(self.gpu_since) if quick and self.monitor else None
                    plan = compute_profile(key, profile, args[args.index('--load-mode')+1], recent)
                if plan != 'stock':
                    from serve.lookup_template import read_template
                    template = read_template(weights)
                    if template:
                        try:
                            template_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
                            path = Path(template_dir.name)/'lookup.jinja'
                            path.write_text(template, encoding='utf8', newline='\n')
                            args.extend(['--chat-template-file',str(path)])
                            if probe:
                                # Slot erase requires a directory. No save or restore, and
                                # the temporary directory is removed before serving chats.
                                args.extend(['--slot-save-path',template_dir.name])
                        except OSError:
                            pass
                    # Fit compact prefixes in RAM. b13468 skips the full 8192 state
                    # (~273 MiB), avoiding eviction of the prepared continuation.
                    args[args.index('--cache-ram')+1] = '160'
                if checkpoint_mode(key):
                    # Reuse user boundaries during the ordinary full prompt pass.
                    args[args.index('--ctx-checkpoints')+1]='6'
                    args.extend(['--checkpoint-min-step','3200'])
                if plan != 'stock':
                    # Keep both the final main block and MTP experts on the GPU.
                    i = args.index('--cpu-moe')
                    args[i:i+1] = ['--n-cpu-moe', '39']
                args.extend(['--moe-cache-mib','256','--moe-cache-cpu-share','0.85'])
                # Built-in Qwen4 MTP head. Only the draft KV is quantized.
                if mtp:
                    methods = 'draft-mtp'
                    if '--chat-template-file' in args:
                        # Try the recent prompt first. Qwen verifies draft tokens;
                        # MTP remains available when a prefix has no match.
                        methods = 'ngram-simple,draft-mtp'
                        args.extend(['--spec-ngram-simple-size-n', '6', '--spec-ngram-simple-size-m', '6'])
                    args.extend(['--spec-type', methods, '--spec-draft-n-max', '1',
                                 '-ctkd', 'q4_0', '-ctvd', 'q4_0', '--spec-draft-n-ubatch', '128'])
            if profile.get('vision'):
                args.extend(['--mmproj', str(HOME/profile['vision']), '--image-max-tokens', '512'])
                if cpu_vision:
                    args.append('--no-mmproj-offload')
            if ticks:
                # The GPU check usually already spans several CPU clock ticks.
                remaining = .06 - (time.perf_counter() - started)
                if remaining > 0:
                    time.sleep(remaining)
                if saturated(ticks, cpu_times()):
                    args[args.index('-t') + 1] = args[args.index('-tb') + 1] = '4'
                    args.extend(['--poll', '0', '--poll-batch', '0'])
            # b13909 skips synchronous mmap prefetch of CPU MoE experts.
            # Only use it on a recent repeat with verified RAM and VRAM headroom.
            if quick and plan == 'resident' and self.can_reload(key):
                binary = RELOAD_ENGINE
                args[0] = str(binary)
            cache = HOME / 'cache' / 'public-prefix'
            use_slot = (quick and prefix and not CONFIG.with_name('no-prefix-cache.local.flag').exists()
                        and (prefix == 'prepare' or (cache / 'prefix.json').is_file()))
            if use_slot:
                from serve.public_prefix import PublicSlot
                try:
                    slot = PublicSlot(cache)
                    slot.start_check()
                    args.extend(['--slot-save-path', str(slot.path.parent)])
                except OSError:
                    pass
            launch = time.perf_counter()
            with LOG.open('w', encoding='utf8') as log:
                self.process = subprocess.Popen(args, cwd=binary.parent, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
            handle = win32api.OpenProcess(0x101, False, self.process.pid)
            try:
                win32job.AssignProcessToJobObject(self.job, handle)
            finally:
                handle.Close()
            deadline=time.monotonic()+240
            while time.monotonic()<deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f'Ошибка запуска модели. Журнал {LOG}')
                try:
                    with HTTP.open(BASE+'/health',timeout=.25) as response:
                        if json.load(response).get('status')=='ok':
                            self.startup = dict(load_ms=round((time.perf_counter()-started)*1000, 2),
                                                setup_ms=round((launch-started)*1000, 2),
                                                runtime='b13909' if binary == RELOAD_ENGINE else 'base',
                                                mode=args[args.index('--load-mode')+1],
                                                threads=int(args[args.index('-t')+1]),
                                                slot='none', prefix_tokens=0)
                            if probe and '--slot-save-path' in args:
                                self.startup_probe = probe_backend(backend_post)
                            if slot is not None or (prefix == 'prepare' and not self.awaiting_chat.is_set()):
                                then = time.perf_counter()
                                try:
                                    self.startup['prefix_tokens'] = prepare_prefix(
                                        backend_post, slot, (binary, weights, args[:-2] if slot else args),
                                        warm=prefix == 'prepare', waiting=self.awaiting_chat, stats=self.startup)
                                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                                    self.startup['slot'] = 'miss'
                                self.startup['prefix_ms'] = round((time.perf_counter()-then)*1000, 2)
                            tmp=CHOICE.with_suffix('.tmp')
                            tmp.write_text(key,encoding='utf8')
                            os.replace(tmp,CHOICE)
                            self.lookup_template = '--chat-template-file' in args
                            self.checkpoints='--checkpoint-min-step' in args
                            self.compute=plan
                            self.mtp=fast and mtp
                            self.state='loaded'
                            return
                except (OSError,ValueError):
                    pass
                time.sleep(.05)
            raise TimeoutError('Загрузка модели превысила 240 с.')
        except Exception as error:
            self.stop()
            if binary == RELOAD_ENGINE and isinstance(error, (OSError, RuntimeError, subprocess.SubprocessError)):
                # One attempt per bridge lifetime on a broken optional install.
                self.reload_failed = True
                if LOG.exists():
                    LOG.with_suffix('.reload-failure.log').write_bytes(LOG.read_bytes())
                return self.load(key, cpu_vision=cpu_vision, fast=fast, mtp=mtp,
                                 optimize=optimize, probe=probe, prefix=prefix)
            if plan != 'stock' and isinstance(error, (RuntimeError, TimeoutError)):
                if LOG.exists():
                    LOG.with_suffix('.resident-failure.log').write_bytes(LOG.read_bytes())
                return self.load(key, cpu_vision=cpu_vision, optimize=False)
            if fast and mtp and isinstance(error, (RuntimeError, TimeoutError)):
                if LOG.exists():
                    LOG.with_suffix('.mtp-failure.log').write_bytes(LOG.read_bytes())
                return self.load(key, cpu_vision=cpu_vision, fast=True, mtp=False)
            if fast and isinstance(error,RuntimeError):
                if LOG.exists():
                    LOG.with_suffix('.cache-failure.log').write_bytes(LOG.read_bytes())
                return self.load(key, cpu_vision=cpu_vision, fast=False)
            if profile.get('vision') and not cpu_vision and isinstance(error,RuntimeError):
                with LOG.open('rb') as src:
                    LOG.with_suffix('.gpu-failure.log').write_bytes(src.read())
                return self.load(key, cpu_vision=True, fast=False)
            self.error=str(error)
            self.state='failed'
            raise RuntimeError(self.error) from error
        finally:
            if slot is not None:
                slot.close()
            if template_dir is not None:
                template_dir.cleanup()

    def prepare(self, body):
        """One optional local start from an editor. No messages or profile switches."""
        if body:
            raise ValueError('Для предварительной загрузки нужен пустой объект.')
        if not self.lock.acquire(blocking=False):
            return {'ok':False}
        try:
            if self.status() == 'loaded':
                return {'ok':True}
            if (self.state != 'unloaded' or self.in_use()
                    or CONFIG.with_name('no-prepare.local.flag').exists()):
                return {'ok':False}
            try:
                info = win32api.GlobalMemoryStatusEx()
                if info['AvailPhys'] < 9 * 1024**3 or info['AvailPageFile'] < 10 * 1024**3:
                    return {'ok':False}
            except (OSError, KeyError, AttributeError, win32api.error):
                return {'ok':False}
            if self.awaiting_chat.is_set():
                return {'ok':False}
            self.load(self.selected, prefix='prepare')
            cached = self.startup.get('prefix_tokens', 0)
            self.memory.touch()
            return {'ok':True, 'prefix_tokens':cached}
        finally:
            self.lock.release()

    def change(self,path,body):
        if not self.lock.acquire(blocking=False):
            raise RuntimeError('Модель уже загружается.')
        try:
            key=body.get('model') or self.selected
            if path.endswith('/unload'):
                if key!=self.selected or self.busy:
                    raise RuntimeError('Модель занята или выбор изменился.')
                self.release('manual')
            else:
                if key != self.selected and self.in_use():
                    raise RuntimeError('Дождитесь завершения ответа и подготовки контекста.')
                self.load(key, probe=True)
                self.memory.touch()
            return {'ok':True,'model':key}
        finally:
            self.lock.release()

def has_image(messages):
    return any(isinstance(m.get('content'), list) and
               any(isinstance(part, dict) and part.get('type') == 'image_url' for part in m['content'])
               for m in messages)


def is_freefall(alias, messages):
    return alias in ('strata','local:export-iq3_xxs:3798184e90aa','freefall') and (
        alias == 'freefall' or any(m.get('role')=='system' and
        str(m.get('content','')).lstrip().startswith('You are Freefall') for m in messages))


def select_profile(alias, selected, messages):
    if is_freefall(alias, messages) and has_image(messages):
        return 'qwen4-standard'
    return selected


def prepare_messages(alias, messages):
    from serve import russian, library
    if alias=='qwen-local':
        return messages
    if is_freefall(alias, messages):
        # Freefall has its own planner, safety rules, language and output grammar.
        # In Drive, a lone say line is parsed as a question and keeps the task waiting.
        out=[]
        for m in messages:
            text=m.get("content")
            if m.get("role")=="system" and isinstance(text,str) and text.startswith("You are Freefall, an agent that operates a Windows"):
                text=text.replace('When the task is complete, write done "summary". If you need the user, use say "...".',
                    'If waiting for the user, ask with say "question" and stop. For a finished task ALWAYS finish with done "result". '
                    'For a simple reply with no actions, output just one done "reply" line. Never claim an unfinished action is done.')
                m={**m,'content':text}
            out.append(m)
        return out
    return russian.apply_russian(messages,library=library.shared())


def serve_shared(bridge, port):
    from http.server import ThreadingHTTPServer
    from serve import library, rolling
    from serve.context_window import Window
    from serve.context_background import Background
    engine = SharedEngine()
    def local_json(path,data):
        request=urllib.request.Request(BASE+path,data=json.dumps(data,ensure_ascii=False).encode(),
                                       headers={'Content-Type':'application/json'})
        if path not in ('/apply-template','/tokenize','/v1/chat/completions/input_tokens'):
            raise ValueError("Подготовка контекста поддерживает только подсчёт токенов.")
        with HTTP.open(request,timeout=20) as response:
            return json.load(response)
    from serve.context_prefill import Prefill
    from serve.gpu_monitor import Monitor
    gpu=Monitor()
    engine.monitor = gpu
    from serve.context_search import HistorySearch
    engine.answering = 0
    turn = [0]
    def available(model):
        with engine.lock:
            return engine.selected==model and engine.status()=='loaded' and not engine.answering

    def read_prefix(tokens):
        # This build predicts one token even for n_predict=0. Discard it explicitly.
        payload = dict(prompt=tokens, n_predict=1, cache_prompt=True, temperature=0, stream=False)
        request = urllib.request.Request(BASE+'/completion', data=json.dumps(payload).encode(),
                                         headers={'Content-Type':'application/json'})
        with HTTP.open(request,timeout=45) as response:
            response.read()

    bridge.BASE = BASE

    class Handler(bridge.Handler):
        def end_headers(self):
            meta=getattr(self,'window_info',None)
            if meta:
                self.send_header('X-Strata-Context',json.dumps(meta,separators=(',',':')))
                self.window_info=None
            super().end_headers()

        def do_GET(self):
            path = self.path.split('?')[0].rstrip('/') or '/'
            if path in ('/health','/v1/status'):
                return self.json(200,dict(engine.health(),prefill=db.prefill.status(),gpu=gpu.snapshot()))
            if path == '/api/models':
                return self.json(200,engine.models())
            if path == '/v1/models':
                return self.json(200,{'object':'list','data':[dict(id=k,object='model',owned_by='local',created=0)
                                                            for k in engine.profiles]})
            if path in ('/api/config','/config'):
                return self.json(200,{'file':CONFIG.name,'keys':[], 'service':'llama.cpp CUDA',
                                      'max_context':CONTEXT, 'profiles':engine.profiles})
            if path=='/mcp':
                return self.json(200,bridge.mcp_status_payload())
            if path in ('/','/api/access','/api/tools','/api/library','/api/skills') or path.startswith(('/web/','/fonts/')):
                return super().do_GET()
            self.json(404,{'error':{'message':'Нет такого маршрута Strata'}})

        def do_DELETE(self):
            self.json(405,{'error':{'message':'Метод недоступен'}})

        def do_POST(self):
            path = self.path.split('?')[0].rstrip('/')
            if path.startswith(('/api/access/','/api/tools/','/api/library/')) or path=='/api/documents/parse':
                if bridge.tool_api.handle_post(self) or library.handle_post(self):
                    return
                if path=='/api/documents/parse':
                    return self.document_parse()
            if path not in ('/api/models/load','/api/models/unload','/api/models/prepare','/v1/chat/completions','/tokenize','/api/context'):
                return self.json(404,{'error':{'message':'Нет такого маршрута Strata'}})
            if not self._own_page('model requests'):
                return
            try:
                body=json.loads(self._body() or b'{}')
                if not isinstance(body,dict):
                    raise ValueError('Ожидается JSON-объект.')
                if path == '/api/models/prepare':
                    return self.json(200,engine.prepare(body))
                if path.startswith('/api/models/'):
                    return self.json(200,engine.change(path,body))
                if path == '/api/context' and engine.status() != 'loaded':
                    return self.json(200,dict(loaded=False,total=CONTEXT))
                wait_start=time.perf_counter()
                with engine.admit(path == '/v1/chat/completions'):
                    lock_ms=round((time.perf_counter()-wait_start)*1000,3)
                    key=engine.selected
                    requested=body.get('model')
                    if requested in engine.profiles:
                        key=requested
                    elif requested and requested not in ('local','strata','freefall','qwen-local','local:export-iq3_xxs:3798184e90aa') and requested not in [x['label'] for x in engine.profiles.values()]:
                        raise ValueError('Модель недоступна. Обновите выбор в Strata.')
                    preview=path=='/api/context'
                    chat=preview or path=='/v1/chat/completions'
                    if preview and engine.status()!='loaded':
                        return self.json(200,dict(loaded=False,total=CONTEXT))
                    if chat:
                        messages=body.get('messages')
                        if not isinstance(messages,list) or not messages or not all(isinstance(m,dict) and isinstance(m.get("role"),str) for m in messages):
                            raise ValueError('Требуется список сообщений.')
                        key=select_profile(requested,key,messages)
                        if not engine.profiles[key].get('vision') and has_image(messages):
                            raise ValueError('Для работы с изображениями выберите обычную Qwen4 GSQ-RCO.')
                        body['messages']=prepare_messages(requested,messages)
                        if is_freefall(requested,messages):
                            body['temperature']=0
                        body['model']=key
                        resume_cache=body.pop('strata_resume_cache',None)
                        full_window=body.pop('strata_full_window',False) is True
                        segment=body.pop('strata_segment_tokens',None)
                        if segment is not None and (type(segment) is not int or not 16<=segment<=CONTEXT):
                            raise ValueError('Размер части должен быть от 16 до 8192 токенов.')
                        can_roll=(not preview and requested!='qwen-local' and
                                  not is_freefall(requested,messages) and rolling.eligible(body))
                        thinking=False
                        if can_roll:
                            thinking=rolling.configure(body)
                        else:
                            body.pop('enable_thinking',None)
                            if body.get('reasoning_effort')=='none':
                                body.pop('reasoning_effort')
                    if not preview:
                        if chat:
                            db.prefill.cancel()
                            turn[0] += 1
                        if chat and requested != 'qwen-local' and default_prompt(body):
                            engine.load(key, prefix='restore')
                        else:
                            engine.load(key)
                        engine.memory.touch()
                        if chat:
                            engine.answering += 1
                    ticket = turn[0]
                    engine.busy+=1
                try:
                    # Only conversational QwenLocal requests carry a scoped ID.
                    # Schema calls, media tasks and the agent keep their own prompts.
                    desk=requested=='qwen-local'
                    if chat and (not desk or self.headers.get('X-Session-Id')) and not is_freefall(requested,messages):
                        session=self.headers.get('X-Session-Id','').strip()
                        reserve=max(0,min(4096,int(body.get('max_tokens',0)))) if desk else 0
                        if desk:
                            session='desk:'+session
                        window=Window(library.shared(),local_json,CONTEXT-reserve,
                                      direct_count=bool(session and not preview and not body.get('tools')),
                                      lookup_template=engine.lookup_template and not desk)
                        source=body['messages']
                        mode=body.pop('context_mode','auto')
                        search=db.prefill.search if mode=='auto' and not thinking and not body.get('tools') else None
                        def count(ms,kwargs):
                            params={'messages':ms}
                            if kwargs:
                                params['chat_template_kwargs']=kwargs
                            try:
                                n=local_json('/v1/chat/completions/input_tokens',params)['input_tokens']
                                if type(n) is int and n>0:
                                    return n
                            except (OSError,ValueError,KeyError):
                                pass
                            prompt=local_json('/apply-template',params)['prompt']
                            return len(local_json('/tokenize',dict(content=prompt,parse_special=True,
                                                                    add_special=False))['tokens'])
                        if thinking:
                            from serve.turn_window import prepare
                            info=prepare(body,CONTEXT,count,early=not full_window)
                        else:
                            info=window.prepare(body,session,preview,early_search=search)
                        info["bridge_lock_ms"]=lock_ms
                        indexed=info['origin']=='retrieval'
                        if search and not indexed:
                            indexed=search.apply(window,source,body,session,info,preview)
                        if preview:
                            with engine.lock:
                                if indexed and ticket==turn[0]:
                                    db.prefill.cancel()
                                elif ticket==turn[0] and available(key) and body.get('cache_prompt',True):
                                    info['prefill']=db.prefill.schedule(session,key,body['messages'])
                                    info['prefill_id']=db.prefill.status()['id']
                            return self.json(200,dict(info,loaded=True))
                        body.setdefault('cache_prompt',True)
                        if segment is None and window.field_plan is not None:
                            from serve.field_completion import generate_field, stream_events
                            result = generate_field(window.field_plan, body, backend_post)
                            if result is not None:
                                info.update(field=True,used=result['timings']['prompt_n'],
                                            lookup_template=False,numeric_format=False)
                                self.window_info=info
                                if not body.get('stream'):
                                    return self.json(200,result)
                                self.send_response(200)
                                self.send_header('Content-Type','text/event-stream')
                                self.send_header('Cache-Control','no-cache')
                                self.end_headers()
                                self.close_connection=True
                                usage=body.get('stream_options',{}).get('include_usage',False)
                                for event in stream_events(result,usage):
                                    self.wfile.write(event)
                                self.wfile.flush()
                                return
                            info['field_fallback']=True
                        if body['cache_prompt'] and session:
                            db.prefill.remember(session,key,body['messages'])
                        self.window_info=info
                        limit=body.get('max_tokens') or -1
                        if (can_roll and not body.get("grammar") and not info.get("compact") and
                                (thinking or segment or limit==-1 or limit>CONTEXT-info['used']-rolling.MARGIN)):
                            staged=None
                            # Explicit cache_prompt=False remains a full opt-out unless
                            # the caller separately opts into reuse within this turn.
                            if (thinking and not segment and engine.answering==1 and
                                    (resume_cache is True or
                                     (resume_cache is None and body['cache_prompt'] is True))):
                                from serve.turn_window import stage_resume
                                staged=stage_resume(body,info,count,backend_post,
                                                    checkpoints=engine.checkpoints)
                            def generate_part(part):
                                # Time through the last count immediately before inference.
                                if thinking and 'before_inference_ms' not in info:
                                    info['before_inference_ms']=round((time.perf_counter()-wait_start)*1000,2)
                                return rolling.request_events(HTTP,BASE,part)
                            return rolling.send(self,body,CONTEXT,count,generate_part,segment,
                                                source=source if thinking else None,
                                                packed=body['messages'] if thinking and info['method']=='packed' else staged,
                                                staged=staged is not None)
                    if preview:
                        return self.json(400,{'error':{'message':'Для этого клиента контекстом управляет приложение.'}})
                    return self.proxy(path,json.dumps(body,ensure_ascii=False).encode(),streaming=bool(body.get('stream')))
                finally:
                    with engine.lock:
                        engine.busy-=1
                        if not preview:
                            engine.memory.touch()
                        if chat and not preview:
                            engine.answering-=1
            except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError):
                return
            except (TypeError, ValueError, RuntimeError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
                self.json(400 if isinstance(exc,(TypeError,ValueError)) else 503,{'error':{'message':str(exc)}})

    class LocalServer(ThreadingHTTPServer):
        allow_reuse_address=False
        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            super().server_bind()

    with LocalServer(('127.0.0.1',port),Handler) as server:
        db = library.shared()
        db.background = Background(db)
        db.prefill = Prefill(db,local_json,read_prefix,available,CONTEXT,telemetry=gpu.snapshot)
        db.prefill.search=HistorySearch()
        engine.prefill=db.prefill
        engine.memory.start(engine)
        gpu.thread.start()
        try:
            server.serve_forever()
        finally:
            engine.memory.close()
            gpu.close()
            db.prefill.close()
            db.background.close()
            engine.stop()
