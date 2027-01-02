"""Verify overlapping public slot checks using only synthetic local files."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parent / 'strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve import public_prefix as pp


class OverlapTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.slot = pp.PublicSlot(Path(root.name))
        self.addCleanup(self.slot.close)
        self.slot.saved.write_bytes(b'public')
        self.meta = dict(key='expected', size=6, digest=pp.digest(self.slot.saved))
        self.slot.meta.write_text(json.dumps(self.meta), encoding='ascii')
        self.post = Mock(return_value=dict(n_restored=3, n_read=6))

    def restore(self):
        return self.slot.restore(self.post, 'expected', 3)

    def finish_background(self):
        self.slot.start_check()
        self.slot._worker.join(5)
        self.assertFalse(self.slot._worker.is_alive())
        self.assertFalse(self.slot.path.exists())

    def test_hash_once_before_link(self):
        with patch.object(pp, 'digest', wraps=pp.digest) as digest:
            self.finish_background()
            self.slot.start_check()
            self.assertTrue(self.restore())
            digest.assert_called_once_with(self.slot.saved)
        self.post.assert_called_once_with('/slots/0?action=restore', {'filename': pp.NAME})

    def test_failed_background_hash_rechecked_at_restore(self):
        with patch.object(pp, 'digest', side_effect=OSError):
            self.finish_background()
        with patch.object(pp, 'digest', wraps=pp.digest) as digest:
            self.assertTrue(self.restore())
            digest.assert_called_once_with(self.slot.path)

    def test_no_worker_and_thread_start_failure(self):
        with patch.object(threading.Thread, 'start', side_effect=RuntimeError):
            self.slot.start_check()
        self.assertTrue(self.restore())

    def test_metadata_rechecked_before_link(self):
        self.finish_background()
        self.meta['key'] = 'other'
        self.slot.meta.write_text(json.dumps(self.meta), encoding='ascii')
        self.assertFalse(self.restore())
        self.assertFalse(self.slot.path.exists())
        self.post.assert_not_called()

    def test_same_size_replacement_during_link(self):
        self.finish_background()
        link = os.link
        def replace_and_link(src, dst):
            times = src.stat()
            other = src.with_suffix('.other')
            other.write_bytes(b'broken')
            os.utime(other, ns=(times.st_atime_ns, times.st_mtime_ns))
            os.replace(other, src)
            link(src, dst)
        with patch.object(os, 'link', side_effect=replace_and_link):
            self.assertFalse(self.restore())
        self.post.assert_not_called()

    def test_corruption_detected_in_worker(self):
        self.slot.saved.write_bytes(b'broken')
        self.slot.start_check()
        self.assertFalse(self.restore())
        self.post.assert_not_called()

    def test_size_limits_precede_hash(self):
        for encoded in (' ' * 1025, json.dumps(dict(self.meta, size=pp.LIMIT + 1)),
                        json.dumps(dict(self.meta, size=5))):
            with self.subTest(length=len(encoded)), patch.object(pp, 'digest') as digest:
                self.slot.meta.write_text(encoded, encoding='ascii')
                self.finish_background()
                self.assertFalse(self.restore())
                digest.assert_not_called()
        self.post.assert_not_called()

    def test_close_joins_worker_if_backend_never_started(self):
        started = threading.Event()
        release = threading.Event()
        def pending(path):
            started.set()
            release.wait(5)
            return self.meta['digest']
        with patch.object(pp, 'digest', side_effect=pending):
            self.slot.start_check()
            self.assertTrue(started.wait(5))
            worker = self.slot._worker
            closer = threading.Thread(target=self.slot.close)
            closer.start()
            try:
                closer.join(.05)
                self.assertTrue(closer.is_alive())
            finally:
                release.set()
                closer.join(5)
            self.assertFalse(worker.is_alive())
            self.assertFalse(closer.is_alive())
            self.assertFalse(self.slot.path.parent.exists())


if __name__ == '__main__':
    unittest.main()
