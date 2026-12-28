"""Tests for fusion-v2-timeline-rotation-label (offscreen Qt).

layer_rotation_range must report the true (min, max) effective
rotation of a V2 image layer (the envelope replaces the fixed
rotation in the render), and the Qt timeline block must label that
rotation instead of leaving it invisible: no rotation keeps the
exact previous label/tooltip, a fixed rotation shows its angle,
and an enveloped layer labels its range.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_rotation_range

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


class LayerRotationRangeTests(unittest.TestCase):
    def test_no_rotation_is_zero_range(self):
        self.assertEqual(layer_rotation_range(_layer()), (0.0, 0.0))

    def test_fixed_rotation_is_both_bounds(self):
        self.assertEqual(layer_rotation_range(_layer(rotation=45.0)),
                         (45.0, 45.0))

    def test_negative_fixed_rotation(self):
        self.assertEqual(layer_rotation_range(_layer(rotation=-30.0)),
                         (-30.0, -30.0))

    def test_envelope_range_uses_keyframe_extremes(self):
        layer = _layer(rotation_envelope=[
            {'t': 0.0, 'rotation': -30.0}, {'t': 4.0, 'rotation': 90.0}])
        self.assertEqual(layer_rotation_range(layer), (-30.0, 90.0))

    def test_envelope_replaces_fixed_rotation(self):
        layer = _layer(rotation=10.0, rotation_envelope=[
            {'t': 0.0, 'rotation': 20.0}, {'t': 4.0, 'rotation': 40.0}])
        self.assertEqual(layer_rotation_range(layer), (20.0, 40.0))

    def test_envelope_interior_keyframe_extreme_counts(self):
        layer = _layer(rotation_envelope=[
            {'t': 0.0, 'rotation': 0.0}, {'t': 2.0, 'rotation': 120.0},
            {'t': 4.0, 'rotation': 10.0}])
        self.assertEqual(layer_rotation_range(layer), (0.0, 120.0))

    def test_envelope_all_zero_is_zero_range(self):
        layer = _layer(rotation_envelope=[
            {'t': 0.0, 'rotation': 0.0}, {'t': 4.0, 'rotation': 0.0}])
        self.assertEqual(layer_rotation_range(layer), (0.0, 0.0))

    def test_no_end_falls_back_to_rotation_at_start(self):
        # layer_rotation_at's own contract: without an end the layer
        # is outside its window everywhere, so its rotation is 0.
        layer = _layer(rotation=45.0)
        del layer['end']
        self.assertEqual(layer_rotation_range(layer), (0.0, 0.0))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineRotationLabelTests(unittest.TestCase):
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

    def test_envelope_layer_labels_its_rotation_range(self):
        texts, tips = self._paint([_layer(rotation_envelope=[
            {'t': 0.0, 'rotation': -30.0}, {'t': 4.0, 'rotation': 90.0}])])
        self.assertTrue(any('rot env -30°–+90°' in t for t in texts), texts)
        self.assertTrue(any('rotación env -30.00°–+90.00°' in t for t in tips), tips)

    def test_fixed_rotation_layer_labels_its_angle(self):
        texts, tips = self._paint([_layer(rotation=45.0)])
        self.assertTrue(any('rot +45°' in t for t in texts), texts)
        self.assertTrue(any('rotación +45.00°' in t for t in tips), tips)

    def test_no_rotation_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png'
                            for t in tips), tips)
        self.assertFalse(any('rotación' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
