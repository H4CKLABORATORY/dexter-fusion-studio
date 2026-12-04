"""Tests for fusion-v1-timeline-transition-label (offscreen Qt).

The timeline transition is real in the render: with cut_style
'crossfade', engine.py subtracts transition_seconds once per join
(len(clips) - 1 times), so a 3-clip timeline of 12.0 s renders 11.2 s
at 0.40 s. But the Qt V1 blocks painted duration and effect only:
hard, fade and crossfade timelines painted byte-identical. The block
of every clip after the first must label its incoming crossfade, and
every other case must keep the exact previous paint. 'fade' is NOT
labelled with transition_seconds: the engine fades each clip in/out
with min(.20, duration/4), a different value entirely.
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
class TimelineTransitionLabelTests(unittest.TestCase):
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

    def test_crossfade_labels_every_clip_after_the_first(self):
        stamps, tips = self._paint(_FakeDoc(_clips(), 'crossfade', 0.40))
        labelled = [t for t in stamps if 'crossfade 0.40s' in t]
        self.assertEqual(len(labelled), 2, stamps)
        self.assertIn('4.0s  ·  clean', stamps)
        labelled_tips = [t for t in tips if 'Transición: crossfade 0.40s' in t]
        self.assertEqual(len(labelled_tips), 2, tips)

    def test_crossfade_labels_its_own_value(self):
        stamps, _ = self._paint(_FakeDoc(_clips(), 'crossfade', 0.80))
        self.assertTrue(any('crossfade 0.80s' in t for t in stamps), stamps)
        self.assertFalse(any('0.40' in t for t in stamps), stamps)

    def test_crossfade_and_hard_paint_differ(self):
        hard, _ = self._paint(_FakeDoc(_clips(), 'hard', 0.25))
        cross, _ = self._paint(_FakeDoc(_clips(), 'crossfade', 0.40))
        self.assertNotEqual(hard, cross)

    def test_hard_keeps_the_old_paint(self):
        stamps, tips = self._paint(_FakeDoc(_clips(), 'hard', 0.40))
        self.assertEqual(stamps, ['4.0s  ·  clean'] * 3)
        self.assertFalse(any('Transición' in t for t in tips), tips)

    def test_fade_is_labelled_with_its_own_value_not_transition_seconds(self):
        # fusion-v1-timeline-fade-label supersedes the old pin: the
        # engine's fade uses min(.20, duration/4) per clip, never
        # transition_seconds -- labelling it 0.40s would be false,
        # but its own 0.20s is true, so fade now labels that value.
        stamps, tips = self._paint(_FakeDoc(_clips(), 'fade', 0.40))
        self.assertTrue(all('fade 0.20s' in t for t in stamps), stamps)
        self.assertFalse(any('0.40' in t for t in stamps), stamps)
        self.assertFalse(any('crossfade' in t for t in tips), tips)

    def test_single_clip_crossfade_has_no_join_to_label(self):
        one = [StudioClip(0.0, 4.0, 'clean', 1.0, 'Uno')]
        stamps, tips = self._paint(_FakeDoc(one, 'crossfade', 0.40))
        self.assertEqual(stamps, ['4.0s  ·  clean'])
        self.assertFalse(any('Transición' in t for t in tips), tips)

    def test_document_without_transition_attributes_keeps_old_paint(self):
        bare = types.SimpleNamespace(
            clips=_clips(), layers={'images': [], 'audio': []},
            output_duration=12.0)
        stamps, tips = self._paint(bare)
        self.assertEqual(stamps, ['4.0s  ·  clean'] * 3)
        self.assertFalse(any('Transición' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
