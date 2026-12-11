"""Tests for fusion-a3-timeline-fade-side-label (offscreen Qt).

An A3 track's fades multiply its effective gain at the edges
(layer_gain_at), so a track that only fades in, one that only
fades out and one that fades both ways can sound opposite at the
same instant. Measured probe: three tracks over 0-4 s at gain
0.8 with 2 s fades painted the identical label 'fade 0%-80%' and
tooltip 'volumen fade 0.00-0.80', while layer_gain_at at 0.5 s is
0.20 (fade in) vs 0.80 (fade out) and at 3.5 s the reverse. The
timeline block already named the fade cause (pieza
fusion-a3-timeline-fade-label) and the V2 block names side and
duration (pieza fusion-v2-timeline-fade-label); the A3 block must
name side and duration too. Tracks with a gain envelope keep the
'env' label (its range already includes the fades), and tracks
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


def _layer(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.8}
    layer.update(overrides)
    return layer


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineA3FadeSideLabelTests(unittest.TestCase):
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

    def test_fade_in_labels_side_and_duration(self):
        texts, tips = self._paint([_layer(fade_in=2.0)])
        self.assertTrue(any('fade 0%–80%  ent 2.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('volumen fade 0.00–0.80 '
                            '(fade de entrada 2.00 s)' in t
                            for t in tips), tips)
        self.assertFalse(any('salida' in t for t in tips), tips)

    def test_fade_out_labels_side_and_duration(self):
        texts, tips = self._paint([_layer(fade_out=2.0)])
        self.assertTrue(any('fade 0%–80%  sal 2.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('volumen fade 0.00–0.80 '
                            '(fade de salida 2.00 s)' in t
                            for t in tips), tips)
        self.assertFalse(any('entrada' in t for t in tips), tips)

    def test_fade_in_and_out_labels_differ(self):
        in_texts, _ = self._paint([_layer(fade_in=2.0)])
        out_texts, _ = self._paint([_layer(fade_out=2.0)])
        self.assertNotEqual(in_texts, out_texts)

    def test_both_fades_label_both_sides(self):
        texts, tips = self._paint([_layer(fade_in=2.0, fade_out=1.0)])
        self.assertTrue(any('fade 0%–80%  ent 2.0s sal 1.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('fades de entrada 2.00 s y salida 1.00 s'
                            in t for t in tips), tips)

    def test_fade_on_partial_gain_labels_its_true_range(self):
        texts, tips = self._paint([_layer(gain=0.5, fade_in=1.0)])
        self.assertTrue(any('fade 0%–50%  ent 1.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('volumen fade 0.00–0.50' in t
                            for t in tips), tips)

    def test_envelope_with_fades_keeps_env_label(self):
        texts, tips = self._paint([_layer(
            gain_envelope=[{'t': 0.0, 'gain': 0.2},
                           {'t': 4.0, 'gain': 1.0}],
            fade_in=1.0)])
        self.assertTrue(any('env 0%–100%' in t for t in texts), texts)
        self.assertTrue(any('volumen env 0.00–1.00' in t
                            for t in tips), tips)
        self.assertFalse(any('volumen fade' in t for t in tips), tips)

    def test_plain_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t.endswith('  80%') for t in texts), texts)
        self.assertTrue(any('volumen 0.80' in t for t in tips), tips)
        self.assertFalse(any('fade' in t for t in texts), texts)
        self.assertFalse(any('fade' in t for t in tips), tips)

    def test_zero_fades_keep_the_old_label(self):
        texts, tips = self._paint([_layer(fade_in=0.0, fade_out=0.0)])
        self.assertTrue(any(t.endswith('  80%') for t in texts), texts)
        self.assertFalse(any('fade' in t for t in texts), texts)


if __name__ == '__main__':
    unittest.main()
