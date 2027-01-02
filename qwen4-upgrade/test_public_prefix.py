"""No live backend, private messages or model weights needed."""
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).parent / 'strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve import public_prefix as pp, shared_runtime as rt, russian


class PrefixTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.slot = pp.PublicSlot(self.root)
        self.addCleanup(self.slot.close)
        self.engine = self.root / 'server.exe'
        self.weights = self.root / 'model.gguf'
        self.engine.touch()
        self.weights.touch()
        self.ctx = (self.engine, self.weights, ['--ctx-size', '8192'])
        self.stats = {}
        self.paths = []

    def post(self, path, body):
        self.paths.append(path)
        if path == '/apply-template':
            msgs = body['messages']
            self.assertEqual(msgs[0]['content'], russian.DEFAULT_CHAT)
            return dict(prompt=msgs[0]['content'] + msgs[1]['content'])
        if path == '/tokenize':
            return dict(tokens=[7, 8, 9])
        if path == '/completion':
            self.assertEqual(body['prompt'], [7, 8, 9])
            return {}
        self.assertEqual(body['filename'], pp.NAME)
        if path.endswith('=save'):
            self.slot.path.write_bytes(b'public')
            return dict(n_written=6, n_saved=3)
        self.assertTrue(path.endswith('=restore'))
        return dict(n_restored=3, n_read=6)

    def prepare(self, warm=True, waiting=None):
        return rt.prepare_prefix(self.post, self.slot, self.ctx, warm=warm,
                                 waiting=waiting or Event(), stats=self.stats)

    def test_fresh_load_then_restore(self):
        self.assertEqual(self.prepare(), 3)
        self.assertEqual(self.stats['slot'], 'saved')
        self.slot.close()
        self.slot = pp.PublicSlot(self.root)
        self.addCleanup(self.slot.close)
        self.paths.clear()
        self.assertEqual(self.prepare(False), 3)
        self.assertEqual(self.stats['slot'], 'restored')
        self.assertNotIn('/completion', self.paths)
        self.slot.close()
        self.assertFalse(self.slot.path.parent.exists())
        self.assertTrue(self.slot.saved.exists())

    def test_replay_only_while_typing(self):
        self.prepare()
        for pending in (False, True):
            self.slot.close()
            self.slot = pp.PublicSlot(self.root)
            self.addCleanup(self.slot.close)
            self.paths.clear()
            event = Event()
            if pending:
                event.set()
            self.assertEqual(self.prepare(waiting=event), 3)
            self.assertEqual('/completion' in self.paths, not pending)
            self.assertNotIn('/slots/0?action=save', self.paths)

    def test_direct_miss_never_generates_or_saves(self):
        self.assertEqual(self.prepare(False), 0)
        waiting = Event()
        waiting.set()
        self.assertEqual(self.prepare(waiting=waiting), 0)
        self.assertNotIn('/completion', self.paths)
        self.assertFalse(self.slot.saved.exists())

    def test_corruption_and_weight_change(self):
        self.prepare()
        self.slot.saved.write_bytes(b'broken')
        self.assertEqual(self.prepare(False), 0)
        self.slot.saved.write_bytes(b'public')
        self.weights.write_bytes(b'changed')
        self.assertEqual(self.prepare(False), 0)
        self.assertNotIn('/slots/0?action=restore', self.paths)

    def test_cache_identity(self):
        base = pp.identity(*self.ctx, [7])
        self.assertNotEqual(base, pp.identity(*self.ctx, [8]))
        self.assertNotEqual(base, pp.identity(self.engine, self.weights, [], [7]))
        (self.root / 'cuda.dll').touch()
        self.assertNotEqual(base, pp.identity(*self.ctx, [7]))

    def test_reject_short_write_and_reset_partial_restore(self):
        self.slot.path.write_bytes(b'xx')
        def short(*_):
            self.slot.path.write_bytes(b'xx')
            return dict(n_saved=2, n_written=2)
        self.assertFalse(self.slot.save(short, 'k', 3))
        self.assertFalse(self.slot.meta.exists())
        self.slot.save(self.post, 'k', 3)
        post = Mock(side_effect=[dict(n_restored=2, n_read=6), dict(n_erased=2)])
        self.assertFalse(self.slot.restore(post, 'k', 3))
        self.assertFalse(self.slot.meta.exists())
        post.assert_called_with('/slots/0?action=erase', {})

    def test_cpu_pressure(self):
        self.assertTrue(rt.saturated((500, 3000), (600, 4000)))
        self.assertFalse(rt.saturated((500, 3000), (700, 4000)))
        self.assertFalse(rt.saturated(None, None))
        self.assertFalse(rt.saturated((1, 1), (1, 1)))
        key = pp.identity(*self.ctx, [5])
        args = self.ctx[-1] + ['-t', '4', '-tb', '4', '--poll', '0', '--poll-batch', '0']
        self.assertEqual(key, pp.identity(self.engine, self.weights, args, [5]))

    def test_scope_and_opt_out(self):
        body = dict(messages=[dict(role='system', content=russian.DEFAULT_CHAT),
                              dict(role='user', content='Hi')])
        self.assertTrue(rt.default_prompt(body))
        for override in [dict(cache_prompt=False), dict(tools=[{}]), dict(messages=[]),
                         dict(chat_template_kwargs=dict(enable_thinking=True))]:
            self.assertFalse(rt.default_prompt({**body, **override}))
        body['messages'][0]['content'] += ' Custom'
        self.assertFalse(rt.default_prompt(body))
