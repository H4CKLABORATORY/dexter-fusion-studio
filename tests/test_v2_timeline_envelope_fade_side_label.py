"""Tests for fusion-v2-timeline-envelope-fade-side-label (offscreen Qt).

The V2 block of an image layer WITH an opacity envelope must also
name the side and duration of its fades: layer_opacity_at composes
envelope x fade and layer_opacity_range already includes the fades,
but the envelope branch named neither side nor duration (the fade
branch does). Before this piece, a 10 s layer with envelope
0 -> 1 -> 0 painted byte-identical labels/tooltips with no fades,
with a 2 s fade-in, with a 3 s fade-out and with both, while its
real opacity at 1 s is 0.20 vs 0.10 and at 9 s 0.20 vs 0.0667.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_opacity_at

try:
    from PySide6.QtWidgets import (QApplication, QGraphicsRectItem,
                                   QGraphicsSimpleTextItem)
    from fusion.studio_qt import TimelineCanvas
except ImportError:
    QApplication = None

ENV = [{'t': 0.0, 'opacity': 0.0}, {'t': 5.0, 'opacity': 1.0},
       {'t': 10.0, 'opacity': 0.0}]


def _layer(**overrides):
    layer = {'path': '/tmp/overlay.png', 'start': 0.0, 'end': 10.0,
             'opacity': 1.0, 'opacity_envelope': list(ENV)}
    layer.update(overrides)
    return layer


class EnvelopeFadeOpacityAtTests(unittest.TestCase):
    def test_fades_multiply_the_enveloped_opacity(self):
        self.assertEqual(layer_opacity_at(_layer(), 1.0), 0.2)
        self.assertEqual(layer_opacity_at(_layer(fade_in=2.0), 1.0), 0.1)
        self.assertEqual(layer_opacity_at(_layer(fade_out=3.0), 9.0), 0.0667)
        self.assertEqual(layer_opacity_at(_layer(), 9.0), 0.2)


class _FakeDoc:
    output_duration = 10.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineEnvelopeFadeSideLabelTests(unittest.TestCase):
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

    def test_fade_in_on_envelope_is_named(self):
        texts, tips = self._paint([_layer(fade_in=2.0)])
        self.assertTrue(any('op env 0%–100%  ent 2.0s' in t for t in texts), texts)
        self.assertTrue(any('opacidad env 0.00–1.00 (fade de entrada 2.00 s)' in t for t in tips), tips)

    def test_fade_out_on_envelope_is_named(self):
        texts, tips = self._paint([_layer(fade_out=3.0)])
        self.assertTrue(any('op env 0%–100%  sal 3.0s' in t for t in texts), texts)
        self.assertTrue(any('opacidad env 0.00–1.00 (fade de salida 3.00 s)' in t for t in tips), tips)

    def test_both_fades_on_envelope_are_named(self):
        texts, tips = self._paint([_layer(fade_in=2.0, fade_out=3.0)])
        self.assertTrue(any('op env 0%–100%  ent 2.0s sal 3.0s' in t for t in texts), texts)
        self.assertTrue(any('fades de entrada 2.00 s y salida 3.00 s' in t for t in tips), tips)

    def test_fade_in_differs_from_fade_out_and_from_no_fade(self):
        plain = self._paint([_layer()])
        pin = self._paint([_layer(fade_in=2.0)])
        pout = self._paint([_layer(fade_out=3.0)])
        self.assertNotEqual(plain, pin)
        self.assertNotEqual(plain, pout)
        self.assertNotEqual(pin, pout)

    def test_partial_range_with_fade_in(self):
        texts, tips = self._paint([_layer(
            opacity_envelope=[{'t': 0.0, 'opacity': 0.5}, {'t': 10.0, 'opacity': 0.5}],
            fade_in=1.0)])
        self.assertTrue(any('op env 0%–50%  ent 1.0s' in t for t in texts), texts)

    def test_nonlinear_fade_curve_marker_follows_the_side_segment(self):
        texts, tips = self._paint([_layer(fade_in=1.0, fade_in_curve='exponential')])
        self.assertTrue(any('op env 0%–100%  ent 1.0s  curva exp' in t for t in texts), texts)

    def test_no_fades_keeps_the_old_paint(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png  op env 0%–100%' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png · opacidad env 0.00–1.00' for t in tips), tips)

    def test_zero_fades_keep_the_old_paint(self):
        texts, tips = self._paint([_layer(fade_in=0.0, fade_out=0.0)])
        self.assertTrue(any(t == '▧  overlay.png  op env 0%–100%' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png · opacidad env 0.00–1.00' for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
