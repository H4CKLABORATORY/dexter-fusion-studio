"""Tests for fusion-v2-timeline-flip-label (offscreen Qt).

layer_flip_modes must report the distinct effective flip modes of
a V2 image layer in visit order (the envelope replaces the fixed
flip in the render; a flip is discrete, so there is no range), and
the Qt timeline block must label that flip instead of leaving it
invisible: no flip keeps the exact previous label/tooltip, a fixed
flip shows its mode, and an enveloped layer labels its modes.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.composition_layers import layer_flip_modes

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


class LayerFlipModesTests(unittest.TestCase):
    def test_no_flip_is_none_only(self):
        self.assertEqual(layer_flip_modes(_layer()), ('none',))

    def test_fixed_flip_is_the_only_mode(self):
        self.assertEqual(layer_flip_modes(_layer(flip='horizontal')),
                         ('horizontal',))

    def test_envelope_modes_in_visit_order(self):
        layer = _layer(flip_envelope=[{'t': 0.0, 'flip': 'none'},
                                      {'t': 2.0, 'flip': 'vertical'}])
        self.assertEqual(layer_flip_modes(layer), ('none', 'vertical'))

    def test_envelope_replaces_fixed_flip(self):
        layer = _layer(flip='both',
                       flip_envelope=[{'t': 0.0, 'flip': 'horizontal'},
                                      {'t': 2.0, 'flip': 'vertical'}])
        self.assertEqual(layer_flip_modes(layer), ('horizontal', 'vertical'))

    def test_repeated_modes_collapse(self):
        layer = _layer(flip_envelope=[{'t': 0.0, 'flip': 'horizontal'},
                                      {'t': 1.0, 'flip': 'vertical'},
                                      {'t': 2.0, 'flip': 'horizontal'},
                                      {'t': 3.0, 'flip': 'horizontal'}])
        self.assertEqual(layer_flip_modes(layer), ('horizontal', 'vertical'))

    def test_envelope_all_none_is_none_only(self):
        layer = _layer(flip_envelope=[{'t': 0.0, 'flip': 'none'},
                                      {'t': 2.0, 'flip': 'none'}])
        self.assertEqual(layer_flip_modes(layer), ('none',))

    def test_no_end_falls_back_to_flip_at_start(self):
        # layer_flip_at's own contract: without an end the layer is
        # outside its window everywhere, so its effective flip is none.
        layer = _layer(flip='vertical')
        del layer['end']
        self.assertEqual(layer_flip_modes(layer), ('none',))


class _FakeDoc:
    output_duration = 4.0
    clips = []

    def __init__(self, images):
        self.layers = {'images': images, 'audio': []}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineFlipLabelTests(unittest.TestCase):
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

    def test_envelope_layer_labels_its_flip_modes(self):
        texts, tips = self._paint([_layer(
            flip_envelope=[{'t': 0.0, 'flip': 'none'},
                           {'t': 2.0, 'flip': 'vertical'}])])
        self.assertTrue(any('flip env V' in t for t in texts), texts)
        self.assertTrue(any('volteo env ninguno→vertical' in t for t in tips), tips)

    def test_fixed_flip_layer_labels_its_flip(self):
        texts, tips = self._paint([_layer(flip='horizontal')])
        self.assertTrue(any('flip H' in t for t in texts), texts)
        self.assertTrue(any('volteo horizontal' in t for t in tips), tips)

    def test_both_flip_layer_labels_hv(self):
        texts, tips = self._paint([_layer(flip='both')])
        self.assertTrue(any('flip HV' in t for t in texts), texts)
        self.assertTrue(any('volteo ambos' in t for t in tips), tips)

    def test_no_flip_layer_keeps_the_old_label(self):
        texts, tips = self._paint([_layer()])
        self.assertTrue(any(t == '▧  overlay.png' for t in texts), texts)
        self.assertTrue(any(t == 'Overlay exportable: overlay.png'
                            for t in tips), tips)
        self.assertFalse(any('volteo' in t for t in tips), tips)


if __name__ == '__main__':
    unittest.main()
