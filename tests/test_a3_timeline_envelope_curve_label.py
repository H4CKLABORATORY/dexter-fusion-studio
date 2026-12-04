"""Tests for fusion-a3-timeline-envelope-curve-label (offscreen Qt).

layer_envelope_curves reports the non-linear curves of the PRESENT
A3 envelopes (gain, then pan); the Qt timeline block appends that
curve to its label. Before this piece, layers with the same gain
envelope 0 -> 1 over 4 s but exponential, logarithmic or smooth
curves painted exactly like a linear one, although layer_gain_at
at t=1 is 0.25 linear, 0.0625 exponential, 0.50 logarithmic
(measured probe). Linear curves keep the exact previous label.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import (layer_envelope_curves,
                                       layer_gain_at, layer_pan_at)

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None

GAIN_ENV = [{'t': 0.0, 'gain': 0.0}, {'t': 4.0, 'gain': 1.0}]
PAN_ENV = [{'t': 0.0, 'pan': -1.0}, {'t': 4.0, 'pan': 1.0}]


def _layer(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.35}
    layer.update(overrides)
    return layer


class LayerEnvelopeCurvesTests(unittest.TestCase):
    def test_no_envelopes_no_curves(self):
        self.assertEqual(layer_envelope_curves(_layer()), [])

    def test_linear_envelope_reports_nothing(self):
        layer = _layer(gain_envelope=GAIN_ENV)
        self.assertEqual(layer_envelope_curves(layer), [])

    def test_nonlinear_gain_envelope_is_reported(self):
        layer = _layer(gain_envelope=GAIN_ENV,
                       gain_envelope_curve='exponential')
        self.assertEqual(layer_envelope_curves(layer),
                         [('gain', 'exponential')])

    def test_curve_without_envelope_is_not_reported(self):
        layer = _layer(gain_envelope_curve='exponential')
        self.assertEqual(layer_envelope_curves(layer), [])

    def test_empty_envelope_is_not_reported(self):
        layer = _layer(gain_envelope=[],
                       gain_envelope_curve='exponential')
        self.assertEqual(layer_envelope_curves(layer), [])

    def test_both_envelopes_in_gain_pan_order(self):
        layer = _layer(gain_envelope=GAIN_ENV,
                       gain_envelope_curve='exponential',
                       pan_envelope=PAN_ENV,
                       pan_envelope_curve='logarithmic')
        self.assertEqual(layer_envelope_curves(layer),
                         [('gain', 'exponential'),
                          ('pan', 'logarithmic')])

    def test_curves_really_change_the_values(self):
        linear = _layer(gain_envelope=GAIN_ENV)
        expo = _layer(gain_envelope=GAIN_ENV,
                      gain_envelope_curve='exponential')
        self.assertAlmostEqual(layer_gain_at(linear, 1.0), 0.25)
        self.assertAlmostEqual(layer_gain_at(expo, 1.0), 0.0625)
        pan_linear = _layer(pan_envelope=PAN_ENV)
        pan_expo = _layer(pan_envelope=PAN_ENV,
                          pan_envelope_curve='exponential')
        self.assertAlmostEqual(layer_pan_at(pan_linear, 1.0), -0.5)
        self.assertAlmostEqual(layer_pan_at(pan_expo, 1.0), -0.875)


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineEnvelopeCurveLabelTests(unittest.TestCase):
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

    def test_exponential_gain_envelope_labels_its_curve(self):
        texts, tips = self._paint([_layer(
            gain_envelope=GAIN_ENV, gain_envelope_curve='exponential')])
        self.assertTrue(any('env 0%–100%  envcurva exp' in t
                            for t in texts), texts)
        self.assertTrue(any('curva de envolvente de ganancia exponencial'
                            in t for t in tips), tips)

    def test_two_envelope_curves_label_both(self):
        texts, tips = self._paint([_layer(
            gain_envelope=GAIN_ENV, gain_envelope_curve='exponential',
            pan_envelope=PAN_ENV, pan_envelope_curve='logarithmic')])
        self.assertTrue(any('envcurva exp/log' in t for t in texts), texts)
        self.assertTrue(any('ganancia exponencial, panorámica logarítmica'
                            in t for t in tips), tips)

    def test_linear_envelope_keeps_the_old_label(self):
        texts, tips = self._paint([_layer(gain_envelope=GAIN_ENV)])
        self.assertTrue(any('env 0%–100%' in t for t in texts), texts)
        self.assertFalse(any('envcurva' in t for t in texts), texts)
        self.assertFalse(any('curva' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
