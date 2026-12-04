"""Tests for fusion-qt-transition-controls.

The previous piece (fusion-qt-save-cut-style-preservation) made
StudioDocument load and re-save cut_style/transition_seconds, but
no Qt control offered them: the transition could only arrive from
phase2 or a hand-edited timeline-v2.json (probe on the real model:
values crossfade/0.4 loaded, no set_transition, no window control).
Now StudioDocument.set_transition chooses them with phase2's gates
checked BEFORE assigning -- an unknown style, an out-of-range
duration or a crossfade longer than half the shortest clip is
rejected at pick time and leaves the previous transition intact --
and the Qt inspector exposes style + duration controls that
_refresh syncs from the document and 'Aplicar transición' writes
back through set_transition.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.project import create_project, read_json
from fusion.phase2 import apply_timeline
from fusion.engine import export_plan
from fusion.media import probe
from fusion.studio_model import StudioDocument

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow
except ImportError:
    QApplication = None
    StudioWindow = None


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class QtTransitionControlsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.source = root / 'original.mp4'
        subprocess.run([
            'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
            '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=12',
            '-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=48000',
            '-t', '3.0', '-c:v', 'mpeg4', '-c:a', 'aac', str(self.source)
        ], check=True)
        self.folder, _ = create_project(root / 'workspace', 'Transiciones',
                                        str(self.source),
                                        profile='freefire_short',
                                        platform='youtube')
        self.timeline_path = Path(self.folder) / 'timeline-v2.json'

    def tearDown(self):
        self.tmp.cleanup()

    def _two_clip_doc(self):
        doc = StudioDocument(self.folder)
        doc.split(0, 1.0)  # clips of 1.0 s and 2.0 s
        return doc

    def test_chosen_crossfade_saves_and_renders_shorter(self):
        doc = self._two_clip_doc()
        doc.set_transition(cut_style='crossfade', transition_seconds=0.4)
        doc.save()
        saved = read_json(self.timeline_path)
        self.assertEqual(saved['cut_style'], 'crossfade')
        self.assertEqual(saved['transition_seconds'], 0.4)
        plan = apply_timeline(self.folder, overwrite=True)
        self.assertEqual(plan['cut_style'], 'crossfade')
        output = export_plan(self.folder, overwrite=True)
        self.assertAlmostEqual(probe(output)['duration'], 2.6, delta=0.15)

    def test_chosen_fade_saves(self):
        doc = self._two_clip_doc()
        doc.set_transition(cut_style='fade', transition_seconds=0.5)
        doc.save()
        saved = read_json(self.timeline_path)
        self.assertEqual(saved['cut_style'], 'fade')
        self.assertEqual(saved['transition_seconds'], 0.5)

    def test_partial_choice_keeps_the_other_field(self):
        doc = self._two_clip_doc()
        doc.set_transition(transition_seconds=0.5)
        self.assertEqual(doc.cut_style, 'hard')
        self.assertEqual(doc.transition_seconds, 0.5)
        doc.set_transition(cut_style='fade')
        self.assertEqual(doc.cut_style, 'fade')
        self.assertEqual(doc.transition_seconds, 0.5)

    def test_unknown_style_rejected_and_previous_kept(self):
        doc = self._two_clip_doc()
        with self.assertRaises(ValueError):
            doc.set_transition(cut_style='spin')
        self.assertEqual(doc.cut_style, 'hard')
        self.assertEqual(doc.transition_seconds, 0.25)

    def test_out_of_range_seconds_rejected_and_previous_kept(self):
        doc = self._two_clip_doc()
        with self.assertRaises(ValueError):
            doc.set_transition(cut_style='fade', transition_seconds=2.0)
        self.assertEqual(doc.cut_style, 'hard')
        self.assertEqual(doc.transition_seconds, 0.25)

    def test_crossfade_longer_than_half_the_shortest_clip_rejected(self):
        doc = self._two_clip_doc()  # shortest clip lasts 1.0 s
        with self.assertRaises(ValueError):
            doc.set_transition(cut_style='crossfade',
                               transition_seconds=0.6)
        self.assertEqual(doc.cut_style, 'hard')
        doc.set_transition(cut_style='crossfade', transition_seconds=0.5)
        self.assertEqual(doc.cut_style, 'crossfade')


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class QtTransitionWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.source = root / 'original.mp4'
        subprocess.run([
            'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
            '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=12',
            '-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=48000',
            '-t', '3.0', '-c:v', 'mpeg4', '-c:a', 'aac', str(self.source)
        ], check=True)
        self.folder, _ = create_project(root / 'workspace', 'Transiciones',
                                        str(self.source),
                                        profile='freefire_short',
                                        platform='youtube')
        self.timeline_path = Path(self.folder) / 'timeline-v2.json'
        doc = StudioDocument(self.folder)
        doc.split(0, 1.0)
        doc.save()
        timeline = read_json(self.timeline_path)
        timeline.update(cut_style='crossfade', transition_seconds=0.4)
        self.timeline_path.write_text(json.dumps(timeline),
                                      encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def test_window_controls_show_and_apply_the_transition(self):
        win = StudioWindow(str(self.folder))
        try:
            self.app.processEvents()
            self.assertEqual(win.transition_combo.currentData(),
                             'crossfade')
            self.assertAlmostEqual(win.transition_spin.value(), 0.4)
            win.transition_combo.setCurrentIndex(
                win.transition_combo.findData('fade'))
            win.transition_spin.setValue(0.5)
            win.apply_transition()
            self.assertEqual(win.document.cut_style, 'fade')
            self.assertEqual(win.document.transition_seconds, 0.5)
            win.save_project()
            saved = read_json(self.timeline_path)
            self.assertEqual(saved['cut_style'], 'fade')
            self.assertEqual(saved['transition_seconds'], 0.5)
        finally:
            win.close()


if __name__ == '__main__':
    unittest.main()
