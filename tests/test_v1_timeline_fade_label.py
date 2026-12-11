"""Tests for fusion-v1-timeline-fade-label (offscreen Qt).

The fade transition is real in the render: with cut_style 'fade',
engine.py fades EVERY clip in and out with d=min(.20, duration/4)
-- 0.20 s on a 4 s clip, 0.10 s on a 0.4 s clip -- and never uses
transition_seconds. But the Qt V1 blocks painted duration and effect
only: hard and fade timelines painted byte-identical (probe measured
SAME_PAINT_HARD_VS_FADE=True). Every block of a fade timeline must
label its own per-clip fade value (the first clip included: fade is
not a join), and every other style must keep the exact previous
paint.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import types
import unittest

from fusion.studio_model import StudioClip

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None


class _FakeDoc:
    def __init__(self, clips, cut_style='hard', transition_seconds=0.25):
        self.clips = clips
        self.layers = {'images': [], 'audio': []}
        self.output_duration = sum(c.duration for c in clips)
        self.cut_style = cut_style
        self.transition_seconds = transition_seconds


def _clips():
    return [StudioClip(0.0, 4.0, 'clean', 1.0, 'Uno'),
            StudioClip(4.0, 8.0, 'clean', 1.0, 'Dos'),
            StudioClip(8.0, 12.0, 'clean', 1.0, 'Tres')]


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineFadeLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _paint(self, doc):
        view = TimelineCanvas()
        view.document = doc
        view.redraw()
        items = list(view._scene.items())
        texts = [i.text() for i in items
                 if isinstance(i, QGraphicsSimpleTextItem)]
        tips = [i.toolTip() for i in items
                if isinstance(i, QGraphicsRectItem) and i.toolTip()]
        view.close()
        stamps = [t for t in texts if 'clean' in t]
        vtips = [t for t in tips if 'Efecto' in t]
        return stamps, vtips

    def test_fade_labels_every_clip_including_the_first(self):
        stamps, tips = self._paint(_FakeDoc(_clips(), 'fade', 0.40))
        labelled = [t for t in stamps if 'fade 0.20s' in t]
        self.assertEqual(len(labelled), 3, stamps)
        labelled_tips = [t for t in tips
                         if 'Transición: fundido 0.20s (entrada y salida)' in t]
        self.assertEqual(len(labelled_tips), 3, tips)

    def test_fade_uses_each_clips_own_value(self):
        # d=min(.20, duration/4): a 0.4 s clip fades 0.10 s, a 4 s
        # clip 0.20 s -- one shared value would be false for one.
        short = [StudioClip(0.0, 0.4, 'clean', 1.0, 'Corto'),
                 StudioClip(0.4, 4.4, 'clean', 1.0, 'Largo')]
        stamps, _ = self._paint(_FakeDoc(short, 'fade', 0.40))
        self.assertTrue(any('fade 0.10s' in t for t in stamps), stamps)
        self.assertTrue(any('fade 0.20s' in t for t in stamps), stamps)

    def test_fade_never_shows_transition_seconds(self):
        stamps, tips = self._paint(_FakeDoc(_clips(), 'fade', 0.80))
        self.assertFalse(any('0.80' in t for t in stamps), stamps)
        self.assertFalse(any('0.80' in t for t in tips), tips)

    def test_fade_and_hard_paint_differ(self):
        hard, _ = self._paint(_FakeDoc(_clips(), 'hard', 0.25))
        fade, _ = self._paint(_FakeDoc(_clips(), 'fade', 0.25))
        self.assertNotEqual(hard, fade)

    def test_hard_keeps_the_old_paint(self):
        stamps, tips = self._paint(_FakeDoc(_clips(), 'hard', 0.40))
        self.assertEqual(stamps, ['4.0s  ·  clean'] * 3)
        self.assertFalse(any('Transición' in t for t in tips), tips)

    def test_crossfade_keeps_its_label_and_gains_no_fade_label(self):
        stamps, tips = self._paint(_FakeDoc(_clips(), 'crossfade', 0.40))
        labelled = [t for t in stamps if 'crossfade 0.40s' in t]
        self.assertEqual(len(labelled), 2, stamps)
        self.assertFalse(any('·  fade ' in t for t in stamps), stamps)
        self.assertFalse(any('fundido' in t for t in tips), tips)

    def test_single_clip_fade_is_labelled(self):
        # The engine fades a lone clip too: the fade is per clip,
        # not per join, so a single-clip fade timeline labels it.
        one = [StudioClip(0.0, 4.0, 'clean', 1.0, 'Uno')]
        stamps, tips = self._paint(_FakeDoc(one, 'fade', 0.40))
        self.assertEqual(len(stamps), 1, stamps)
        self.assertIn('fade 0.20s', stamps[0])
        self.assertTrue(any('fundido 0.20s' in t for t in tips), tips)

    def test_document_without_transition_attributes_keeps_old_paint(self):
        bare = types.SimpleNamespace(
            clips=_clips(), layers={'images': [], 'audio': []},
            output_duration=12.0)
        stamps, tips = self._paint(bare)
        self.assertEqual(stamps, ['4.0s  ·  clean'] * 3)
        self.assertFalse(any('Transición' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
