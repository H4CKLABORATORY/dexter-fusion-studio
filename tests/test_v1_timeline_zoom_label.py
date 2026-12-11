"""Tests for fusion-v1-timeline-zoom-label (offscreen Qt).

The V1 clip zoom is real in the render (engine.py crops the frame
centre to width/zoom when zoom > 1.001; validate() allows 1..1.6 and
the Tk timeline shows a zoom column), but the Qt timeline block
painted only duration and effect: a clip at zoom 1.6 (visible width
62.5% of the frame) and a plain clip at 1.0 painted byte-identical.
The block must label an effective zoom, and a plain clip (or one at
the render no-op threshold) must keep the exact previous paint.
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
    def __init__(self, clips):
        self.clips = clips
        self.layers = {'images': [], 'audio': []}
        self.output_duration = sum(c.duration for c in clips)


def _clip(zoom=1.0, label='Clip prueba'):
    return StudioClip(0.0, 4.0, 'clean', zoom, label)


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineZoomLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _paint(self, clips):
        view = TimelineCanvas()
        view.document = _FakeDoc(clips)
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

    def test_zoomed_clip_labels_its_zoom(self):
        stamps, tips = self._paint([_clip(1.6)])
        self.assertTrue(any('zoom 1.60×' in t for t in stamps), stamps)
        self.assertTrue(any('Zoom: 1.60×' in t for t in tips), tips)

    def test_partial_zoom_labels_its_value(self):
        stamps, tips = self._paint([_clip(1.2)])
        self.assertTrue(any('zoom 1.20×' in t for t in stamps), stamps)
        self.assertTrue(any('Zoom: 1.20×' in t for t in tips), tips)

    def test_zoomed_and_plain_paint_differ(self):
        plain, _ = self._paint([_clip(1.0)])
        zoomed, _ = self._paint([_clip(1.6)])
        self.assertNotEqual(plain, zoomed)

    def test_plain_clip_keeps_the_old_paint(self):
        stamps, tips = self._paint([_clip(1.0)])
        self.assertEqual(stamps, ['4.0s  ·  clean'])
        self.assertEqual(tips, ['Clip prueba\nFuente 00:00:00:00 a '
                                '00:00:04:00\nEfecto: clean'])

    def test_render_noop_threshold_keeps_the_old_paint(self):
        stamps, tips = self._paint([_clip(1.001)])
        self.assertEqual(stamps, ['4.0s  ·  clean'])
        self.assertFalse(any('Zoom' in t for t in tips), tips)

    def test_clip_without_zoom_attribute_keeps_the_old_paint(self):
        bare = types.SimpleNamespace(start=0.0, end=4.0, duration=4.0,
                                     effect='clean', label='Clip prueba')
        stamps, tips = self._paint([bare])
        self.assertEqual(stamps, ['4.0s  ·  clean'])
        self.assertFalse(any('Zoom' in t for t in tips), tips)

    def test_two_clips_label_only_the_zoomed_one(self):
        stamps, _ = self._paint([_clip(1.0, 'Uno'), _clip(1.35, 'Dos')])
        self.assertIn('4.0s  ·  clean', stamps)
        self.assertTrue(any('zoom 1.35×' in t for t in stamps), stamps)


if __name__ == '__main__':
    unittest.main()
