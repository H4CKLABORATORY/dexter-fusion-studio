"""Tests for fusion-v2-timeline-envelope-curve-label (offscreen Qt).

layer_v2_envelope_curves reports the non-linear curves of the
PRESENT V2 envelopes (opacity, position, rotation, size, in that
order); the Qt timeline block appends ONE combined marker for them.
Before this piece, layers with the same envelope ranges but
exponential, logarithmic or smooth curves painted exactly like a
linear one, although at t=1 of a 4 s sweep the effective values
differ up to 8x (rotation 22.5 linear vs 5.625 exponential vs
45.0 logarithmic; measured probe). Linear curves keep the exact
previous label, and the combined marker adds at most 25 chars to
the fullest V2 label (120 chars measured) instead of one marker
per transform.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import (layer_opacity_at,
                                       layer_position_at,
                                       layer_rotation_at,
                                       layer_v2_envelope_curves,
                                       layer_width_at)

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None

OPACITY_ENV = [{'t': 0.0, 'opacity': 0.0}, {'t': 4.0, 'opacity': 1.0}]
POSITION_ENV = [{'t': 0.0, 'x': 0.2, 'y': 0.3},
                {'t': 4.0, 'x': 0.8, 'y': 0.9}]
ROTATION_ENV = [{'t': 0.0, 'rotation': 0.0}, {'t': 4.0, 'rotation': 90.0}]
SIZE_ENV = [{'t': 0.0, 'width': 0.20}, {'t': 4.0, 'width': 0.60}]


def _layer(**overrides):
    layer = {'path': '/tmp/overlay.png', 'start': 0.0, 'end': 4.0,
             'opacity': 1.0, 'x': 0.5, 'y': 0.8, 'width': 0.24}
    layer.update(overrides)
    return layer


class LayerV2EnvelopeCurvesTests(unittest.TestCase):
    def test_no_envelopes_no_curves(self):
        self.assertEqual(layer_v2_envelope_curves(_layer()), [])

    def test_linear_envelopes_report_nothing(self):
        layer = _layer(opacity_envelope=OPACITY_ENV,
                       rotation_envelope=ROTATION_ENV)
        self.assertEqual(layer_v2_envelope_curves(layer), [])

    def test_nonlinear_opacity_envelope_is_reported(self):
        layer = _layer(opacity_envelope=OPACITY_ENV,
                       opacity_envelope_curve='exponential')
        self.assertEqual(layer_v2_envelope_curves(layer),
                         [('opacity', 'exponential')])

    def test_curve_without_envelope_is_not_reported(self):
        layer = _layer(rotation_envelope_curve='exponential')
        self.assertEqual(layer_v2_envelope_curves(layer), [])

    def test_empty_envelope_is_not_reported(self):
        layer = _layer(size_envelope=[], size_envelope_curve='smooth')
        self.assertEqual(layer_v2_envelope_curves(layer), [])

    def test_all_four_in_display_order(self):
        layer = _layer(
            size_envelope=SIZE_ENV, size_envelope_curve='smooth',
            rotation_envelope=ROTATION_ENV,
            rotation_envelope_curve='logarithmic',
            position_envelope=POSITION_ENV,
            position_envelope_curve='exponential',
            opacity_envelope=OPACITY_ENV,
            opacity_envelope_curve='exponential')
        self.assertEqual(layer_v2_envelope_curves(layer),
                         [('opacity', 'exponential'),
                          ('position', 'exponential'),
                          ('rotation', 'logarithmic'),
                          ('size', 'smooth')])

    def test_curves_really_change_the_values(self):
        linear = _layer(opacity_envelope=OPACITY_ENV)
        expo = _layer(opacity_envelope=OPACITY_ENV,
                      opacity_envelope_curve='exponential')
        self.assertAlmostEqual(layer_opacity_at(linear, 1.0), 0.25)
        self.assertAlmostEqual(layer_opacity_at(expo, 1.0), 0.0625)
        rot_linear = _layer(rotation_envelope=ROTATION_ENV)
        rot_expo = _layer(rotation_envelope=ROTATION_ENV,
                          rotation_envelope_curve='exponential')
        self.assertAlmostEqual(layer_rotation_at(rot_linear, 1.0), 22.5)
        self.assertAlmostEqual(layer_rotation_at(rot_expo, 1.0), 5.625)
        size_linear = _layer(size_envelope=SIZE_ENV)
        size_expo = _layer(size_envelope=SIZE_ENV,
                           size_envelope_curve='exponential')
        self.assertAlmostEqual(layer_width_at(size_linear, 1.0), 0.30)
        self.assertAlmostEqual(layer_width_at(size_expo, 1.0), 0.225)
        pos_linear = _layer(position_envelope=POSITION_ENV)
        pos_expo = _layer(position_envelope=POSITION_ENV,
                          position_envelope_curve='exponential')
        self.assertEqual(layer_position_at(pos_linear, 1.0), (0.35, 0.45))
        self.assertEqual(layer_position_at(pos_expo, 1.0),
                         (0.2375, 0.3375))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineV2EnvelopeCurveLabelTests(unittest.TestCase):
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

    def test_exponential_opacity_envelope_labels_its_curve(self):
        texts, tips = self._paint([_layer(
            opacity_envelope=OPACITY_ENV,
            opacity_envelope_curve='exponential')])
        self.assertTrue(any('op env 0%–100%  envcurva exp' in t
                            for t in texts), texts)
        self.assertTrue(any('curva de envolvente de opacidad exponencial'
                            in t for t in tips), tips)

    def test_several_curves_share_one_combined_marker(self):
        texts, tips = self._paint([_layer(
            opacity_envelope=OPACITY_ENV,
            opacity_envelope_curve='exponential',
            rotation_envelope=ROTATION_ENV,
            rotation_envelope_curve='logarithmic',
            size_envelope=SIZE_ENV, size_envelope_curve='smooth')])
        label = [t for t in texts if 'envcurva' in t]
        self.assertEqual(len(label), 1, texts)
        self.assertIn('envcurva exp/log/smooth', label[0])
        self.assertTrue(any(
            'opacidad exponencial, rotación logarítmica, tamaño suave'
            in t for t in tips), tips)

    def test_linear_envelopes_keep_the_old_label(self):
        texts, tips = self._paint([_layer(
            opacity_envelope=OPACITY_ENV, rotation_envelope=ROTATION_ENV,
            size_envelope=SIZE_ENV)])
        self.assertTrue(any('op env 0%–100%' in t for t in texts), texts)
        self.assertFalse(any('envcurva' in t for t in texts), texts)
        self.assertFalse(any('curva' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
