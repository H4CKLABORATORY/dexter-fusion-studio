"""Tests for fusion-qt-save-cut-style-preservation.

A timeline generated outside the Qt editor (phase2 build_timeline
with select_highlights) can carry cut_style 'crossfade' with
transition_seconds 0.4: the engine joins the parts with
xfade/acrossfade and the output lasts sum(clips) - 0.4*(n-1).
StudioDocument did not load either field and its save() wrote
'hard'/0.25 hardcoded, so opening that project in Qt and saving --
without touching anything -- silently destroyed the transition
(probe measured on the real model: render 2.600 s before the Qt
save, 3.000 s after). The document must carry both fields from the
saved timeline through save(), reject values phase2 would reject,
and keep the old 'hard'/0.25 defaults for a project with no saved
timeline.
"""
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


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class QtSaveCutStyleTests(unittest.TestCase):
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

    def _save_two_clips(self):
        doc = StudioDocument(self.folder)
        doc.split(0, 1.0)
        doc.save()
        return doc

    def _rewrite_timeline(self, **changes):
        timeline = read_json(self.timeline_path)
        timeline.update(changes)
        self.timeline_path.write_text(json.dumps(timeline),
                                      encoding='utf-8')

    def test_crossfade_timeline_survives_qt_open_and_save(self):
        self._save_two_clips()
        self._rewrite_timeline(cut_style='crossfade',
                               transition_seconds=0.4)
        doc = StudioDocument(self.folder)
        self.assertEqual(doc.cut_style, 'crossfade')
        self.assertEqual(doc.transition_seconds, 0.4)
        doc.save()
        saved = read_json(self.timeline_path)
        self.assertEqual(saved['cut_style'], 'crossfade')
        self.assertEqual(saved['transition_seconds'], 0.4)

    def test_fade_timeline_survives_qt_open_and_save(self):
        self._save_two_clips()
        self._rewrite_timeline(cut_style='fade', transition_seconds=0.5)
        doc = StudioDocument(self.folder)
        doc.save()
        saved = read_json(self.timeline_path)
        self.assertEqual(saved['cut_style'], 'fade')
        self.assertEqual(saved['transition_seconds'], 0.5)

    def test_new_project_keeps_the_hard_default(self):
        doc = StudioDocument(self.folder)
        self.assertEqual(doc.cut_style, 'hard')
        self.assertEqual(doc.transition_seconds, 0.25)
        doc.save()
        saved = read_json(self.timeline_path)
        self.assertEqual(saved['cut_style'], 'hard')
        self.assertEqual(saved['transition_seconds'], 0.25)

    def test_render_after_qt_save_keeps_the_crossfade(self):
        self._save_two_clips()
        self._rewrite_timeline(cut_style='crossfade',
                               transition_seconds=0.4)
        StudioDocument(self.folder).save()
        plan = apply_timeline(self.folder, overwrite=True)
        self.assertEqual(plan['cut_style'], 'crossfade')
        output = export_plan(self.folder, overwrite=True)
        self.assertAlmostEqual(probe(output)['duration'], 2.6, delta=0.15)

    def test_invalid_cut_style_rejected_on_open(self):
        self._save_two_clips()
        self._rewrite_timeline(cut_style='spin')
        with self.assertRaises(ValueError):
            StudioDocument(self.folder)

    def test_transition_out_of_range_rejected_on_open(self):
        self._save_two_clips()
        self._rewrite_timeline(cut_style='crossfade',
                               transition_seconds=3.0)
        with self.assertRaises(ValueError):
            StudioDocument(self.folder)


if __name__ == '__main__':
    unittest.main()
