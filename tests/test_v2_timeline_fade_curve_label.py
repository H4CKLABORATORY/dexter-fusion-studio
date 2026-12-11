"""Tests for fusion-v2-timeline-fade-curve-label (offscreen Qt).

layer_fade_curves already reported the non-linear curves of the
ACTIVE fades of any layer (it drives the A3 label), and the V2
image fades use the same keys to shape the effective opacity via
layer_opacity_at — but the Qt timeline V2 block never labelled
them. Before this piece, layers with the same 2 s fade-in but
exponential, logarithmic or smooth curves painted exactly like a
linear one, although at 0.5 s the effective opacity is 0.25
linear, 0.0625 exponential, 0.50 logarithmic, 0.1562 smooth
(measured probe, SAME_LABEL_ACROSS_CURVES=True). Linear curves
add no curve marker. (The opacity segment of the label was later
re-pinned by fusion-v2-timeline-fade-label, which names the fade
cause/side/duration there; this file's curve expectations were
updated mechanically for that adjacency, logic untouched.)
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_fade_curves, layer_opacity_at

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None


def _layer(**overrides):
    layer = {'path': '/tmp/overlay.png', 'start': 0.0, 'end': 4.0,
             'opacity': 1.0, 'x': 0.5, 'y': 0.8, 'width': 0.24}
    layer.update(overrides)
    return layer


class LayerFadeCurvesV2Tests(unittest.TestCase):
    def test_no_fades_no_curves(self):
        self.assertEqual(layer_fade_curves(_layer()), [])

    def test_linear_fades_report_nothing(self):
        layer = _layer(fade_in=2.0, fade_out=2.0)
        self.assertEqual(layer_fade_curves(layer), [])

    def test_nonlinear_fade_in_is_reported(self):
        layer = _layer(fade_in=2.0, fade_in_curve='exponential')
        self.assertEqual(layer_fade_curves(layer),
                         [('in', 'exponential')])

    def test_curve_without_active_fade_is_not_reported(self):
        layer = _layer(fade_in_curve='exponential')
        self.assertEqual(layer_fade_curves(layer), [])

    def test_both_fades_in_display_order(self):
        layer = _layer(fade_out=2.0, fade_out_curve='logarithmic',
                       fade_in=2.0, fade_in_curve='exponential')
        self.assertEqual(layer_fade_curves(layer),
                         [('in', 'exponential'), ('out', 'logarithmic')])

    def test_curves_really_change_the_opacity(self):
        cases = {'linear': 0.25, 'exponential': 0.0625,
                 'logarithmic': 0.5, 'smooth': 0.1562}
        for curve, expected in cases.items():
            layer = _layer(fade_in=2.0, fade_in_curve=curve)
            self.assertAlmostEqual(layer_opacity_at(layer, 0.5),
                                   expected, places=4, msg=curve)


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineV2FadeCurveLabelTests(unittest.TestCase):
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

    def test_exponential_fade_in_labels_its_curve(self):
        texts, tips = self._paint([_layer(
            fade_in=2.0, fade_in_curve='exponential')])
        self.assertTrue(any('op fade 0%–100%  ent 2.0s  curva exp' in t
                            for t in texts), texts)
        self.assertTrue(any('curva de fade de entrada exponencial'
                            in t for t in tips), tips)

    def test_both_fades_share_one_marker(self):
        texts, tips = self._paint([_layer(
            fade_in=2.0, fade_in_curve='exponential',
            fade_out=2.0, fade_out_curve='logarithmic')])
        label = [t for t in texts if 'curva' in t]
        self.assertEqual(len(label), 1, texts)
        self.assertIn('curva exp/log', label[0])
        self.assertTrue(any(
            'entrada exponencial, salida logarítmica' in t
            for t in tips), tips)

    def test_linear_fades_keep_the_old_label(self):
        # Curve-wise the old label stands (no 'curva' marker); the
        # opacity segment itself is the fade label of
        # fusion-v2-timeline-fade-label (mechanical re-pin).
        texts, tips = self._paint([_layer(fade_in=2.0, fade_out=2.0)])
        self.assertTrue(any('op fade 0%–100%  ent 2.0s sal 2.0s' in t
                            for t in texts), texts)
        self.assertFalse(any('curva' in t for t in texts), texts)
        self.assertFalse(any('curva' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
