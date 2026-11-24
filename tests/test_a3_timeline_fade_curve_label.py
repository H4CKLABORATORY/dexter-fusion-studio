"""Tests for fusion-a3-timeline-fade-curve-label (offscreen Qt).

layer_fade_curves reports the non-linear curves of the ACTIVE A3
fades; the Qt timeline block appends that curve to its gain label.
Before this piece, layers with the same fade range but exponential,
logarithmic or smooth curves painted exactly like a linear one,
although layer_gain_at differs by up to 8x mid-fade (measured probe:
at t=0.5 of a 2 s fade-in on gain 0.8, exponential gives 0.05 and
logarithmic 0.40). Linear curves keep the exact previous label.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_fade_curves, layer_gain_at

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


class LayerFadeCurvesTests(unittest.TestCase):
    def test_no_fades_no_curves(self):
        self.assertEqual(layer_fade_curves(_layer()), [])

    def test_linear_fades_report_nothing(self):
        layer = _layer(fade_in=2.0, fade_out=1.0)
        self.assertEqual(layer_fade_curves(layer), [])

    def test_active_nonlinear_fade_in_is_reported(self):
        layer = _layer(fade_in=2.0, fade_in_curve='exponential')
        self.assertEqual(layer_fade_curves(layer),
                         [('in', 'exponential')])

    def test_inactive_fade_curve_is_not_reported(self):
        layer = _layer(fade_in_curve='exponential')
        self.assertEqual(layer_fade_curves(layer), [])

    def test_both_sides_in_order(self):
        layer = _layer(fade_in=1.0, fade_in_curve='logarithmic',
                       fade_out=1.0, fade_out_curve='smooth')
        self.assertEqual(layer_fade_curves(layer),
                         [('in', 'logarithmic'), ('out', 'smooth')])

    def test_curves_really_change_the_gain(self):
        linear = _layer(fade_in=2.0)
        expo = _layer(fade_in=2.0, fade_in_curve='exponential')
        self.assertAlmostEqual(layer_gain_at(linear, 0.5), 0.2)
        self.assertAlmostEqual(layer_gain_at(expo, 0.5), 0.05)


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineFadeCurveLabelTests(unittest.TestCase):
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

    def test_exponential_fade_in_labels_its_curve(self):
        texts, tips = self._paint([_layer(
            fade_in=2.0, fade_in_curve='exponential')])
        # Pin mecanico (pieza fusion-a3-timeline-fade-side-label):
        # el segmento de fade ahora nombra lado y duracion entre el
        # rango y la curva ('fade 0%-80%  ent 2.0s  curva exp').
        self.assertTrue(any('fade 0%–80%  ent 2.0s  curva exp' in t
                             for t in texts), texts)
        self.assertTrue(any('curva de fade de entrada exponencial' in t
                             for t in tips), tips)

    def test_two_curves_label_both_sides(self):
        texts, tips = self._paint([_layer(
            fade_in=1.0, fade_in_curve='logarithmic',
            fade_out=1.0, fade_out_curve='smooth')])
        self.assertTrue(any('curva log/smooth' in t for t in texts), texts)
        self.assertTrue(any('entrada logarítmica, salida suave' in t
                             for t in tips), tips)

    def test_linear_fade_keeps_the_old_label(self):
        texts, tips = self._paint([_layer(fade_in=2.0)])
        self.assertTrue(any('fade 0%–80%' in t for t in texts), texts)
        self.assertFalse(any('curva' in t for t in texts), texts)
        self.assertFalse(any('curva' in t for t in tips), tips)

    def test_envelope_with_curved_fade_keeps_env_and_adds_curve(self):
        texts, tips = self._paint([_layer(
            gain_envelope=[{'t': 0.0, 'gain': 0.2},
                           {'t': 4.0, 'gain': 1.0}],
            fade_in=1.0, fade_in_curve='exponential')])
        # Pin updated by fusion-a3-timeline-envelope-fade-side-label:
        # the fade side segment now sits between the env range and
        # the curve marker, as in the fade branch's own ordering.
        self.assertTrue(any('env 0%–100%  ent 1.0s  curva exp' in t
                             for t in texts), texts)
        self.assertTrue(any('volumen env 0.00–1.00' in t
                             for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
