"""Tests for fusion-v2-timeline-opacity-label (offscreen Qt).

layer_opacity_range must report the true effective-opacity range of
a V2 image layer (the envelope replaces the fixed opacity in the
render and the fades multiply it at the edges), and the Qt timeline
block must label that opacity instead of leaving it invisible:
full opacity keeps the exact previous label/tooltip, a fixed
opacity shows its value, and an enveloped layer labels its range.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_opacity_range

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


class LayerOpacityRangeTests(unittest.TestCase):
    def test_envelope_range_replaces_fixed_opacity(self):
        layer = _layer(opacity=0.5,
                       opacity_envelope=[{'t': 0.0, 'opacity': 0.0},
                                         {'t': 4.0, 'opacity': 1.0}])
        self.assertEqual(layer_opacity_range(layer), (0.0, 1.0))

    def test_mid_keyframe_extremes(self):
        layer = _layer(opacity_envelope=[{'t': 0.0, 'opacity': 1.0},
                                         {'t': 2.0, 'opacity': 0.25},
                                         {'t': 4.0, 'opacity': 0.75}])
        self.assertEqual(layer_opacity_range(layer), (0.25, 1.0))

    def test_curved_envelope_keeps_keyframe_extremes(self):
        layer = _layer(opacity_envelope=[{'t': 0.0, 'opacity': 0.5},
                                         {'t': 4.0, 'opacity': 0.25}],
                       opacity_envelope_curve='exponential')
        self.assertEqual(layer_opacity_range(layer), (0.25, 0.5))

    def test_fixed_opacity_is_both_bounds(self):
        self.assertEqual(layer_opacity_range(_layer(opacity=0.6)), (0.6, 0.6))

    def test_full_opacity_range_is_one(self):
        self.assertEqual(layer_opacity_range(_layer()), (1.0, 1.0))

    def test_fades_widen_the_range_to_zero(self):
        layer = _layer(fade_in=1.0, fade_out=1.0)
        self.assertEqual(layer_opacity_range(layer), (0.0, 1.0))

    def test_start_offset_shifts_envelope_times(self):
        layer = _layer(start=2.0, end=6.0,
                       opacity_envelope=[{'t': 0.0, 'opacity': 0.0},
                                         {'t': 4.0, 'opacity': 1.0}])
        self.assertEqual(layer_opacity_range(layer), (0.0, 1.0))

    def test_no_end_falls_back_to_opacity_at_start(self):
        layer = _layer()
        del layer['end']
        self.assertEqual(layer_opacity_range(layer), (0.0, 0.0))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineOpacityLabelTests(unittest.TestCase):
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

    def test_envelope_layer_labels_its_opacity_range(self):
        texts, tips = self._paint([_layer(
            opacity_envelope=[{'t': 0.0, 'opacity': 0.0},
                              {'t': 4.0, 'opacity': 1.0}])])
        self.assertTrue(any('op env 0%–100%' in t for t in texts), texts)
        self.assertTrue(any('opacidad env 0.00–1.00' in t for t in tips), tips)

    def test_fixed_opacity_layer_labels_its_opacity(self):
        texts, tips = self._paint([_layer(opacity=0.6)])
        self.assertTrue(any('op 60%' in t for t in texts), texts)
        self.assertTrue(any('opacidad 0.60' in t for t in tips), tips)

    def test_full_opacity_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png'
                            for t in tips), tips)
        self.assertFalse(any('opacidad' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
