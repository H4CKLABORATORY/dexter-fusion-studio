"""Tests for fusion-v2-timeline-position-label (offscreen Qt).

layer_position_range must report the true per-axis range of the
effective position of a V2 image layer (the envelope replaces the
fixed x/y in the render), and the Qt timeline block must label that
position instead of leaving it invisible: the default position
(0.5, 0.8) keeps the exact previous label/tooltip, a fixed position
shows its point, and an enveloped layer labels its per-axis range.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_position_range

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None


def _layer(**overrides):
    layer = {'path': '/tmp/overlay.png', 'start': 0.0, 'end': 4.0,
             'opacity': 1.0}
    layer.update(overrides)
    return layer


class LayerPositionRangeTests(unittest.TestCase):
    def test_default_position_is_default_point_range(self):
        self.assertEqual(layer_position_range(_layer()),
                         ((0.5, 0.5), (0.8, 0.8)))

    def test_fixed_position_is_both_bounds(self):
        self.assertEqual(layer_position_range(_layer(x=0.2, y=0.3)),
                         ((0.2, 0.2), (0.3, 0.3)))

    def test_envelope_range_uses_keyframe_extremes(self):
        layer = _layer(position_envelope=[
            {'t': 0.0, 'x': 0.2, 'y': 0.3}, {'t': 4.0, 'x': 0.8, 'y': 0.9}])
        self.assertEqual(layer_position_range(layer),
                         ((0.2, 0.8), (0.3, 0.9)))

    def test_envelope_replaces_fixed_position(self):
        layer = _layer(x=0.1, y=0.1, position_envelope=[
            {'t': 0.0, 'x': 0.2, 'y': 0.2}, {'t': 4.0, 'x': 0.4, 'y': 0.6}])
        self.assertEqual(layer_position_range(layer),
                         ((0.2, 0.4), (0.2, 0.6)))

    def test_envelope_interior_keyframe_extreme_counts(self):
        layer = _layer(position_envelope=[
            {'t': 0.0, 'x': 0.5, 'y': 0.5}, {'t': 2.0, 'x': 0.9, 'y': 0.1},
            {'t': 4.0, 'x': 0.5, 'y': 0.5}])
        self.assertEqual(layer_position_range(layer),
                         ((0.5, 0.9), (0.1, 0.5)))

    def test_envelope_all_default_is_default_range(self):
        layer = _layer(position_envelope=[
            {'t': 0.0, 'x': 0.5, 'y': 0.8}, {'t': 4.0, 'x': 0.5, 'y': 0.8}])
        self.assertEqual(layer_position_range(layer),
                         ((0.5, 0.5), (0.8, 0.8)))

    def test_no_end_falls_back_to_position_at_start(self):
        # layer_position_at's own contract: without an end the fixed
        # position holds everywhere, so the range is that point.
        layer = _layer(x=0.2, y=0.3)
        del layer['end']
        self.assertEqual(layer_position_range(layer),
                         ((0.2, 0.2), (0.3, 0.3)))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelinePositionLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _paint(self, images):
        view = TimelineCanvas()
        view.document = _FakeDoc(images)
        view.redraw()
        texts = [i.text() for i in view._scene.items()
                 if isinstance(i, QGraphicsSimpleTextItem)]
        tips = [i.toolTip() for i in view._scene.items()
                if isinstance(i, QGraphicsRectItem) and i.toolTip()]
        view.close()
        return texts, tips

    def test_envelope_layer_labels_its_position_range(self):
        texts, tips = self._paint([_layer(position_envelope=[
            {'t': 0.0, 'x': 0.2, 'y': 0.3}, {'t': 4.0, 'x': 0.8, 'y': 0.9}])])
        self.assertTrue(any('pos env 0.20–0.80,0.30–0.90' in t for t in texts), texts)
        self.assertTrue(any('posición env x 0.20–0.80 y 0.30–0.90' in t for t in tips), tips)

    def test_fixed_position_layer_labels_its_point(self):
        texts, tips = self._paint([_layer(x=0.2, y=0.3)])
        self.assertTrue(any('pos 0.20,0.30' in t for t in texts), texts)
        self.assertTrue(any('posición x 0.20 y 0.30' in t for t in tips), tips)

    def test_default_position_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png'
                            for t in tips), tips)
        self.assertFalse(any('posición' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
