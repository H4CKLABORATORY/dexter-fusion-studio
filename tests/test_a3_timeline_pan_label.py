"""Tests for fusion-a3-timeline-pan-label (offscreen Qt).

layer_pan_range must report the true effective-pan range of an A3
layer (envelope replaces the fixed pan in the render), and the Qt
timeline block must label that pan instead of leaving it invisible:
fixed pan 0 keeps the exact previous label/tooltip, a fixed pan
shows its value, and an enveloped track labels its range.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_pan_range

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None


def _layer(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.35}
    layer.update(overrides)
    return layer


class LayerPanRangeTests(unittest.TestCase):
    def test_envelope_range_replaces_fixed_pan(self):
        layer = _layer(pan_envelope=[{'t': 0.0, 'pan': -1.0},
                                     {'t': 4.0, 'pan': 1.0}])
        self.assertEqual(layer_pan_range(layer), (-1.0, 1.0))

    def test_mid_keyframe_extremes(self):
        layer = _layer(pan_envelope=[{'t': 0.0, 'pan': 0.0},
                                     {'t': 2.0, 'pan': -1.0},
                                     {'t': 4.0, 'pan': 0.5}])
        self.assertEqual(layer_pan_range(layer), (-1.0, 0.5))

    def test_curved_envelope_keeps_keyframe_extremes(self):
        layer = _layer(pan_envelope=[{'t': 0.0, 'pan': -0.5},
                                     {'t': 4.0, 'pan': 0.25}],
                       pan_envelope_curve='exponential')
        self.assertEqual(layer_pan_range(layer), (-0.5, 0.25))

    def test_fixed_pan_is_both_bounds(self):
        self.assertEqual(layer_pan_range(_layer(pan=-1.0)), (-1.0, -1.0))
        self.assertEqual(layer_pan_range(_layer(pan=0.5)), (0.5, 0.5))

    def test_centre_pan_range_is_zero(self):
        self.assertEqual(layer_pan_range(_layer()), (0, 0))

    def test_no_duration_falls_back_to_pan_at_zero(self):
        layer = _layer(pan_envelope=[{'t': 0.0, 'pan': -1.0},
                                     {'t': 4.0, 'pan': 1.0}])
        del layer['duration']
        self.assertEqual(layer_pan_range(layer), (-1.0, -1.0))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelinePanLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _paint(self, audio):
        view = TimelineCanvas()
        view.document = _FakeDoc(audio)
        view.redraw()
        texts = [i.text() for i in view._scene.items()
                 if isinstance(i, QGraphicsSimpleTextItem)]
        tips = [i.toolTip() for i in view._scene.items()
                if isinstance(i, QGraphicsRectItem) and i.toolTip()]
        view.close()
        return texts, tips

    def test_envelope_layer_labels_its_pan_range(self):
        texts, tips = self._paint([_layer(
            pan_envelope=[{'t': 0.0, 'pan': -1.0},
                          {'t': 4.0, 'pan': 1.0}])])
        self.assertTrue(any('pan env -1.00–+1.00' in t for t in texts), texts)
        self.assertTrue(any('pan env -1.00–+1.00' in t for t in tips), tips)

    def test_fixed_pan_layer_labels_its_pan(self):
        texts, tips = self._paint([_layer(pan=-1.0)])
        self.assertTrue(any('pan -1.00' in t for t in texts), texts)
        self.assertTrue(any('pan -1.00' in t for t in tips), tips)

    def test_centre_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t.endswith('  35%') for t in texts), texts)
        self.assertTrue(any('volumen 0.35' in t for t in tips), tips)
        self.assertFalse(any('pan' in t for t in texts), texts)
        self.assertFalse(any('pan' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
