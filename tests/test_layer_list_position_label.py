"""Tests for fusion-layer-list-position-label (offscreen Qt).

A V2 image layer's effective position decides where the render
centres it over the base video: layer_position_at (the helper the
render and the preview share) is (0.5, 0.8) for a default layer,
(0.2, 0.3) for one placed there, and a position envelope
(0.2, 0.3) -> (0.8, 0.9) sweeps through (0.5, 0.6) at mid-layer.
The timeline block already labels it ('pos 0.20,0.30',
'pos env 0.20-0.80,0.30-0.90'), but the layer list
(_refresh_layers) named only file, composition start and
duration: measured probe, layers at the default position, at
(0.2, 0.3) and with that envelope all read byte-identical in the
list ('V2  \u25a7  foto.png  \u00b7  1.0s / 3.0s', SAME_LIST=True for both
pairs). The list item must label the effective range from
layer_position_range with the timeline's 'pos' wording, and keep
the exact previous text at the default position (0.5, 0.8 on
both axes, or the keys absent); A3 items never gain the suffix.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow
except ImportError:
    QApplication = None

OLD_V2 = 'V2  \u25a7  foto.png  \u00b7  1.0s / 3.0s'
OLD_A3 = 'A3  \u266b  musica.wav  \u00b7  0.0s / 4.0s'


class _FakeDoc:
    def __init__(self, images=(), audio=()):
        self.layers = {'images': list(images), 'audio': list(audio)}


def _image(**overrides):
    layer = {'path': '/tmp/foto.png', 'start': 1.0, 'end': 4.0}
    layer.update(overrides)
    return layer


def _audio(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.8, 'source_start': 0.0}
    layer.update(overrides)
    return layer


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class LayerListPositionLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _items(self, doc):
        win = StudioWindow()
        win.document = doc
        win._refresh_layers()
        self.app.processEvents()
        items = [(win.layer_list.item(i).text(),
                  win.layer_list.item(i).data(Qt.ItemDataRole.UserRole))
                 for i in range(win.layer_list.count())]
        win.close()
        return items

    def test_fixed_position_labels_its_point(self):
        items = self._items(_FakeDoc(images=[_image(x=0.2, y=0.3)]))
        self.assertEqual(items, [(OLD_V2 + '  \u00b7  pos 0.20,0.30',
                                  ('images', 0))])

    def test_x_only_displacement_labels_its_point(self):
        items = self._items(_FakeDoc(images=[_image(x=0.2)]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  pos 0.20,0.80')

    def test_envelope_layer_labels_its_range(self):
        layer = _image(position_envelope=[{'t': 0.0, 'x': 0.2, 'y': 0.3},
                                          {'t': 3.0, 'x': 0.8, 'y': 0.9}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  pos 0.20\u20130.80,0.30\u20130.90')

    def test_envelope_mid_extreme_labels_its_range(self):
        layer = _image(position_envelope=[{'t': 0.0, 'x': 0.5, 'y': 0.8},
                                          {'t': 1.5, 'x': 0.2, 'y': 0.3},
                                          {'t': 3.0, 'x': 0.5, 'y': 0.8}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  pos 0.20\u20130.50,0.30\u20130.80')

    def test_default_position_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image(x=0.5, y=0.8)]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_absent_position_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image()]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_position_combines_after_opacity(self):
        layer = _image(opacity=0.5, x=0.2, y=0.3)
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  op 50%  \u00b7  pos 0.20,0.30')

    def test_default_and_fixed_layers_differ(self):
        items = self._items(_FakeDoc(images=[_image(),
                                             _image(x=0.2, y=0.3)]))
        self.assertEqual(items[0][0], OLD_V2)
        self.assertEqual(items[1][0], OLD_V2 + '  \u00b7  pos 0.20,0.30')
        self.assertEqual(items[1][1], ('images', 1))

    def test_audio_items_never_gain_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image(x=0.2, y=0.3)],
                                     audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  pos 0.20,0.30')
        self.assertEqual(items[1], (OLD_A3, ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
