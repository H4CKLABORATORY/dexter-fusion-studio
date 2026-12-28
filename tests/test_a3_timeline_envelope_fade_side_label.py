"""Tests for fusion-a3-timeline-envelope-fade-side-label (offscreen Qt).

An A3 track's fades multiply its gain envelope in the render
(layer_gain_at and _volume_filter compose envelope x fade), and
layer_gain_range already folds the fades into the 'env' range --
but the envelope branch of the timeline block named neither the
fade side nor its duration. Measured probe: a 10 s track with a
0 -> 1 -> 0 envelope over its span painted the identical label
'env 0%-100%' and tooltip 'volumen env 0.00-1.00' with no fades,
with a 2 s fade-in, with a 3 s fade-out and with both, while
layer_gain_at at 1 s is 0.20 (no fade / fade-out) vs 0.10
(fade-in) and at 9 s is 0.20 (no fade / fade-in) vs 0.0667
(fade-out). The fade branch already names side and duration
(pieza fusion-a3-timeline-fade-side-label); the envelope branch
must name them too, with the same wording. Enveloped tracks
without effective fades keep the exact previous label/tooltip.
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


_ENV = [{'t': 0.0, 'gain': 0.0}, {'t': 5.0, 'gain': 1.0},
        {'t': 10.0, 'gain': 0.0}]


def _layer(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 10.0,
             'gain': 0.8, 'gain_envelope': [dict(k) for k in _ENV]}
    layer.update(overrides)
    return layer


class _FakeDoc:
    output_duration = 10.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineA3EnvelopeFadeSideLabelTests(unittest.TestCase):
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

    def test_envelope_fade_in_labels_side_and_duration(self):
        texts, tips = self._paint([_layer(fade_in=2.0)])
        self.assertTrue(any('env 0%–100%  ent 2.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('volumen env 0.00–1.00 '
                            '(fade de entrada 2.00 s)' in t
                            for t in tips), tips)
        self.assertFalse(any('salida' in t for t in tips), tips)

    def test_envelope_fade_out_labels_side_and_duration(self):
        texts, tips = self._paint([_layer(fade_out=3.0)])
        self.assertTrue(any('env 0%–100%  sal 3.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('volumen env 0.00–1.00 '
                            '(fade de salida 3.00 s)' in t
                            for t in tips), tips)
        self.assertFalse(any('entrada' in t for t in tips), tips)

    def test_envelope_both_fades_label_both_sides(self):
        texts, tips = self._paint([_layer(fade_in=2.0, fade_out=3.0)])
        self.assertTrue(any('env 0%–100%  ent 2.0s sal 3.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('fades de entrada 2.00 s y salida 3.00 s'
                            in t for t in tips), tips)

    def test_envelope_fade_in_and_out_paint_differ(self):
        in_paint = self._paint([_layer(fade_in=2.0)])
        out_paint = self._paint([_layer(fade_out=3.0)])
        plain_paint = self._paint([_layer()])
        self.assertNotEqual(in_paint, out_paint)
        self.assertNotEqual(plain_paint, in_paint)
        self.assertNotEqual(plain_paint, out_paint)

    def test_envelope_partial_range_labels_its_true_range(self):
        texts, tips = self._paint([_layer(
            duration=4.0,
            gain_envelope=[{'t': 0.0, 'gain': 0.5},
                           {'t': 4.0, 'gain': 0.5}],
            fade_in=1.0)])
        self.assertTrue(any('env 0%–50%  ent 1.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('volumen env 0.00–0.50 '
                            '(fade de entrada 1.00 s)' in t
                            for t in tips), tips)

    def test_envelope_curved_fade_keeps_curve_after_side(self):
        texts, tips = self._paint([_layer(
            duration=4.0,
            gain_envelope=[{'t': 0.0, 'gain': 0.2},
                           {'t': 4.0, 'gain': 1.0}],
            fade_in=1.0, fade_in_curve='exponential')])
        self.assertTrue(any('env 0%–100%  ent 1.0s  curva exp' in t
                            for t in texts), texts)
        self.assertTrue(any('curva de fade de entrada exponencial'
                            in t for t in tips), tips)

    def test_envelope_without_fades_keeps_the_old_paint(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t.endswith('env 0%–100%')
                            for t in texts), texts)
        self.assertTrue(any(t == 'Música exportable: musica.wav'
                            ' · volumen env 0.00–1.00'
                            for t in tips), tips)
        self.assertFalse(any('fade' in t for t in texts), texts)
        self.assertFalse(any('fade' in t for t in tips), tips)

    def test_envelope_zero_fades_keeps_the_old_paint(self):
        texts, tips = self._paint([_layer(fade_in=0.0, fade_out=0.0)])
        self.assertTrue(any(t.endswith('env 0%–100%')
                            for t in texts), texts)
        self.assertFalse(any('ent' in t.split('env')[-1]
                             for t in texts if 'env' in t), texts)
        self.assertFalse(any('fade' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
