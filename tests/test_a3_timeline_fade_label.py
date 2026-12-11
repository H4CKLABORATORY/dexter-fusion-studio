"""Tests for fusion-a3-timeline-fade-label (offscreen Qt).

layer_gain_range already folds the A3 fades into the effective gain
(fade_factor_at), but the Qt timeline block bypassed that range for
any layer without a gain envelope and labelled the fixed gain, so a
faded track painted exactly like a plain one. The block must label
the fade range when fades alone sweep the gain, keep the envelope
label when an envelope is present, and keep the exact previous
label/tooltip for a plain layer.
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
             'gain': 0.8}
    layer.update(overrides)
    return layer


class LayerGainFadeRangeTests(unittest.TestCase):
    def test_fade_in_lowers_the_minimum(self):
        self.assertEqual(layer_gain_range(_layer(fade_in=2.0)), (0.0, 0.8))

    def test_fade_out_lowers_the_minimum(self):
        self.assertEqual(layer_gain_range(_layer(fade_out=2.0)), (0.0, 0.8))

    def test_both_fades_lower_the_minimum(self):
        self.assertEqual(
            layer_gain_range(_layer(fade_in=1.0, fade_out=1.0)), (0.0, 0.8))

    def test_curved_fade_keeps_the_extremes(self):
        layer = _layer(fade_in=2.0, fade_in_curve='exponential')
        self.assertEqual(layer_gain_range(layer), (0.0, 0.8))

    def test_plain_layer_range_is_its_fixed_gain(self):
        self.assertEqual(layer_gain_range(_layer()), (0.8, 0.8))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineFadeLabelTests(unittest.TestCase):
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

    def test_fade_in_layer_labels_its_fade_range(self):
        texts, tips = self._paint([_layer(fade_in=2.0)])
        self.assertTrue(any('fade 0%–80%' in t for t in texts), texts)
        self.assertTrue(any('volumen fade 0.00–0.80' in t for t in tips), tips)

    def test_fade_out_layer_labels_its_fade_range(self):
        texts, tips = self._paint([_layer(fade_out=2.0)])
        self.assertTrue(any('fade 0%–80%' in t for t in texts), texts)
        self.assertTrue(any('volumen fade 0.00–0.80' in t for t in tips), tips)

    def test_envelope_with_fades_keeps_the_envelope_label(self):
        texts, tips = self._paint([_layer(
            gain_envelope=[{'t': 0.0, 'gain': 0.2},
                           {'t': 4.0, 'gain': 1.0}],
            fade_in=1.0)])
        self.assertTrue(any('env 0%–100%' in t for t in texts), texts)
        self.assertTrue(
            any('volumen env 0.00–1.00' in t for t in tips), tips)
        self.assertFalse(any('volumen fade' in t for t in tips), tips)

    def test_plain_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t.endswith('  80%') for t in texts), texts)
        self.assertTrue(any('volumen 0.80' in t for t in tips), tips)
        self.assertFalse(any('fade' in t for t in texts), texts)
        self.assertFalse(any('fade' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
