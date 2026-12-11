"""Tests for fusion-a3-timeline-source-start-label (offscreen Qt).

An A3 layer's source_start selects the fragment inside its file:
the render trims with atrim=start=source_start, the waveform and
the meters decode that same slice, and the layer panel edits it as
'Inicio dentro de audio (s)'. Measured probe: a two-tone WAV (loud
first half, quiet second half) peaks 0.898 from source_start 0 and
0.090 from source_start 1.5, yet both layers painted the identical
timeline label/tooltip ('two-tone.wav  80%' / 'volumen 0.80'), so
which fragment plays was invisible in the block. The block must
label a non-zero source_start, and keep the exact previous
label/tooltip when it is 0 or absent.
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
             'gain': 0.8, 'source_start': 0.0}
    layer.update(overrides)
    return layer


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, audio):
        self.layers = {'images': [], 'audio': audio}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineSourceStartLabelTests(unittest.TestCase):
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

    def test_offset_layer_labels_its_source_start(self):
        texts, tips = self._paint([_layer(source_start=30.0)])
        self.assertTrue(any('desde 30.0s' in t for t in texts), texts)
        self.assertTrue(
            any('inicio en el archivo 30.00 s' in t for t in tips), tips)

    def test_fractional_offset_labels_with_one_decimal(self):
        texts, tips = self._paint([_layer(source_start=1.5)])
        self.assertTrue(any('desde 1.5s' in t for t in texts), texts)
        self.assertTrue(
            any('inicio en el archivo 1.50 s' in t for t in tips), tips)

    def test_zero_offset_keeps_the_old_label(self):
        texts, tips = self._paint([_layer(source_start=0.0)])
        self.assertTrue(any(t.endswith('  80%') for t in texts), texts)
        self.assertTrue(any('volumen 0.80' in t for t in tips), tips)
        self.assertFalse(any('desde' in t for t in texts), texts)
        self.assertFalse(any('inicio en el archivo' in t for t in tips), tips)

    def test_absent_offset_keeps_the_old_label(self):
        layer = _layer()
        del layer['source_start']
        texts, tips = self._paint([layer])
        self.assertTrue(any(t.endswith('  80%') for t in texts), texts)
        self.assertFalse(any('desde' in t for t in texts), texts)
        self.assertFalse(any('inicio en el archivo' in t for t in tips), tips)

    def test_offset_combines_with_gain_and_pan_labels(self):
        texts, tips = self._paint([_layer(source_start=12.0, pan=-1.0)])
        self.assertTrue(any('pan -1.00' in t and 'desde 12.0s' in t
                            for t in texts), texts)
        self.assertTrue(any('pan -1.00' in t and
                            'inicio en el archivo 12.00 s' in t
                            for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
