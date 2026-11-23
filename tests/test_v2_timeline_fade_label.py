"""Tests for fusion-v2-timeline-fade-label (offscreen Qt).

A V2 layer's fades multiply its effective opacity at the edges
(layer_opacity_at), so a layer that only fades in, one that only
fades out and one that fades both ways can look opposite at the
same instant. Measured probe: three layers over 0-4 s at opacity
1 with 2 s fades painted the identical label 'op 0%-100%' and
tooltip 'opacidad 0.00-1.00', while layer_opacity_at at 0.5 s is
0.25 (fade in) vs 1.00 (fade out) and at 3.5 s the reverse. The
timeline block must name the fade cause and side/duration in the
opacity slot (the A3 block already names its fades); layers with
an opacity envelope keep the 'env' label (its range already
includes the fades, as in A3), and layers without effective
fades keep the exact previous label/tooltip.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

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


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineV2FadeLabelTests(unittest.TestCase):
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

    def test_fade_in_layer_labels_cause_side_and_duration(self):
        texts, tips = self._paint([_layer(fade_in=2.0)])
        self.assertTrue(any('op fade 0%–100%  ent 2.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('opacidad fade 0.00–1.00 '
                            '(fade de entrada 2.00 s)' in t
                            for t in tips), tips)
        self.assertFalse(any('salida' in t for t in tips), tips)

    def test_fade_out_layer_labels_cause_side_and_duration(self):
        texts, tips = self._paint([_layer(fade_out=2.0)])
        self.assertTrue(any('op fade 0%–100%  sal 2.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('opacidad fade 0.00–1.00 '
                            '(fade de salida 2.00 s)' in t
                            for t in tips), tips)
        self.assertFalse(any('entrada' in t for t in tips), tips)

    def test_fade_in_and_out_labels_differ(self):
        in_texts, _ = self._paint([_layer(fade_in=2.0)])
        out_texts, _ = self._paint([_layer(fade_out=2.0)])
        self.assertNotEqual(in_texts, out_texts)

    def test_both_fades_label_both_sides(self):
        texts, tips = self._paint([_layer(fade_in=2.0, fade_out=1.0)])
        self.assertTrue(any('op fade 0%–100%  ent 2.0s sal 1.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('fades de entrada 2.00 s y salida 1.00 s'
                            in t for t in tips), tips)

    def test_fade_on_partial_opacity_labels_its_true_range(self):
        texts, tips = self._paint([_layer(opacity=0.6, fade_in=1.0)])
        self.assertTrue(any('op fade 0%–60%  ent 1.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('opacidad fade 0.00–0.60' in t
                            for t in tips), tips)

    def test_envelope_layer_with_fades_keeps_env_label(self):
        texts, tips = self._paint([_layer(
            opacity_envelope=[{'t': 0.0, 'opacity': 0.0},
                              {'t': 4.0, 'opacity': 1.0}],
            fade_in=1.0)])
        self.assertTrue(any('op env 0%–100%' in t for t in texts), texts)
        self.assertTrue(any('opacidad env 0.00–1.00' in t
                            for t in tips), tips)
        self.assertFalse(any('op fade' in t for t in texts), texts)

    def test_plain_full_opacity_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png'
                            for t in tips), tips)
        self.assertFalse(any('fade' in t for t in texts), texts)

    def test_fixed_opacity_keeps_the_old_label(self):
        texts, tips = self._paint([_layer(opacity=0.6)])
        self.assertTrue(any('op 60%' in t for t in texts), texts)
        self.assertTrue(any('opacidad 0.60' in t for t in tips), tips)
        self.assertFalse(any('op fade' in t for t in texts), texts)


if __name__ == '__main__':
    unittest.main()
