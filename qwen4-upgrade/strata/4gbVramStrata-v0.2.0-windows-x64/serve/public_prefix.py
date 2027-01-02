"""One bounded llama.cpp slot, created only from the public system prompt at startup."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

LIMIT = 192 * 1024**2
NAME = 'prefix.bin'


def stamp(path):
    stat = path.stat()
    return [path.name, stat.st_size, stat.st_mtime_ns, stat.st_ino]


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def identity(engine, weights, args, tokens):
    # The temporary server paths change on every load. Compare actual template
    # bytes and tokens, plus the runtime, GGUF, placement, checkpoints and MTP.
    # Thread counts and polling tune scheduling only. They are allowed to
    # change under CPU pressure without evicting an otherwise identical slot.
    stable = list(args)
    for option in ('-t', '-tb', '--poll', '--poll-batch'):
        if option in stable:
            i = stable.index(option)
            del stable[i:i+2]
    if '--chat-template-file' in stable:
        i = stable.index('--chat-template-file') + 1
        stable[i] = digest(Path(stable[i]))
    versions = [stamp(p) for p in (weights, engine, *sorted(engine.parent.glob('*.dll')))]
    data = json.dumps([1, versions, stable, tokens], ensure_ascii=True)
    return hashlib.sha256(data.encode()).hexdigest()


class PublicSlot:
    """The backend only sees a fresh private subdirectory during startup."""
    def __init__(self, root):
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True)
        self.path = Path(self.temp.name) / NAME
        self.saved = root / NAME
        self.meta = root / 'prefix.json'

    def close(self):
        self.temp.cleanup()

    def save(self, post, key, count):
        self.path.unlink(missing_ok=True)
        result = post('/slots/0?action=save', {'filename': NAME})
        size = self.path.stat().st_size
        if not (0 < size <= LIMIT and result.get('n_saved') == count
                and result.get('n_written') == size):
            return False
        metadata = dict(key=key, size=size, digest=digest(self.path))
        temp = self.path.with_suffix('.json')
        temp.write_text(json.dumps(metadata), encoding='ascii')
        os.replace(self.path, self.saved)
        os.replace(temp, self.meta)
        return True

    def restore(self, post, key, count):
        try:
            if self.meta.stat().st_size > 1024:
                return False
            meta = json.loads(self.meta.read_text(encoding='ascii'))
            if not isinstance(meta, dict) or meta.get('key') != key:
                return False
            # Same volume. No 135 MiB copy on each reload. Keep the master out
            # of the server directory, even while the server is accepting calls.
            os.link(self.saved, self.path)
            size = self.path.stat().st_size
            if not (0 < size <= LIMIT and size == meta.get('size')
                    and digest(self.path) == meta.get('digest')):
                return False
        except (OSError, ValueError):
            return False
        try:
            result = post('/slots/0?action=restore', {'filename': NAME})
            if result.get('n_restored') == count and result.get('n_read') == size:
                return True
            raise ValueError('incomplete public slot')
        except (OSError, ValueError, AttributeError):
            # Never serve from a partial restore. If even reset fails, force
            # the normal cold-start fallback in the caller.
            try:
                self.meta.unlink(missing_ok=True)
                result = post('/slots/0?action=erase', {})
                if type(result.get('n_erased')) is not int or result['n_erased'] < 0:
                    raise ValueError('incomplete reset')
            except (OSError, ValueError, AttributeError) as error:
                raise RuntimeError('Cannot reset incomplete slot') from error
            return False
