"""Tests for fusion-v2-timeline-size-label (offscreen Qt).

layer_width_range must report the true range of the effective
relative width of a V2 image layer (the size envelope replaces the
fixed width in the render), and the Qt timeline block must label
that width instead of leaving it invisible: the default width
(0.24) keeps the exact previous label/tooltip, a fixed width shows
its value, and an enveloped layer labels its range.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_width_range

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


class LayerWidthRangeTests(unittest.TestCase):
    def test_default_width_is_default_point_range(self):
        self.assertEqual(layer_width_range(_layer()), (0.24, 0.24))

    def test_fixed_width_is_both_bounds(self):
        self.assertEqual(layer_width_range(_layer(width=0.40)),
                         (0.40, 0.40))

    def test_envelope_range_uses_keyframe_extremes(self):
        layer = _layer(size_envelope=[
            {'t': 0.0, 'width': 0.20}, {'t': 4.0, 'width': 0.60}])
        self.assertEqual(layer_width_range(layer), (0.20, 0.60))

    def test_envelope_replaces_fixed_width(self):
        layer = _layer(width=0.10, size_envelope=[
            {'t': 0.0, 'width': 0.20}, {'t': 4.0, 'width': 0.40}])
        self.assertEqual(layer_width_range(layer), (0.20, 0.40))

    def test_envelope_interior_keyframe_extreme_counts(self):
        layer = _layer(size_envelope=[
            {'t': 0.0, 'width': 0.30}, {'t': 2.0, 'width': 0.70},
            {'t': 4.0, 'width': 0.30}])
        self.assertEqual(layer_width_range(layer), (0.30, 0.70))

    def test_envelope_all_default_is_default_range(self):
        layer = _layer(size_envelope=[
            {'t': 0.0, 'width': 0.24}, {'t': 4.0, 'width': 0.24}])
        self.assertEqual(layer_width_range(layer), (0.24, 0.24))

    def test_no_end_falls_back_to_width_at_start(self):
        # layer_width_at's own contract: without an end the fixed
        # width holds everywhere, so the range is that point.
        layer = _layer(width=0.40)
        del layer['end']
        self.assertEqual(layer_width_range(layer), (0.40, 0.40))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineSizeLabelTests(unittest.TestCase):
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

    def test_envelope_layer_labels_its_width_range(self):
        texts, tips = self._paint([_layer(size_envelope=[
            {'t': 0.0, 'width': 0.20}, {'t': 4.0, 'width': 0.60}])])
        self.assertTrue(any('tam env 20%–60%' in t for t in texts), texts)
        self.assertTrue(any('tamaño env 0.20–0.60' in t for t in tips), tips)

    def test_fixed_width_layer_labels_its_value(self):
        texts, tips = self._paint([_layer(width=0.40)])
        self.assertTrue(any('tam 40%' in t for t in texts), texts)
        self.assertTrue(any('tamaño 0.40' in t for t in tips), tips)

    def test_default_width_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png'
                            for t in tips), tips)
        self.assertFalse(any('tamaño' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
