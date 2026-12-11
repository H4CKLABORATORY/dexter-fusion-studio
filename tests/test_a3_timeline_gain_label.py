"""Tests for fusion-a3-timeline-gain-envelope-label (offscreen Qt).

layer_gain_range must report the true effective-gain range of an A3
layer (envelope replaces the fixed gain in the render; fades count),
and the Qt timeline block of an enveloped track must label that range
instead of the fixed gain it no longer sounds at. Plain layers keep
the exact previous label/tooltip.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_gain_range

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


class LayerGainRangeTests(unittest.TestCase):
    def test_envelope_range_replaces_fixed_gain(self):
        layer = _layer(gain_envelope=[{'t': 0.0, 'gain': 0.0},
                                      {'t': 4.0, 'gain': 1.0}])
        self.assertEqual(layer_gain_range(layer), (0.0, 1.0))

    def test_mid_peak_keyframe_is_the_max(self):
        layer = _layer(gain_envelope=[{'t': 0.0, 'gain': 0.0},
                                      {'t': 2.0, 'gain': 1.0},
                                      {'t': 4.0, 'gain': 0.0}])
        self.assertEqual(layer_gain_range(layer), (0.0, 1.0))

    def test_curved_envelope_keeps_keyframe_extremes(self):
        layer = _layer(gain_envelope=[{'t': 0.0, 'gain': 0.2},
                                      {'t': 4.0, 'gain': 0.8}],
                       gain_envelope_curve='exponential')
        self.assertEqual(layer_gain_range(layer), (0.2, 0.8))

    def test_plain_layer_range_is_its_fixed_gain(self):
        self.assertEqual(layer_gain_range(_layer()), (0.35, 0.35))

    def test_fade_out_lowers_the_minimum(self):
        layer = _layer(gain=0.8, fade_out=2.0)
        self.assertEqual(layer_gain_range(layer), (0.0, 0.8))

    def test_no_duration_falls_back_to_gain_at_zero(self):
        layer = _layer()
        del layer['duration']
        self.assertEqual(layer_gain_range(layer), (0.35, 0.35))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineGainLabelTests(unittest.TestCase):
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

    def test_envelope_layer_labels_its_range(self):
        texts, tips = self._paint([_layer(
            gain_envelope=[{'t': 0.0, 'gain': 0.0},
                           {'t': 4.0, 'gain': 1.0}])])
        self.assertTrue(any('env 0%–100%' in t for t in texts), texts)
        self.assertTrue(
            any('volumen env 0.00–1.00' in t for t in tips), tips)

    def test_plain_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t.endswith('  35%') for t in texts), texts)
        self.assertTrue(any('volumen 0.35' in t for t in tips), tips)
        self.assertFalse(any('env' in t for t in texts), texts)


if __name__ == '__main__':
    unittest.main()
